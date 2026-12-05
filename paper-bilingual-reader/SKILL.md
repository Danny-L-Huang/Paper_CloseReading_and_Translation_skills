---
name: paper-bilingual-reader
description: 把某篇论文做成中英对照的离线 HTML 阅读页。仅当用户**明确要求翻译某篇论文**时触发——例如"把这篇论文翻译成中文""从某个网址翻译这篇""做成中英对照""翻译并做成 HTML"。不用于"讲讲这篇论文""这篇讲了什么""帮我读一下"这类理解类请求。
---

# 论文中英对照阅读页

> 本文所有命令写的是 `python`。macOS / Linux 上若提示 `command not found: python`，换成 `python3`；Windows 保持 `python`（conda 环境通常没有 `python3.exe`）。

把一篇论文（HTML 源）切成可翻译的块，逐块译成中文，保留英文原文可展开，组装成单个离线 HTML：公式带符号说明、图片带中文图注、脚注可弹层、原文交互组件照原样重建。

## 什么时候用

用户**明确要求翻译**，并且给出了来源（URL、本地 HTML、或已经抓下来的页面目录）。

不适用：

- "这篇论文讲了什么""帮我读一下""解释一下第三节"——这是理解任务，直接答，不要建页面。
- 只需要摘要/节选翻译。那直接在对话里译，不值得建页。

### 遇到 PDF 怎么办

本 skill 的脚本只解析 HTML，不读 PDF。但**不要直接拒绝用户，也不要闷头硬转**，按两步走：

1. **先确认。** 用一句话说明：「这份源是 PDF，本 skill 处理不了；我可以先想办法转成 HTML 再翻译，代价是公式可能没有 TeX 源码、图会变成位图、双栏排版容易错乱。要继续吗？」
2. **用户确认后，自行解决。** 可选路径，按质量从高到低：
   - 换成该论文的 HTML 版本（`arxiv.org/html/<id>`、`ar5iv.labs.arxiv.org/abs/<id>`），无损；
   - 用 PDF 工具抽出文本与图片，自己组装成 `prepare.py` 能吃的 HTML；
   - 直接读 PDF，手工写 `_src/blocks.json` 与译文。

交付时要把降级项讲清楚（哪些公式没有 TeX 源码、哪些图只能配图注、有没有段落顺序不确定），不要假装和 HTML 源一样。

## 动手前先定三件事

一次性问完，不要分多轮：

1. **图内文字**。论文插图多是截图，里面的英文（标签、示例、prompt/completion）无法直接翻译。默认口径：保留原图 + 每条写一句中文图注，说明这张图在讲什么、图中关键英文是什么意思。备选：重绘关键图（工作量大）、图下给逐段对照。
2. **交互组件**。先看 `_src/fex.json` 有没有内容——distill 系论文常有 `div.feature-examples` 这类 token 热力图组件。默认只复现原文确实具备的交互，不凭空重做。
3. **公式说明**。默认给：每个独立公式下方一个可展开的「符号说明与公式解释」，含符号表 + 整式的中文读法。

用户 prompt 里已经讲清楚的就跳过对应问题。

## 流程

设 `OUT` 为输出目录（建议 `<论文所在目录>/<短名>/`），`SKILL` 为本 skill 目录。

### 1. 抓取与资源本地化

```bash
python "$SKILL/scripts/prepare.py" <url> "$OUT"
```

产出 `_src/orig.html`、`_src/slim.html`（base64 图片已剥成 `assets/figNN.png`）、`assets/katex/`（20 个字体，断网可用）。

看输出确认：图片数、KaTeX 是否成功。失败时模板会退回 CDN，要在交付说明里提一句"公式需联网"。

### 2. 解析成块 + 填元信息

```bash
python "$SKILL/scripts/parse_page.py" "$OUT"
```

产出 `_src/blocks.json`（每块一个 id）、`footnotes.json`、`fex.json`、`refs.json`、`meta.json`。

然后**手填 `_src/meta.json`**：`title_zh`、`title_en`、`kicker`（如 "Transformer Circuits Thread · 2024"）、`authors`、`published`、`source_url`、`hero`（首页大图路径，可空）、`hero_note`、`feature_url`（特征浏览器前缀，没有就留空）、`footer`、`hint_extra`。

把统计报给用户当施工清单：段落 N、图 N、组件 N、公式 N、脚注 N、参考文献 N。数量异常（比如段落 0）说明解析没命中，先修再翻。

**解析只跑一次**。blocks 的 id 是按顺序发的，重跑会重排 id，已写好的 `zh.json` 全部错位。要改解析逻辑，先备份 `zh.json` 并按内容重新对位。

### 3. 分块翻译

