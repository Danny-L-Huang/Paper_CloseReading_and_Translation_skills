#!/usr/bin/env python3
"""把 parts/ 里的分片拼成 index.html，并生成图片、KaTeX 与批注引擎全部内联的单文件版。

目录约定：
    <site>/parts/_shell.html   外壳，正文处放 <!--BODY-->
    <site>/parts/01_*.html …   按文件名排序拼装
    <site>/assets/…            图片（fig00.png …）、katex/ 与 annotator/

用法：
    python build_site.py <site> [--single-name 论文名-中文精读.html] [--paper-id slug] [--fix-cjk] [--no-annotator]
"""

import argparse
import base64
import os
import re
import shutil
from html.parser import HTMLParser


CJK = r"\u4e00-\u9fff\u3000-\u303f\uff01-\uff65"
SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _resource(root, *parts):
    """资源目录：不同平台命名不一（resources / assets），按候选顺序探测。"""
    for name in ("resources", "assets"):
        p = os.path.join(root, name, *parts)
        if os.path.exists(p):
            return p
    return ""


ANNOTATOR_SRC = _resource(SKILL_ROOT, "annotator")


def fix_cjk(html):
    """删除两个中文字符之间的源码换行/缩进；标签视为不可见。"""
    toks = re.split(r"(<[^>]+>)", html)
    vis = []
    for t in toks:
        if t.startswith("<"):
            vis.append(None)
        else:
            s = t.strip()
            vis.append((s[0], s[-1]) if s else None)

    skip = False
    out = []
    for i, t in enumerate(toks):
        if t.startswith("<"):
            low = t.lower()
            if low.startswith("<script") or low.startswith("<style"):
                skip = True
            elif low.startswith("</script") or low.startswith("</style"):
                skip = False
            out.append(t)
            continue
        if skip or not t.strip():
            out.append(t)
            continue
        body = t.strip()
        body = re.sub(r"(?<=[" + CJK + r"])[ \t\r\n]+(?=[" + CJK + r"])", "", body)
        lead = t[: len(t) - len(t.lstrip())]
        trail = t[len(t.rstrip()):]
        if lead:
            prev = next((vis[k][1] for k in range(i - 1, -1, -1) if vis[k] is not None), None)
            if prev and re.match("[" + CJK + "]", prev) and re.match("[" + CJK + "]", body[0]):
                lead = ""
        if trail:
            nxt = next((vis[k][0] for k in range(i + 1, len(toks)) if vis[k] is not None), None)
            if nxt and re.match("[" + CJK + "]", body[-1]) and re.match("[" + CJK + "]", nxt):
                trail = ""
        out.append(lead + body + trail)
    return "".join(out)


class _BlockIdScanner(HTMLParser):
    """无损扫描 <article> 内的语义块开标签位置，记录需要插入 data-bid 的精确偏移。"""

    TARGET_TAGS = {"p", "li", "figcaption", "td", "q", "figure", "h2", "h3", "h4"}
    DIV_CLASSES = {"plain", "callout", "fcard"}

    def __init__(self, html):
        super().__init__(convert_charrefs=False)
        self.html = html
        self.line_starts = [0]
        for idx, ch in enumerate(html):
            if ch == "\n":
                self.line_starts.append(idx + 1)
        self.in_article = 0
        self.in_skip = 0
        self.inserts = []  # [(offset, bid)]
        self.counter = 1

    def _abs_pos(self):
        line, col = self.getpos()
        return self.line_starts[line - 1] + col

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t == "article":
            self.in_article += 1
            return
        if t in ("footer", "script", "style"):
            self.in_skip += 1
            return
        if self.in_article <= 0 or self.in_skip > 0:
            return
        attr_map = dict(attrs)
        if "data-bid" in attr_map:
            self.counter += 1
            return
        should = t in self.TARGET_TAGS
        if not should and t == "div":
            cls = set((attr_map.get("class") or "").split())
            if cls & self.DIV_CLASSES:
                should = True
        if not should:
            return
        start = self._abs_pos()
        raw = self.get_starttag_text() or ""
        if not raw or not raw.endswith(">"):
            return
        ins = start + len(raw) - (2 if raw.endswith("/>") else 1)
        self.inserts.append((ins, f"b{self.counter:04d}"))
        self.counter += 1

    def handle_endtag(self, tag):
        t = tag.lower()
        if t == "article" and self.in_article > 0:
            self.in_article -= 1
        elif t in ("footer", "script", "style") and self.in_skip > 0:
            self.in_skip -= 1


