#!/usr/bin/env python3
"""检查每张公式卡的记号表是否覆盖公式里出现的全部符号。

用法：
    python check_symbols.py <site>/index.html

判据（启发式）：
    · 公式里出现的每个单字母变量、每个希腊字母、每个具名算子（∂ ∫ Σ ⊙ ∅ 𝔼）都要能在卡片里找到；
    · 记号表首列有独立一行 → ✓；只在「含义」列被提到 → ⚠（建议补一行）；
    · 完全没有 → ✗（必须补）。

不检查排版类命令（\\frac、\\left、\\right、\\quad 之类），它们不是数学符号。
依赖：beautifulsoup4
"""

import re
import sys

from bs4 import BeautifulSoup

SKIP_CMDS = {
    "frac", "tfrac", "dfrac", "left", "right", "big", "Big", "bigg",
    "quad", "qquad", "begin", "end", "displaystyle", "textstyle",
    "text", "mathrm", "mathsf", "mathbb", "mathcal", "operatorname",
    "sim", "in", "to", "cdot", "ldots", "dots", "cdots",
    "le", "ge", "leq", "geq", "approx", "lt", "gt", "mid",
}

CHECK_OPS = {"partial", "int", "sum", "prod", "odot", "varnothing", "emptyset"}
GREEK = ("alpha", "beta", "gamma", "delta", "Delta", "epsilon", "varepsilon",
         "tau", "sigma", "theta", "lambda", "mu", "rho", "sigma")


def tokens_of(tex):
    """从 TeX 源码里抽出需要解释的符号。"""
    toks = set()

    # 具名符号：\mathsf{RelP}、\operatorname{do}；\text{} 里是英文单词，不算符号
    for name in re.findall(r"\\(?:mathsf|mathrm|operatorname)\{([A-Za-z]+)\}", tex):
        toks.add(name)
    # 黑板体 / 花体：\mathbb{E}、\mathcal{D}
    for cmd in ("mathbb", "mathcal"):
        for name in re.findall(r"\\%s\{([A-Za-z]+)\}" % cmd, tex):
            toks.add("\\%s{%s}" % (cmd, name))
    # 希腊字母与算子
    for g in GREEK:
        if re.search(r"\\%s\b" % g, tex):
            toks.add("\\" + g)
    for op in CHECK_OPS:
        if re.search(r"\\%s\b" % op, tex):
            toks.add("\\" + op)

    # 单字母变量：先剥掉具名命令的参数，再剥掉其余命令
    stripped = re.sub(r"\\(?:mathsf|mathrm|text|operatorname|mathbb|mathcal)\{[A-Za-z]+\}", " ", tex)
    stripped = re.sub(r"\\[A-Za-z]+", " ", stripped)
    stripped = re.sub(r"\\[^A-Za-z]", " ", stripped)
    for ch in re.findall(r"(?<![A-Za-z])[A-Za-z](?![A-Za-z])", stripped):
        toks.add(ch)

    return toks


def in_cell(tok, text):
    if tok.startswith("\\"):
        return tok in text
    if len(tok) > 1:
        return tok in text
    return re.search(r"(?<![A-Za-z\\])%s(?![A-Za-z])" % re.escape(tok), text) is not None


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "index.html"
    soup = BeautifulSoup(open(path, encoding="utf-8").read(), "html.parser")
    cards = soup.select(".fcard")
    if not cards:
        print("没有找到 .fcard，检查路径是否指向构建后的 index.html")
        return 1

    bad = 0
    for card in cards:
        head = card.select_one(".fhead")
        name = head.get_text(" ", strip=True) if head else "(未命名)"
        math = card.select_one(".math.tex")
        if math is None:
            continue
        tex = math.get_text()
        cells = [td.get_text() for td in card.select(".sym td.sym-tex")]
        if not cells:
            print("%s\n  ✗ 缺少记号表" % name)
            bad += 1
            continue
        if not card.select_one("details.symbox .sym"):
            print("%s\n  ⚠ 记号表没有包在 details.symbox 里（应默认收起、点击展开）" % name)
        first_col = " ".join(cells)
        whole = card.select_one(".sym").get_text(" ", strip=True)

        hard, soft = [], []
        for tok in sorted(tokens_of(tex)):
            if in_cell(tok, first_col):
                continue
            if in_cell(tok, whole):
                soft.append(tok)
            else:
                hard.append(tok)

        if hard or soft:
            print(name)
            for t in hard:
                print("  ✗ %s" % t)
            for t in soft:
                print("  ⚠ %s（只在含义列出现，建议单独一行）" % t)
        if hard:
            bad += 1

    print("\n%d 张公式卡，%d 张有未解释的符号" % (len(cards), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
