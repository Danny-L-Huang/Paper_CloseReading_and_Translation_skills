#!/usr/bin/env python3
"""论文精读本地阅读与批注同步服务（路线 B）。

功能：
  1. 将指定目录（如 Articles/ 或单个精读目录）以本地静态站点提供给浏览器阅读；
  2. 提供 /_library 精读库首页，一键打开各篇论文及其 notes.md；
  3. 当精读页面在本地服务中打开时，annotator.js 会自动检测 /api/health 并启用实时同步：
     每次划线或写批注都会自动写入论文同目录的 notes.json 与 notes.md，
     既永久落盘，也方便 AI 助手直接读取你的阅读批注继续讨论。

用法（零第三方依赖，仅用 Python 标准库）：
    python reader_server.py <root_dir> [--port 8765] [--open]
"""

import argparse
import html as html_lib
import json
import os
import posixpath
import threading
import webbrowser
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse


def safe_resolve_note_dir(root_dir, doc_path, paper_id):
    """根据 doc 路径把 notes 落到对应论文目录；严防路径穿越。"""
    root_real = os.path.realpath(root_dir)
    if doc_path:
        clean = posixpath.normpath("/" + unquote(doc_path).replace("\\", "/")).lstrip("/")
        cand = os.path.realpath(os.path.join(root_real, clean))
        if cand.startswith(root_real + os.sep) or cand == root_real:
            target_dir = cand if os.path.isdir(cand) else os.path.dirname(cand)
            if os.path.isdir(target_dir) and (target_dir == root_real or target_dir.startswith(root_real + os.sep)):
                return target_dir
    safe_id = "".join(c if (c.isalnum() or c in "-_") else "_" for c in (paper_id or "paper"))[:80]
    fallback = os.path.join(root_real, ".pcr_notes", safe_id)
    os.makedirs(fallback, exist_ok=True)
    return fallback


def atomic_write(path, content):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    os.replace(tmp, path)


def discover_papers(root_dir):
    """扫描目录下的精读页面，生成书架列表。"""
    root_real = os.path.realpath(root_dir)
    items = []
    skip_dirs = {"assets", "parts", "parts2", "shots", ".git", ".workbuddy", "node_modules", "__pycache__"}
    for cur, dirs, files in os.walk(root_real):
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs and not d.startswith("."))
        rel_dir = os.path.relpath(cur, root_real)
        candidates = []
        if "index.html" in files:
            candidates.append(("index.html", "分文件版"))
        for fn in sorted(files):
            if fn.endswith("-中文精读.html"):
                candidates.append((fn, "单文件版"))
        if not candidates:
            continue
        notes_count = 0
        notes_json = os.path.join(cur, "notes.json")
        has_md = os.path.exists(os.path.join(cur, "notes.md"))
        if os.path.exists(notes_json):
            try:
                data = json.load(open(notes_json, encoding="utf-8"))
                notes_count = len(data.get("items") or [])
            except Exception:
                pass
        for fn, kind in candidates:
            rel = fn if rel_dir == "." else os.path.join(rel_dir, fn).replace("\\", "/")
            md_rel = ("notes.md" if rel_dir == "." else os.path.join(rel_dir, "notes.md").replace("\\", "/")) if has_md else ""
            items.append({
                "dir": rel_dir if rel_dir != "." else os.path.basename(root_real),
                "file": fn,
                "kind": kind,
                "url": "/" + quote(rel, safe="/"),
                "md_url": ("/" + quote(md_rel, safe="/")) if md_rel else "",
                "notes_count": notes_count,
            })
    return items


