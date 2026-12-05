---
name: paper-close-reading
description: 把一篇论文做成中文精读版 HTML —— 按原文章节顺序的中文讲解、论文原图、TeX 公式卡（含记号表与白话解释）、可复现的交互组件，产出分文件版与单文件离线版。仅当用户明确要求"做某篇论文的精读版 / 精读页面 / 精读 HTML"时触发；一般的论文问答、单段解释、逐段翻译都不使用本技能。
---

# 论文精读版生成器

> 本文所有命令写的是 `python`。macOS / Linux 上若提示 `command not found: python`，换成 `python3`；Windows 保持 `python`（conda 环境通常没有 `python3.exe`）。

## 触发条件

**只在用户明确点名要"精读版"时使用**，例如：

- "把这篇论文做成精读版"
- "生成一份 XX 的精读 HTML"
- "按上次那个精读页的样子再做一篇"

**不要触发**：

| 用户说法                   | 应该做什么                                    |
| ---------------------- | ---------------------------------------- |
| "帮我读一下这篇论文" / "这篇讲了什么" | 直接在对话里讲解，不建页面                            |
| "翻译这篇" / "做个逐段对照"      | 属于翻译任务（见 `paper-bilingual-reader`），先确认范围 |
| "解释这段公式"               | 直接回答                                     |
| "这篇和那篇有什么区别"           | 对话回答，最多画个对照图                             |

## 第一条硬规则：精读 ≠ 翻译

精读版是**用自己的话重述论证链**，不是把原文逐句换成中文。两者交付物不同，用户预期也不同。

**如果用户要的是翻译，却被做成精读，会直接翻车**。因此：

- 用户说"翻译""逐段""原文对照""双语" → 停下来确认，或走翻译技能，不要自作主张改精读。
- 用户说"精读""讲解""帮我读懂" → 走本技能。
- 需求模糊时，用一句话问清："要逐段译文，还是要按章节的中文讲解？"

同时：不要把原文成段搬进页面，但**每一节都必须带原文**——摘 1–3 处关键句，放进折叠块，让读者随时能核对你的转述有没有走样。摘什么、摘多少，见 `references/content-rules.md` 的「原文摘录怎么选」。

## 交付物

默认两份，放在同一目录：

```
<paper-slug>/
├── index.html                      # 分文件版，依赖 assets/
├── <Paper-Name>-中文精读.html        # 单文件版，图片 + KaTeX + 批注引擎全部内联
├── assets/                         # 论文原图（fig00.png…）+ katex/ + annotator/
├── parts/                          # 分片源码：01_head.html、02_…、_shell.html
├── （可选）build.sh                 # 包装 <skill>/scripts/build_site.py，免去每次敲长参数
└── notes.json / notes.md           # （可选）通过本地服务阅读时自动落盘的批注
```

告知用户：分文件版要带 `assets/` 一起拷；单文件版可直接发；**两版均自带划线与批注功能**（离线支持 `localStorage` +「保存含批注 HTML」+ 导出 Markdown/JSON；配合 `scripts/reader_server.py` 本地打开还可自动落盘 `notes.md`）。

## 工作流

### 第 0 步：起骨架

```bash
mkdir -p <site_dir>/parts
cp <skill>/resources/template/shell.html <site_dir>/parts/_shell.html
```

把 shell 里的 `{{PAPER_ID}}`、`{{PAPER_TITLE}}`、`{{PAPER_SHORT}}`、`{{PAPER_URL}}` 和目录项换成实际内容。样式、脚本、KaTeX 挂载与划线批注接口都已经在里面，不要重写。

### 第 1 步：抓取与盘点

```bash
python scripts/extract_paper.py <url> <site_dir>
```

脚本会：下载页面 → 抽出 `blocks.json`（标题/段落/列表/图，保持文档顺序）→ 导出图片到 `assets/`（宽 >1500px 的等比缩小）→ 打印清单。

盘点时必须确认三件事，它们决定后面的工作量：

