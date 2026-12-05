#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 2: split a paper page into translatable blocks.

Usage:
    python parse_page.py <outdir> [--bib <url-or-path>]

Reads  <outdir>/_src/slim.html
Writes <outdir>/_src/blocks.json      [{id,type,en,...}]
       <outdir>/_src/footnotes.json   footnote HTML (math preserved)
       <outdir>/_src/fex.json         interactive feature-example widgets, if any
       <outdir>/_src/refs.json        bibliography, numbered by first citation
       <outdir>/_src/meta.json        title / source / counts (edit by hand)

Supports two page shapes:
  * distill articles (<d-article>, <d-math>, <d-footnote>, <d-cite>)
  * generic HTML (article/main body, h1-h4 + p + figure + lists)
"""
import json
import os
import re
import sys
import urllib.request
from html.parser import HTMLParser

UA = {'User-Agent': 'Mozilla/5.0 (compatible; paper-reader/1.0)'}


# ---------------------------------------------------------------- helpers
def read(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def write(p, s):
    with open(p, 'w', encoding='utf-8') as f:
        f.write(s)


def find_div_end(t, start):
    depth = 0
    for m in re.finditer(r'<div\b|</div>', t[start:]):
        if m.group(0).startswith('</'):
            depth -= 1
            if depth == 0:
                return start + m.end()
        else:
            depth += 1
    return -1


class Tok(HTMLParser):
    """Whitelist rewriter: keeps b/i/a/code/li/ul/ol/p, drops wrappers."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.out = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('b', 'strong'):
            self.out.append('<b>'); self.stack.append('b')
        elif tag in ('i', 'em'):
            self.out.append('<i>'); self.stack.append('i')
        elif tag == 'br':
            self.out.append('<br>')
        elif tag == 'li':
            self.out.append('<li>'); self.stack.append('li')
        elif tag in ('ul', 'ol'):
            self.out.append('<%s>' % tag); self.stack.append(tag)
        elif tag == 'p':
            self.out.append('<p>'); self.stack.append('p')
        elif tag == 'code':
            self.out.append('<code>'); self.stack.append('code')
        elif tag == 'a':
            href = a.get('href', '')
            if 'featureId=' in href or 'feature=' in href:
                self.out.append('<a class="chip" href="%s" target="_blank" rel="noopener">' % href)
            else:
                self.out.append('<a href="%s">' % href)
            self.stack.append('a')
        elif tag == 'span':
            st = a.get('style', '')
            if 'font-weight: 700' in st and 'font-style: italic' in st:
                self.out.append('<b><i>'); self.stack.append('bi')
            elif 'font-weight: 700' in st:
                self.out.append('<b>'); self.stack.append('b')
            elif 'font-style: italic' in st:
                self.out.append('<i>'); self.stack.append('i')
            else:
                self.stack.append('span')

    def handle_endtag(self, tag):
        want = {'b': 'b', 'strong': 'b', 'i': 'i', 'em': 'i', 'li': 'li',
                'ul': 'ul', 'ol': 'ol', 'p': 'p', 'code': 'code', 'a': 'a'}.get(tag)
        if want and want in self.stack:
            while self.stack:
                top = self.stack.pop()
                self.out.append('</i></b>' if top == 'bi' else '</%s>' % top)
                if top == want:
                    break

    def handle_data(self, d):
        self.out.append(d)

    def handle_entityref(self, n):
        self.out.append('&%s;' % n)

    def handle_charref(self, n):
        self.out.append('&#%s;' % n)


