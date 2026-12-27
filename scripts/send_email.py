#!/usr/bin/env python3
"""Render index.html as a minimal editorial HTML email and send via Brevo v3 API."""

import argparse
import datetime
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request

BREVO_API_BASE = "https://api.brevo.com/v3"
DEFAULT_SITE_URL = "https://vienna.niceweatherwerehaving.com"
DEFAULT_SENDER_NAME = "Vienna & Austria Daily Briefing"

FONT_SERIF = "Georgia, 'Times New Roman', serif"
FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
FONT_MONO = "'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"

COLOR_BG = "#FFFFFF"
COLOR_TINT = "#F4F6F8"
COLOR_INK = "#14191F"
COLOR_INK2 = "#2C353F"
COLOR_MUTE = "#4A5662"
COLOR_HAIR = "#D3DBE2"
COLOR_ACCENT = "#1E5C4E"
COLOR_ACCENT_TEXT = "#14453A"
COLOR_ACCENT_2 = "#8A2C3D"
COLOR_ACCENT_2_TEXT = "#6E1F2E"


def strip_tags(fragment: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", fragment)).strip())


def style_links(fragment: str) -> str:
    """Apply consistent pine-green inline link styles for email clients."""
    def _repl(match: re.Match) -> str:
        attrs = match.group(1)
        if "style=" in attrs.lower():
            return match.group(0)
        return (
            f'<a{attrs} style="color:{COLOR_ACCENT_TEXT};'
            f'text-decoration:underline;text-underline-offset:2px;">'
        )
    return re.sub(r"<a\b([^>]*)>", _repl, fragment, flags=re.I)


def extract_section(page_html: str, section_id: str) -> str:
    m = re.search(
        rf'<section\b[^>]*id="{re.escape(section_id)}"[^>]*>(.*?)</section>',
        page_html,
        flags=re.S | re.I,
    )
    return m.group(1).strip() if m else ""


def extract_heading(section_html: str, fallback: str) -> str:
    m = re.search(r"<h2[^>]*>(.*?)</h2>", section_html, flags=re.S | re.I)
    return strip_tags(m.group(1)) if m else fallback


def render_section_header(title: str) -> str:
    return (
        f'<tr><td style="padding:28px 0 12px 0;border-top:1px solid {COLOR_HAIR};">'
        f'<h2 style="margin:0;font-family:{FONT_SERIF};font-size:22px;line-height:1.25;'
        f'font-weight:700;color:{COLOR_INK};">{html.escape(title)}</h2>'
        f"</td></tr>"
    )


def wrap_html_lines(doc: str, max_len: int = 800) -> str:
    """Ensure no HTML line exceeds SMTP's 998-char line limit by breaking safely."""
    doc = re.sub(r"(</(?:tr|td|table|div|li|ol|ul|h[1-6]|p)>)(<)", r"\1\n\2", doc)
    out_lines: list[str] = []
    for line in doc.splitlines():
        if len(line) <= max_len:
            out_lines.append(line)
            continue
        parts = re.split(r"(<[^>]+>)", line)
        cur = ""
        for part in parts:
            if not part:
                continue
            if part.startswith("<"):
                if cur and len(cur) + len(part) > max_len:
                    out_lines.append(cur.rstrip())
                    cur = part
                else:
                    cur += part
            else:
                for token in re.split(r"(\s+)", part):
                    if not token:
                        continue
                    if cur and len(cur) + len(token) > max_len and token.isspace():
                        out_lines.append(cur.rstrip())
                        cur = ""
                    else:
                        cur += token
        if cur:
            out_lines.append(cur.rstrip())
    return "\n".join(out_lines) + "\n"


def render_austria_section(section_html: str) -> str:
    if not section_html:
        return ""
    title = extract_heading(section_html, "[🇦🇹 Austria National]")
    blocks = re.findall(
        r'<div class="story-block">(.*?)</div>(?=\s*(?:<div class="story-block">|</div>))',
        section_html,
        flags=re.S,
    )
    rows = [render_section_header(title)]
    if not blocks:
        # Fallback: strip outer wrappers and render paragraphs
        paras = re.findall(r"<p[^>]*>(.*?)</p>", section_html, flags=re.S)
        for p in paras:
            rows.append(
                f'<tr><td style="padding:0 0 14px 0;font-family:{FONT_SANS};font-size:15px;'
                f'line-height:1.6;color:{COLOR_INK2};">{style_links(p)}</td></tr>'
            )
        return "".join(rows)

    for idx, block in enumerate(blocks):
        m_meta = re.search(r'<div class="meta-line">(.*?)</div>', block, flags=re.S)
        m_h3 = re.search(r"<h3[^>]*>(.*?)</h3>", block, flags=re.S)
        m_p = re.search(r"<p[^>]*>(.*?)</p>", block, flags=re.S)

        border_top = f"border-top:1px solid {COLOR_HAIR};padding-top:16px;" if idx > 0 else "padding-top:4px;"
        parts = []
        if m_meta:
            parts.append(
                f'<div style="font-family:{FONT_MONO};font-size:11px;color:{COLOR_MUTE};'
                f'margin:0 0 4px 0;">{html.escape(strip_tags(m_meta.group(1)))}</div>'
            )
        if m_h3:
            parts.append(
                f'<div style="font-family:{FONT_SANS};font-size:16px;line-height:1.35;'
                f'font-weight:700;color:{COLOR_INK};margin:0 0 6px 0;">{style_links(m_h3.group(1))}</div>'
            )
        if m_p:
            parts.append(
                f'<div style="font-family:{FONT_SANS};font-size:15px;line-height:1.6;'
                f'color:{COLOR_INK2};margin:0;">{style_links(m_p.group(1))}</div>'
            )
        rows.append(f'<tr><td style="{border_top}padding-bottom:16px;">{"".join(parts)}</td></tr>')
    return "".join(rows)


def render_vienna_section(section_html: str, band_html: str) -> str:
    if not section_html and not band_html:
        return ""
    rows = []
    if section_html:
        title = extract_heading(section_html, "[🏛️ Vienna Local]")
        rows.append(render_section_header(title))
        cards = re.findall(
            r'<div class="col-item([^"]*)">(.*?)</div>(?=\s*(?:<div class="col-item|</div>))',
            section_html,
            flags=re.S,
        )
        for cls_extra, card in cards:
            accent = COLOR_ACCENT_2 if "alt" in cls_extra else COLOR_ACCENT
            m_meta = re.search(r'<div class="meta-line">(.*?)</div>', card, flags=re.S)
            m_h3 = re.search(r"<h3[^>]*>(.*?)</h3>", card, flags=re.S)
            m_p = re.search(r"<p[^>]*>(.*?)</p>", card, flags=re.S)
            parts = []
            if m_meta:
                parts.append(
                    f'<div style="font-family:{FONT_MONO};font-size:11px;color:{COLOR_MUTE};'
                    f'margin:0 0 4px 0;">{html.escape(strip_tags(m_meta.group(1)))}</div>'
                )
            if m_h3:
                parts.append(
                    f'<div style="font-family:{FONT_SANS};font-size:16px;line-height:1.35;'
                    f'font-weight:700;color:{COLOR_INK};margin:0 0 6px 0;">{style_links(m_h3.group(1))}</div>'
                )
            if m_p:
                parts.append(
                    f'<div style="font-family:{FONT_SANS};font-size:15px;line-height:1.6;'
                    f'color:{COLOR_INK2};margin:0;">{style_links(m_p.group(1))}</div>'
                )
            rows.append(
                f'<tr><td style="padding:12px 0 16px 0;">'
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
                f'<tr><td style="border-top:2px solid {accent};padding-top:10px;">{"".join(parts)}</td></tr>'
                f"</table></td></tr>"
            )

    if band_html:
        m_h3 = re.search(r"<h3[^>]*>(.*?)</h3>", band_html, flags=re.S)
        m_p = re.search(r"<p[^>]*>(.*?)</p>", band_html, flags=re.S)
        h3_html = (
            f'<div style="font-family:{FONT_SANS};font-size:14px;font-weight:700;'
            f'color:{COLOR_INK};margin:0 0 6px 0;">{style_links(m_h3.group(1))}</div>'
            if m_h3 else ""
        )
        p_html = (
            f'<div style="font-family:{FONT_SANS};font-size:14px;line-height:1.55;'
            f'color:{COLOR_INK2};margin:0;">{style_links(m_p.group(1))}</div>'
            if m_p else ""
        )
        rows.append(
            f'<tr><td style="padding:8px 0 16px 0;">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
            f'style="background-color:{COLOR_TINT};border-left:3px solid {COLOR_ACCENT};">'
            f'<tr><td style="padding:14px 16px;">{h3_html}{p_html}</td></tr>'
            f"</table></td></tr>"
        )
    return "".join(rows)


def render_events_section(section_html: str) -> str:
    if not section_html:
        return ""
    title = extract_heading(section_html, "[🎭 Expat Culture & Events]")
    rows = [render_section_header(title)]

    # Render the events table cleanly for email clients
    m_tbody = re.search(r"<tbody>(.*?)</tbody>", section_html, flags=re.S)
    if m_tbody:
        tr_list = re.findall(r"<tr>(.*?)</tr>", m_tbody.group(1), flags=re.S)
        if tr_list:
            event_rows = []
            for tr in tr_list:
                tds = re.findall(r"<td([^>]*)>(.*?)</td>", tr, flags=re.S)
                if not tds:
                    continue
                col_event = style_links(tds[0][1]) if len(tds) > 0 else ""
                col_when = style_links(tds[1][1]) if len(tds) > 1 else ""
                col_price_cls = tds[2][0] if len(tds) > 2 else ""
                col_price = strip_tags(tds[2][1]) if len(tds) > 2 else ""
                col_notes = style_links(tds[3][1]) if len(tds) > 3 else ""

                price_color = COLOR_INK
                if "price-free" in col_price_cls:
                    price_color = COLOR_ACCENT_TEXT
                elif "price-budget" in col_price_cls:
                    price_color = COLOR_ACCENT_2_TEXT

                notes_div = (
                    f'<div style="font-family:{FONT_SANS};font-size:13px;line-height:1.5;'
                    f'color:{COLOR_MUTE};margin-top:4px;">{col_notes}</div>'
                    if col_notes else ""
                )
                when_parts = re.split(r"<br\s*/?>", col_when, maxsplit=1, flags=re.I)
                if len(when_parts) == 2:
                    when_div = (
                        f'<div style="font-family:{FONT_SANS};font-size:13px;line-height:1.45;'
                        f'color:{COLOR_INK2};margin-top:4px;">{when_parts[0].strip()}</div>'
                        f'<div style="font-family:{FONT_SANS};font-size:13px;line-height:1.45;'
                        f'color:{COLOR_INK2};margin-top:1px;">{when_parts[1].strip()}</div>'
                    )
                else:
                    when_div = (
                        f'<div style="font-family:{FONT_SANS};font-size:13px;line-height:1.45;'
                        f'color:{COLOR_INK2};margin-top:4px;">{col_when}</div>'
                    )
                event_rows.append(
                    f'<tr><td style="padding:12px 0;border-bottom:1px solid {COLOR_HAIR};">'
                    f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
                    f'<tr>'
                    f'<td style="font-family:{FONT_SANS};font-size:14px;line-height:1.45;color:{COLOR_INK2};vertical-align:top;">{col_event}</td>'
                    f'<td align="right" style="font-family:{FONT_MONO};font-size:12px;font-weight:700;color:{price_color};'
                    f'white-space:nowrap;vertical-align:top;padding-left:12px;">{html.escape(col_price)}</td>'
                    f'</tr></table>'
                    f"{when_div}"
                    f"{notes_div}"
                    f"</td></tr>"
                )
            rows.append(
                '<tr><td style="padding:0 0 12px 0;">'
                '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
                + "".join(event_rows)
                + "</table></td></tr>"
            )

    # Render lookahead list if present
    m_h3 = re.search(r"<h3[^>]*>(.*?)</h3>", section_html, flags=re.S)
    m_ul = re.search(r"<ul[^>]*>(.*?)</ul>", section_html, flags=re.S)
    if m_h3:
        rows.append(
            f'<tr><td style="padding:16px 0 8px 0;font-family:{FONT_SANS};font-size:16px;'
            f'font-weight:700;color:{COLOR_INK};">{html.escape(strip_tags(m_h3.group(1)))}</td></tr>'
        )
    if m_ul:
        lis = re.findall(r"<li>(.*?)</li>", m_ul.group(1), flags=re.S)
        for li in lis:
            if not strip_tags(li):
                continue
            rows.append(
                f'<tr><td style="padding:6px 0;border-bottom:1px solid {COLOR_HAIR};'
                f'font-family:{FONT_SANS};font-size:14px;line-height:1.55;color:{COLOR_INK2};">'
                f'<span style="color:{COLOR_ACCENT_TEXT};font-weight:700;">&mdash;</span> '
                f"{style_links(li)}</td></tr>"
            )

    return "".join(rows)


def render_sources_section(section_html: str) -> str:
    if not section_html:
        return ""
    lis = [li for li in re.findall(r"<li>(.*?)</li>", section_html, flags=re.S) if strip_tags(li)]
    if not lis:
        return ""
    items = "".join(
        f'<li style="margin:0 0 4px 0;">{style_links(li)}</li>'
        for li in lis
    )
    return (
        f'<tr><td style="padding:24px 0 8px 0;border-top:1px solid {COLOR_HAIR};">'
        f'<div style="font-family:{FONT_MONO};font-size:11px;letter-spacing:0.06em;'
        f'text-transform:uppercase;color:{COLOR_MUTE};margin:0 0 8px 0;">Sources</div>'
        f'<ol style="margin:0;padding-left:18px;font-family:{FONT_SANS};font-size:12px;'
        f'line-height:1.55;color:{COLOR_MUTE};">{items}</ol>'
        f"</td></tr>"
    )


def build_email_from_index(index_html: str, site_url: str) -> tuple[str, str, str]:
    """Return (subject, preview_text, full_email_html) parsed from index.html."""
    site_url = site_url.rstrip("/")
    logo_url = f"{site_url}/assets/logo.png"
    archive_url = f"{site_url}/archive/"

    m_title = re.search(r"<title>(.*?)</title>", index_html, flags=re.S | re.I)
    subject = (
        strip_tags(m_title.group(1))
        if m_title
        else f"Vienna & Austria Daily Briefing — {datetime.datetime.now(datetime.timezone.utc).strftime('%A, %B %d, %Y')}"
    )

    m_deck = re.search(r'<p class="deck">(.*?)</p>', index_html, flags=re.S | re.I)
    deck_html = m_deck.group(1).strip() if m_deck else (
        "National policy, Vienna transit updates, and free or budget-friendly local events."
    )
    preview_text = strip_tags(deck_html)[:140]

    sec_austria = extract_section(index_html, "austria-national")
    sec_vienna = extract_section(index_html, "vienna-local")
    sec_events = extract_section(index_html, "expat-events")
    sec_sources = extract_section(index_html, "sources")
    m_band = re.search(r'<div class="band">(.*?)</div>', index_html, flags=re.S | re.I)
    band_html = m_band.group(1).strip() if m_band else ""

    body_rows = "".join([
        render_austria_section(sec_austria),
        render_vienna_section(sec_vienna, band_html),
        render_events_section(sec_events),
        render_sources_section(sec_sources),
    ])

    year = datetime.datetime.now(datetime.timezone.utc).year
    subject_esc = html.escape(subject)
    preview_esc = html.escape(preview_text)
    site_url_esc = html.escape(site_url, quote=True)
    archive_url_esc = html.escape(archive_url, quote=True)
    logo_url_esc = html.escape(logo_url, quote=True)

    email_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{subject_esc}</title>
</head>
<body style="margin:0;padding:0;background-color:{COLOR_BG};color:{COLOR_INK};-webkit-font-smoothing:antialiased;">
  <div style="display:none;max-height:0;overflow:hidden;mso-hide:all;">{preview_esc}</div>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:{COLOR_BG};">
    <tr>
      <td align="center" style="padding:24px 16px 40px 16px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;background-color:{COLOR_BG};">
          <!-- Masthead -->
          <tr>
            <td style="padding:0 0 16px 0;border-bottom:2px solid {COLOR_INK};">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td width="44" valign="middle">
                    <a href="{site_url_esc}" style="text-decoration:none;">
                      <img src="{logo_url_esc}" alt="V" width="36" height="36" style="display:block;border:0;width:36px;height:36px;">
                    </a>
                  </td>
                  <td valign="middle" style="padding-left:10px;">
                    <div style="font-family:{FONT_MONO};font-size:11px;letter-spacing:0.08em;text-transform:uppercase;color:{COLOR_ACCENT_TEXT};font-weight:700;">Vienna &amp; Austria Daily Briefing</div>
                    <div style="font-family:{FONT_SANS};font-size:12px;color:{COLOR_MUTE};">Free 2-minute English briefing</div>
                  </td>
                  <td align="right" valign="middle">
                    <a href="{site_url_esc}" style="font-family:{FONT_SANS};font-size:12px;font-weight:600;color:{COLOR_ACCENT_TEXT};text-decoration:underline;white-space:nowrap;">Read online &rarr;</a>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Edition Headline & Deck -->
          <tr>
            <td style="padding:24px 0 20px 0;">
              <h1 style="margin:0 0 10px 0;font-family:{FONT_SERIF};font-size:28px;line-height:1.18;font-weight:700;color:{COLOR_INK};">{subject_esc}</h1>
              <p style="margin:0;font-family:{FONT_SANS};font-size:15px;line-height:1.55;color:{COLOR_INK2};">{style_links(deck_html)}</p>
            </td>
          </tr>

          <!-- Briefing Sections -->
          {body_rows}

          <!-- Share prompt -->
          <tr>
            <td style="padding:20px 0 16px 0;font-family:{FONT_SANS};font-size:13px;line-height:1.5;color:{COLOR_MUTE};">
              Know someone in Vienna who&rsquo;d enjoy a calm 2-minute morning read? Forward this email or share <a href="{site_url_esc}" style="color:{COLOR_ACCENT_TEXT};text-decoration:underline;">{html.escape(site_url.replace("https://", "").replace("http://", ""))}</a>.
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="padding:28px 0 0 0;border-top:2px solid {COLOR_INK};">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td width="34" valign="top">
                    <img src="{logo_url_esc}" alt="V" width="26" height="26" style="display:block;border:0;width:26px;height:26px;">
                  </td>
                  <td valign="top" style="padding-left:10px;font-family:{FONT_SANS};font-size:12px;line-height:1.6;color:{COLOR_MUTE};">
                    <div>&copy; {year} Vienna &amp; Austria Daily Briefing</div>
                    <div style="margin-top:4px;">
                      <a href="{site_url_esc}" style="color:{COLOR_ACCENT_TEXT};text-decoration:underline;">Today&rsquo;s briefing</a>
                      &nbsp;&middot;&nbsp;
                      <a href="{archive_url_esc}" style="color:{COLOR_ACCENT_TEXT};text-decoration:underline;">Archive</a>
                      &nbsp;&middot;&nbsp;
                      <a href="{{{{ mirror }}}}" style="color:{COLOR_ACCENT_TEXT};text-decoration:underline;">View in browser</a>
                      &nbsp;&middot;&nbsp;
                      <a href="{{{{ unsubscribe }}}}" style="color:{COLOR_MUTE};text-decoration:underline;">Unsubscribe</a>
                    </div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""
    return subject, preview_text, wrap_html_lines(email_html)


def brevo_request(method: str, path: str, api_key: str, payload: dict | None = None) -> tuple[int, dict]:
    url = f"{BREVO_API_BASE}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else b""
    req = urllib.request.Request(
        url,
        data=data if method in ("POST", "PUT", "PATCH") else None,
        method=method,
        headers={
            "api-key": api_key,
            "content-type": "application/json",
            "accept": "application/json",
            "user-agent": "ViennaDailyBriefingBot/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace").strip()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Brevo API {method} {path} failed ({exc.code}): {body}") from exc


def parse_list_ids(raw: str) -> list[int]:
    ids = []
    for part in raw.split(","):
        part = part.strip()
        if part:
            ids.append(int(part))
    return ids


def main() -> None:
    parser = argparse.ArgumentParser(description="Send the daily briefing via Brevo.")
    parser.add_argument("--input", default=os.environ.get("OUTPUT_PATH", "index.html"))
    parser.add_argument("--out", default="", help="Optional path to write rendered email HTML.")
    parser.add_argument("--dry-run", action="store_true", help="Render HTML only; do not call Brevo.")
    parser.add_argument("--draft-only", action="store_true", help="Create campaign in Brevo without sending.")
    parser.add_argument(
        "--test-email",
        default=os.environ.get("TEST_EMAIL", "").strip(),
        help="Send only a test email to this address instead of the full list.",
    )
    args = parser.parse_args()

    dry_run = args.dry_run or os.environ.get("DRY_RUN", "").strip().lower() in ("1", "true", "yes")
    site_url = os.environ.get("SITE_URL", DEFAULT_SITE_URL).strip() or DEFAULT_SITE_URL

    if not os.path.isfile(args.input):
        print(f"ERROR: Input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    with open(args.input, "r", encoding="utf-8") as f:
        index_html = f.read()

    subject, preview_text, email_html = build_email_from_index(index_html, site_url)
    print(f"Prepared email: {subject!r} ({len(email_html)} bytes)")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(email_html)
        print(f"Wrote preview HTML to {args.out}")

    if dry_run:
        print("DRY_RUN enabled — skipping Brevo API calls.")
        return

    api_key = os.environ.get("BREVO_API_KEY", "").strip()
    sender_email = os.environ.get("BREVO_SENDER_EMAIL", "").strip()
    sender_name = os.environ.get("BREVO_SENDER_NAME", DEFAULT_SENDER_NAME).strip() or DEFAULT_SENDER_NAME
    reply_to = os.environ.get("BREVO_REPLY_TO", "").strip()
    list_ids_raw = os.environ.get("BREVO_LIST_ID", "").strip()

    if not api_key or not sender_email:
        print(
            "Brevo not configured yet (missing BREVO_API_KEY or BREVO_SENDER_EMAIL) — skipping email send."
        )
        return

    if not args.test_email and not list_ids_raw:
        print("BREVO_LIST_ID is not set — skipping live email send.")
        return

    date_slug = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    campaign_payload: dict = {
        "name": f"Vienna Daily Briefing — {date_slug}",
        "subject": subject,
        "previewText": preview_text,
        "sender": {"name": sender_name, "email": sender_email},
        "htmlContent": email_html,
    }
    if reply_to:
        campaign_payload["replyTo"] = reply_to
    if list_ids_raw:
        campaign_payload["recipients"] = {"listIds": parse_list_ids(list_ids_raw)}

    status, created = brevo_request("POST", "/emailCampaigns", api_key, campaign_payload)
    campaign_id = created.get("id")
    if not campaign_id:
        raise RuntimeError(f"Unexpected Brevo create response ({status}): {created}")
    print(f"Created Brevo campaign #{campaign_id}")

    if args.draft_only:
        print("Draft-only mode — campaign left as draft in Brevo.")
        return

    if args.test_email:
        recipients = [e.strip() for e in args.test_email.split(",") if e.strip()]
        brevo_request("POST", f"/emailCampaigns/{campaign_id}/sendTest", api_key, {"emailTo": recipients})
        print(f"Sent test email for campaign #{campaign_id} to {', '.join(recipients)}")
        return

    brevo_request("POST", f"/emailCampaigns/{campaign_id}/sendNow", api_key, {})
    print(f"Sent live campaign #{campaign_id} to Brevo list(s) {list_ids_raw}")


if __name__ == "__main__":
    main()