1. **图是位图还是可重建的数据**。base64 PNG 居多说明图是截图，只能配图注；若页面里有 `data-args`、`tokens`、坐标数组，则可以重建成真交互。
2. **公式在哪**。原文若给 LaTeX 源码（`\mathbf`、`\sum`），直接复用；若是渲染好的图片，就要自己写 TeX。
3. **正文词数**。超过 1.5 万词时，先跟用户对齐覆盖范围（正文全做 / 只做核心章节），不要默认全做。

### 第 2 步：逐图核对（不可跳过）

写图注前，用 `ViewImage` 把每张图**实际看一遍**。仅凭上下文猜图注必然出错——真实案例里 44 张图有 6 张图注和实际内容对不上（把"负向钳制"写成"正向"、把"归因排序"写成"换一道题"），全部返工。

看图时记录：面板布局、坐标轴、颜色含义、图内标题、关键数值。图注写成"**图 N｜一句话结论。** 怎么读：……"，与图片内容严格对应。

### 第 3 步：写中文正文

按原文章节顺序，一节一个 `<section>`。每节的固定结构：

1. **导语**：这一节要回答什么问题，为什么需要它（2–4 句）。
2. **论证链**：方法 → 证据 → 结论，用中文语序重写，不逐句对译。
3. **关键数字**：用 `.kpis` 卡片或表格单列，全部与原文核对。
4. **公式卡**：见下节规范。
5. **图**：原图 + 中文图注。
6. **原文摘录**（每节必做，1–3 块）：`<details class="src">`，每块 2–5 句，按主题分组，每块前面加一句中文提示「这段在说什么」（不是翻译）。优先摘：定义句、支撑结论的论断、承载数字的句子、作者自我限定的句子。不摘：文献综述、背景铺垫、章节过渡。

写作口径：

- 先给结论，再给理由；作者自己承认的局限必须写进去，不能只挑漂亮的结论。
- 推测与事实分开标注（"论文推测……" / "论文实测……"）。
- 不要替作者拔高：把 "may be safety-relevant" 写成 "证明了对安全有用" 是硬错误。
- **术语一律写成 `{{中文|English}}`**，如 `{{稀疏自编码器|sparse autoencoder}}`。构建时自动补括号、自动把首次出现标成 `first`，页面顶栏可切「中 / 中英」。不要手写"中文（English）"——那样切换按钮对它无效。

### 第 4 步：公式（强制 TeX）

**所有公式必须写成 TeX，用 KaTeX 渲染。禁止用 `<span>` + `sup/sub` 手拼数学排版**——手拼的求和号会掉行、上下限会缩到看不见、上下标会和后面的符号粘连，最终效果"很怪"。

```bash
python scripts/vendor_katex.py <site_dir>/assets/katex
```

每张公式卡的结构固定：

```html
<div class="fcard avoid">
  <div class="fhead"><span class="tag">公式 1</span><span class="fname">中文名</span></div>
  <div class="math tex">\hat{\mathbf{x}} = \mathbf{b}^{\mathrm{dec}} + \sum_{i=1}^{F} f_i(\mathbf{x})\,\mathbf{W}^{\mathrm{dec}}_{\cdot,i}</div>
  <details class="symbox">
    <summary>记号表<span class="cnt" hidden> · <b class="symcount"></b> 个符号</span></summary>
    <table class="sym">
      <tr><th>符号</th><th>读法</th><th>含义</th></tr>
      <tr><td class="sym-tex">\hat{\mathbf{x}}</td><td>「x 帽」</td><td>重建出来的激活向量。</td></tr>
      <tr><td class="sym-tex">\mathbf{x}</td><td>「x」</td><td>原始激活向量，维度 D。</td></tr>
      <tr><td class="sym-tex">\mathbf{b}^{\mathrm{dec}}</td><td>「b dec」</td><td>解码偏置；上标 dec 是 decoder 的缩写。</td></tr>
      <tr><td class="sym-tex">f_i</td><td>「第 i 个特征」</td><td>第 i 个稀疏特征的激活强度。</td></tr>
      <tr><td class="sym-tex">\mathbf{W}^{\mathrm{dec}}_{\cdot,i}</td><td>「解码矩阵第 i 列」</td><td>第 i 个特征的解码方向。</td></tr>
      <tr><td class="sym-tex">F</td><td>「特征数」</td><td>求和上限，等于字典宽度。</td></tr>
      <tr><td class="sym-tex">\sum_{i=1}^{F}</td><td>「对 i 求和」</td><td>把 F 个特征的贡献加起来。</td></tr>
    </table>
  </details>
  <div class="plain"><b>白话：</b>……把符号全换成中文说法，不看公式也能读懂。</div>
  <details><summary>为什么这样写？</summary><div class="body">……</div></details>
</div>
```

