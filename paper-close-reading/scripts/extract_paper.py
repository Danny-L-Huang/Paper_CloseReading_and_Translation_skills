#!/usr/bin/env python3
"""抓取论文页面，抽出结构化内容块与插图，并打印盘点清单。

用法：
    python extract_paper.py <url> <site_dir> [--max-width 1500]

产出：
    <site_dir>/raw.html          原始页面
    <site_dir>/blocks.json       有序内容块：[{t:"h2"|"h3"|"h4"|"p"|"li"|"fig", x:"文本"/i:图序号}]
    <site_dir>/assets/figNN.png  插图（base64 内嵌或相对路径均可导出）

依赖：requests、beautifulsoup4、Pillow
"""

import argparse
import base64
import io
import json
import os
import re
import sys
from collections import Counter
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

UA = {"User-Agent": "Mozilla/5.0 (compatible; paper-close-reading/1.0)"}


def export_image(src, page_url, out_dir, idx, max_width):
    """把 base64 或 URL 图片存成 assets/figNN.png，返回文件名。"""
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"fig{idx:02d}.png")
    try:
        if src.startswith("data:"):
            raw = base64.b64decode(src.split(",", 1)[1])
        else:
            raw = requests.get(urljoin(page_url, src), timeout=60, headers=UA).content
        try:
            from PIL import Image

            im = Image.open(io.BytesIO(raw))
            if im.width > max_width:
                im = im.convert("RGB")
                im.thumbnail((max_width, 100000), Image.LANCZOS)
            im.save(path, optimize=True)
        except Exception:
            with open(path, "wb") as f:
                f.write(raw)
        return os.path.basename(path), os.path.getsize(path)
    except Exception as e:
        print(f"  ! 图 {idx} 导出失败：{e}")
        return None, 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("out")
    ap.add_argument("--max-width", type=int, default=1500)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    r = requests.get(args.url, timeout=90, headers=UA)
    r.raise_for_status()
    html = r.text
    raw_path = os.path.join(args.out, "raw.html")
    with open(raw_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"页面：{len(r.content) / 1024 / 1024:.1f} MB → {raw_path}")

    soup = BeautifulSoup(html, "html.parser")
    art = soup.find("article") or soup.body or soup

    blocks, fig_idx = [], 0
    for el in art.find_all(["h1", "h2", "h3", "h4", "p", "li", "figure", "table"]):
        if el.name == "table":
            blocks.append({"t": "table"})
            continue
        if el.name == "figure":
            img = el.find("img")
            name, size = (None, 0)
            if img and img.get("src"):
                name, size = export_image(img["src"], args.url,
                                          os.path.join(args.out, "assets"), fig_idx, args.max_width)
            blocks.append({"t": "fig", "i": fig_idx, "file": name, "kb": size // 1024})
            fig_idx += 1
            continue
        if el.name == "li" and el.find_parent("li"):
            continue
        txt = el.get_text(" ", strip=True)
        if not txt:
            continue
        blocks.append({"t": el.name, "x": txt})

    with open(os.path.join(args.out, "blocks.json"), "w", encoding="utf-8") as f:
        json.dump(blocks, f, ensure_ascii=False, indent=1)

    # ---- 盘点 ----
    words = sum(len(b.get("x", "").split()) for b in blocks)
    print("\n=== 内容块 ===")
    print(dict(Counter(b["t"] for b in blocks)), f"| 约 {words} 词")

    print("\n=== 章节结构 ===")
    cur = None
    for b in blocks:
        if b["t"] in ("h1", "h2", "h3", "h4"):
            cur = {"t": b["t"], "n": 0}
            print(f'{b["t"]:>3}  {b["x"][:70]}')
        elif cur is not None and b["t"] in ("p", "li"):
            cur["n"] += 1

    figs = [b for b in blocks if b["t"] == "fig"]
    big = sorted(figs, key=lambda b: -b.get("kb", 0))[:5]
    print(f'\n=== 插图 {len(figs)} 张 ===')
    for b in big:
        print(f'  fig{b["i"]:02d}  {b.get("kb")} KB  {b.get("file") or "（未导出）"}')
    total_kb = sum(b.get("kb", 0) for b in figs)
    print(f"  合计约 {total_kb / 1024:.1f} MB")

    inline = len(re.findall(r"data-args=", html))
    has_tex = len(re.findall(r"\\mathbf|\\sum|\\frac", html))
    print(f"\n可重建的内嵌数据（data-args 等）：{inline} 处")
    print(f"页面内可见的 LaTeX 源码：{has_tex} 处")
    print("\n下一步：逐张 ViewImage 核对图片，再写正文与图注。")


if __name__ == "__main__":
    main()