def make_normalizer(state):
    """Returns normalize(html) using a shared footnote/cite collector."""
    def normalize(t):
        t = re.sub(r'<!--.*?-->', '', t, flags=re.S)
        holds = []

        def hold(x):
            holds.append(x)
            return '\x00%d\x00' % (len(holds) - 1)

        t = re.sub(r'<d-math[^>]*\bblock\b[^>]*>(.*?)</d-math>',
                   lambda m: hold('@@BLOCKMATH@@' + m.group(1).strip()), t, flags=re.S)
        t = re.sub(r'<d-math[^>]*>(.*?)</d-math>',
                   lambda m: hold('@@MATH@@' + m.group(1).strip()), t, flags=re.S)

        def fn(m):
            inner = m.group(1)
            state['footnotes'].append(inner)
            # keep math inside footnotes readable
            inner = re.sub(r'<d-math[^>]*>(.*?)</d-math>', lambda x: '\\(' + x.group(1).strip() + '\\)', inner, flags=re.S)
            inner = re.sub(r'<[^>]+>', '', inner)
            inner = re.sub(r'\s+', ' ', inner).strip()
            state['fn_text'].append(inner)
            return hold('@@FN@@%d' % len(state['footnotes']))

        t = re.sub(r'<d-footnote>(.*?)</d-footnote>', fn, t, flags=re.S)
        t = re.sub(r'<d-cite[^>]*\bkeys?="([^"]+)"[^>]*>\s*</d-cite>',
                   lambda m: hold('@@CITE@@' + m.group(1)), t, flags=re.S)
        t = re.sub(r'<d-code[^>]*>(.*?)</d-code>', lambda m: hold('@@CODE@@' + m.group(1)), t, flags=re.S)

        p = Tok(); p.feed(t)
        while p.stack:
            top = p.stack.pop()
            p.out.append('</i></b>' if top == 'bi' else '</%s>' % top)
        t = ''.join(p.out)

        def back(m):
            h = holds[int(m.group(1))]
            if h.startswith('@@BLOCKMATH@@'):
                return '</p><div class="eq">\\[' + h[13:] + '\\]</div><p>'
            if h.startswith('@@MATH@@'):
                return '\\(' + h[8:] + '\\)'
            if h.startswith('@@FN@@'):
                n = h[6:]
                return '<sup class="fn" data-fn="%s">%s</sup>' % (n, n)
            if h.startswith('@@CITE@@'):
                return '<cite class="c" data-key="%s"></cite>' % h[8:]
            if h.startswith('@@CODE@@'):
                return '<code>%s</code>' % h[8:]
            return h

        t = re.sub(r'\x00(\d+)\x00', back, t)
        t = re.sub(r'\s+', ' ', t)
        t = re.sub(r'>\s+<', '><', t)
        t = t.strip()
        t = t.replace('</span>', '')
        t = t.replace('<span class="mathblock">', '<div class="eq">')
        return t
    return normalize


# ---------------------------------------------------------------- block split
BLOCK_RE = re.compile(r'<(h2|h3|h4|p|figure|ul|ol|blockquote|table|pre)\b[^>]*>(.*?)</\1>', re.S)


JUNK = re.compile(r'^[\s\-\>\<\|\*#=~_]{0,12}$')


def split_blocks(text, normalize, blocks, fexs=None):
    pos = 0
    for m in BLOCK_RE.finditer(text):
        gap = text[pos:m.start()].strip()
        if gap:
            g = re.sub(r"^<span style=['\"]font-weight: 300;?['\"]>\s*", '', gap)
            g = re.sub(r'</span>\s*$', '', g)
            for fm in re.finditer(r'@@FEX(\d+)@@', g):
                if fexs is not None:
                    blocks.append({'id': len(blocks), 'type': 'fex', 'n': int(fm.group(1)), 'en': ''})
        tag, inner, raw = m.group(1), m.group(2), m.group(0)
        if '@@FEX' in inner:
            pre = inner.split('@@FEX')[0]
            if re.sub(r'<[^>]+>', '', pre).strip():
                blocks.append({'id': len(blocks), 'type': 'p', 'en': normalize(pre)})
            for fm in re.finditer(r'@@FEX(\d+)@@', inner):
                if fexs is not None:
                    blocks.append({'id': len(blocks), 'type': 'fex', 'n': int(fm.group(1)), 'en': ''})
        elif tag in ('h2', 'h3', 'h4'):
            am = re.search(r"<a id=['\"]([^'\"]+)['\"]", inner)
            blocks.append({'id': len(blocks), 'type': tag,
                           'anchor': am.group(1) if am else None,
                           'en': re.sub(r'<[^>]+>', '', inner).strip()})
        elif tag == 'figure':
            im = re.search(r"<img[^>]*src=['\"]([^'\"]+)['\"]", raw)
            blocks.append({'id': len(blocks), 'type': 'figure',
                           'src': im.group(1) if im else None, 'en': ''})
        elif tag == 'table':
            blocks.append({'id': len(blocks), 'type': 'table', 'en': raw})
        elif tag == 'pre':
            blocks.append({'id': len(blocks), 'type': 'pre', 'en': inner})
        else:
            en = normalize(inner)
            if JUNK.match(re.sub(r'<[^>]+>', '', en)):
                pos = m.end()          # must advance: continue would re-scan this span
                continue
            blocks.append({'id': len(blocks), 'type': tag, 'en': en})
        pos = m.end()
    tail = text[pos:].strip()
    if tail:
        for fm in re.finditer(r'@@FEX(\d+)@@', tail):
            if fexs is not None:
                blocks.append({'id': len(blocks), 'type': 'fex', 'n': int(fm.group(1)), 'en': ''})


