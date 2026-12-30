#!/usr/bin/env python3
"""Check published-page HTTP status, redirects, sitemap and SEO URL targets.

Examples:
  python3 scripts/validate-seo-http.py --base-url http://127.0.0.1:8765
  python3 scripts/validate-seo-http.py --base-url https://sci5a.github.io/al-seraj
"""
from __future__ import annotations

import argparse
import json
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SM = "http://www.sitemaps.org/schemas/sitemap/0.9"
XHTML = "http://www.w3.org/1999/xhtml"
NS = {"sm": SM, "xhtml": XHTML}


class HeadParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.canonical: str | None = None
        self.alternates: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "link":
            return
        values = dict(attrs)
        rel = values.get("rel", "").split()
        href = values.get("href")
        if not href:
            return
        if "canonical" in rel:
            self.canonical = href
        if "alternate" in rel and values.get("hreflang"):
            self.alternates[values["hreflang"]] = href


def public_pages() -> list[Path]:
    return sorted(
        p for p in ROOT.rglob("*.html")
        if "archive" not in p.relative_to(ROOT).parts and ".git" not in p.parts
    )


def relative_path_from_site_url(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.netloc != "sci5a.github.io":
        return None
    path = parsed.path
    marker = "/al-seraj"
    if marker in path:
        path = path.split(marker, 1)[1]
    elif path in ("", "/"):
        path = "/"
    else:
        return None
    return path.lstrip("/") or "index.html"


def request_status(url: str, timeout: float) -> dict[str, object]:
    request = Request(url, headers={"User-Agent": "al-seraj-seo-quality-gate/1.0"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return {"url": url, "status": response.status, "final_url": response.geturl()}
    except HTTPError as exc:
        return {"url": url, "status": exc.code, "final_url": exc.geturl(), "error": str(exc)}
    except URLError as exc:
        return {"url": url, "status": None, "final_url": None, "error": str(exc.reason)}
    except Exception as exc:  # pragma: no cover - defensive network guard
        return {"url": url, "status": None, "final_url": None, "error": str(exc)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True, help="Site base URL, with or without trailing slash")
    parser.add_argument("--output", type=Path, help="Write JSON results to this path")
    parser.add_argument("--timeout", type=float, default=15.0)
    args = parser.parse_args()
    base = args.base_url.rstrip("/") + "/"
    errors: list[str] = []
    checked: list[dict[str, object]] = []

    sitemap_path = ROOT / "sitemap.xml"
    try:
        sitemap_root = ET.parse(sitemap_path).getroot()
    except Exception as exc:
        errors.append(f"sitemap.xml cannot be parsed: {exc}")
        sitemap_root = None

    urls: set[str] = set()
    if sitemap_root is not None:
        locs = [node.text.strip() for node in sitemap_root.findall("sm:url/sm:loc", NS) if node.text]
        if len(locs) != len(set(locs)):
            errors.append("sitemap.xml contains duplicate <loc> URLs")
        for node in sitemap_root.findall("sm:url", NS):
            loc = node.findtext("sm:loc", namespaces=NS)
            if not loc:
                errors.append("sitemap.xml contains <url> without <loc>")
                continue
            if urlparse(loc).netloc != "sci5a.github.io":
                errors.append(f"sitemap.xml URL is outside official domain: {loc}")
            urls.add(loc)
            if "/archive/" in loc or "legacy-pages" in loc:
                errors.append(f"sitemap.xml contains archive URL: {loc}")
            alternates = {
                link.get("href") for link in node.findall("xhtml:link", NS) if link.get("href")
            }
            for alternate in alternates:
                if urlparse(alternate).netloc != "sci5a.github.io":
                    errors.append(f"sitemap.xml alternate is outside official domain: {alternate}")
            urls.update(alternates)

    # Check every published page and every URL declared by the sitemap.
    site_paths = {p.relative_to(ROOT).as_posix() for p in public_pages()}
    targets = set(site_paths)
    targets.update(filter(None, (relative_path_from_site_url(u) for u in urls)))
    targets.add("sitemap.xml")
    for rel in sorted(targets):
        result = request_status(base + rel, args.timeout)
        checked.append(result)
        status = result["status"]
        final_url = result["final_url"]
        if status != 200:
            errors.append(f"{rel}: expected HTTP 200, got {status}")
        if final_url and final_url.rstrip("/") != (base + rel).rstrip("/"):
            errors.append(f"{rel}: unexpected redirect to {final_url}")

    # Check canonical and hreflang targets over the selected base URL.
    for page in public_pages():
        hp = HeadParser()
        hp.feed(page.read_text(encoding="utf-8", errors="ignore"))
        declared = [hp.canonical, *hp.alternates.values()]
        for declared_url in filter(None, declared):
            rel = relative_path_from_site_url(declared_url)
            if rel is None:
                errors.append(f"{page.relative_to(ROOT)}: SEO URL is outside official site: {declared_url}")
                continue
            result = request_status(base + rel, args.timeout)
            if result["status"] != 200:
                errors.append(f"{page.relative_to(ROOT)}: SEO target {rel} returned {result['status']}")

    report = {
        "base_url": base,
        "published_pages": len(site_paths),
        "sitemap_urls": len(urls),
        "checked_requests": len(checked),
        "errors": errors,
        "status": "PASS" if not errors else "FAIL",
        "requests": checked,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
