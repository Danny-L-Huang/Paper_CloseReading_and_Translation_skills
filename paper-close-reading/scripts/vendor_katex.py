#!/usr/bin/env python3
"""下载 KaTeX（JS/CSS/woff2 字体）到本地目录，供离线渲染使用。

用法：
    python vendor_katex.py <dest_dir> [--version 0.16.11]
"""

import argparse
import os
import re
import sys

import requests

BASE = "https://cdn.jsdelivr.net/npm/katex@{v}/dist/"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dest")
    ap.add_argument("--version", default="0.16.11")
    args = ap.parse_args()

    os.makedirs(os.path.join(args.dest, "fonts"), exist_ok=True)
    base = BASE.format(v=args.version)

    for name in ("katex.min.js", "katex.min.css"):
        r = requests.get(base + name, timeout=60)
        r.raise_for_status()
        path = os.path.join(args.dest, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(r.text)
        print(f"{name}: {len(r.content) // 1024} KB")

    css_path = os.path.join(args.dest, "katex.min.css")
    css = open(css_path, encoding="utf-8").read()
    fonts = sorted(set(re.findall(r"url\(fonts/([^)]+\.woff2)\)", css)))
    if not fonts:
        sys.exit("CSS 中没有解析到 woff2 字体，检查 KaTeX 版本")

    for fn in fonts:
        r = requests.get(base + "fonts/" + fn, timeout=60)
        if r.status_code != 200:
            print(f"  ! 跳过 {fn}（HTTP {r.status_code}）")
            continue
        with open(os.path.join(args.dest, "fonts", fn), "wb") as f:
            f.write(r.content)

    print(f"字体：{len(fonts)} 个 → {os.path.join(args.dest, 'fonts')}")
    print("在 HTML head 中加入：")
    print('  <link rel="stylesheet" href="assets/katex/katex.min.css">')
    print('  <script defer src="assets/katex/katex.min.js"></script>')


if __name__ == "__main__":
    main()