**五件事缺一不可：TeX 本体、穷举式记号表、白话翻译、必要的"为什么"、以及"不许有裸公式"。**

记号表的硬规则（这几条都实际返工过，别省）：

1. **穷举**：式子里出现的**每一个**符号都要有独立一行。不只是主角，还包括 `M`（模型）、`x`（输入）、`\mathcal{D}`（数据集）、上下标、以及 `\partial`、`\int`、`\sum`、`\odot`、`\mathbb{E}`、`\operatorname{do}` 这类算子。判据是：读者只看这张表，能不能把式子念完。
2. **跨卡重列**：同一符号在上一张卡定义过，这一张仍要重新列。读者不会回头翻，而且同一个字母在不同卡里可能换意思。
3. **一字母多义必须显式区分**：如 `E`（边集）与 `\mathbb{E}`（期望）、`C`（电路 / 类别数）、`d`（样本 / 维度）。
4. **顺序**：被定义量 → 自变量 → 模型与数据 → 运算符。
5. **首列只放符号本体**（`\Delta v`），展开式（`v(x)-v(x')`）写进「含义」列 —— 首列 `white-space:nowrap`，塞长式子会把整张表撑爆。
6. **不许有裸公式**：任何 display 公式都必须包在 `.fcard` 里、配齐记号表与白话。页面开头的"读法约定"不能替代逐卡重列。
7. **记号表默认收起**：外面套 `<details class="symbox">`，`<summary>` 只写"记号表 · N 个符号"，展开才看表。穷举之后一张表能有 15–20 行，常展开会把正文压成一堆表格，读者没法顺着论证读。`N` 由脚本按 `td.sym-tex` 行数填，打印前用 `beforeprint` 全部展开。

配套 CSS 在 `_shell.html` 里（`details.symbox` 一组规则 + 打印时隐藏 summary）；照抄即可，不要另起样式。

改完跑一遍：

```bash
python scripts/check_symbols.py <site_dir>/index.html
# 期望输出：N 张公式卡，0 张有未解释的符号
```

脚本会抽出式子里的单字母变量、希腊字母和具名算子，比对记号表首列；只在「含义」列出现过的记为 ⚠（建议补一行），完全没出现的记为 ✗。

### 第 5 步：构建与自检

```bash
python <skill>/scripts/build_site.py <paper-slug> --single-name "<Paper-Name>-中文精读.html" --fix-cjk
```

`build_site.py` 提供可复用的拼装逻辑（分片 → index.html + 单文件版）：

- 带 `--fix-cjk` 时会把中文字符之间的源码换行删掉（不处理的话，宋体下每行都会出现明显空隙）；
- 默认自动为正文语义块注入稳定锚点 `data-bid`、拷贝 `resources/annotator/` 到 `assets/annotator/` 并在单文件版中一并内联（可用 `--no-annotator` 关闭）；
- 如需让划线与批注自动落盘为 `notes.json` 与 `notes.md`（方便离线备份与让 AI 直接读取批注），运行：
  ```bash
  python scripts/reader_server.py <articles_root_dir> --port 8765 --open
  ```
  **macOS 上建议始终用它打开**（双击 HTML 走的是 `file://`，Safari 对 `file://` 的 localStorage 限制较严，批注可能存不住）；Windows / Chrome 双击一般没问题。

自检清单（用 Playwright，缺一不可）：

