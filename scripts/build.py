#!/usr/bin/env python3
"""Fetch a published Google Sheet CSV and render the Vienna & Austria Daily Briefing site."""

import argparse
import csv
import datetime
import html
import io
import os
import re
import sys
import urllib.parse
import urllib.request

SHEET_CSV_URL = (
    os.environ.get("SHEET_CSV_URL", "").strip()
    or os.environ.get("DOC_URL", "").strip()
)
OUTPUT_PATH = os.environ.get("OUTPUT_PATH", "index.html")
ARCHIVE_DIR = os.environ.get("ARCHIVE_DIR", "archive").strip()
SIGNUP_ACTION = os.environ.get("SIGNUP_ACTION", "").strip()
SITE_URL = os.environ.get("SITE_URL", "https://vienna.niceweatherwerehaving.com").strip().rstrip("/")
SITE_DESCRIPTION = (
    "A free 2-minute daily briefing for expats and English speakers in Vienna "
    "— national policy, transit updates, and budget-friendly local events."
)


def strip_tags(fragment: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", fragment)).strip())


def is_safe_http_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def render_inline_markdown(text: str) -> str:
    """Convert inline [label](url), **bold**, and *italic* into safe HTML."""
    if not text:
        return ""

    # Tokenize markdown links first so URLs aren't altered by bold/italic regexes
    link_pat = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")
    tokens: list[tuple[str, str]] = []
    pos = 0
    for m in link_pat.finditer(text):
        if m.start() > pos:
            tokens.append(("text", text[pos:m.start()]))
        label = html.escape(m.group(1))
        url = m.group(2).strip()
        if is_safe_http_url(url):
            safe_url = html.escape(url, quote=True)
            tokens.append(
                ("html", f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer">{label}</a>')
            )
        else:
            tokens.append(("text", m.group(0)))
        pos = m.end()
    if pos < len(text):
        tokens.append(("text", text[pos:]))

    out: list[str] = []
    for kind, val in tokens:
        if kind == "html":
            out.append(val)
            continue
        escaped = html.escape(val)
        escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
        escaped = re.sub(r"(?<!\*)\*([^*]+?)\*(?!\*)", r"<em>\1</em>", escaped)
        out.append(escaped)

    return "".join(out)


def bold_key_figures(text_html: str) -> str:
    """Lightly emphasize the first euro amount if not already inside tags/links."""
    if "<strong>" in text_html:
        return text_html
    parts = re.split(r"(<a\b[^>]*>.*?</a>|<[^>]+>)", text_html, flags=re.S)
    out = []
    bolded = False
    for p in parts:
        if p.startswith("<") or bolded:
            out.append(p)
        else:
            new_p, count = re.subn(
                r"(~?€\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?(?:\s*(?:million|billion|less))?)",
                r"<strong>\1</strong>",
                p,
                count=1,
            )
            if count:
                bolded = True
            out.append(new_p)
    return "".join(out)


def format_title_with_optional_link(title: str, url: str, body_html: str) -> str:
    """Escape title and wrap in <a> if url is provided and not already linked in body."""
    title_esc = html.escape(title)
    if url and is_safe_http_url(url) and url not in body_html:
        safe_url = html.escape(url, quote=True)
        return f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer">{title_esc}</a>'
    return title_esc


def build_section_austria(rows: list[dict[str, str]]) -> str:
    """Render Austria National in the asymmetric 2-column split layout."""
    if not rows:
        return ""

    blocks = []
    lead_title = ""
    for idx, row in enumerate(rows):
        meta = row.get("meta_date", "").strip()
        title = row.get("title", "").strip()
        body_html = bold_key_figures(render_inline_markdown(row.get("body", "").strip()))
        url = row.get("url", "").strip()

        if idx == 0 and title:
            lead_title = title

        meta_el = f'<div class="meta-line">{html.escape(meta)}</div>' if meta else ""
        if title:
            title_html = format_title_with_optional_link(title, url, body_html)
            blocks.append(
                f'<div class="story-block">{meta_el}'
                f'<h3>{title_html}</h3>'
                f'<p>{body_html}</p></div>'
            )
        else:
            blocks.append(f'<div class="story-block">{meta_el}<p>{body_html}</p></div>')

    lead_p = f'<p class="measure">{html.escape(lead_title)}.</p>' if lead_title else ""

    return (
        '<section class="sec" id="austria-national">'
        '<div class="split">'
        f'<div class="split-left"><h2>[🇦🇹 Austria National]</h2>{lead_p}</div>'
        f'<div class="split-right">{"".join(blocks)}</div>'
        '</div></section>'
    )


def build_section_vienna(
    rows: list[dict[str, str]],
    transit_notes: list[dict[str, str]],
) -> str:
    """Render Vienna Local as an open 3-column grid plus optional transit note band(s)."""
    if not rows and not transit_notes:
        return ""

    cards = []
    for idx, row in enumerate(rows):
        alt_cls = " alt" if idx % 2 == 1 else ""
        meta = row.get("meta_date", "").strip()
        title = row.get("title", "").strip()
        body_html = bold_key_figures(render_inline_markdown(row.get("body", "").strip()))
        url = row.get("url", "").strip()

        meta_el = f'<div class="meta-line">{html.escape(meta)}</div>' if meta else ""
        if title:
            title_html = format_title_with_optional_link(title, url, body_html)
            cards.append(
                f'<div class="col-item{alt_cls}">{meta_el}'
                f'<h3>{title_html}</h3>'
                f'<p>{body_html}</p></div>'
            )
        else:
            cards.append(f'<div class="col-item{alt_cls}">{meta_el}<p>{body_html}</p></div>')

    grid_html = f'<div class="cols-3">{"".join(cards)}</div>' if cards else ""
    sec_html = (
        '<section class="sec" id="vienna-local">'
        '<h2>[🏛️ Vienna Local]</h2>'
        f'{grid_html}</section>'
    )

    bands = []
    for note in transit_notes:
        title = note.get("title", "").strip() or "Quick transit note"
        body_html = render_inline_markdown(note.get("body", "").strip())
        url = note.get("url", "").strip()
        title_html = format_title_with_optional_link(title, url, body_html)
        bands.append(f'<div class="band"><h3>{title_html}</h3><p>{body_html}</p></div>')

    return sec_html + "".join(bands)


def build_section_events(
    event_rows: list[dict[str, str]],
    lookahead_rows: list[dict[str, str]],
) -> str:
    """Render Expat Culture & Events as an open editorial table plus optional lookahead list."""
    if not event_rows and not lookahead_rows:
        return ""

    parts: list[str] = []

    if event_rows:
        thead_html = (
            "<thead><tr>"
            "<th>Vibe &amp; Event</th>"
            "<th>When &amp; Where</th>"
            "<th>Approx. Price</th>"
            "<th>Notes</th>"
            "</tr></thead>"
        )
        body_rows = []
        for row in event_rows:
            vibe = row.get("vibe", "").strip()
            title = row.get("title", "").strip()
            url = row.get("url", "").strip()
            when_where = row.get("when_where", "").strip()
            price = row.get("price", "").strip()
            notes_html = render_inline_markdown(row.get("body", "").strip())

            if url and is_safe_http_url(url):
                safe_url = html.escape(url, quote=True)
                title_html = f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer">{html.escape(title)}</a>'
            else:
                title_html = html.escape(title)

            if vibe and title_html:
                col1 = f"<strong>{html.escape(vibe)}</strong><br>{title_html}"
            elif vibe:
                col1 = f"<strong>{html.escape(vibe)}</strong>"
            else:
                col1 = title_html

            if "|" in when_where:
                dt_part, where_part = [p.strip() for p in when_where.split("|", 1)]
                col2 = f"<strong>{html.escape(dt_part)}</strong><br>{html.escape(where_part)}"
            elif "\n" in when_where:
                dt_part, where_part = [p.strip() for p in when_where.split("\n", 1)]
                col2 = f"<strong>{html.escape(dt_part)}</strong><br>{html.escape(where_part)}"
            else:
                col2 = html.escape(when_where)

            if re.match(r"^(?:free|first\s+game\s+free)\b", price, re.I):
                price_td = f'<td class="num price-free">{html.escape(price)}</td>'
            elif re.match(r"^~?€\s?\d", price):
                price_td = f'<td class="num price-budget">{html.escape(price)}</td>'
            else:
                price_td = f'<td class="num">{html.escape(price)}</td>'

            body_rows.append(
                f"<tr><td>{col1}</td><td>{col2}</td>{price_td}<td>{notes_html}</td></tr>"
            )

        parts.append(
            f'<div class="table-wrap"><table>{thead_html}<tbody>{"".join(body_rows)}</tbody></table></div>'
        )

    if lookahead_rows:
        li_items = []
        for row in lookahead_rows:
            title = row.get("title", "").strip()
            body_html = render_inline_markdown(row.get("body", "").strip())
            url = row.get("url", "").strip()
            if title:
                title_html = format_title_with_optional_link(title, url, body_html)
                li_items.append(f"<li><strong>{title_html}:</strong> {body_html}</li>")
            else:
                li_items.append(f"<li>{body_html}</li>")
        parts.append(
            '<h3 style="margin-top: 40px;">Also worth knowing</h3>'
            f'<ul class="simple-list measure">{"".join(li_items)}</ul>'
        )

    return (
        '<section class="sec" id="expat-events">'
        '<h2>[🎭 Expat Culture &amp; Events]</h2>'
        f'{"".join(parts)}</section>'
    )


def build_section_sources(
    rendered_html: str,
    all_rows: list[dict[str, str]],
) -> str:
    """Collect unique external URLs in order and render the Sources list."""
    seen: set[str] = set()
    sources: list[tuple[str, str]] = []

    def add_source(url: str, label: str) -> None:
        url = url.strip()
        if not is_safe_http_url(url) or url in seen:
            return
        seen.add(url)
        domain = urllib.parse.urlparse(url).netloc.replace("www.", "")
        label = label.strip()
        display = f"{label} ({domain})" if label and domain not in label.lower() else (label or domain)
        sources.append((url, display))

    # 1. Extract all links rendered inline in document order
    for m in re.finditer(r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>', rendered_html, flags=re.S):
        add_source(html.unescape(m.group(1)), strip_tags(m.group(2)))

    # 2. Include any explicit row URLs (or section=source rows) not already captured
    for row in all_rows:
        url = row.get("url", "").strip()
        if not url:
            continue
        label = row.get("source_label", "").strip() or row.get("title", "").strip()
        add_source(url, label)

    if not sources:
        return ""

    li_items = "".join(
        f'<li><a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{html.escape(display)}</a></li>'
        for url, display in sources
    )
    return (
        '<section class="sec" id="sources">'
        '<h2>Sources</h2>'
        f'<ol class="sources-list">{li_items}</ol>'
        '</section>'
    )


def parse_briefing_csv(csv_text: str) -> tuple[str, str, str, str]:
    """Parse structured briefing CSV into (page_title, hero_title, hero_deck, content_html)."""
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValueError("CSV has no header row.")

    rows: list[dict[str, str]] = []
    for raw_row in reader:
        norm = {
            (k.strip().lower() if k else ""): (v.strip() if isinstance(v, str) else "")
            for k, v in raw_row.items()
            if k is not None
        }
        if any(norm.values()):
            rows.append(norm)

    if not rows:
        raise ValueError("CSV contains no data rows.")

    today_label = datetime.datetime.now(datetime.timezone.utc).strftime("%A, %B %d, %Y")
    hero_title = "Vienna & Austria Daily Briefing"
    meta_date = today_label
    hero_deck = (
        f"Your expat-friendly briefing for {today_label}. "
        "Separated into national news, Vienna municipal updates, and free or budget English-friendly things to do around town."
    )

    austria_rows: list[dict[str, str]] = []
    vienna_rows: list[dict[str, str]] = []
    transit_rows: list[dict[str, str]] = []
    event_rows: list[dict[str, str]] = []
    lookahead_rows: list[dict[str, str]] = []

    for row in rows:
        sec = row.get("section", "").strip().lower()
        if sec == "meta":
            if row.get("title"):
                hero_title = row["title"]
            if row.get("meta_date"):
                meta_date = row["meta_date"]
            if row.get("body"):
                hero_deck = render_inline_markdown(row["body"])
        elif sec in ("austria", "austria_national", "national"):
            austria_rows.append(row)
        elif sec in ("vienna", "vienna_local", "local"):
            vienna_rows.append(row)
        elif sec in ("transit_note", "transit", "note"):
            transit_rows.append(row)
        elif sec in ("event", "events", "expat_events"):
            event_rows.append(row)
        elif sec in ("lookahead", "ongoing", "extra"):
            lookahead_rows.append(row)

    if not (austria_rows or vienna_rows or event_rows):
        raise ValueError(
            "CSV did not contain any austria, vienna, or event rows. "
            "Check that the 'section' column uses values: meta, austria, vienna, transit_note, event, lookahead."
        )

    page_title = f"{hero_title} — {meta_date}" if meta_date and meta_date not in hero_title else hero_title

    sections_out = [
        build_section_austria(austria_rows),
        build_section_vienna(vienna_rows, transit_rows),
        build_section_events(event_rows, lookahead_rows),
    ]
    main_html = "\n\n".join(s for s in sections_out if s)
    sources_html = build_section_sources(main_html, rows)
    combined = f"{main_html}\n\n{sources_html}".strip() if sources_html else main_html

    return page_title, html.escape(hero_title), hero_deck, combined


PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title_plain}</title>
  <meta name="description" content="{site_description}">
  <link rel="icon" type="image/svg+xml" href="{asset_prefix}assets/favicon.svg">
  <meta property="og:type" content="website">
  <meta property="og:title" content="{title_plain}">
  <meta property="og:description" content="{site_description}">
  <meta property="og:image" content="{og_image_url}">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{title_plain}">
  <meta name="twitter:description" content="{site_description}">
  <meta name="twitter:image" content="{og_image_url}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,400;0,9..144,500;0,9..144,600;1,9..144,400&family=Instrument+Serif:ital@0;1&family=JetBrains+Mono:wght@400;500&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root {{
      --paper: #FFFFFF;
      --paper-tint: #F4F6F8;
      --ink: #14191F;
      --ink2: #2C353F;
      --mute: #4A5662;
      --hair: #D3DBE2;
      --accent: #1E5C4E;
      --accent-text: #14453A;
      --accent-2: #8A2C3D;
      --accent-2-text: #6E1F2E;
      --pad-x: clamp(24px, 9vw, 112px);
      --radius: 0px;
    }}

    *, *::before, *::after {{
      box-sizing: border-box;
    }}

    html {{
      scroll-behavior: smooth;
    }}

    body {{
      margin: 0;
      padding: 56px var(--pad-x) 92px;
      background: var(--paper);
      color: var(--ink);
      font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
      font-size: 16px;
      line-height: 1.65;
      -webkit-font-smoothing: antialiased;
    }}

    /* Typography */
    h1, h2, h3 {{
      font-family: 'Fraunces', Georgia, serif;
      color: var(--ink);
      margin: 0;
      font-weight: 500;
      text-wrap: pretty;
    }}

    h1 {{
      font-size: clamp(36px, 4.8vw, 60px);
      line-height: 1.08;
      letter-spacing: -0.025em;
      max-width: 28ch;
    }}

    h2 {{
      font-size: clamp(28px, 3.6vw, 40px);
      line-height: 1.16;
      letter-spacing: -0.015em;
      margin-bottom: 16px;
    }}

    h3 {{
      font-size: 20px;
      line-height: 1.28;
      letter-spacing: -0.01em;
      margin-bottom: 8px;
      font-weight: 600;
      font-family: 'Plus Jakarta Sans', sans-serif;
    }}

    p {{
      margin: 0 0 16px;
      color: var(--ink2);
    }}

    .measure {{
      max-width: 68ch;
    }}

    a {{
      color: var(--accent-text);
      text-decoration: underline;
      text-underline-offset: 3px;
      text-decoration-thickness: 1px;
    }}

    a:hover {{
      text-decoration-thickness: 2px;
    }}

    /* Header & Hero */
    .hero {{
      padding-bottom: 40px;
      border-bottom: 2px solid var(--ink);
    }}

    .deck {{
      margin-top: 20px;
      font-size: 18px;
      line-height: 1.55;
      color: var(--ink2);
      max-width: 64ch;
    }}

    .quick-nav {{
      display: flex;
      flex-wrap: wrap;
      gap: 12px 28px;
      margin-top: 28px;
      padding-top: 18px;
      border-top: 1px solid var(--hair);
      font-size: 14px;
      font-weight: 600;
    }}

    .quick-nav a {{
      text-decoration: none;
      color: var(--ink);
      border-bottom: 2px solid transparent;
      padding-bottom: 2px;
    }}

    .quick-nav a:hover {{
      border-bottom-color: var(--accent);
      color: var(--accent-text);
    }}

    /* Sections */
    .sec {{
      margin-top: 72px;
      padding-top: 28px;
      border-top: 1px solid var(--hair);
    }}

    .sec:first-of-type {{
      margin-top: 56px;
      border-top: none;
      padding-top: 0;
    }}

    .sec-lead {{
      font-size: 17px;
      line-height: 1.6;
      color: var(--ink);
      max-width: 66ch;
      margin-bottom: 32px;
    }}

    /* Asymmetric Split (Heading / text left, story blocks right) */
    .split {{
      display: grid;
      grid-template-columns: repeat(12, 1fr);
      gap: 24px 32px;
      align-items: start;
    }}

    .split-left {{
      grid-column: 1 / 6;
    }}

    .split-right {{
      grid-column: 6 / 13;
    }}

    .story-block {{
      padding: 20px 0;
      border-top: 1px solid var(--hair);
    }}

    .story-block:first-child {{
      padding-top: 0;
      border-top: none;
    }}

    .meta-line {{
      font-family: 'JetBrains Mono', monospace;
      font-size: 12px;
      color: var(--mute);
      margin-bottom: 6px;
    }}

    /* Open 3-Column Strip */
    .cols-3 {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 28px;
      margin-top: 24px;
    }}

    .col-item {{
      padding-top: 16px;
      border-top: 2px solid var(--accent);
    }}

    .col-item.alt {{
      border-top-color: var(--accent-2);
    }}

    /* Callout Quote */
    .pull-quote {{
      margin: 44px 0;
      padding: 24px 0 24px 28px;
      border-left: 3px solid var(--accent);
      max-width: 58ch;
    }}

    .pull-quote p {{
      font-family: 'Instrument Serif', Georgia, serif;
      font-style: italic;
      font-weight: 400;
      font-size: clamp(26px, 3vw, 34px);
      line-height: 1.24;
      color: var(--ink);
      margin: 0 0 8px;
    }}

    .pull-quote cite {{
      font-style: normal;
      font-size: 13px;
      color: var(--mute);
    }}

    /* Metric Strip */
    .metric-strip {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 24px;
      margin: 32px 0;
      padding: 24px 0;
      border-top: 1px solid var(--hair);
      border-bottom: 1px solid var(--hair);
    }}

    .metric-num {{
      font-family: 'Fraunces', Georgia, serif;
      font-size: clamp(32px, 3.8vw, 44px);
      font-weight: 500;
      line-height: 1.05;
      color: var(--accent-text);
      white-space: nowrap;
    }}

    .metric-label {{
      margin-top: 6px;
      font-size: 14px;
      color: var(--ink2);
      line-height: 1.4;
    }}

    /* Open Table (no zebra stripes, no cards) */
    .table-wrap {{
      overflow-x: auto;
      margin-top: 24px;
    }}

    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 15px;
      line-height: 1.45;
    }}

    th {{
      text-align: left;
      font-family: 'JetBrains Mono', monospace;
      font-size: 12px;
      font-weight: 500;
      color: var(--mute);
      padding: 12px 14px 10px 0;
      border-bottom: 2px solid var(--ink);
      vertical-align: bottom;
    }}

    td {{
      padding: 14px 14px 14px 0;
      border-bottom: 1px solid var(--hair);
      color: var(--ink2);
      vertical-align: top;
    }}

    td strong {{
      color: var(--ink);
    }}

    td.num {{
      font-family: 'JetBrains Mono', monospace;
      font-size: 13px;
      white-space: nowrap;
      color: var(--ink);
    }}

    .price-free {{
      color: var(--accent-text);
      font-weight: 600;
    }}

    .price-budget {{
      color: var(--accent-2-text);
      font-weight: 600;
    }}

    /* Lookahead list */
    .simple-list {{
      margin: 16px 0 0;
      padding: 0;
      list-style: none;
    }}

    .simple-list li {{
      position: relative;
      padding: 12px 0 12px 20px;
      border-bottom: 1px solid var(--hair);
      color: var(--ink2);
    }}

    .simple-list li::before {{
      content: "—";
      position: absolute;
      left: 0;
      color: var(--accent-text);
      font-weight: 700;
    }}

    /* Sources */
    .sources-list {{
      margin: 16px 0 0;
      padding-left: 20px;
      font-size: 14px;
      line-height: 1.6;
      color: var(--mute);
    }}

    .sources-list li {{
      margin-bottom: 8px;
    }}

    /* Full-bleed subtle note band */
    .band {{
      margin: 56px calc(-1 * var(--pad-x)) 0;
      padding: 36px var(--pad-x);
      background: var(--paper-tint);
      border-top: 1px solid var(--hair);
      border-bottom: 1px solid var(--hair);
    }}

    .band h3 {{
      margin-bottom: 8px;
    }}

    .band p {{
      margin: 0;
      max-width: 72ch;
    }}

    footer {{
      margin-top: 72px;
      padding-top: 18px;
      border-top: 1px solid var(--hair);
      font-size: 13px;
      color: var(--mute);
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 8px;
    }}

    /* Email signup bar */
    .signup-bar {{
      margin-top: 28px;
      padding: 18px 22px;
      background: var(--paper-tint);
      border-top: 1px solid var(--hair);
      border-bottom: 1px solid var(--hair);
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px 20px;
    }}

    .signup-copy {{
      font-size: 14px;
      color: var(--ink2);
      margin: 0;
    }}

    .signup-copy strong {{
      color: var(--ink);
    }}

    .signup-form {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }}

    .signup-form input[type="email"] {{
      font-family: inherit;
      font-size: 14px;
      padding: 8px 12px;
      border: 1px solid var(--hair);
      background: #FFFFFF;
      color: var(--ink);
      min-width: 220px;
      border-radius: 0px;
    }}

    .signup-form button {{
      font-family: inherit;
      font-size: 14px;
      font-weight: 600;
      padding: 8px 16px;
      border: 1px solid var(--accent);
      background: var(--accent);
      color: #FFFFFF;
      cursor: pointer;
      border-radius: 0px;
    }}

    .signup-btn {{
      display: inline-block;
      font-family: inherit;
      font-size: 14px;
      font-weight: 600;
      padding: 9px 18px;
      border: 1px solid var(--accent);
      background: var(--accent);
      color: #FFFFFF;
      text-decoration: none;
      border-radius: 0px;
      white-space: nowrap;
    }}

    .signup-btn:hover {{
      background: var(--accent-text);
      border-color: var(--accent-text);
      color: #FFFFFF;
      text-decoration: none;
    }}

    .signup-form button:hover {{
      background: var(--accent-text);
      border-color: var(--accent-text);
    }}

    /* Archive list */
    .archive-list {{
      margin: 24px 0 0;
      padding: 0;
      list-style: none;
    }}

    .archive-list li {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      gap: 6px 20px;
      padding: 16px 0;
      border-bottom: 1px solid var(--hair);
    }}

    .archive-date {{
      font-family: 'JetBrains Mono', monospace;
      font-size: 13px;
      color: var(--mute);
      white-space: nowrap;
    }}

    .archive-link {{
      font-family: 'Fraunces', Georgia, serif;
      font-size: 20px;
      font-weight: 500;
      text-decoration: none;
      color: var(--ink);
    }}

    .archive-link:hover {{
      color: var(--accent-text);
      text-decoration: underline;
    }}

    @media screen and (max-width: 820px) {{
      body {{
        padding: 32px 20px 64px;
        font-size: 15.5px;
      }}
      .split {{
        grid-template-columns: 1fr;
      }}
      .split-left, .split-right {{
        grid-column: 1 / -1;
      }}
      .cols-3, .metric-strip {{
        grid-template-columns: 1fr;
        gap: 20px;
      }}
      table {{
        font-size: 14px;
      }}
    }}

    @media print {{
      @page {{ size: A4; margin: 12mm 8mm; background: var(--paper, #fff); }}
      :root {{ --pad-x: 4mm; }}
      body {{ margin: 0 !important; padding: 0 var(--pad-x) !important; }}
      section, .sec {{ margin-top: 32px !important; }}
      .cols-3, .metric-strip, .split {{ break-inside: avoid; }}
      tr, li, blockquote {{ break-inside: avoid; }}
      h1, h2, h3 {{ break-after: avoid; }}
    }}
  </style>
</head>
<body>

  <header class="hero">
    <h1>{hero_title}</h1>
    <p class="deck">{hero_deck}</p>
    <nav class="quick-nav" aria-label="Briefing sections">
{nav_html}
    </nav>
  </header>
{signup_html}

  <main>
{content}
  </main>

  <footer>
    <span>Refreshed daily around 2:00–3:00 AM Vienna time</span>
    <span>Last built: {timestamp}</span>
  </footer>

</body>
</html>
"""


def build_signup_html(archive_href: str) -> str:
    """Render hosted subscribe button (Brevo/beehiiv) or POST form when SIGNUP_ACTION is set."""
    if SIGNUP_ACTION:
        action_esc = html.escape(SIGNUP_ACTION, quote=True)
        hosted_domains = ("beehiiv.com", "sibforms.com", "brevo.com")
        if any(domain in SIGNUP_ACTION.lower() for domain in hosted_domains):
            return (
                '  <aside class="signup-bar" aria-label="Daily email signup">'
                '<p class="signup-copy"><strong>Get this in your inbox</strong> each morning — free, short, expat-friendly Vienna briefing.</p>'
                f'<a class="signup-btn" href="{action_esc}" target="_blank" rel="noopener noreferrer">Subscribe free →</a>'
                '</aside>'
            )
        return (
            '  <aside class="signup-bar" aria-label="Daily email signup">'
            '<p class="signup-copy"><strong>Get this in your inbox</strong> each morning — free, short, expat-friendly Vienna briefing.</p>'
            f'<form class="signup-form" action="{action_esc}" method="post" target="_blank">'
            '<input type="email" name="email" placeholder="you@example.com" aria-label="Email address" required>'
            '<button type="submit">Subscribe</button>'
            '</form>'
            '</aside>'
        )
    return (
        '  <aside class="signup-bar" aria-label="Briefing updates">'
        '<p class="signup-copy"><strong>Daily email delivery is coming soon.</strong> '
        f'Until then, bookmark this page or browse past editions in the <a href="{html.escape(archive_href, quote=True)}">Archive</a>.</p>'
        '</aside>'
    )


def build_nav_html(is_archive_page: bool = False) -> str:
    if is_archive_page:
        return (
            '      <a href="../">← Today\'s Briefing</a>\n'
            '      <a href="#austria-national">[🇦🇹 Austria National]</a>\n'
            '      <a href="#vienna-local">[🏛️ Vienna Local]</a>\n'
            '      <a href="#expat-events">[🎭 Expat Culture &amp; Events]</a>\n'
            '      <a href="#sources">Sources</a>\n'
            '      <a href="./">Archive</a>'
        )
    return (
        '      <a href="#austria-national">[🇦🇹 Austria National]</a>\n'
        '      <a href="#vienna-local">[🏛️ Vienna Local]</a>\n'
        '      <a href="#expat-events">[🎭 Expat Culture &amp; Events]</a>\n'
        '      <a href="#sources">Sources</a>\n'
        '      <a href="archive/">Archive</a>'
    )


def write_archive_index(archive_dir: str) -> None:
    """Scan dated YYYY-MM-DD.html files and write archive/index.html."""
    if not os.path.isdir(archive_dir):
        return
    entries = []
    for name in os.listdir(archive_dir):
        m = re.match(r"^(\d{4}-\d{2}-\d{2})\.html$", name)
        if not m:
            continue
        date_str = m.group(1)
        path = os.path.join(archive_dir, name)
        title = f"Vienna & Austria Daily Briefing — {date_str}"
        try:
            with open(path, "r", encoding="utf-8") as f:
                head = f.read(4096)
            mt = re.search(r"<title>(.*?)</title>", head, flags=re.S)
            if mt:
                title = html.unescape(mt.group(1)).strip()
        except OSError:
            pass
        entries.append((date_str, name, title))

    entries.sort(key=lambda e: e[0], reverse=True)
    items_html = "".join(
        f'<li><a class="archive-link" href="{html.escape(name, quote=True)}">{html.escape(title)}</a>'
        f'<span class="archive-date">{html.escape(date_str)}</span></li>'
        for date_str, name, title in entries
    )
    nav_html = (
        '      <a href="../">← Today\'s Briefing</a>\n'
        '      <a href="./">Archive</a>'
    )
    signup_html = build_signup_html("./")
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    og_image_url = html.escape(f"{SITE_URL}/assets/thumbnail.png", quote=True)
    page = PAGE_TEMPLATE.format(
        title_plain="Archive — Vienna &amp; Austria Daily Briefing",
        site_description=html.escape(SITE_DESCRIPTION, quote=True),
        asset_prefix="../",
        og_image_url=og_image_url,
        hero_title="Briefing Archive",
        hero_deck="Past daily editions of the Vienna &amp; Austria Daily Briefing, saved permanently for reference and search.",
        nav_html=nav_html,
        signup_html=signup_html,
        content=f'<section class="sec" style="margin-top:40px;border-top:none;padding-top:0;"><ul class="archive-list">{items_html}</ul></section>',
        timestamp=timestamp,
    )
    with open(os.path.join(archive_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Wrote {os.path.join(archive_dir, 'index.html')} ({len(entries)} editions)")


def fetch_csv(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "ViennaDailyBriefingBot/2.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8-sig", errors="replace")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build index.html and archive from Google Sheet CSV.")
    parser.add_argument("--csv", default=os.environ.get("CSV_FILE", "").strip(), help="Optional local CSV path for testing.")
    parser.add_argument("--out", default=OUTPUT_PATH, help="Output HTML path (default: index.html).")
    parser.add_argument("--no-archive", action="store_true", help="Skip writing dated archive copy.")
    args = parser.parse_args()

    if args.csv:
        print(f"Reading local CSV: {args.csv}")
        with open(args.csv, "r", encoding="utf-8-sig") as f:
            csv_text = f.read()
    else:
        if not SHEET_CSV_URL:
            print("SHEET_CSV_URL is not set — skipping rebuild.", file=sys.stderr)
            sys.exit(0)
        print(f"Fetching CSV: {SHEET_CSV_URL}")
        csv_text = fetch_csv(SHEET_CSV_URL)

    if "<html" in csv_text[:500].lower() and ("servicelogin" in csv_text[:4000].lower() or "signin" in csv_text[:4000].lower()):
        print(
            "ERROR: Google redirected to sign-in. Make sure the Google Sheet is published to the web as CSV "
            "(File -> Share -> Publish to web -> CSV) or shared as 'Anyone with the link can view'.",
            file=sys.stderr,
        )
        sys.exit(1)

    page_title, hero_title, hero_deck, content = parse_briefing_csv(csv_text)
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    timestamp = now_utc.strftime("%Y-%m-%d %H:%M UTC")
    date_slug = now_utc.strftime("%Y-%m-%d")

    og_image_url = html.escape(f"{SITE_URL}/assets/thumbnail.png", quote=True)
    site_desc_esc = html.escape(SITE_DESCRIPTION, quote=True)

    page = PAGE_TEMPLATE.format(
        title_plain=html.escape(page_title),
        site_description=site_desc_esc,
        asset_prefix="",
        og_image_url=og_image_url,
        hero_title=hero_title,
        hero_deck=hero_deck,
        nav_html=build_nav_html(is_archive_page=False),
        signup_html=build_signup_html("archive/"),
        content=content,
        timestamp=timestamp,
    )
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Wrote {args.out} ({len(page)} bytes)")

    if ARCHIVE_DIR and not args.no_archive:
        os.makedirs(ARCHIVE_DIR, exist_ok=True)
        archive_page = PAGE_TEMPLATE.format(
            title_plain=html.escape(page_title),
            site_description=site_desc_esc,
            asset_prefix="../",
            og_image_url=og_image_url,
            hero_title=hero_title,
            hero_deck=hero_deck,
            nav_html=build_nav_html(is_archive_page=True),
            signup_html=build_signup_html("./"),
            content=content,
            timestamp=timestamp,
        )
        archive_path = os.path.join(ARCHIVE_DIR, f"{date_slug}.html")
        with open(archive_path, "w", encoding="utf-8") as f:
            f.write(archive_page)
        print(f"Wrote {archive_path} ({len(archive_page)} bytes)")
        write_archive_index(ARCHIVE_DIR)


if __name__ == "__main__":
    main()