按 `h2` 分节，每批 2500–4000 词。写入 `_src/zh.json`，格式 `{"<block_id>": "中文 HTML"}`。

- 保留块内的 `<b> <i> <a> <sup class="fn"> <cite> <code> <a class="chip">`，只换文字。
- `<div class="eq">` 的 LaTeX 原样保留，不要改写；公式的中文解释写进 `_src/eq_notes.json`（按 block id）。
- 独立公式的 `eq_notes` 结构：`{"symbols": [["\\(x\\)", "含义", "作用"]], "text": "整式的中文读法"}`。
- 术语按 `references/glossary.md`；遇到新领域术语，先定一个译法，全文统一，事后追加到 glossary。
- 中文引号用 “ ”，不要留直引号（`qa_check` 会查）。
- 列表块（`ul`/`ol`）的中文写 `<li>…</li>` 序列，不要包 `<ul>`。

### 4. 图注（必须逐张看图）

对 `assets/fig*.png` 每张调 `ViewImage`，问清：这张图是什么类型、坐标轴/标题是什么、在讲什么。然后写 `_src/fig_notes.json`，key 是文件名去扩展名（`fig05`）。

- 禁止只凭正文猜图注。正文说"下面展示分布"时，图可能是四联而非两联，凭猜必错。
- 图序容易错位：一次看多张时用拼图（见 `references/quality-gates.md`），别靠记忆。
- 图注里引用其他图时，写之前核一遍编号（正文图号 = 出现顺序，不是文件名序号）。

### 5. 交互组件与表格

- 组件：`_src/fex.json` 里每个组件写 `_src/fex_names.json`（`{"34M_31164353": "金门大桥"}`），key 是 `run_feature`。脚本会自动渲染 token 热力图、展开按钮、特征编号链接。
- 大表：如果正文有一张几十行的特征/数据表需要翻译，手工建 `_src/table_rows.json`（`[{"sec":"章节名"},{"id":"34M_3104705","en":"English"}]`）和 `_src/zh_table.txt`（`@@34M_3104705` 换行中文），脚本会按章节分组渲染；不建则表格不显示。
- 脚注：写 `_src/fn_zh.json`（`{"1": "中文"}`）。

### 6. 组装

```bash
python "$SKILL/scripts/build_page.py" "$OUT"
```

### 7. 逐句精修

导出中文全文通读（按块 id 排序），逐段改 `zh.json`。重点抓：翻译腔（"对……进行""被……所"）、长定语堆叠、术语前后不一、数字/否定/因果方向错、中文引号与空格。

改完重跑第 6 步。

### 8. 质检

```bash
python "$SKILL/scripts/qa_check.py" "$OUT"
```

报告里第 1–6 项必须清零（未翻译、数字缺失、断链、空段、图号断档/缺图注、直引号）。第 7 项术语频次用来发现"同一术语两种译法"。

再走一遍 `references/quality-gates.md` 的人工清单。

### 9. 交付

`present_files` 打开 `index.html`，说明：源、规模（段/图/组件/脚注/文献）、口径（图内文字怎么处理）、已知遗留。

## 硬约束

- **不要用整段 `<summary>` 包中文**。`summary` 里的链接触发点击时会把 details 一起 toggle，而且 `summary` 不能放 `ul`。用本 skill 模板的做法：中文常显，段末一个淡色「原文 ⇣」。
- **不要自动写图注**。必须看图。
- **不要引用 CDN** 作为默认方案。先本地化，失败才降级，且要告知用户。
- **不要吞掉看不懂的结构**。解析遇到不认识的容器（带 `data-args` 的自定义组件、`<canvas>`、iframe），保留原 HTML 并在报告里列出来，让用户决定怎么处理。
- **不要改原文的 LaTeX**。`\(...\)` / `\[...\]` 原样搬运，渲染交给 KaTeX。
- **不要在翻译里加原文没有的论断**。拿不准的表述保持模糊度，不要"补全"成更确定的说法。

## 验收

- `qa_check` 第 1–6 项全绿。
- 随机抽 3 张图，图注与图内容一致。
- 浏览器里点一遍：目录跳转、脚注弹层、图片放大、组件展开、明暗切换。
- 窄屏（≈500px）无横向溢出。
- 断网刷新，公式仍正常渲染。

## 文件

```
scripts/prepare.py        抓取 + 剥图 + KaTeX 本地化
scripts/parse_page.py     切块（distill / 通用 HTML 两种模式）+ bib 编号
scripts/build_page.py     组装 index.html
scripts/qa_check.py        机械质检
resources/template.html   HTML 模板（CSS + JS，占位符 {{TITLE}} 等）
references/quality-gates.md  人工质检清单
references/pitfalls.md       已知技术坑
references/glossary.md       术语对照（可积累）
```
