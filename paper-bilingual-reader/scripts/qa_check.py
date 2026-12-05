#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 4: mechanical QA on a built page.

Usage:
    python qa_check.py <outdir>

Checks that are cheap to automate:
  1. blocks without a translation
  2. numbers in the English source that vanished from the Chinese
  3. internal anchors vs <a href="#...">
  4. empty paragraphs / leftover placeholders
  5. figure numbering continuity and missing captions
  6. straight quotes left in Chinese prose
  7. glossary drift (same English term rendered two ways)
  8. widgets / footnotes / references counts

Prints a Markdown report. Anything listed still needs a human read;
this script cannot judge translation quality.
"""
import json
import os
import re
import sys
from collections import Counter

GLOSSARY = {
    'feature': '特征',
    'sparse autoencoder': '稀疏自编码器',
    'residual stream': '残差流',
    'dictionary learning': '字典学习',
    'attribution': '归因',
    'ablation': '消融',
    'superposition': '叠加',
    'monosemantic': '单义',
    'polysemantic': '多义',
    'scaling law': '规模律',
    'steering': '引导',
    'specificity': '特定性',
}


def read(p, default=''):
    if not os.path.exists(p):
        return default
    with open(p, encoding='utf-8') as f:
        return f.read()


def strip(t):
    return re.sub(r'<[^>]+>', '', t)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else '.'
    src = os.path.join(out, '_src')
    blocks = json.load(open(os.path.join(src, 'blocks.json'), encoding='utf-8'))
    zh = {int(k): v for k, v in json.load(open(os.path.join(src, 'zh.json'), encoding='utf-8')).items()} \
        if os.path.exists(os.path.join(src, 'zh.json')) else {}
    page = read(os.path.join(out, 'index.html'))
    fignotes = json.load(open(os.path.join(src, 'fig_notes.json'), encoding='utf-8')) \
        if os.path.exists(os.path.join(src, 'fig_notes.json')) else {}

    print('# QA 报告\n')

    # 1 untranslated
    missing = [b for b in blocks
               if b['type'] in ('p', 'h2', 'h3', 'h4', 'ul', 'ol', 'blockquote')
               and strip(b.get('en', '')).strip()
               and not strip(zh.get(b['id'], '')).strip()]
    print('## 1. 未翻译块：%d' % len(missing))
    for b in missing[:20]:
        print('- [%d] %s %s' % (b['id'], b['type'], strip(b['en'])[:70]))

    # 2 numbers
    print('\n## 2. 数字缺失（英文有、中文没有）')
    n_issue = 0
    for b in blocks:
        if b['type'] not in ('p', 'ul', 'ol', 'blockquote'):
            continue
        e, z = strip(b.get('en', '')), strip(zh.get(b['id'], ''))
        if not z:
            continue
        for num in set(re.findall(r'\d+(?:[.,]\d+)*', e)):
            core = num.replace(',', '')
            if core not in z.replace(',', ''):
                n_issue += 1
                if n_issue <= 15:
                    print('- [%d] 缺 %s ｜ %s' % (b['id'], num, e[:60]))
    if not n_issue:
        print('（无）')

    # 3 anchors
    ids = set(re.findall(r'id="([^"]+)"', page))
    links = set(re.findall(r'href="#([^"]+)"', page))
    broken = sorted(links - ids)
    print('\n## 3. 断链：%d' % len(broken))
    for b in broken[:10]:
        print('- #%s' % b)

    # 4 empty / placeholders
    empties = len(re.findall(r'<p class="zh"></p>', page))
    ph = re.findall(r'\{\{[A-Z_]+\}\}', page)
    print('\n## 4. 空段落 %d ｜ 未替换占位符 %d' % (empties, len(ph)))
    for p in set(ph):
        print('- %s' % p)

    # 5 figures
    figs = re.findall(r'<span class="num">图 (\d+)</span>', page)
    nums = [int(x) for x in figs]
    gaps = [i for i in range(1, (max(nums) if nums else 0) + 1) if i not in nums]
    print('\n## 5. 图：%d 张，编号断档 %s' % (len(nums), gaps or '无'))
    meta = json.load(open(os.path.join(src, 'meta.json'), encoding='utf-8')) \
        if os.path.exists(os.path.join(src, 'meta.json')) else {}
    hero = os.path.splitext(os.path.basename(meta.get('hero', '')))[0]
    no_note = [k for k in re.findall(r'assets/(fig\d+)\.', page)
               if k not in fignotes and k != hero]
    if no_note:
        print('- 缺图注：%s' % ', '.join(sorted(set(no_note))[:10]))

    # 6 quotes
    straight = 0
    for m in re.finditer(r'<p class="zh">(.*?)</p>', page, re.S):
        straight += strip(m.group(1)).count('"')
    print('\n## 6. 中文段落里的直引号：%d（应为 0）' % straight)

    # 7 glossary drift
    print('\n## 7. 术语频次')
    allz = ''.join(strip(v) for v in zh.values())
    for en, zhterm in GLOSSARY.items():
        c = allz.count(zhterm)
        if c:
            print('- %s → %s ×%d' % (en, zhterm, c))

    # 8 counts
    print('\n## 8. 结构统计')
    print('- 段落 %d ｜ 组件 %d ｜ 脚注 %d ｜ 参考文献 %d'
          % (page.count('class="para"'), page.count('class="fex"'),
             len(re.findall(r'<li id="fn-\d+"', page)), len(re.findall(r'<li id="ref-\d+"', page))))
    print('- 英文原文块 %d' % page.count('class="enwrap"'))


if __name__ == '__main__':
    main()
