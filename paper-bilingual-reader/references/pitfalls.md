# 已知技术坑

## distill 页面

**图片全是 base64**。一页十几 MB 很正常，先剥成文件再处理，否则正则跑几次就卡死。`prepare.py` 已处理。

**`<d-footnote>` 里可能嵌 `<d-math>`**。直接 `re.sub(r'<[^>]+>','')` 会把公式内容一起删掉，脚注变成"把 x 调小、把 y 调大"这种空话。提取脚注时要先转换 `<d-math>`，再剥标签。`parse_page.py` 的 `fn` 分支已处理，并同时保留 `footnotes.json`（纯文本）与正文里的编号。

**`<d-cite>` 没有 bibliography 就渲染成空**。`<d-bibliography src="bibliography.bib">` 里的路径是相对页面 URL 的，必须 `urljoin(page_url, src)`，不能只拼域名（拼域名会 403）。

**`<d-math>` 有三种**：行内（`\(...\)`）、块级（`\[...\]`，带 `block` 属性）、以及藏在脚注里的。块级要拆成独立的 `<div class="eq">`，不能让 KaTeX 塞进 `<p>` 里。

**KaTeX 渲染时不要忽略 `code`/`pre`**。默认 `ignoredTags` 里含 `code`，如果公式被包在 `<code>` 里就不会渲染。

## 自定义组件

transformer-circuits 系的论文有 `div.feature-examples`，带 `data-args='{...}'` 和一堆 token span。两个要点：

- 切这个 div 不能用正则，必须做 `<div>`/`</div>` 配对计数（嵌套的 `top`/`example` 也是 div）。
- token 的 `background-color` 就是激活强度，别丢；`.tk` 用 `display:inline-block` 避免 token 内部断行。

遇到其他 `data-args` 容器、`<canvas>`、`<iframe>`，不要猜，原样保留并在报告里列出来。

## 切块游标

`for m in BLOCK_RE.finditer(text)` 里只要有一处 `continue` 忘了 `pos = m.end()`，游标就停在原地，下一轮的 "gap" 会把刚处理过的整段重新扫一遍——表现是同一批组件被加进 blocks 两次。这次就是被这个坑到：加了"跳过纯标点残片"的过滤后，43 个组件变成 68 个。

判断方法：组件块的 `n` 序列不是严格 0,1,2,…，说明有重复。

## 折叠交互

**整段 `<summary>` 包中文有三个坑**：

1. `summary` 里的链接被点击时，details 仍会 toggle（summary 的 activation behavior 不经过冒泡，`stopPropagation` 拦不住）。
2. `summary` 只能放 phrasing content，`ul`/`div` 放进去会被浏览器挪出去。
3. 整段可点击，选中文字复制时容易误触。

正确做法：中文 `<p>` 常显，紧跟一个 `<details class="enwrap">`，summary 只是一行小字「原文」。模板里已实现。

## 构建脚本

**块内可能出现 `</p><div class="eq">` 和 `</div><p>` 的碎片**。normalize 时为了让块级公式合法，插入了闭合/重开标签，渲染前要清掉，否则页面上出现孤立的 `</p>`。

**`<table>` 会被 HTMLParser 白名单丢掉**。`<tr>`/`<td>` 不在白名单里，整张表会退化成 `<p>` 序列。要翻译表格就单独写 `table_rows.json`；不想翻就保留原始 HTML 整块输出。

## 截图验证

- **Chrome headless 在 Windows 上受 DPI 影响**：`--window-size=390,844` 实际 `innerWidth` 可能是 500+。验证窄屏前先读 `window.innerWidth`，按真实宽度判断有没有溢出，别拿截图宽度当视口宽度。
- **`--screenshot` 与 JS 滚动不兼容**：先 `window.scrollTo()` 再截图，得到的常是空白或错位画面。要看某一段，把该段 HTML 单独抽成 mini 页面再截，不要指望滚动截图。
- Playwright 未装浏览器时会直接报 `Executable doesn't exist`，不必反复重试；用系统 Chrome 的 `--headless=new` 即可。

## 前端

- `grid-template-columns: 1fr` 的 `1fr` 最小值是 `auto`，长内容会撑破容器。窄屏一律写 `minmax(0,1fr)`。
- 图片加 `width`/`height` 属性（原始像素），浏览器据此预留空间，避免懒加载导致滚动位置漂移。
- 页面脚本里取 `getElementById` 的结果，用前都要判空。一个 null 会让后面所有 `addEventListener` 全部不执行——脚注弹层、图片放大一起失效，而且控制台只有一个错。
- 长文档里 40 多张大图必须 `loading="lazy"`，否则首屏要等十几 MB。

## 中文排版

- 直引号 `"` 在中文里很难看，成对替换成 “ ”。注意只处理标签外的文本，否则会把 `href="..."` 一起改坏。
- 中英文之间留空格，但不要把 HTML 实体（`&lt;`）前后的空格也吃掉。