# ---------------------------------------------------------------- distill
def parse_distill(html):
    art = html[html.find('<d-article'):html.find('</d-article>')]
    art = re.sub(r'<d-contents>.*?</d-contents>', '', art, flags=re.S)
    i = html.find('<d-appendix')
    app = html[i:html.find('</d-appendix>')] if i > 0 else ''

    fexs = []
    ranges = []
    pos = 0
    while True:
        k = art.find('<div class="feature-examples"', pos)
        if k < 0:
            break
        e = find_div_end(art, k)
        if e < 0:                      # unmatched div: skip past the opening tag
            e = k + len('<div class="feature-examples"')
        ranges.append((k, e))
        pos = e
    out, prev, idx = [], 0, 0
    for a, b in ranges:
        out.append(art[prev:a]); out.append('\n\n@@FEX%d@@\n\n' % idx)
        prev = b; idx += 1
    out.append(art[prev:])
    art = ''.join(out)

    state = {'footnotes': [], 'fn_text': []}
    normalize = make_normalizer(state)
    blocks = []
    split_blocks(art, normalize, blocks, fexs)
    if app:
        split_blocks(app, normalize, blocks, fexs)
    return blocks, state, ranges


def extract_fex_raw(seg):
    import html as H
    m = re.search(r"data-args='(\{.*?\})'\s*>", seg, re.S) or re.search(r'data-args="(\{.*?\})"\s*>', seg, re.S)
    meta = json.loads(m.group(1)) if m else {}
    exs = []
    for em in re.finditer(r'<div class="example">(.*?)</div>', seg, re.S):
        toks = []
        for tm in re.finditer(
                r'<span class="token" style="background-color: rgb\((\d+), (\d+), (\d+)\)">(.*?)</span>',
                em.group(1), re.S):
            toks.append({'t': H.unescape(tm.group(4)),
                         'c': [int(tm.group(1)), int(tm.group(2)), int(tm.group(3))]})
        if toks:
            exs.append(toks)
    return {'meta': meta, 'ex': exs}


# ---------------------------------------------------------------- generic
def parse_generic(html):
    body = html
    for pat in (r'<article[^>]*>(.*)</article>', r'<main[^>]*>(.*)</main>'):
        m = re.search(pat, html, re.S)
        if m:
            body = m.group(1)
            break
    body = re.sub(r'<(nav|script|style|header|footer|aside)[^>]*>.*?</\1>', '', body, flags=re.S)
    state = {'footnotes': [], 'fn_text': []}
    normalize = make_normalizer(state)
    blocks = []
    split_blocks(body, normalize, blocks, None)
    return blocks, state


# ---------------------------------------------------------------- bib
def parse_bib(text):
    entries = {}
    i = 0
    while True:
        m = re.search(r'@(\w+)\s*\{', text[i:])
        if not m:
            break
        j = i + m.end()
        k = text.find(',', j)
        key = text[j:k].strip()
        depth, p = 1, k + 1
        while p < len(text) and depth > 0:
            if text[p] == '{':
                depth += 1
            elif text[p] == '}':
                depth -= 1
            p += 1
        body = text[k + 1:p - 1]
        fields = {}
        for fm in re.finditer(r'(\w+)\s*=\s*\{', body):
            name = fm.group(1).lower()
            st = fm.end() - 1
            d, q = 0, st
            while q < len(body):
                if body[q] == '{':
                    d += 1
                elif body[q] == '}':
                    d -= 1
                    if d == 0:
                        break
                q += 1
            fields[name] = re.sub(r'\s+', ' ', body[st + 1:q]).strip()
        entries[key] = fields
        i = p
    return entries


def fmt_authors(a):
    parts = [x.strip() for x in re.split(r'\s+and\s+', a.replace('\n', ' ')) if x.strip()]
    out = []
    for x in parts:
        if ',' in x:
            last, first = x.split(',', 1)
        else:
            ws = x.split()
            if len(ws) < 2:
                out.append(x); continue
            last, first = ws[-1], ' '.join(ws[:-1])
        initials = ' '.join(w[0].upper() + '.' for w in first.split() if w and w[0].isalpha())
        out.append((last.strip() + ', ' + initials).strip().rstrip(','))
    if len(out) > 4:
        return ', '.join(out[:3]) + ', et al.'
    return ', '.join(out)


