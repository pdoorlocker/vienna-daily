#!/usr/bin/env python3
"""Fetch a published Google Doc HTML page and wrap it in an editorial journal UI."""

import datetime
import html
import os
import re
import sys
import urllib.parse
import urllib.request
from html.parser import HTMLParser

DOC_URL = os.environ.get("DOC_URL", "").strip()
OUTPUT_PATH = os.environ.get("OUTPUT_PATH", "index.html")
ARCHIVE_DIR = os.environ.get("ARCHIVE_DIR", "archive").strip()
SIGNUP_ACTION = os.environ.get("SIGNUP_ACTION", "").strip()
SITE_URL = os.environ.get("SITE_URL", "https://vienna.niceweatherwerehaving.com").strip().rstrip("/")
SITE_DESCRIPTION = (
    "A free 2-minute daily briefing for expats and English speakers in Vienna "
    "— national policy, transit updates, and budget-friendly local events."
)


def unwrap_google_redirect(href: str) -> str:
    """Turn Google Docs redirect links into direct target URLs."""
    if not href:
        return ""
    parsed = urllib.parse.urlparse(href)
    if parsed.netloc.endswith("google.com") and parsed.path == "/url":
        qs = urllib.parse.parse_qs(parsed.query)
        if "q" in qs and qs["q"]:
            return qs["q"][0]
    return href


ALLOWED_TAGS = {
    "h1", "h2", "h3", "h4", "p", "ul", "ol", "li", "strong", "b", "em", "i",
    "a", "br", "hr", "table", "tr", "th", "td",
}
SKIP_TAGS = {"style", "script", "head", "title", "meta"}
VOID_TAGS = {"br", "hr"}
# Ignore structural wrappers that Google Docs exports in invalid order
IGNORE_WRAPPER_TAGS = {"thead", "tbody", "tfoot", "colgroup", "col"}