- [ ] `console` 无 error；`pageerror` 为空
- [ ] 900 / 1100 / 1440 三档宽度下 `document.scrollWidth <= innerWidth`（含打开/收起右侧批注抽屉）
- [ ] `.math.tex .katex` 数量 = 公式数；`.sym-tex .katex` 数量 = 记号表行数；且 `.math.tex[data-tex]` 已保存原始 TeX
- [ ] 跑 `scripts/check_symbols.py`，输出「0 张有未解释的符号」；⚠ 项若确有歧义也要补行
- [ ] 每张 `.fcard` 都有 `.sym` 表，页面上不存在裸 display 公式
- [ ] 所有 `details.symbox` 默认 `open === false`，点击能展开且展开后表格排版正常
- [ ] 打印预览（或 `page.emulate_media(media="print")`）里记号表是展开的
- [ ] 图片 `naturalWidth > 0`（灯箱里那张空 `src` 的 img 除外）
- [ ] 交互逐项点一遍：切换、滑块、搜索、灯箱、详情展开
- [ ] 划线与批注自检：正文跨标签划词不报错、能生成 `<mark class="pcr-hl">` 且刷新后从 `localStorage` 恢复；公式卡/图右上角支持卡片批注；导出 Markdown / 含批注 HTML 正常
- [ ] 每一节都有至少一处原文摘录，且摘的是关键句（定义 / 论断 / 数字 / 限定），不是过渡句
- [ ] 术语用 `{{中文|English}}` 标记；顶栏「中 / 中英」两态都点一遍，首现在两种模式下都保持中英
- [ ] 截图目视：首屏、公式卡、表格、图注、移动端 400px

## 常见坑

| 现象                                   | 原因                                      | 处理                                                   |
| ------------------------------------ | --------------------------------------- | ---------------------------------------------------- |
| 中文段落里出现莫名大空隙                         | 源码换行在中文字符之间保留成空格                        | 构建时删除 CJK 之间的空白；标签要当作不可见字符，否则 `</strong>` 后的换行删不掉    |
| 求和号掉到下一行 / 上下限看不见                    | 用 inline-flex 纵向堆叠 + 负 `vertical-align` | 改用 TeX；不要手拼                                          |
| 记号表首列与读法错行                           | 注入时把表头行也算作数据行                           | 按"含 `<td>` 的行"计数，并断言行数等于 TeX 数                       |
| 图注与图不符                               | 只读上下文没看图                                | 逐张 `ViewImage` 核对                                    |
| 单文件版公式不显示                            | 只内联了图片，KaTeX 仍走 CDN                     | 内联 CSS/JS，并把 woff2 转 base64（同时删掉 woff/ttf 回退，避免 404） |
| 图号手工维护易错                             | 增删图后编号错位                                | 图号由 JS 按 DOM 顺序填 `.figno`，正文不引用图号                    |
| 公式里有符号没解释（最常漏 `M`、`x`、`\mathcal{D}`） | 记号表只列了"主角"，其余当成常识                       | 跑 `scripts/check_symbols.py`，逐卡补行；跨卡复用也要重列           |
| 页面上出现没卡片的公式                          | 顺手写了个 `<div class="math tex">`          | 所有 display 公式一律包进 `.fcard`，配记号表与白话                   |
| 公式里的反斜杠变成 `//`                       | 用 shell heredoc 传 TeX，`\m`、`\ ` 这类序列被吞  | 改公式用 Edit/Write 直接写文件，别用 heredoc 拼 TeX               |
| 术语没有切换效果                              | 正文写成"中文（English）"，或标记跨了标签               | 按写作口径补成术语标记；标记必须落在同一文本节点内                         |

## 参考文件

- `references/design-system.md`：配色、字体、组件（公式卡、KPI、术语提示、图注、侧栏目录、灯箱）的完整 CSS 与标记。
- `references/content-rules.md`：中文写作口径、数字核对清单、图注写法、交付话术。
- `scripts/extract_paper.py`、`scripts/vendor_katex.py`、`scripts/build_site.py`、`scripts/reader_server.py`：抓取、字体本地化、拼装（含批注内联）、本地批注自动落盘服务。
- `resources/template/shell.html`、`resources/annotator/annotator.{css,js}`：整页模板外壳与零依赖划线批注引擎。
- `scripts/check_symbols.py`：逐卡核对记号表是否覆盖公式里的全部符号（自检必跑）。