def build_refs(entries, blocks):
    keys = []
    for b in blocks:
        for m in re.finditer(r'data-key="([^"]+)"', b.get('en', '')):
            for k in m.group(1).split(','):
                k = k.strip()
                if k and k not in keys:
                    keys.append(k)
    refs = []
    for n, k in enumerate(keys, 1):
        f = entries.get(k)
        if not f:
            print('  ! missing bib entry:', k)
            continue
        refs.append({
            'n': n, 'key': k,
            'au': fmt_authors(f.get('author', '')),
            'ti': re.sub(r'[{}]', '', f.get('title', '')),
            've': re.sub(r'[{}]', '', f.get('journal') or f.get('booktitle') or f.get('publisher') or f.get('organization') or ''),
            'yr': f.get('year', '').strip(),
            'url': f.get('url', ''),
        })
    return refs


# ---------------------------------------------------------------- main
def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    outdir = sys.argv[1]
    bib_arg = None
    if '--bib' in sys.argv:
        bib_arg = sys.argv[sys.argv.index('--bib') + 1]

    src = os.path.join(outdir, '_src')
    html = read(os.path.join(src, 'slim.html'))
    is_distill = '<d-article' in html
    print('mode:', 'distill' if is_distill else 'generic')

    if is_distill:
        # keep the pre-extraction slice to cut widgets from
        art0 = html[html.find('<d-article'):html.find('</d-article>')]
        blocks, state, ranges = parse_distill(html)
        fexs = []
        for a, b in ranges:
            seg = re.sub(r'^\s*<span[^>]*>', '', art0[a:b])
            fexs.append(extract_fex_raw(seg))
        write(os.path.join(src, 'fex.json'), json.dumps(fexs, ensure_ascii=False, indent=1))
        if fexs:
            print('  feature widgets:', len(fexs))
        # d-bibliography
        bm = re.search(r'<d-bibliography[^>]*src=["\']([^"\']+)["\']', html)
        if bm and not bib_arg:
            bib_arg = bm.group(1)
            if not bib_arg.startswith('http'):
                src_txt = os.path.join(src, 'source.txt')
                page_url = read(src_txt).strip() if os.path.exists(src_txt) else ''
                if page_url:
                    from urllib.parse import urljoin
                    bib_arg = urljoin(page_url, bib_arg)
    else:
        blocks, state = parse_generic(html)
        fexs = []

    write(os.path.join(src, 'blocks.json'), json.dumps(blocks, ensure_ascii=False, indent=1))
    write(os.path.join(src, 'footnotes.json'), json.dumps(state['fn_text'], ensure_ascii=False, indent=1))

    refs = []
    if bib_arg:
        try:
            if bib_arg.startswith('http'):
                src_txt = os.path.join(src, 'source.txt')
                ref = read(src_txt).strip() if os.path.exists(src_txt) else ''
                hdr = dict(UA); hdr['Referer'] = ref
                req = urllib.request.Request(bib_arg, headers=hdr)
                bib_text = urllib.request.urlopen(req, timeout=60).read().decode('utf-8', 'replace')
            else:
                bib_text = read(bib_arg)
            refs = build_refs(parse_bib(bib_text), blocks)
            write(os.path.join(src, 'refs.json'), json.dumps(refs, ensure_ascii=False, indent=1))
            print('  references:', len(refs))
        except Exception as e:
            print('  ! bibliography failed:', e)

    from collections import Counter
    print('  blocks:', len(blocks), Counter(b['type'] for b in blocks))
    print('  footnotes:', len(state['fn_text']))

    meta_p = os.path.join(src, 'meta.json')
    if not os.path.exists(meta_p):
        tm = re.search(r'<title>(.*?)</title>', html, re.S)
        write(meta_p, json.dumps({
            'title_zh': '',
            'title_en': re.sub(r'\s+', ' ', tm.group(1)).strip() if tm else '',
            'kicker': '',
            'authors': '',
            'published': '',
            'source_url': '',
            'hero': '',
            'footer': '',
            'hint_extra': '',
        }, ensure_ascii=False, indent=1))
        print('  wrote meta.json (fill it before building)')


if __name__ == '__main__':
    main()