def render_library_page(root_dir):
    papers = discover_papers(root_dir)
    rows = []
    for p in papers:
        badge = f'<span class="nb">{p["notes_count"]} 条批注</span>' if p["notes_count"] else '<span class="nb zero">0 条批注</span>'
        md_link = f'<a class="sub-link" href="{p["md_url"]}" target="_blank">查看 notes.md</a>' if p["md_url"] else ""
        rows.append(
            f'<div class="card">'
            f'<div class="meta">{html_lib.escape(p["dir"])} · {p["kind"]} {badge}</div>'
            f'<div class="row"><a class="title" href="{p["url"]}">{html_lib.escape(p["file"])}</a>{md_link}</div>'
            f'</div>'
        )
    body = "\n".join(rows) if rows else '<p class="empty">当前目录下未找到 index.html 或 *-中文精读.html。</p>'
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>论文精读库 · 本地批注服务</title>
<style>
body{{margin:0;background:#f7f4ee;color:#1f1c18;font-family:"Source Han Sans SC","Microsoft YaHei",system-ui,sans-serif;line-height:1.7}}
main{{max-width:820px;margin:0 auto;padding:42px 24px 80px}}
h1{{margin:0 0 6px;font-size:26px}}
.tip{{color:#857a6b;font-size:13px;margin:0 0 26px}}
.card{{background:#fffdfa;border:1px solid #e4dccd;border-radius:10px;padding:14px 18px;margin-bottom:12px}}
.meta{{font-size:12px;color:#857a6b;margin-bottom:4px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}}
.nb{{background:#f8ece1;color:#b44a12;padding:1px 8px;border-radius:999px;font-weight:600;font-size:11px}}
.nb.zero{{background:#f0eae0;color:#857a6b;font-weight:400}}
.row{{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}}
a.title{{color:#b44a12;font-weight:600;font-size:15.5px;text-decoration:none}}
a.title:hover{{text-decoration:underline}}
a.sub-link{{font-size:12px;color:#2f6b63;text-decoration:none;border:1px solid #c6dcd7;padding:2px 9px;border-radius:999px;background:#f2f6f4}}
.empty{{color:#857a6b;padding:28px;border:1px dashed #e4dccd;border-radius:10px;text-align:center}}
</style></head><body><main>
<h1>论文精读库</h1>
<p class="tip">根目录：<code>{html_lib.escape(os.path.abspath(root_dir))}</code> · 划线与批注会自动落盘为对应论文目录下的 <code>notes.json</code> 与 <code>notes.md</code>。</p>
{body}
</main></body></html>"""


def make_handler(root_dir):
    write_lock = threading.Lock()

    class ReaderHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=root_dir, **kwargs)

        def _send_json(self, obj, status=HTTPStatus.OK):
            raw = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _send_html(self, text, status=HTTPStatus.OK):
            raw = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/api/health":
                self._send_json({"ok": True, "mode": "local-server", "root": os.path.abspath(root_dir)})
                return
            if parsed.path == "/api/notes":
                qs = parse_qs(parsed.query)
                paper_id = (qs.get("paper_id") or [""])[0]
                doc = (qs.get("doc") or [""])[0]
                ndir = safe_resolve_note_dir(root_dir, doc, paper_id)
                jpath = os.path.join(ndir, "notes.json")
                if os.path.exists(jpath):
                    try:
                        data = json.load(open(jpath, encoding="utf-8"))
                        self._send_json(data)
                        return
                    except Exception:
                        pass
                self._send_json({"version": 1, "paperId": paper_id, "updatedAt": 0, "items": [], "deletedIds": {}})
                return
            if parsed.path == "/_library" or (parsed.path == "/" and not os.path.exists(os.path.join(root_dir, "index.html"))):
                self._send_html(render_library_page(root_dir))
                return
            return super().do_GET()

        def do_POST(self):
            parsed = urlparse(self.path)
            if parsed.path != "/api/notes":
                self._send_json({"ok": False, "error": "not found"}, HTTPStatus.NOT_FOUND)
                return
            try:
                length = int(self.headers.get("Content-Length") or "0")
                if length <= 0 or length > 20 * 1024 * 1024:
                    self._send_json({"ok": False, "error": "invalid content length"}, HTTPStatus.BAD_REQUEST)
                    return
                body = self.rfile.read(length)
                data = json.loads(body.decode("utf-8"))
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, HTTPStatus.BAD_REQUEST)
                return

            paper_id = str(data.get("paperId") or "paper")
            doc_path = str(data.get("docPath") or "")
            markdown = str(data.get("markdown") or "")
            note_payload = {
                "version": data.get("version", 1),
                "paperId": paper_id,
                "paperTitle": data.get("paperTitle", ""),
                "updatedAt": data.get("updatedAt", 0),
                "items": data.get("items") or [],
                "deletedIds": data.get("deletedIds") or {},
            }

            ndir = safe_resolve_note_dir(root_dir, doc_path, paper_id)
            jpath = os.path.join(ndir, "notes.json")
            mpath = os.path.join(ndir, "notes.md")
            with write_lock:
                atomic_write(jpath, json.dumps(note_payload, ensure_ascii=False, indent=2) + "\n")
                if markdown:
                    atomic_write(mpath, markdown)
            self._send_json({
                "ok": True,
                "jsonPath": jpath,
                "mdPath": mpath,
                "mdName": "notes.md",
                "count": len(note_payload["items"]),
            })

        def log_message(self, fmt, *args):
            # 保持终端清爽，仅打印 API 写入或错误
            if args and (str(args[0]).startswith("POST ") or (len(args) > 1 and str(args[1]).startswith(("4", "5")))):
                super().log_message(fmt, *args)

    return ReaderHandler


def main():
    ap = argparse.ArgumentParser(description="论文精读本地阅读与自动批注落盘服务")
    ap.add_argument("root", nargs="?", default=".", help="论文精读根目录（如 Articles/）")
    ap.add_argument("--host", default="127.0.0.1", help="监听地址（默认仅本机 127.0.0.1）")
    ap.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    ap.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    args = ap.parse_args()

    root_dir = os.path.abspath(args.root)
    if not os.path.isdir(root_dir):
        raise SystemExit(f"目录不存在：{root_dir}")

    server = ThreadingHTTPServer((args.host, args.port), make_handler(root_dir))
    url = f"http://{args.host}:{args.port}/_library"
    print(f"论文精读本地批注服务已启动：{url}")
    print(f"根目录：{root_dir}")
    print("按 Ctrl+C 停止服务。")
    if args.open:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止服务。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
