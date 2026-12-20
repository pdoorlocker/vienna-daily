#!/usr/bin/env python3
"""Fetch a published Google Doc HTML page and wrap it in a clean editorial UI."""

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


PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Vienna &amp; Austria Daily Briefing</title>
  <style>
    :root {{
      --paper: #FFFFFF;
      --tint: #F4F6F8;
      --ink: #14191F;
      --ink2: #2C353F;
      --mute: #52606D;
      --hair: #D5DCE2;
      --accent: #1E5C4E;
      --accent-text: #14453A;
    }}
    *, *::before, *::after {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: clamp(28px, 6vw, 64px) clamp(20px, 6vw, 48px) 72px;
      background: var(--paper);
      color: var(--ink2);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      font-size: 16px;
      line-height: 1.65;
      -webkit-font-smoothing: antialiased;
    }}
    main {{
      max-width: 820px;
      margin: 0 auto;
    }}
    h1 {{
      font-family: "Iowan Old Style", "Palatino Linotype", Georgia, serif;
      font-size: clamp(32px, 5vw, 50px);
      line-height: 1.08;
      letter-spacing: -0.02em;
      color: var(--ink);
      margin: 0 0 12px;
      font-weight: 600;
    }}
    h2 {{
      font-family: "Iowan Old Style", "Palatino Linotype", Georgia, serif;
      font-size: clamp(24px, 3.2vw, 32px);
      line-height: 1.2;
      color: var(--ink);
      margin: 48px 0 16px;
      padding-top: 20px;
      border-top: 2px solid var(--ink);
      font-weight: 600;
    }}
    h3 {{
      font-size: 19px;
      color: var(--ink);
      margin: 32px 0 12px;
      font-weight: 600;
    }}
    p {{ margin: 0 0 16px; }}
    ul, ol {{
      margin: 0 0 20px;
      padding-left: 22px;
    }}
    li {{ margin-bottom: 12px; }}
    a {{
      color: var(--accent-text);
      text-decoration: underline;
      text-underline-offset: 3px;
      text-decoration-thickness: 1px;
    }}
    a:hover {{ text-decoration-thickness: 2px; }}
    hr {{
      border: 0;
      border-top: 1px solid var(--hair);
      margin: 32px 0;
    }}
    .table-wrap {{
      overflow-x: auto;
      margin: 20px 0 28px;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 14.5px;
      line-height: 1.48;
    }}
    tr:first-child td, th {{
      font-weight: 600;
      color: var(--ink);
      background: var(--tint);
      border-bottom: 2px solid var(--ink);
    }}
    td, th {{
      padding: 12px 12px 12px 10px;
      border-bottom: 1px solid var(--hair);
      vertical-align: top;
      text-align: left;
    }}
    footer {{
      margin-top: 56px;
      padding-top: 16px;
      border-top: 1px solid var(--hair);
      font-size: 13px;
      color: var(--mute);
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 8px;
    }}
    @media (max-width: 600px) {{
      body {{ font-size: 15.5px; }}
      table {{ font-size: 13.5px; }}
    }}
  </style>
</head>
<body>
  <main>
{content}
    <footer>
      <span>Refreshed daily around 8:00 AM Vienna time</span>
      <span>Last built: {timestamp}</span>
    </footer>
  </main>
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

    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    page = PAGE_TEMPLATE.format(content=clean, timestamp=timestamp)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Wrote {OUTPUT_PATH} ({len(page)} bytes)")


if __name__ == "__main__":
    main()