def inject_block_ids(html):
    """为 <article> 内语义块注入稳定的 data-bid，不改动其他任何字符。"""
    scanner = _BlockIdScanner(html)
    scanner.feed(html)
    if not scanner.inserts:
        return html
    out = []
    last = 0
    for pos, bid in scanner.inserts:
        out.append(html[last:pos])
        out.append(f' data-bid="{bid}"')
        last = pos
    out.append(html[last:])
    return "".join(out)


# ---------- 术语标记：正文写 {{中文|English}}，构建时转成可切换的 .t ----------
TERM_TAG_RE = re.compile(r"\{\{([^{}|\n]{1,40})\|([^{}|\n]{1,80})\}\}")


def inject_terms(html):
    """把 {{中文|English}} 转成 <span class="t">，同一术语首次出现加 first。

    t-zh / t-en 两段都留在 DOM 里，只靠 CSS 显隐切换，不改文本——划线批注的
    文本偏移保持稳定。标记已转成 span 后不会再匹配，二次构建安全。
    """
    seen = set()

    def repl(m):
        zh, en = m.group(1).strip(), m.group(2).strip()
        if not zh or not en:
            return m.group(0)
        first = en.lower() not in seen
        seen.add(en.lower())
        return ('<span class="%s"><span class="t-zh">%s</span>'
                '<span class="t-en">（%s）</span></span>'
                % ("t first" if first else "t", zh, en))

    return TERM_TAG_RE.sub(repl, html)


def _upgrade_legacy_katex_render(html):
    """兼容旧版 _shell.html：给 katex.render 补上 data-tex 备份，避免导出含批注 HTML 后二次渲染乱码。"""
    if "data-tex" in html:
        return html
    old_sym = "katex.render(el.textContent, el, {displayMode:false, throwOnError:false, strict:false});"
    new_sym = (
        "var s=el.getAttribute('data-tex')||el.textContent;el.setAttribute('data-tex',s);"
        "katex.render(s, el, {displayMode:false, throwOnError:false, strict:false});"
    )
    html = html.replace(old_sym, new_sym)
    old_math = "var src = el.textContent;\n      try { katex.render(src, el,"
    new_math = "var src = el.getAttribute('data-tex') || el.textContent;\n      el.setAttribute('data-tex', src);\n      try { katex.render(src, el,"
    html = html.replace(old_math, new_math)
    return html


def prepare_annotator(html, base, paper_id):
    """拷贝 annotator 静态资源并确保 HTML 包含 paper-id、资源引用与数据槽。"""
    dest = os.path.join(base, "assets", "annotator")
    if os.path.isdir(ANNOTATOR_SRC):
        os.makedirs(dest, exist_ok=True)
        for fn in ("annotator.css", "annotator.js"):
            src = os.path.join(ANNOTATOR_SRC, fn)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(dest, fn))

    if "{{PAPER_ID}}" in html:
        html = html.replace("{{PAPER_ID}}", paper_id)
    elif 'name="paper-id"' not in html:
        html = re.sub(
            r"(<head[^>]*>)",
            rf'\1\n<meta name="paper-id" content="{paper_id}">',
            html,
            count=1,
            flags=re.I,
        )

    if "assets/annotator/annotator.css" not in html:
        html = html.replace(
            "</head>",
            '<link rel="stylesheet" href="assets/annotator/annotator.css">\n</head>',
            1,
        )
    if "assets/annotator/annotator.js" not in html:
        html = html.replace(
            "</head>",
            '<script defer src="assets/annotator/annotator.js"></script>\n</head>',
            1,
        )
    if 'id="pcr-annotations"' not in html:
        html = html.replace(
            "</body>",
            '<script id="pcr-annotations" type="application/json">[]</script>\n</body>',
            1,
        )

    html = _upgrade_legacy_katex_render(html)
    html = inject_block_ids(html)
    html = inject_terms(html)
    return html


def inline_annotator(html, base):
    """单文件版内联 annotator.css 与 annotator.js。"""
    adir = os.path.join(base, "assets", "annotator")
    css_path = os.path.join(adir, "annotator.css")
    js_path = os.path.join(adir, "annotator.js")
    if os.path.exists(css_path):
        css = open(css_path, encoding="utf-8").read()
        html = re.sub(
            r'<link[^>]+href="[^"]*annotator\.css"[^>]*>',
            lambda m: "<style>" + css + "</style>",
            html,
        )
    if os.path.exists(js_path):
        js = open(js_path, encoding="utf-8").read()
        html = re.sub(
            r'<script[^>]+src="[^"]*annotator\.js"[^>]*>\s*</script>',
            lambda m: "<script>" + js + "</script>",
            html,
        )
    return html


