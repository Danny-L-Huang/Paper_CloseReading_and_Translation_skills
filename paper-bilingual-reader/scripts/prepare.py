#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 1: fetch a paper page, extract embedded images, vendor KaTeX.

Usage:
    python prepare.py <url> <outdir>

Creates:
    <outdir>/_src/orig.html     raw download
    <outdir>/_src/slim.html     same page with data: URIs replaced by assets/ paths
    <outdir>/assets/figNN.ext   extracted images
    <outdir>/assets/katex/      local KaTeX (falls back to CDN notice)
"""
import base64
import os
import re
import sys
import urllib.request

UA = {'User-Agent': 'Mozilla/5.0 (compatible; paper-reader/1.0)'}
KATEX = 'https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/'


def fetch(url, binary=False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=90) as r:
        data = r.read()
    return data if binary else data.decode('utf-8', 'replace')


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = 'wb' if isinstance(data, bytes) else 'w'
    with open(path, mode, **({} if mode == 'wb' else {'encoding': 'utf-8'})) as f:
        f.write(data)


def extract_data_uris(html, assets_dir):
    n = [0]

    def rep(m):
        ext = m.group(1).lower()
        if ext in ('jpeg', 'jpg'):
            ext = 'jpg'
        n[0] += 1
        name = 'fig%02d.%s' % (n[0], ext)
        try:
            raw = base64.b64decode(re.sub(r'\s+', '', m.group(2)))
        except Exception:
            return m.group(0)
        save(os.path.join(assets_dir, name), raw)
        return 'assets/' + name

    out = re.sub(r'data:image/([a-zA-Z+]+);base64,([A-Za-z0-9+/=\s]+)', rep, html)
    return out, n[0]


def pull_remote_images(html, page_url, assets_dir):
    """Download <img src="http..."> so the page works offline."""
    base = re.match(r'(https?://[^/]+)', page_url)
    base = base.group(1) if base else ''
    n = [0]
    seen = {}

    def rep(m):
        src = m.group(1)
        if src.startswith('data:') or src.startswith('assets/'):
            return m.group(0)
        url = src if src.startswith('http') else base + ('/' if src.startswith('/') else '/') + src.lstrip('./')
        if url in seen:
            return m.group(0).replace(src, seen[url])
        n[0] += 1
        ext = os.path.splitext(url.split('?')[0])[1].lower() or '.png'
        if ext not in ('.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp'):
            ext = '.png'
        name = 'img%02d%s' % (n[0], ext)
        try:
            save(os.path.join(assets_dir, name), fetch(url, binary=True))
        except Exception as e:
            print('  ! image failed: %s (%s)' % (url[:80], e))
            return m.group(0)
        seen[url] = 'assets/' + name
        return m.group(0).replace(src, 'assets/' + name)

    return re.sub(r'<img[^>]+src=["\']([^"\']+)["\']', rep, html), n[0]


def vendor_katex(assets_dir):
    kdir = os.path.join(assets_dir, 'katex')
    os.makedirs(os.path.join(kdir, 'fonts'), exist_ok=True)
    try:
        css = fetch(KATEX + 'katex.min.css')
        save(os.path.join(kdir, 'katex.min.css'), css)
        for f in ('katex.min.js', 'contrib/auto-render.min.js'):
            save(os.path.join(kdir, os.path.basename(f)), fetch(KATEX + f))
        fonts = sorted(set(re.findall(r'fonts/[A-Za-z0-9_-]+\.woff2', css)))
        for f in fonts:
            save(os.path.join(kdir, f), fetch(KATEX + f, binary=True))
        print('  katex: %d fonts vendored' % len(fonts))
        return True
    except Exception as e:
        print('  ! KaTeX download failed (%s); keep CDN <link> in the template' % e)
        return False


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    url, outdir = sys.argv[1], sys.argv[2]
    assets = os.path.join(outdir, 'assets')
    src = os.path.join(outdir, '_src')
    os.makedirs(assets, exist_ok=True)
    os.makedirs(src, exist_ok=True)

    print('fetching', url)
    with open(os.path.join(src, 'source.txt'), 'w', encoding='utf-8') as f:
        f.write(url)
    html = fetch(url)
    save(os.path.join(src, 'orig.html'), html)
    print('  %d chars' % len(html))

    html, n_data = extract_data_uris(html, assets)
    print('  base64 images extracted:', n_data)

    html, n_remote = pull_remote_images(html, url, assets)
    if n_remote:
        print('  remote images downloaded:', n_remote)

    save(os.path.join(src, 'slim.html'), html)

    # strip the distill runtime: it rewrites typography and needs network
    slim = re.sub(r'<script[^>]+src="[^"]*distill[^"]*"[^>]*>\s*</script>', '', html)
    save(os.path.join(src, 'slim.html'), slim)

    vendor_katex(assets)
    print('done ->', os.path.join(outdir, '_src', 'slim.html'))


if __name__ == '__main__':
    main()
