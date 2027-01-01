#!/usr/bin/env python3
"""Validate a staged static-site artifact before GitHub Pages deployment."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path, PurePosixPath

REQUIRED_FILES = (
    "index.html",
    "en/index.html",
    "manifest.json",
    "robots.txt",
    "sitemap.xml",
    "content-pages.css",
    "development-content.css",
    "development-content.js",
    "theme-language.js",
    "homepage-ux.css",
    "homepage-menu.js",
    "images/logo.jpg",
    "images/al-seraj-corporate-banner.webp",
    "icons/favicon-32.png",
)
REQUIRED_DIRECTORIES = ("images", "icons", "en")
FORBIDDEN_PREFIXES = (".git/", ".github/", "scripts/", "archive/", "content/")
FORBIDDEN_SUFFIXES = (".md", ".py", ".yml", ".yaml", ".disabled")
STATIC_SUFFIXES = {
    ".avif", ".css", ".eot", ".gif", ".html", ".ico", ".jpeg", ".jpg",
    ".js", ".json", ".mjs", ".png", ".svg", ".ttf", ".txt", ".webmanifest",
    ".webp", ".woff", ".woff2", ".xml",
}

HTML_ATTR_RE = re.compile(r"\b(?:src|href|poster)\s*=\s*([\"'])(.*?)\1", re.I | re.S)
CSS_URL_RE = re.compile(r"url\(\s*([\"']?)(.*?)\1\s*\)", re.I | re.S)
# Deliberately narrow JS patterns: only expressions that explicitly load or assign an asset URL.
JS_LOAD_RE = re.compile(
    r"(?:fetch|import|new\s+URL)\s*\(\s*([\"'`])([^\"'`]+)\1"
    r"|(?:setAttribute\s*\(\s*[\"'](?:src|href|poster)[\"']\s*,\s*"
    r"|(?:src|href|poster)\s*=\s*)([\"'`])([^\"'`]+)\3",
    re.I,
)


def normalize_reference(value: str) -> str:
    value = value.strip().split("?", 1)[0].split("#", 1)[0]
    if value.startswith("/"):
        value = value.lstrip("/")
        # GitHub Pages project-site absolute URLs may include the repository prefix.
        if value == "al-seraj":
            return ""
        if value.startswith("al-seraj/"):
            value = value[len("al-seraj/") :]
    return value


def is_external(value: str) -> bool:
    lowered = value.lower().strip()
    return (
        not lowered
        or lowered.startswith(("#", "//", "http:", "https:", "mailto:", "tel:", "data:", "javascript:"))
    )


def should_validate(value: str) -> bool:
    """Avoid treating arbitrary JS strings or route fragments as asset paths."""
    if is_external(value):
        return False
    normalized = normalize_reference(value)
    if not normalized:
        return False
    path = PurePosixPath(normalized)
    if path.suffix.lower() in STATIC_SUFFIXES:
        return True
    return normalized.startswith(("images/", "icons/", "en/"))


def resolve_reference(owner: Path, value: str) -> Path | None:
    if not should_validate(value):
        return None
    normalized = normalize_reference(value)
    if value.lstrip().startswith("/") or normalized.startswith(("images/", "icons/", "en/")):
        candidate = Path(normalized)
    else:
        candidate = owner.parent / normalized
    return Path(*candidate.parts)


def add_reference(refs: list[tuple[Path, str]], owner: Path, value: str) -> None:
    candidate = resolve_reference(owner, value)
    if candidate is not None:
        refs.append((candidate, f"{owner}: {value}"))


def collect_references(root: Path) -> list[tuple[Path, str]]:
    refs: list[tuple[Path, str]] = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".html", ".css", ".js"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        relative = path.relative_to(root)
        if path.suffix.lower() == ".html":
            for match in HTML_ATTR_RE.finditer(text):
                add_reference(refs, relative, match.group(2))
        elif path.suffix.lower() == ".css":
            for match in CSS_URL_RE.finditer(text):
                add_reference(refs, relative, match.group(2))
        else:
            for match in JS_LOAD_RE.finditer(text):
                value = match.group(2) or match.group(4)
                if value:
                    add_reference(refs, relative, value)
    return refs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path, help="staged artifact directory, e.g. _site")
    args = parser.parse_args()
    root = args.artifact.resolve()
    errors: list[str] = []

    if not root.is_dir():
        print(f"ERROR: artifact directory does not exist: {root}")
        return 1

    files = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    directories = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_dir()}

    for directory in REQUIRED_DIRECTORIES:
        if directory not in directories:
            errors.append(f"required directory is missing: {directory}/")

    for required in REQUIRED_FILES:
        if required not in files:
            errors.append(f"required file is missing: {required}")

    for relative in sorted(files):
        if relative.startswith(FORBIDDEN_PREFIXES):
            errors.append(f"forbidden path is present in artifact: {relative}")
        if any(relative.endswith(suffix) for suffix in FORBIDDEN_SUFFIXES):
            errors.append(f"forbidden file type is present in artifact: {relative}")

    missing_refs: set[tuple[str, str]] = set()
    for target, origin in collect_references(root):
        if not (root / target).is_file():
            missing_refs.add((target.as_posix(), origin))
    for target, origin in sorted(missing_refs):
        errors.append(f"missing local reference: {target} ({origin})")

    if errors:
        print(f"FAIL: {len(errors)} validation issue(s) found in {root}")
        for error in errors:
            print(f"- {error}")
        return 1

    print(f"PASS: staged artifact is valid ({len(files)} files)")
    print("PASS: required directories and files are present")
    print("PASS: forbidden internal files are excluded")
    print("PASS: validated local HTML/CSS and explicit JavaScript asset references")
    return 0


if __name__ == "__main__":
    sys.exit(main())