def inline_images(html, base):
    def repl(m):
        prefix, src, suffix = m.group(1), m.group(2), m.group(3)
        if src.startswith(("data:", "http")):
            return m.group(0)
        low = src.lower()
        if low.endswith(".png"):
            mime = "image/png"
        elif low.endswith((".jpg", ".jpeg")):
            mime = "image/jpeg"
        elif low.endswith(".svg"):
            mime = "image/svg+xml"
        elif low.endswith(".webp"):
            mime = "image/webp"
        elif low.endswith(".gif"):
            mime = "image/gif"
        else:
            return m.group(0)
        fp = os.path.join(base, src)
        if not os.path.exists(fp):
            return m.group(0)
        data = base64.b64encode(open(fp, "rb").read()).decode()
        return f'{prefix}data:{mime};base64,{data}{suffix}'

    return re.sub(r'(<img\b[^>]*?\bsrc=")([^"]+)(")', repl, html, flags=re.I)


def inline_katex(html, base):
    """把 KaTeX 的 <link>/<script> 换成内联，woff2 转 base64。"""
    kdir = os.path.join(base, "assets", "katex")
    css_path = os.path.join(kdir, "katex.min.css")
    js_path = os.path.join(kdir, "katex.min.js")
    if not (os.path.exists(css_path) and os.path.exists(js_path)):
        print("  · 未找到 assets/katex，跳过内联（公式将依赖外链）")
        return html

    css = open(css_path, encoding="utf-8").read()
    # 去掉 woff/ttf 回退，避免内联后 404
    css = re.sub(
        r',url\(fonts/[^)]+\.woff\) format\("woff"\),url\(fonts/[^)]+\.ttf\) format\("truetype"\)',
        "", css,
    )

    def font_uri(m):
        fp = os.path.join(kdir, "fonts", m.group(1))
        if not os.path.exists(fp):
            return "url()"
        b64 = base64.b64encode(open(fp, "rb").read()).decode()
        return 'url("data:font/woff2;base64,%s")' % b64

    css = re.sub(r"url\(fonts/([^)]+\.woff2)\)", font_uri, css)
    js = open(js_path, encoding="utf-8").read()

    html = re.sub(r'<link[^>]+href="[^"]*katex[^"]*\.css"[^>]*>',
                  lambda m: "<style>" + css + "</style>", html)
    html = re.sub(r'<script[^>]+src="[^"]*katex[^"]*\.js"[^>]*>\s*</script>',
                  lambda m: "<script>" + js + "</script>", html)
    return html


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("site")
    ap.add_argument("--single-name", default="single.html")
    ap.add_argument("--paper-id", default="", help="论文唯一标识（默认取目录名）")
    ap.add_argument("--fix-cjk", action="store_true")
    ap.add_argument("--no-annotator", action="store_true", help="禁用划线批注功能")
    ap.add_argument("--shell", default="parts/_shell.html")
    args = ap.parse_args()

    base = os.path.abspath(args.site)
    paper_id = args.paper_id.strip() or os.path.basename(base)
    shell = open(os.path.join(base, args.shell), encoding="utf-8").read()
    pdir = os.path.join(base, "parts")
    parts = sorted(
        f for f in os.listdir(pdir)
        if f.endswith(".html") and not f.startswith("_")
    )
    body = "\n".join(open(os.path.join(pdir, p), encoding="utf-8").read() for p in parts)

    html = shell.replace("<!--BODY-->", body)
    if args.fix_cjk:
        html = fix_cjk(html)
    if not args.no_annotator:
        html = prepare_annotator(html, base, paper_id)

    out = os.path.join(base, "index.html")
    open(out, "w", encoding="utf-8").write(html)
    print(f"index.html  {len(html) / 1024:.0f} KB  （{len(parts)} 个分片）")

    single = inline_katex(inline_images(html, base), base)
    if not args.no_annotator:
        single = inline_annotator(single, base)
    spath = os.path.join(base, args.single_name)
    open(spath, "w", encoding="utf-8").write(single)
    print(f"{args.single_name}  {len(single) / 1024 / 1024:.1f} MB")
    print("\n自检：900/1100/1440 三档宽度无横向溢出；.math.tex 全部渲染为 .katex；图片 naturalWidth>0；划词批注正常。")


if __name__ == "__main__":
    main()
