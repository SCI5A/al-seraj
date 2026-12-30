#!/usr/bin/env python3
"""Validate published language annotations and sitemap coverage.

Run from the repository root:
    python3 scripts/validate-seo-localization.py
"""
from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse
from xml.etree import ElementTree as ET
import sys

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://sci5a.github.io/al-seraj/"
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
        attrs_dict = dict(attrs)
        rel = attrs_dict.get("rel", "").split()
        href = attrs_dict.get("href")
        if not href:
            return
        if "canonical" in rel:
            self.canonical = href
        if "alternate" in rel and attrs_dict.get("hreflang"):
            self.alternates[attrs_dict["hreflang"]] = href


def public_html_files() -> list[Path]:
    return sorted(
        path
        for path in ROOT.rglob("*.html")
        if "archive" not in path.relative_to(ROOT).parts
        and ".git" not in path.parts
    )


def page_url(path: Path) -> str:
    rel = path.relative_to(ROOT).as_posix()
    return BASE if rel == "index.html" else BASE + rel


def local_target(url: str) -> Path | None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.netloc != "sci5a.github.io":
        return None
    prefix = "/al-seraj"
    if not parsed.path.startswith(prefix):
        return None
    rel = parsed.path[len(prefix):].lstrip("/") or "index.html"
    target = ROOT / rel
    if target.is_dir():
        target /= "index.html"
    return target


def fail(errors: list[str], message: str) -> None:
    errors.append(message)


def main() -> int:
    errors: list[str] = []
    pages = public_html_files()
    page_urls = {page_url(path): path for path in pages}

    # Validate HTML canonical and language annotations.
    for path in pages:
        parser = HeadParser()
        parser.feed(path.read_text(encoding="utf-8", errors="ignore"))
        url = page_url(path)
        if parser.canonical != url:
            fail(errors, f"{path.relative_to(ROOT)}: canonical is {parser.canonical!r}, expected {url!r}")

        required = {"ar", "en"}
        languages = set(parser.alternates)
        if not required.issubset(languages):
            fail(errors, f"{path.relative_to(ROOT)}: missing hreflang language(s): {sorted(required - languages)}")

        for language, alternate in parser.alternates.items():
            target = local_target(alternate)
            if target is None or not target.is_file():
                fail(errors, f"{path.relative_to(ROOT)}: {language} target does not exist or is outside site: {alternate}")

        # Self-referencing and reciprocal ar/en annotations.
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith("en/"):
            expected_ar = BASE + (rel[3:] if rel[3:] != "index.html" else "")
            expected_en = url
        else:
            expected_ar = url
            expected_en = BASE + "en/index.html" if rel == "index.html" else BASE + "en/" + rel
        if parser.alternates.get("ar") != expected_ar:
            fail(errors, f"{path.relative_to(ROOT)}: ar hreflang is {parser.alternates.get('ar')!r}, expected {expected_ar!r}")
        if parser.alternates.get("en") != expected_en:
            fail(errors, f"{path.relative_to(ROOT)}: en hreflang is {parser.alternates.get('en')!r}, expected {expected_en!r}")

        x_default = parser.alternates.get("x-default")
        if x_default:
            target = local_target(x_default)
            if target is None or not target.is_file():
                fail(errors, f"{path.relative_to(ROOT)}: x-default target does not exist: {x_default}")

    # Validate Sitemap syntax, loc uniqueness, archive exclusion and coverage.
    sitemap = ROOT / "sitemap.xml"
    try:
        sitemap_root = ET.parse(sitemap).getroot()
    except Exception as exc:
        fail(errors, f"sitemap.xml: invalid XML: {exc}")
        sitemap_root = None

    sitemap_urls: set[str] = set()
    if sitemap_root is not None:
        locs = [node.text.strip() for node in sitemap_root.findall("sm:url/sm:loc", NS) if node.text]
        if len(locs) != len(set(locs)):
            fail(errors, "sitemap.xml: duplicate <loc> URL")
        sitemap_urls = set(locs)
        for node in sitemap_root.findall("sm:url", NS):
            loc = node.findtext("sm:loc", namespaces=NS)
            alternates = {
                link.get("hreflang"): link.get("href")
                for link in node.findall("xhtml:link", NS)
                if link.get("hreflang") and link.get("href")
            }
            if not loc:
                fail(errors, "sitemap.xml: <url> without <loc>")
                continue
            if "/archive/" in loc or "legacy-pages" in loc:
                fail(errors, f"sitemap.xml: archive URL present: {loc}")
            if not {"ar", "en"}.issubset(alternates):
                fail(errors, f"sitemap.xml: {loc} missing ar/en alternate")
            for language, alternate in alternates.items():
                target = local_target(alternate)
                if target is None or not target.is_file():
                    fail(errors, f"sitemap.xml: {language} target missing for {loc}: {alternate}")

        expected_urls = set(page_urls)
        missing_from_sitemap = sorted(expected_urls - sitemap_urls)
        extra_in_sitemap = sorted(sitemap_urls - expected_urls)
        for url in missing_from_sitemap:
            fail(errors, f"orphan page not listed in sitemap.xml: {url}")
        for url in extra_in_sitemap:
            fail(errors, f"sitemap URL has no published page: {url}")

    print(f"Published HTML pages: {len(pages)}")
    print(f"Sitemap <loc> URLs: {len(sitemap_urls)}")
    print(f"Validation status: {'PASS' if not errors else 'FAIL'}")
    if errors:
        print("\nFindings:")
        for error in errors:
            print(f"- {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
