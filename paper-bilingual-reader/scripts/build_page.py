#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 3: assemble <outdir>/index.html from blocks + translation data.

Usage:
    python build_page.py <outdir>

Reads (all under <outdir>/_src unless noted):
    blocks.json  footnotes.json  refs.json  meta.json
    zh.json            {block_id: 中文 HTML}            required for prose
    fn_zh.json         {footnote_no: 中文 HTML}
    fig_notes.json     {"fig02": "中文图注", ...}        keyed by image basename
    fex_names.json     {"34M_31164353": "中文特征名"}
    eq_notes.json      {"<block_id>": {"symbols": [[符号, 含义, 作用]], "text": "自然语言解释"}}
    table_rows.json + zh_table.txt   optional, for a hand-translated big table
    resources/template.html 或 assets/template.html (from the skill)

Writes <outdir>/index.html
"""
import html as H
import json
import os
import re
import sys

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _resource(root, *parts):
    """资源目录：不同平台命名不一（resources / assets），按候选顺序探测。"""
    for name in ("resources", "assets"):
        p = os.path.join(root, name, *parts)
        if os.path.exists(p):
            return p
    return ""


TEMPLATE = _resource(SKILL, 'template.html')


def load(p, default=None):
    if not os.path.exists(p):
        return default
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def read(p, default=''):
    if not os.path.exists(p):
        return default
    with open(p, encoding='utf-8') as f:
        return f.read()


def parse_delimited(text, key_re=r'@@([0-9A-Za-z_:]+)'):
    """@@id 换行 body 形式的文本 -> dict"""
    out = {}
    parts = re.split(r'^' + key_re + r'\s*$', text, flags=re.M)
    for i in range(1, len(parts), 2):
        out[parts[i]] = parts[i + 1].strip()
    return out


def slug(t):
    t = re.sub(r'<[^>]+>', '', t).lower()
    t = re.sub(r'[^a-z0-9]+', '-', t).strip('-')
    return t[:48] or 'sec'


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    out = sys.argv[1]
    src = os.path.join(out, '_src')

    blocks = load(os.path.join(src, 'blocks.json'), [])
    meta = load(os.path.join(src, 'meta.json'), {})
    zh = {int(k): v for k, v in load(os.path.join(src, 'zh.json'), {}).items()}
    refs = load(os.path.join(src, 'refs.json'), [])
    fns = load(os.path.join(src, 'footnotes.json'), [])
    fn_zh = {int(k): v for k, v in load(os.path.join(src, 'fn_zh.json'), {}).items()}
    fig_notes = load(os.path.join(src, 'fig_notes.json'), {})
    fex_raw = load(os.path.join(src, 'fex.json'), [])
    fex_names = load(os.path.join(src, 'fex_names.json'), {})
    eq_notes = load(os.path.join(src, 'eq_notes.json'), {})
    trows = load(os.path.join(src, 'table_rows.json'))
    tzh = parse_delimited(read(os.path.join(src, 'zh_table.txt'))) if trows else {}

    key2n = {r['key']: r['n'] for r in refs}
    FURL = meta.get('feature_url', '')
    fig_no = [0]

    def cites(t):
        def rep(m):
            ns = [key2n.get(k.strip()) for k in m.group(1).split(',') if k.strip()]
            ns = [n for n in ns if n]
            if not ns:
                return ''
            return '<sup class="cite">[' + ','.join('<a href="#ref-%d">%d</a>' % (n, n) for n in ns) + ']</sup>'
        return re.sub(r'<cite class="c" data-key="([^"]+)"></cite>', rep, t)

    def clean_block(t):
        t = t.replace('</div></div><p>', '</div><p>')
        if t.startswith('</p>') and '<div class="eq">' in t:
            t = t[4:]
        t = re.sub(r'<p>\s*$', '', t)
        return t.strip()

    def split_eq(t):
        res, pos = [], 0
        for m in re.finditer(r'<div class="eq">(.*?)</div>', t, flags=re.S):
            pre = t[pos:m.start()].strip()
            if pre:
                res.append(('html', pre))
            res.append(('eq', m.group(1).strip()))
            pos = m.end()
        rest = t[pos:].strip()
        if rest:
            res.append(('html', rest))
        return res

    def eq_block(latex, bid):
        note = eq_notes.get(str(bid))
        h = ['<div class="eqblock"><div class="eq">%s</div>' % latex]
        if note:
            h.append('<details class="eqnote"><summary>符号说明与公式解释</summary><div class="eqnote-body">')
            h.append('<table class="symtbl"><thead><tr><th>符号</th><th>读法与含义</th><th>在这里的作用</th></tr></thead><tbody>')
            for sym, mean, role in note.get('symbols', []):
                h.append('<tr><td class="sym">%s</td><td>%s</td><td>%s</td></tr>' % (sym, mean, role))
            h.append('</tbody></table>')
            if note.get('text'):
                h.append('<p class="eqtext">%s</p>' % note['text'])
            h.append('</div></details>')
        h.append('</div>')
        return ''.join(h)

    def para(bid, z, e):
        z = clean_block(z or '')
        e = clean_block(e or '')
        if not z:
            return ''
        zp = split_eq(z)
        ep = split_eq(e)
        if len(zp) == 1 and zp[0][0] == 'html':
            en = cites(ep[0][1]) if ep else ''
            return ('<div class="para"><p class="zh">%s</p>'
                    '<details class="enwrap"><summary>原文</summary><div class="en">%s</div></details></div>'
                    % (cites(zp[0][1]), en))
        res, ei = [], 0
        for kind, val in zp:
            if kind == 'eq':
                res.append(eq_block(val, bid))
            else:
                en = ''
                if ei < len(ep) and ep[ei][0] == 'html':
                    en = cites(ep[ei][1]); ei += 1
                elif ei < len(ep):
                    ei += 1
                res.append('<div class="para"><p class="zh">%s</p>'
                           '<details class="enwrap"><summary>原文</summary><div class="en">%s</div></details></div>'
                           % (cites(val), en))
        return ''.join(res)

    def lst(z, e, ordered):
        tag = 'ol' if ordered else 'ul'
        if not z:
            return ''
        return ('<div class="listblock"><%s class="zh-list">%s</%s>'
                '<details class="enwrap"><summary>原文</summary><div class="en"><%s>%s</%s></div></details></div>'
                % (tag, cites(z), tag, tag, cites(e or ''), tag))

    def figure(src_path):
        fig_no[0] += 1
        name = os.path.splitext(os.path.basename(src_path or ''))[0]
        note = fig_notes.get(name, '')
        w = h = None
        try:
            from PIL import Image
            im = Image.open(os.path.join(out, src_path))
            w, h = im.size
        except Exception:
            pass
        dim = ' width="%d" height="%d"' % (w, h) if w else ''
        return ('<figure id="fig-%d"><img src="%s" alt="图 %d"%s loading="lazy">'
                '<figcaption><span class="num">图 %d</span>%s</figcaption></figure>'
                % (fig_no[0], src_path, fig_no[0], dim, fig_no[0], note))

    def fex(n):
        if n >= len(fex_raw):
            return ''
        c = fex_raw[n]
        m = c['meta']
        run, feat = m.get('run', ''), m.get('feature', '')
        fid = '%s_%s' % (run, feat)
        zhname = fex_names.get(fid, m.get('name', ''))
        desc = m.get('description', '')
        h = ['<div class="fex">', '<div class="fex-top">']
        if run and feat:
            href = (FURL + fid) if FURL else '#'
            h.append('<a class="chip" href="%s"%s>%s/%s</a>'
                     % (href, ' target="_blank" rel="noopener"' if FURL else '', run, feat))
        h.append('<strong>%s</strong><em>%s</em>' % (H.escape(zhname), H.escape(m.get('name', ''))))
        if desc:
            h.append('<span class="fex-desc">%s</span>' % H.escape(desc))
        h.append('</div><div class="fex-body">')
        for i, ex in enumerate(c['ex']):
            cls = 'ex' if i < 2 else 'ex hidden'
            toks = ''.join('<span class="tk" style="background:rgb(%d,%d,%d)">%s</span>'
                           % (t['c'][0], t['c'][1], t['c'][2], H.escape(t['t'])) for t in ex)
            h.append('<div class="%s">%s</div>' % (cls, toks))
        h.append('</div>')
        if len(c['ex']) > 2:
            h.append('<button class="fex-more" type="button">展开全部 %d 条示例</button>' % len(c['ex']))
        h.append('</div>')
        return ''.join(h)

    def table_block():
        if not trows:
            return ''
        h = ['<div class="ftable">']
        si = 0
        for r in trows:
            if 'sec' in r:
                h.append('<div class="ft-sec">%s</div>' % tzh.get('sec:%d' % si, r['sec']))
                si += 1
            else:
                d = tzh.get(r['id'], r.get('en', ''))
                href = (FURL + r['id']) if FURL else '#'
                h.append('<div class="ft-row"><a class="chip" href="%s"%s>%s</a><span>%s</span></div>'
                         % (href, ' target="_blank" rel="noopener"' if FURL else '',
                            r['id'].replace('_', '/'), d))
        h.append('</div>')
        return ''.join(h)

    body = []
    seen = set()
    for b in blocks:
        t, bid = b['type'], b['id']
        if t == 'fex':
            body.append(fex(b['n'])); continue
        if t == 'figure':
            body.append(figure(b.get('src'))); continue
        if t == 'table':
            body.append(table_block())
            continue
        e = b.get('en', '')
        z = zh.get(bid, '')
        if t in ('p', 'blockquote') and not re.sub(r'<[^>]+>', '', e).strip():
            continue
        if t in ('h2', 'h3', 'h4'):
            anchor = b.get('anchor') or slug(e)
            base = anchor
            k = 2
            while anchor in seen:
                anchor = '%s-%d' % (base, k); k += 1
            seen.add(anchor)
            title = re.sub(r'<[^>]+>', '', e).strip().replace('"', '&quot;')
            body.append('<%s id="%s" data-en="%s">%s</%s>' % (t, anchor, title, z or e, t))
        elif t == 'p':
            body.append(para(bid, z, e))
        elif t in ('ul', 'ol'):
            body.append(lst(z, e, t == 'ol'))
        elif t == 'blockquote':
            body.append(z if z.startswith('<div') else '<div class="prompt">%s</div>' % z)
        elif t == 'pre':
            body.append('<pre class="plain">%s</pre>' % e)
    ARTICLE = '\n'.join(x for x in body if x)

    toc = []
    for b in blocks:
        if b['type'] not in ('h2', 'h3'):
            continue
        anchor = b.get('anchor') or slug(b['en'])
        z = re.sub(r'<[^>]+>', '', zh.get(b['id'], b['en'])).strip()
        toc.append((b['type'], anchor, z))
    TOC = '\n'.join('<a class="toc-%s" href="#%s">%s</a>' % (t, a, H.escape(z)) for t, a, z in toc)

    notes = []
    for i, raw in enumerate(fns, 1):
        notes.append('<li id="fn-%d"><span class="fnn">%d.</span><div class="fnbody"><p>%s</p>'
                     '<details class="fn-en"><summary>英文原文</summary><div class="en">%s</div></details></div></li>'
                     % (i, i, fn_zh.get(i, ''), cites(raw)))
    NOTES = '\n'.join(notes)

    reflist = []
    for r in refs:
        ve = ' <i>%s</i>,' % H.escape(r['ve']) if r['ve'] else ''
        url = ' <a class="refurl" href="%s" target="_blank" rel="noopener">链接</a>' % r['url'] if r['url'] else ''
        reflist.append('<li id="ref-%d"><span class="refau">%s</span> <span class="refti">%s</span>.%s %s.%s</li>'
                       % (r['n'], H.escape(r['au']), H.escape(r['ti']), ve, r['yr'], url))
    REFS = '\n'.join(reflist)

    byline = []
    if meta.get('authors'):
        byline.append('<b>作者</b>　%s' % meta['authors'])
    if meta.get('published'):
        byline.append('<b>发布</b>　%s' % meta['published'])
    if meta.get('source_url'):
        byline.append('<b>原文</b>　<a href="%s" target="_blank" rel="noopener">%s</a>'
                      % (meta['source_url'], re.sub(r'^https?://', '', meta['source_url']).split('/')[0]))

    hero = ''
    if meta.get('hero'):
        hero = '<figure><img src="%s" alt="原文首页图" loading="lazy">%s</figure>' % (
            meta['hero'],
            '<figcaption><span class="num">首页图</span>%s</figcaption>' % meta['hero_note'] if meta.get('hero_note') else '')

    if not TEMPLATE:
        print('错误：%s 下找不到 template.html（已尝试 resources/ 与 assets/）' % SKILL)
        sys.exit(1)
    tpl = read(TEMPLATE)
    page = (tpl.replace('{{ARTICLE}}', ARTICLE)
               .replace('{{TOC}}', TOC)
               .replace('{{NOTES}}', NOTES)
               .replace('{{REFS}}', REFS)
               .replace('{{TITLE}}', H.escape(meta.get('title_zh') or meta.get('title_en') or '论文'))
               .replace('{{TITLE_EN}}', H.escape(meta.get('title_en', '')))
               .replace('{{KICKER}}', H.escape(meta.get('kicker', '')))
               .replace('{{BYLINE}}', '<br>'.join(byline))
               .replace('{{HERO}}', hero)
               .replace('{{FOOTER}}', meta.get('footer', '译文仅供学习参考，术语与人名以原文为准。'))
               .replace('{{HINT_EXTRA}}', meta.get('hint_extra', '')))
    with open(os.path.join(out, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(page)
    print('index.html: %d chars | figures %d | notes %d | refs %d'
          % (len(page), fig_no[0], len(notes), len(refs)))


if __name__ == '__main__':
    main()
