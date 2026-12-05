# 版式与组件

`resources/template/shell.html` 是可用的整页骨架（含全部 CSS、KaTeX 挂载与划线批注挂钩），直接复制到项目 `parts/_shell.html`，替换 `{{PAPER_ID}}`、`{{PAPER_TITLE}}`、`{{PAPER_SHORT}}`、`{{PAPER_URL}}` 与目录项即可。

## 设计令牌

```css
--paper:#f7f4ee;    /* 页面底色，暖白 */
--card:#fffdfa;     /* 卡片 */
--ink:#1f1c18;      /* 正文 */
--ink2:#453f36;     /* 次级正文 */
--muted:#857a6b;    /* 注释、图注、元信息 */
--line:#e4dccd;     /* 分隔线 */
--accent:#b44a12;   /* 主强调色（橙），用于编号、链接、强调 */
--accent-soft:#f8ece1;
--teal:#2f6b63;     /* 结论/提示块 */
```

字体：正文 `"Source Han Serif SC","Noto Serif CJK SC","Songti SC",SimSun,Georgia,serif`；标题与元信息 `"Source Han Sans SC","PingFang SC","Microsoft YaHei",sans-serif`；代码 `JetBrains Mono, Consolas`。

正文 17px / 1.95 倍行距，`article` 最大宽 780px——再宽一行超过 45 个汉字，读起来会累。

## 版面骨架

```css
:root{--aside-w:276px;--aside-w-min:212px}
.layout{display:grid;grid-template-columns:var(--aside-w) minmax(0,1fr);
  max-width:1440px;margin:0 auto;padding-top:52px;
  transition:grid-template-columns .22s cubic-bezier(.4,0,.2,1)}
body.pcr-drawer-open .layout{grid-template-columns:var(--aside-w-min) minmax(0,1fr)}
main{padding:0 40px 120px;min-width:0}
article{max-width:780px;margin:0 auto;transition:transform .22s}
```

顶栏固定 52px。目录栏平时 276px；打开批注抽屉时收窄到 212px，同时正文左移，为右侧 348px 的抽屉让位。

位移量由 `annotator.js` 的 `shiftForDrawer()` 动态计算，不写死像素：

```
need = 正文右边缘 + 16 − 抽屉左边缘     // 需要让出多少
room = 正文左边缘 − 目录栏右边缘 − 6     // 左侧最多能腾多少
dx   = clamp(need, 0, room)
```

关键约束是**只改位置不改宽度**：`article` 宽度被 `max-width` 锁死，平移不会触发换行重排，所以位移可以带过渡动画。实测 1920 下原本就够宽（`need < 0`，不位移）；1366 需要 −177px；1280 因左侧空间不足只能让到 138px，仍会轻微重叠——这是物理上限，不是 bug。

## 组件

### 章节头

```html
<section id="s1">
  <h2 class="sec-h"><span class="num">一</span>把字典学习放大</h2>
  <p class="sec-note">对应原文 <em>Scaling Dictionary Learning</em> · <a href="…">原节链接 ↗</a></p>
```

`scroll-margin-top` 要给到 64px，否则锚点跳转会被固定顶栏挡住。

### 公式卡

```html
<div class="fcard avoid">
  <div class="fhead"><span class="tag">公式 1</span><span class="fname">用特征重建模型激活</span></div>
  <div class="math tex">\hat{\mathbf{x}} = \mathbf{b}^{\mathrm{dec}} + \sum_{i=1}^{F} f_i(\mathbf{x})\,\mathbf{W}^{\mathrm{dec}}_{\cdot,i}</div>
  <details class="symbox">
    <summary>记号表<span class="cnt" hidden> · <b class="symcount"></b> 个符号</span></summary>
    <table class="sym">
      <tr><th>符号</th><th>读法</th><th>含义</th></tr>
      <tr><td class="sym-tex">\hat{\mathbf{x}}</td><td>“x 帽”</td><td>重建出来的激活向量。</td></tr>
      <tr><td class="sym-tex">\mathbf{x}</td><td>“x”</td><td>归一化后的激活向量，维度 D。</td></tr>
      <tr><td class="sym-tex">\mathbf{b}^{\mathrm{dec}}</td><td>“b dec”</td><td>解码偏置；上标 dec 是 decoder 的缩写。</td></tr>
      <tr><td class="sym-tex">f_i</td><td>“第 i 个特征”</td><td>第 i 个稀疏特征的激活强度。</td></tr>
      <tr><td class="sym-tex">\mathbf{W}^{\mathrm{dec}}_{\cdot,i}</td><td>“解码矩阵第 i 列”</td><td>第 i 个特征的解码方向。</td></tr>
      <tr><td class="sym-tex">F</td><td>“特征数”</td><td>求和上限，等于字典宽度。</td></tr>
      <tr><td class="sym-tex">\sum_{i=1}^{F}</td><td>“对 i 求和”</td><td>把 F 个特征的贡献加起来。</td></tr>
    </table>
  </details>
  <div class="plain"><b>白话：</b>……</div>
  <details><summary><b>为什么这样写？</b></summary><div class="body">……</div></details>
</div>
```

记号表是**穷举**的，不是只列主角：式子里的每个符号（含 `M`、`x`、`\mathcal{D}`、上下标、`\partial`/`\int`/`\sum`/`\odot`/`\mathbb{E}` 这类算子）各占一行；跨卡复用的符号在新卡里重新列一遍；一字母多义（`E` 边集 vs `\mathbb{E}` 期望）要显式区分。顺序按「被定义量 → 自变量 → 模型与数据 → 运算符」。首列只放符号本体，展开式写进「含义」列 —— 首列 `white-space:nowrap`，长式子会把表格撑爆。

任何 display 公式都必须有卡片，页面上不允许出现裸的 `<div class="math tex">`。

