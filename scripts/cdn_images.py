
#!/usr/bin/env python3
"""
Kasdoor CDN image migration.

Usage:
    python3 scripts/cdn_images.py download
    python3 scripts/cdn_images.py replace
"""

import re
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlparse, unquote, urljoin

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
IMAGE_DIR = WEB / "public" / "images"

CDN_BASE = "https://cdn.casbin.org"

IMAGE_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg",
    ".ico", ".webp", ".avif", ".bmp"
}

SKIP_DIRS = {
    ".git", "node_modules", "vendor", "build",
    "dist", "coverage", ".next",
}

TEXT_EXTS = {
    ".go", ".js", ".jsx", ".ts", ".tsx", ".vue",
    ".html", ".htm", ".css", ".scss", ".less",
    ".json", ".yaml", ".yml", ".toml", ".conf",
    ".xml", ".md", ".mdx",
}

URL_RE = re.compile(r'https?://[^\s\'"<>`]+', re.I)

# 匹配类似：
# `${Setting.StaticBaseUrl}/img${item.link}.png`
# `${StaticBaseUrl}/images/${item.name}.svg`
DYNAMIC_RE = re.compile(
    r'\$\{(?:Setting\.)?StaticBaseUrl\}'
    r'([^`"\']*)',
    re.I,
)

# 提取对象中的 link: "/xxx" 或 "link": "/xxx"
LINK_RE = re.compile(
    r'\blink\s*:\s*["\']([^"\']+)["\']'
    r'|["\']link["\']\s*:\s*["\']([^"\']+)["\']'
)


def source_files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue

        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue

        if IMAGE_DIR in path.parents:
            continue

        if path.suffix.lower() not in TEXT_EXTS:
            continue

        yield path


def read_source(path):
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def is_image_url(url):
    path = urlparse(url).path
    return Path(path).suffix.lower() in IMAGE_EXTS


def filename_from_url(url):
    return unquote(Path(urlparse(url).path).name)


def collect_link_values():
    values = set()

    for path in source_files():
        content = read_source(path)
        if content is None:
            continue

        for match in LINK_RE.finditer(content):
            value = match.group(1) or match.group(2)
            if value:
                values.add(value)

    return sorted(values)


def collect_direct_urls():
    urls = set()

    for path in source_files():
        content = read_source(path)
        if content is None:
            continue

        for match in URL_RE.findall(content):
            url = match.rstrip(".,;:!?)")
            if is_image_url(url):
                urls.add(url)

    return urls


def collect_dynamic_urls():
    urls = set()
    link_values = collect_link_values()

    for path in source_files():
        content = read_source(path)
        if content is None:
            continue

        for match in DYNAMIC_RE.finditer(content):
            template = match.group(1)

            # 只处理明显属于图片路径的模板
            if not re.search(
                r'\.(png|jpe?g|gif|svg|ico|webp|avif|bmp)',
                template,
                re.I,
            ):
                continue

            for value in link_values:
                # 替换模板中的动态变量
                candidate = re.sub(
                    r'\$\{(?:item|data|row)\.link\}',
                    value,
                    template,
                )

                # 无法识别的其他动态变量不猜测
                if "${" in candidate:
                    continue

                url = urljoin(CDN_BASE + "/", candidate.lstrip("/"))

                if is_image_url(url):
                    urls.add(url)

    return urls


def collect_all_urls():
    urls = collect_direct_urls()
    urls.update(collect_dynamic_urls())
    return sorted(urls)


def download():
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    urls = collect_all_urls()
    print(f"发现图片 URL：{len(urls)} 个")

    success = 0
    failed = 0

    for index, url in enumerate(urls, 1):
        filename = filename_from_url(url)

        if not filename:
            continue

        target = IMAGE_DIR / filename

        try:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0"},
            )

            with urllib.request.urlopen(request, timeout=30) as response:
                target.write_bytes(response.read())

            success += 1
            print(f"[{index}/{len(urls)}] 下载 {filename}")

        except Exception as exc:
            failed += 1
            print(f"[失败] {url}: {exc}")

    print()
    print(f"URL 总数：{len(urls)}")
    print(f"下载成功：{success}")
    print(f"下载失败：{failed}")
    print(f"保存目录：{IMAGE_DIR}")


def replace():
    urls = collect_all_urls()

    replacements = {
        url: f"/images/{filename_from_url(url)}"
        for url in urls
        if filename_from_url(url)
    }

    changed_files = 0
    replaced_count = 0

    for path in source_files():
        content = read_source(path)
        if content is None:
            continue

        original = content

        # 替换完整 CDN 图片 URL
        for url, local_path in replacements.items():
            count = content.count(url)
            if count:
                content = content.replace(url, local_path)
                replaced_count += count

        # 替换动态 StaticBaseUrl 图片模板。
        # 例如：
        # `${Setting.StaticBaseUrl}/img${item.link}.png`
        # 改为：
        # `/images/${item.link}.png`
        content = re.sub(
            r'\$\{(?:Setting\.)?StaticBaseUrl\}'
            r'(/img)(\$\{(?:item|data|row)\.link\})'
            r'(\.(?:png|jpe?g|gif|svg|webp|ico|avif|bmp))',
            r'/images/\2\3',
            content,
            flags=re.I,
        )

        if content != original:
            path.write_text(content, encoding="utf-8")
            changed_files += 1
            print(f"[修改] {path.relative_to(ROOT)}")

    print()
    print(f"替换 URL：{replaced_count} 处")
    print(f"修改文件：{changed_files} 个")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {
        "download", "replace"
    }:
        print("Usage:")
        print("  python3 scripts/cdn_images.py download")
        print("  python3 scripts/cdn_images.py replace")
        sys.exit(1)

    if sys.argv[1] == "download":
        download()
    else:
        replace()
