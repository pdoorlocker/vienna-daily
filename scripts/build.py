#!/usr/bin/env python3
"""Fetch a published Google Doc HTML page and wrap it in a magazine-editorial UI."""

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
    "a", "br", "hr", "table", "thead", "tbody", "tr", "th", "td",
}
SKIP_TAGS = {"style", "script", "head", "title", "meta"}
VOID_TAGS = {"br", "hr"}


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
        if self.skip_depth > 0:
            return
        if tag == "table":
            self.out.append('<div class="table-wrap"><table>')
            self.open_tags.append("table")
            return
        if tag in ALLOWED_TAGS:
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
        if not self.in_body or self.skip_depth > 0:
            return
        if tag in ALLOWED_TAGS and tag not in VOID_TAGS:
            if tag in self.open_tags:
                while self.open_tags:
                    t = self.open_tags.pop()
                    self.out.append(f"</{t}>")
                    if t == "table":
                        self.out.append("</div>")
                    if t == tag:
                        break

    def handle_data(self, data):
        if self.in_body and self.skip_depth == 0:
            self.out.append(html.escape(data))

    def get_clean_html(self) -> str:
        while self.open_tags:
            t = self.open_tags.pop()
            self.out.append(f"</{t}>")
            if t == "table":
                self.out.append("</div>")
        raw = "".join(self.out)
        raw = re.sub(r"<p>\s*</p>", "", raw)
        raw = re.sub(r"<h[1-4]>\s*</h[1-4]>", "", raw)
        return raw.strip()


def enhance_editorial_layout(clean_html: str) -> tuple[str, str, str]:
    """Split header (h1 + subtitle/intro) from sections and add editorial anchors & café image."""
    # Extract title (h1), subtitle (first p after h1), and intro (optional second p before first h2)
    hero_title = "Vienna &amp; Austria Daily Briefing"
    hero_deck = ""

    m_h1 = re.search(r"<h1[^>]*>(.*?)</h1>", clean_html, re.S)
    if m_h1:
        hero_title = re.sub(r"<[^>]+>", "", m_h1.group(1)).strip() or hero_title
        rest = clean_html[m_h1.end():].lstrip()
    else:
        rest = clean_html

    # Pull up to 2 leading <p> tags into the hero deck
    deck_parts = []
    for _ in range(2):
        m_p = re.match(r"^<p>(.*?)</p>\s*", rest, re.S)
        if m_p:
            deck_parts.append(m_p.group(1).strip())
            rest = rest[m_p.end():].lstrip()
        else:
            break
    hero_deck = " ".join(deck_parts)

    # Remove redundant standalone <hr> dividers between sections
    rest = re.sub(r"<hr\s*/?>", "", rest)

    # Normalize the 3 main section headings (Google Doc sometimes exports them as h1 or h2)
    def tag_section(match):
        inner = match.group(2)
        plain = re.sub(r"<[^>]+>", "", inner).strip()
        if "Austria National" in plain:
            return f'<h2 id="austria-national" class="sec-h">{plain}</h2>'
        if "Vienna Local" in plain:
            return f'<h2 id="vienna-local" class="sec-h">{plain}</h2>'
        if "Expat Culture" in plain:
            cafe_fig = (
                '<figure class="section-figure">'
                '<div class="img-wrap">'
                '<img src="assets/vienna-cafe-social.jpg" '
                'alt="Warm interior of a classic Viennese coffeehouse at dusk with marble tables, coffee cups, and small groups chatting over a board game">'
                '</div>'
                '<figcaption>Coffeehouse conversation tables, writing sessions, and low-key social meetups remain Vienna\'s easiest ways to meet fellow English speakers. Editorial illustration.</figcaption>'
                '</figure>'
            )
            return f'<h2 id="expat-events" class="sec-h sec-h-accent">{plain}</h2>{cafe_fig}'
        return match.group(0)

    rest = re.sub(r"<(h[12])>(.*?)</\1>", tag_section, rest, flags=re.S)

    # Highlight standalone "Free" / "Free entry" / price cells nicely
    rest = re.sub(
        r"<td>\s*(Free(?:\s+entry|\s*/\s*[^<]+)?)\s*</td>",
        r'<td class="price-free">\1</td>',
        rest,
        flags=re.I,
    )
    rest = re.sub(
        r"<td>\s*(€\s*\d+(?:[.,]\d{2})?)\s*</td>",
        r'<td class="price-budget">\1</td>',
        rest,
    )

    return hero_title, hero_deck, rest.strip()


PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title_plain}</title>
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
    }}
    *, *::before, *::after {{ box-sizing: border-box; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      margin: 0;
      padding: 52px var(--pad-x) 84px;
      background: var(--paper);
      color: var(--ink);
      font-family: "Avenir Next", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      font-size: 16px;
      line-height: 1.65;
      -webkit-font-smoothing: antialiased;
    }}
    h1, h2.sec-h {{
      font-family: "Iowan Old Style", "Palatino Linotype", "Book Antiqua", Georgia, serif;
      color: var(--ink);
      margin: 0;
      font-weight: 500;
      text-wrap: pretty;
    }}
    h1 {{
      font-size: clamp(36px, 4.9vw, 60px);
      line-height: 1.07;
      letter-spacing: -0.025em;
      max-width: 24ch;
    }}
    h2.sec-h {{
      font-size: clamp(28px, 3.6vw, 40px);
      line-height: 1.16;
      letter-spacing: -0.015em;
      margin: 72px 0 20px;
      padding-top: 24px;
      border-top: 2px solid var(--accent);
    }}
    h2.sec-h-accent {{
      border-top-color: var(--accent-2);
    }}
    h2:not(.sec-h), h3 {{
      font-family: "Avenir Next", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      font-size: 20px;
      line-height: 1.3;
      font-weight: 600;
      color: var(--ink);
      margin: 36px 0 12px;
    }}
    p {{
      margin: 0 0 16px;
      color: var(--ink2);
      max-width: 72ch;
    }}
    a {{
      color: var(--accent-text);
      text-decoration: underline;
      text-underline-offset: 3px;
      text-decoration-thickness: 1px;
    }}
    a:hover {{ text-decoration-thickness: 2px; }}

    /* Hero */
    .hero {{
      padding-bottom: 44px;
      border-bottom: 2px solid var(--ink);
    }}
    .deck {{
      margin-top: 18px;
      font-size: 18px;
      line-height: 1.55;
      color: var(--ink2);
      max-width: 66ch;
    }}
    .deck em {{
      font-family: "Iowan Old Style", Georgia, serif;
      font-style: italic;
      color: var(--mute);
      display: block;
      margin-bottom: 8px;
    }}
    .quick-nav {{
      display: flex;
      flex-wrap: wrap;
      gap: 12px 28px;
      margin-top: 26px;
      padding-top: 16px;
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
    .hero-figure, .section-figure {{
      margin: 32px 0 28px;
    }}
    .img-wrap {{
      width: 100%;
      overflow: hidden;
      border-radius: 0px;
    }}
    .hero-figure img, .section-figure img {{
      display: block;
      width: 100%;
      height: auto;
      border-radius: 0px;
    }}
    figcaption {{
      margin-top: 10px;
      font-size: 13px;
      line-height: 1.45;
      color: var(--mute);
    }}

    /* Content Lists */
    main ul, main ol {{
      margin: 0 0 24px;
      padding: 0;
      list-style: none;
    }}
    main ul li {{
      position: relative;
      padding: 16px 0 16px 22px;
      border-bottom: 1px solid var(--hair);
      color: var(--ink2);
      max-width: 78ch;
    }}
    main ul li::before {{
      content: "";
      position: absolute;
      left: 0;
      top: 26px;
      width: 8px;
      height: 2px;
      background: var(--accent);
    }}
    main ul li strong:first-child {{
      color: var(--ink);
    }}

    /* Open Table */
    .table-wrap {{
      overflow-x: auto;
      margin: 28px 0 32px;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 15px;
      line-height: 1.48;
    }}
    tr:first-child td, th {{
      font-family: "SF Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px;
      font-weight: 500;
      color: var(--mute);
      background: transparent;
      border-bottom: 2px solid var(--ink);
      padding: 12px 14px 10px 0;
    }}
    td {{
      padding: 14px 14px 14px 0;
      border-bottom: 1px solid var(--hair);
      color: var(--ink2);
      vertical-align: top;
    }}
    td.price-free {{
      font-family: "SF Mono", ui-monospace, Menlo, monospace;
      font-size: 13px;
      white-space: nowrap;
      color: var(--accent-text);
      font-weight: 600;
    }}
    td.price-budget {{
      font-family: "SF Mono", ui-monospace, Menlo, monospace;
      font-size: 13px;
      white-space: nowrap;
      color: var(--accent-2-text);
      font-weight: 600;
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
    @media (max-width: 680px) {{
      body {{ padding: 32px 20px 64px; font-size: 15.5px; }}
      h2.sec-h {{ margin-top: 52px; }}
      table {{ font-size: 14px; }}
    }}
    @media print {{
      @page {{ size: A4; margin: 12mm 8mm; }}
      :root {{ --pad-x: 4mm; }}
      body {{ padding: 0 var(--pad-x); }}
      h2.sec-h {{ margin-top: 28px; break-after: avoid; }}
      tr, li, figure {{ break-inside: avoid; }}
    }}
  </style>
</head>
<body>
  <header class="hero">
    <h1>{hero_title}</h1>
    <p class="deck">{hero_deck}</p>
    <nav class="quick-nav" aria-label="Briefing sections">
      <a href="#austria-national">[🇦🇹 Austria National]</a>
      <a href="#vienna-local">[🏛️ Vienna Local]</a>
      <a href="#expat-events">[🎭 Expat Culture &amp; Events]</a>
    </nav>
    <figure class="hero-figure">
      <div class="img-wrap">
        <img src="assets/vienna-tram-hero.jpg" alt="A classic red and white Vienna tram gliding past glowing Advent lights along the Ringstraße at blue-hour winter twilight">
      </div>
      <figcaption>Blue-hour twilight along Vienna's Ringstraße. Editorial illustration.</figcaption>
    </figure>
  </header>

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

    hero_title, hero_deck, content = enhance_editorial_layout(clean)
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    page = PAGE_TEMPLATE.format(
        title_plain=hero_title,
        hero_title=hero_title,
        hero_deck=hero_deck,
        content=content,
        timestamp=timestamp,
    )
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Wrote {OUTPUT_PATH} ({len(page)} bytes)")


if __name__ == "__main__":
    main()
