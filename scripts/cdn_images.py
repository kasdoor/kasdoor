#!/usr/bin/env python3
"""Download and localize Kasdoor-owned images from cdn.casbin.org.

Usage:
    python3 scripts/cdn_images.py download
    python3 scripts/cdn_images.py replace
    python3 scripts/cdn_images.py report
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = ROOT / "web" / "public"
IMAGE_DIR = PUBLIC_DIR / "images"
MANIFEST = ROOT / "cdn-assets.json"

CDN_HOST = "cdn.casbin.org"
LOCAL_PREFIX = "/images"

IMAGE_EXTENSIONS = {
    ".apng", ".avif", ".bmp", ".gif", ".ico",
    ".jpeg", ".jpg", ".png", ".svg", ".webp",
}

TEXT_EXTENSIONS = {
    ".go", ".ts", ".tsx", ".js", ".jsx",
    ".html", ".htm", ".css", ".scss", ".less",
    ".json", ".yaml", ".yml", ".toml", ".ini",
    ".conf", ".md", ".mdx", ".xml", ".sh",
    ".py", ".txt", ".vue", ".properties",
}

SKIP_DIRS = {
    ".git", "node_modules", "vendor", "build", "dist",
    "coverage", ".next", ".turbo", "__pycache__",
}

URL_RE = re.compile(
    r"""https://cdn\.casbin\.org/[^\s"'`<>)]*"""
    r"""\.(?:apng|avif|bmp|gif|ico|jpe?g|png|svg|webp)"""
    r"""(?:\?[^\s"'`<>)]*)?(?:\#[^\s"'`<>)]*)?""",
    re.IGNORECASE,
)

TRAILING_PUNCTUATION = ".,;:!?"


def iter_text_files():
    """Yield UTF-8 text files in the repository, excluding generated folders."""
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue

        relative = path.relative_to(ROOT)

        if any(part in SKIP_DIRS for part in relative.parts):
            continue

        if relative.parts[:3] == ("web", "public", "images"):
            continue

        if path == MANIFEST or path.suffix.lower() not in TEXT_EXTENSIONS:
            continue

        try:
            if path.stat().st_size > 5 * 1024 * 1024:
                continue
            path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        yield path


def extract_image_urls(content: str) -> set[str]:
    urls = set()

    for match in URL_RE.findall(content):
        url = match.rstrip(TRAILING_PUNCTUATION)

        try:
            parsed = urlsplit(url)
        except ValueError:
            continue

        if parsed.scheme != "https" or parsed.hostname != CDN_HOST:
            continue

        if Path(unquote(parsed.path)).suffix.lower() not in IMAGE_EXTENSIONS:
            continue

        urls.add(url)

    return urls


def scan_references():
    """Return exact image URLs and the source files containing each URL."""
    references: dict[str, set[str]] = {}

    for path in iter_text_files():
        try:
            content = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        for url in extract_image_urls(content):
            references.setdefault(url, set()).add(
                path.relative_to(ROOT).as_posix()
            )

    return references


def local_relative_path(url: str) -> Path:
    parsed = urlsplit(url)
    parts = [unquote(part) for part in parsed.path.split("/") if part]

    # Reject path traversal and malformed paths.
    if not parts or any(part in {".", ".."} for part in parts):
        raise ValueError(f"Unsafe CDN image path: {url}")

    relative = Path(*parts)

    if relative.suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError(f"Not an image URL: {url}")

    return relative