class CleanDocParser(HTMLParser):
    """Extract clean semantic HTML from Google Docs HTML export/publish output."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_body = False
        self.skip_depth = 0
        self.out = []
        self.open_tags = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "body":
            self.in_body = True
            return
        if not self.in_body:
            return
        if tag in SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0 or tag in IGNORE_WRAPPER_TAGS:
            return
        if tag == "table":
            self.out.append("<table>")
            self.open_tags.append("table")
            return
        if tag in ALLOWED_TAGS:
            # Avoid <p> inside <td>/<th> (Google Docs wraps every cell in <p>)
            if tag == "p" and self.open_tags and self.open_tags[-1] in ("td", "th"):
                return
            attr_str = ""
            if tag == "a":
                href = ""
                for k, v in attrs:
                    if k.lower() == "href" and v:
                        href = unwrap_google_redirect(v)
                        break
                if href:
                    safe_href = html.escape(href, quote=True)
                    attr_str = f' href="{safe_href}" target="_blank" rel="noopener noreferrer"'
            if tag in VOID_TAGS:
                self.out.append(f"<{tag}>")
            else:
                self.out.append(f"<{tag}{attr_str}>")
                self.open_tags.append(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "body":
            self.in_body = False
            return
        if tag in SKIP_TAGS and self.skip_depth > 0:
            self.skip_depth -= 1
            return
        if not self.in_body or self.skip_depth > 0 or tag in IGNORE_WRAPPER_TAGS:
            return
        if tag == "p" and self.open_tags and self.open_tags[-1] in ("td", "th"):
            if self.out and self.out[-1] != "<br>":
                self.out.append("<br>")
            return
        if tag in ALLOWED_TAGS and tag not in VOID_TAGS:
            if tag in self.open_tags:
                while self.open_tags:
                    t = self.open_tags.pop()
                    self.out.append(f"</{t}>")
                    if t == tag:
                        break

    def handle_data(self, data):
        if self.in_body and self.skip_depth == 0:
            cleaned = data.replace("\xa0", " ")
            self.out.append(html.escape(cleaned))

    def get_clean_html(self) -> str:
        while self.open_tags:
            t = self.open_tags.pop()
            self.out.append(f"</{t}>")
        raw = "".join(self.out)
        raw = re.sub(r"<p>\s*</p>", "", raw)
        raw = re.sub(r"<h[1-4]>\s*</h[1-4]>", "", raw)
        raw = re.sub(r"<li>\s*(?:<br\s*/?>)?\s*</li>", "", raw)
        raw = re.sub(r"<ul[^>]*>\s*</ul>", "", raw)
        raw = re.sub(r"<hr\s*/?>", "", raw)
        return raw.strip()


def strip_tags(fragment: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", fragment)).strip())


def split_lead_colon(item_html: str) -> tuple[str, str, str]:
    """Split a list item like 'Title (Dec 18, 2026): Body...' into (meta, title, body)."""
    m = re.match(r"^(.*?):\s+(.*)$", item_html.strip(), re.S)
    if not m:
        return "", "", item_html.strip()

    head_html = m.group(1).strip()
    body_html = m.group(2).strip()
    head_plain = strip_tags(head_html)

    # Guard against splitting on a clock time or overly long lead sentence
    if len(head_plain) > 120 or re.match(r"^\d{1,2}$", head_plain):
        return "", "", item_html.strip()

    # If the heading already contains a link, keep it inline inside the title
    meta = ""
    m_date = re.search(
        r"\s*\(((?:Mon|Tue|Wed|Thu|Fri|Sat|Sun|[A-Z][a-z]{2,8})[^)]{0,32})\)\s*$",
        head_plain,
    )
    if m_date and "<a " not in head_html:
        meta = m_date.group(1).strip()
        head_plain = head_plain[: m_date.start()].strip()
        title_html = html.escape(head_plain)
    else:
        title_html = head_html

    return meta, title_html, body_html


def bold_key_figures(text_html: str) -> str:
    """Lightly emphasize euro amounts and standalone deadlines outside HTML tags/links."""
    parts = re.split(r"(<a\b[^>]*>.*?</a>|<[^>]+>)", text_html, flags=re.S)
    out = []
    for p in parts:
        if p.startswith("<"):
            out.append(p)
        else:
            p = re.sub(
                r"(~?€\s?\d+(?:[.,]\d{2})?(?:\s*(?:million|billion|less))?)",
                r"<strong>\1</strong>",
                p,
                count=1,
            )
            out.append(p)
    return "".join(out)


def clean_table(table_html: str) -> str:
    """Convert raw Google Docs table HTML into an open editorial table with <th> & price tags."""
    rows = re.findall(r"<tr>(.*?)</tr>", table_html, flags=re.S)
    if not rows:
        return table_html

    def extract_cells(row_inner: str) -> list[str]:
        return [
            c.strip()
            for c in re.findall(r"<(?:td|th)>(.*?)</(?:td|th)>", row_inner, flags=re.S)
        ]

    header_cells = extract_cells(rows[0])
    thead_html = (
        "<thead><tr>"
        + "".join(f"<th>{strip_tags(c)}</th>" for c in header_cells)
        + "</tr></thead>"
    )

    def split_outside_links(cell_html: str, sep: str = " — ") -> tuple[str, str] | None:
        """Split cell_html on the first sep that is not inside an <a>...</a> tag."""
        parts = re.split(r"(<a\b[^>]*>.*?</a>)", cell_html, flags=re.S | re.I)
        prefix = []
        for i, part in enumerate(parts):
            if i % 2 == 0 and sep in part:
                before, after = part.split(sep, 1)
                lead = "".join(prefix) + before
                sub = after + "".join(parts[i + 1 :])
                return lead.strip(), sub.strip()
            prefix.append(part)
        return None

    body_rows = []
    for r in rows[1:]:
        cells = extract_cells(r)
        if not cells:
            continue
        tds = []
        for idx, c in enumerate(cells):
            c = re.sub(r"^(?:<br\s*/?>)+|(?:<br\s*/?>)+$", "", c.strip())
            plain = strip_tags(c)
            # First column: bold lead (vibe or title) and break subtitle on em-dash outside <a> tags
            if idx == 0:
                split_res = split_outside_links(c, " — ")
                if split_res:
                    lead, sub = split_res
                    # Avoid double-wrapping if lead is already wrapped in <strong>/<b>
                    if not re.match(r"^<(?:strong|b)\b.*</(?:strong|b)>$", lead, flags=re.S | re.I):
                        lead = f"<strong>{lead}</strong>"
                    tds.append(f"<td>{lead}<br>{sub}</td>")
                else:
                    tds.append(f"<td>{c}</td>")
            elif idx == 1:
                if "<br>" in c:
                    dt_part, where_part = c.split("<br>", 1)
                    tds.append(f"<td><strong>{dt_part.strip()}</strong><br>{where_part.strip()}</td>")
                else:
                    # Fallback if date/time and venue ran together without a break
                    m_dt = re.match(
                        r"^((?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[^<]*?\d{1,2}:\d{2}(?:\s*[–-]\s*\d{1,2}:\d{2})?)\s*(.+)$",
                        c,
                        flags=re.S,
                    )
                    if m_dt:
                        tds.append(f"<td><strong>{m_dt.group(1).strip()}</strong><br>{m_dt.group(2).strip()}</td>")
                    else:
                        tds.append(f"<td>{c}</td>")
            elif idx == 2 or re.match(r"^(Free|€)", plain, re.I):
                if re.match(r"^Free\b", plain, re.I):
                    tds.append(f'<td class="num price-free">{c}</td>')
                elif re.match(r"^€\s?\d", plain):
                    tds.append(f'<td class="num price-budget">{c}</td>')
                else:
                    tds.append(f'<td class="num">{c}</td>')
            else:
                tds.append(f"<td>{c}</td>")
        body_rows.append("<tr>" + "".join(tds) + "</tr>")

    return f'<div class="table-wrap"><table>{thead_html}<tbody>{"".join(body_rows)}</tbody></table></div>'


def extract_sources(html_blob: str) -> list[tuple[str, str]]:
    """Collect unique external URLs and readable link labels in document order."""
    seen = set()
    sources = []
    for m in re.finditer(r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>', html_blob, flags=re.S):
        url = html.unescape(m.group(1)).strip()
        label = strip_tags(m.group(2)).strip()
        if not url.startswith("http") or url in seen:
            continue
        seen.add(url)
        domain = urllib.parse.urlparse(url).netloc.replace("www.", "")
        display = f"{label} ({domain})" if label and domain not in label.lower() else (label or url)
        sources.append((url, display))
    return sources


def build_section_austria(title_plain: str, body_html: str) -> str:
    """Render Austria National in the asymmetric 2-column split layout."""
    items = re.findall(r"<li>(.*?)</li>", body_html, flags=re.S)
    m_first_ul = re.search(r"<ul>.*?</ul>", body_html, flags=re.S)
    extra_after = body_html[m_first_ul.end():].strip() if m_first_ul else ""

    if not items:
        return (
            f'<section class="sec" id="austria-national">'
            f'<div class="split">'
            f'<div class="split-left"><h2>{html.escape(title_plain)}</h2></div>'
            f'<div class="split-right">{body_html}</div>'
            f'</div></section>'
        )

    blocks = []
    lead_bits = []
    for idx, item in enumerate(items):
        meta, title_html, detail_html = split_lead_colon(item)
        if title_html:
            meta_el = f'<div class="meta-line">{html.escape(meta)}</div>' if meta else ""
            if idx == 0:
                lead_bits.append(strip_tags(title_html))
            blocks.append(
                f'<div class="story-block">{meta_el}'
                f'<h3>{title_html}</h3>'
                f'<p>{bold_key_figures(detail_html)}</p></div>'
            )
        else:
            blocks.append(f'<div class="story-block"><p>{bold_key_figures(item)}</p></div>')

    # Keep lead concise and factual based on the section's story headings
    lead_p = ""
    if lead_bits:
        lead_p = f'<p class="measure">{html.escape(lead_bits[0])}.</p>'

    return (
        f'<section class="sec" id="austria-national">'
        f'<div class="split">'
        f'<div class="split-left"><h2>{html.escape(title_plain)}</h2>{lead_p}</div>'
        f'<div class="split-right">{"".join(blocks)}{extra_after}</div>'
        f'</div></section>'
    )


def build_section_vienna(title_plain: str, body_html: str) -> str:
    """Render Vienna Local as an open 3-column grid plus an optional subtle transit note band."""
    items = re.findall(r"<li>(.*?)</li>", body_html, flags=re.S)
    m_first_ul = re.search(r"<ul>.*?</ul>", body_html, flags=re.S)
    extra_after = body_html[m_first_ul.end():].strip() if m_first_ul else ""

    if not items:
        return (
            f'<section class="sec" id="vienna-local">'
            f'<h2>{html.escape(title_plain)}</h2>'
            f'{body_html}</section>'
        )

    grid_items = []
    band_html = ""
    for item in items:
        meta, title_html, detail_html = split_lead_colon(item)
        title_plain_item = strip_tags(title_html)
        if re.search(r"quick\s+(?:transit\s+)?note", title_plain_item, re.I):
            band_html = (
                f'<div class="band">'
                f'<h3>{title_html}</h3>'
                f'<p>{detail_html}</p></div>'
            )
        else:
            grid_items.append((meta, title_html, detail_html, item))

    cards = []
    for idx, (meta, title_html, detail_html, raw_item) in enumerate(grid_items):
        alt_cls = " alt" if idx % 2 == 1 else ""
        if title_html:
            meta_el = f'<div class="meta-line">{html.escape(meta)}</div>' if meta else ""
            cards.append(
                f'<div class="col-item{alt_cls}">{meta_el}'
                f'<h3>{title_html}</h3>'
                f'<p>{bold_key_figures(detail_html)}</p></div>'
            )
        else:
            cards.append(f'<div class="col-item{alt_cls}"><p>{raw_item}</p></div>')

    # Use 3-column grid cleanly even with 4 items (wraps to a balanced row)
    grid_html = f'<div class="cols-3">{"".join(cards)}</div>' if cards else ""

    return (
        f'<section class="sec" id="vienna-local">'
        f'<h2>{html.escape(title_plain)}</h2>'
        f'{grid_html}{extra_after}</section>{band_html}'
    )


def build_section_events(title_plain: str, body_html: str) -> str:
    """Render Expat Culture & Events with a clean open table and lookahead list."""
    body_html = re.sub(
        r"<table>.*?</table>",
        lambda m: clean_table(m.group(0)),
        body_html,
        flags=re.S,
    )
    body_html = re.sub(r"<ul>", '<ul class="simple-list measure">', body_html)
    body_html = re.sub(r"<h2>", '<h3 style="margin-top: 40px;">', body_html)
    body_html = re.sub(r"</h2>", "</h3>", body_html)
    return (
        f'<section class="sec" id="expat-events">'
        f'<h2>{html.escape(title_plain)}</h2>'
        f'{body_html}</section>'
    )


def enhance_editorial_layout(clean_html: str) -> tuple[str, str, str, str]:
    """Parse cleaned Google Doc HTML into hero metadata and editorial sections."""
    section_names = ("Austria National", "Vienna Local", "Expat Culture", "Sources")
    today_label = datetime.datetime.now(datetime.timezone.utc).strftime("%A, %B %d, %Y")
    page_title = f"Vienna & Austria Daily Briefing — {today_label}"
    hero_title = "Vienna &amp; Austria Daily Briefing"
    hero_deck = (
        f"Your expat-friendly briefing for {today_label}. "
        "Separated into national news, Vienna municipal updates, and free or budget English-friendly things to do around town."
    )

    rest = clean_html

    # Only consume the leading h1 as the hero headline if it is NOT one of the section headings
    m_h1 = re.match(r"^\s*<h1[^>]*>(.*?)</h1>\s*", rest, flags=re.S)
    if m_h1:
        h1_plain = strip_tags(m_h1.group(1))
        if not any(name in h1_plain for name in section_names):
            hero_title = html.escape(h1_plain)
            page_title = h1_plain
            rest = rest[m_h1.end():].lstrip()
            deck_parts = []
            for _ in range(2):
                m_p = re.match(r"^<p>(.*?)</p>\s*", rest, flags=re.S)
                if m_p:
                    deck_parts.append(m_p.group(1).strip())
                    rest = rest[m_p.end():].lstrip()
                else:
                    break
            if deck_parts:
                hero_deck = " ".join(deck_parts)

    # Split content by top-level section headings (Austria National / Vienna Local / Expat Culture / Sources)
    heading_pat = re.compile(r"<(h[12])>(.*?)</\1>", flags=re.S)
    matches = [
        m for m in heading_pat.finditer(rest)
        if any(name in strip_tags(m.group(2)) for name in section_names)
    ]

    if not matches:
        return page_title, hero_title, hero_deck, rest

    sections_out = []
    has_sources = False
    for idx, m in enumerate(matches):
        sec_title = strip_tags(m.group(2))
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(rest)
        sec_body = rest[start:end].strip()

        if "Austria National" in sec_title:
            sections_out.append(build_section_austria(f"[{sec_title}]" if not sec_title.startswith("[") else sec_title, sec_body))
        elif "Vienna Local" in sec_title:
            sections_out.append(build_section_vienna(f"[{sec_title}]" if not sec_title.startswith("[") else sec_title, sec_body))
        elif "Expat Culture" in sec_title:
            sections_out.append(build_section_events(f"[{sec_title}]" if not sec_title.startswith("[") else sec_title, sec_body))
        elif "Sources" in sec_title:
            has_sources = True
            sec_body = re.sub(r"<ol>", '<ol class="sources-list">', sec_body)
            sections_out.append(f'<section class="sec" id="sources"><h2>Sources</h2>{sec_body}</section>')

    combined = "\n\n".join(sections_out)

    # Auto-generate a clean numbered Sources section if the doc doesn't include one
    if not has_sources:
        sources = extract_sources(combined)
        if sources:
            li_items = "".join(
                f'<li><a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{html.escape(label)}</a></li>'
                for url, label in sources
            )
            combined += (
                f'\n\n<section class="sec" id="sources">'
                f'<h2>Sources</h2>'
                f'<ol class="sources-list">{li_items}</ol>'
                f'</section>'
            )

    return page_title, hero_title, hero_deck, combined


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

def fetch_doc_html(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "ViennaDailyBriefingBot/1.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def main():
    if not DOC_URL:
        print("DOC_URL is not set — skipping rebuild.", file=sys.stderr)
        sys.exit(0)

    print(f"Fetching: {DOC_URL}")
    raw_html = fetch_doc_html(DOC_URL)
    if "ServiceLogin" in raw_html or "signin" in raw_html[:2000].lower():
        print(
            "ERROR: Google redirected to sign-in. Make sure the Google Doc is published to the web "
            "(File -> Share -> Publish to web) and DOC_URL is set to the public URL.",
            file=sys.stderr,
        )
        sys.exit(1)

    parser = CleanDocParser()
    parser.feed(raw_html)
    clean = parser.get_clean_html()
    if len(clean) < 100:
        print("ERROR: Extracted content was unexpectedly short; aborting overwrite.", file=sys.stderr)
        sys.exit(1)

    page_title, hero_title, hero_deck, content = enhance_editorial_layout(clean)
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
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Wrote {OUTPUT_PATH} ({len(page)} bytes)")

    if ARCHIVE_DIR:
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