配套 CSS 关键几条：

```css
.math.tex{white-space:normal;font-family:inherit;padding:20px 18px;line-height:1.2}
.math.tex .katex{font-size:1.06em}
.math.tex .katex-display{margin:0}
.sym td.sym-tex .katex{font-size:1.02em}
details.symbox{margin:8px 0 0;border-top:1px solid var(--line2)}
details.symbox>summary{cursor:pointer;list-style:none;display:flex;align-items:center;gap:6px;padding:9px 2px;font-family:var(--sans);font-size:12px;color:var(--muted)}
details.symbox>summary::before{content:"▸";color:var(--accent);transition:transform .2s}
details.symbox[open]>summary::before{transform:rotate(90deg)}
details.symbox .sym{margin:2px 0 8px}
@media print{details.symbox>summary{display:none}}
```

记号表**默认收起**（穷举之后一张 15–20 行，常展开会把正文压成表格堆）。`<summary>` 里的符号数由脚本按 `td.sym-tex` 行数填进 `.symcount`，同时取消 `.cnt` 的 `hidden`；打印前用 `beforeprint` 把所有 `details` 打开，否则纸上没有表。

渲染脚本（`DOMContentLoaded`，KaTeX 用 `defer` 加载，此时已就绪）：

```js
document.querySelectorAll('.sym-tex').forEach(el =>
  katex.render(el.textContent, el, {displayMode:false, throwOnError:false}));
document.querySelectorAll('.math.tex').forEach(el =>
  katex.render(el.textContent, el, {displayMode:true, throwOnError:false}));
```

### 关键数字

```html
<div class="kpis">
  <div class="kpi"><div class="v">≥65%</div><div class="l">重建能解释的激活方差</div></div>
</div>
```

一屏最多 4 个；超过就改用表格。

### 图与图注

```html
<figure class="fig">
  <img src="assets/fig04.png" alt="">
  <figcaption><b>图 <i class="figno"></i>｜一句话结论。</b>怎么读：……</figcaption>
</figure>
```

图号由 JS 按 DOM 顺序填 `.figno`，正文不要写死"图 4"。图片 `cursor:zoom-in`，点击进灯箱。

### 原文摘录

每节 1–3 块，每块 2–5 句，按主题分组；摘什么见 `content-rules.md` 第二节。

```html
<details class="src">
  <summary>原文摘录 · 本节的三处关键表述</summary>
  <div class="body">
    <p class="seg">① 电路的定义</p>
    <q>…原文…</q>
    <p class="seg">② 效应量的量级</p>
    <q>…原文…</q>
    <a class="link" href="…">→ 原节</a>
  </div>
</details>
```

配套 CSS：`.seg` 用无衬线 + 强调色做块内小标签，不要用加粗（会和正文抢注意力）；`q` 改成块级并加一条细左边线，多段之间才分得开。

```css
details.src .body .seg{font-family:var(--sans);font-size:11.5px;letter-spacing:.04em;color:var(--accent);margin:12px 0 3px}
details.src .body .seg:first-child{margin-top:0}
details.src .body q{display:block;margin:0 0 8px;padding-left:12px;border-left:2px solid #e6d6c2}
```

单块不超过 5 句，整段原文不进页面。

### 术语提示

```html
<span class="term" data-tip="Superposition：N 维空间用近似正交的方向表示远多于 N 个特征。">叠加</span>
```

鼠标悬停显示，移动端不触发，所以关键术语在正文里仍要有一句解释。

### 划线高亮

四色，黄色是基准。选色的唯一原则是**明度贴近黄色**：`#f8e697` 是 L79% / S88%，比纸底（L96%）低 17 个点才「立得住」；饱和度反而可以低，明度差才是可见度来源。曾试过把三色压到 L93% 走「淡雅」路线，结果糊进纸里、完全看不出划过。

```css
mark.pcr-hl[data-style="bg"][data-color="yellow"]{background:#f8e697}
mark.pcr-hl[data-style="bg"][data-color="green"]{background:#c9e6a8}   /* 黄绿 L78 */
mark.pcr-hl[data-style="bg"][data-color="blue"]{background:#bcd6ef}    /* 雾蓝 L84 */
mark.pcr-hl[data-style="bg"][data-color="pink"]{background:#f6c6bd}    /* 珊瑚 L85 */
/* 下划线样式取对应色相的深调，明度与原值持平 */
green #6f8f3c / blue #4a7cb0 / pink #c2554a
```

选色面板（`#pcr-pop`）与编辑器（`#pcr-editor`）里的小圆点比背景色饱和一档——圆点浮在深色浮层上，直接用背景色会看不清。

颜色只存名字（`data-color="green"`），换色值不影响已存的批注，不必让用户重划。

### 术语中英切换

正文术语不手写，由 `build_site.py` 把 `{{中文|English}}` 转成下面这个结构。`t-zh` / `t-en` 两段都留在 DOM 里，只靠 CSS 显隐，文本内容不动——划线批注的文本偏移因此不会错位。

```html
<span class="t first"><span class="t-zh">稀疏自编码器</span><span class="t-en">（sparse autoencoder）</span></span>
```

```css
.t .t-zh,.t .t-en{display:inline}
[data-tmode="zh"] .t:not(.first) .t-en{display:none}
```

`<html data-tmode>` 取 `zh`（默认）或 `both`，由顶栏 `.tseg` 切换并写入 `localStorage`（键 `pcr-tmode`）；读到旧值或非法值时回落到 `zh`。`.first` 在两种模式下都保持中英；打印时强制两者都显示。

## 打印

`@media print` 里隐藏顶栏、侧栏、灯箱、交互组件与 `details.src`，正文改 11pt——用户常把这类页面打成 PDF 带走。