def load_manifest():
    if not MANIFEST.exists():
        raise RuntimeError(
            f"Manifest not found: {MANIFEST}\n"
            "Run the download phase first."
        )

    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def save_manifest(data):
    MANIFEST.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def download_phase():
    references = scan_references()

    if not references:
        print(f"No static image URLs found on https://{CDN_HOST}.")
        return

    assets = []
    destinations: dict[str, str] = {}

    for url in sorted(references):
        relative = local_relative_path(url)
        destination = IMAGE_DIR / relative
        local_path = (Path("web") / "public" / "images" / relative).as_posix()

        # Two different URLs must not silently overwrite the same file.
        previous_url = destinations.get(local_path)
        if previous_url and previous_url != url:
            raise RuntimeError(
                f"Destination collision:\n"
                f"  {previous_url}\n"
                f"  {url}\n"
                f"  -> {local_path}"
            )
        destinations[local_path] = url

        record = {
            "url": url,
            "local": local_path,
            "references": sorted(references[url]),
            "status": "pending",
        }

        print(f"Downloading: {url}")

        try:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "Kasdoor-CDN-Image-Migrator/1.0"},
            )

            with urllib.request.urlopen(request, timeout=30) as response:
                content_type = response.headers.get(
                    "Content-Type", ""
                ).split(";")[0].strip().lower()

                data = response.read()

            if not data:
                raise RuntimeError("Empty response")

            if content_type and not content_type.startswith("image/"):
                raise RuntimeError(
                    f"Unexpected Content-Type: {content_type}"
                )

            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)

            record["status"] = "downloaded"
            record["size"] = len(data)
            record["sha256"] = hashlib.sha256(data).hexdigest()

            print(f"  -> {local_path} ({len(data)} bytes)")

        except Exception as exc:
            record["status"] = "failed"
            record["error"] = str(exc)
            print(f"  FAILED: {exc}", file=sys.stderr)

        assets.append(record)

    save_manifest({
        "cdn_host": CDN_HOST,
        "local_prefix": LOCAL_PREFIX,
        "assets": assets,
    })

    failed = [item for item in assets if item["status"] != "downloaded"]

    print()
    print(f"Found: {len(assets)}")
    print(f"Downloaded: {len(assets) - len(failed)}")
    print(f"Failed: {len(failed)}")
    print(f"Manifest: {MANIFEST.relative_to(ROOT)}")

    if failed:
        print("Fix failed downloads before running the replace phase.")
        sys.exit(1)


def replace_phase():
    manifest = load_manifest()
    assets = manifest.get("assets", [])

    failed = [
        item for item in assets
        if item.get("status") != "downloaded"
    ]
    if failed:
        raise RuntimeError(
            f"{len(failed)} assets were not downloaded successfully. "
            "Replacement aborted."
        )

    replacements = {
        item["url"]: item["local"].replace("web/public", "")
        for item in assets
    }

    changed_files = 0
    replacement_count = 0

    for path in iter_text_files():
        try:
            original = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        updated = original
        file_replacements = 0

        for url, local_path in replacements.items():
            count = updated.count(url)
            if count:
                updated = updated.replace(url, local_path)
                file_replacements += count

        if updated != original:
            path.write_text(updated, encoding="utf-8")
            changed_files += 1
            replacement_count += file_replacements
            print(
                f"Updated {path.relative_to(ROOT)} "
                f"({file_replacements} replacements)"
            )

    print()
    print(f"Changed files: {changed_files}")
    print(f"Replacements: {replacement_count}")
    print("Replacement uses exact URL matches only.")


def report_phase():
    """Show remaining CDN references for manual review."""
    remaining = []

    for path in iter_text_files():
        try:
            content = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        for line_number, line in enumerate(content.splitlines(), 1):
            if CDN_HOST in line:
                remaining.append(
                    (path.relative_to(ROOT), line_number, line.strip())
                )

    if not remaining:
        print(f"No remaining references to {CDN_HOST}.")
        return

    print(f"Remaining references to {CDN_HOST}:")
    for path, line_number, line in remaining:
        print(f"{path}:{line_number}: {line}")


def main():
    parser = argparse.ArgumentParser(
        description="Localize Kasdoor-owned CDN images."
    )
    parser.add_argument(
        "phase",
        choices=("download", "replace", "report"),
    )
    args = parser.parse_args()

    if args.phase == "download":
        download_phase()
    elif args.phase == "replace":
        replace_phase()
    else:
        report_phase()


if __name__ == "__main__":
    main()