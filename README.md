# 论文精读 · 中英对照

**这个仓库里装的是两个独立的 agent skill**，各自可以单独安装、单独使用：

- `paper-close-reading` —— 把论文做成**中文精读页**：按章节重述论证链、公式卡（TeX + 穷举记号表 + 白话）、术语中英切换、划线与批注。产出分文件版 + 单文件离线版。
- `paper-bilingual-reader` —— 把论文做成**中英对照阅读页**：中文译文常显、英文原文可展开、原文里的交互组件照原样重建。产出单个离线 HTML。

Two agent skills that turn a paper into one self-contained HTML reading page: a Chinese close-reading site, or a bilingual (EN→ZH) side-by-side reader. No CDN, works offline.

> 📄 **源格式**：推荐使用论文的 **HTML 版本**（arXiv 的 `/html/`、`ar5iv.labs.arxiv.org`、distill 系文章）——公式能拿到 TeX 源码、图片能重建交互、段落顺序可靠。只有 PDF 时，agent 会先跟你说明代价（公式可能没有 TeX 源码、图变成位图、双栏排版容易错乱）再问是否继续；确认后由 agent 自行想办法转换，但**成品质感会低于 HTML 源**。

## 适用人群

**需要高效阅读大量文献的中文母语者**，尤其是对阅读的论文领域不太熟悉的人。中文将允许你更高效地阅读和理解，精读版通过梳理逻辑抓住文章重点，公式卡片帮助你迅速看懂公式内容。**划线批注功能使你能边读边记笔记，并自动保存。**

## 什么时候用哪个

|        | `paper-close-reading`         | `paper-bilingual-reader` |
| ------ | ----------------------------- | ------------------------ |
| 做什么    | 用自己的话**重述**论证链，按原文章节          | 逐块**翻译**，保留英文原文可展开       |
| 正文     | 中文讲解 + 每节 1–3 处原文摘句           | 中文译文常显，段末「原文 ⇣」          |
| 公式     | 公式卡：TeX + 穷举记号表 + 白话 + 为什么这样写 | 每个公式下方一个「符号说明」折叠块        |
| 依赖     | `requests`、`beautifulsoup4`   | 仅标准库                     |
| 什么时候选它 | 你想**读懂**这篇论文                  | 你想要一份能**对照原文**的译本        |

精读 ≠ 翻译。需求模糊时先问清是「逐段译文」还是「按章节讲解」——这两者的交付物完全不同。

## 效果

**精读版**：目录栏 + 章节重述 + 术语标记 + 公式卡，右侧“批注”可查看本篇所有划线和批注。

![精读版首屏](docs/screenshots/01-close-reading-hero.png)

**公式卡**：每张卡强制配齐 TeX 本体、穷举记号表（符号 / 读法 / 含义）、白话翻译，以及「为什么这样写」。下面这张卡有 8 个符号，`Φ`、`f`、`co`、`c`、`u`、`U`、`φ`、`mean` 全部单独列行——判据是「只看这张表能不能把式子念完」。

![公式卡与记号表](docs/screenshots/02-formula-card.png)

**中英对照版**：中文译文常显，英文原文按需展开；原文里的交互组件（token 热力图、卡片选择器）照原样重建。

![中英对照阅读页](docs/screenshots/05-bilingual.png)

经实测，使用 gemini-4-neon high 生成的内容已经不需要微调，使用 ds v4.1-flash 和 glm 5.3 生成的中文语句在某些地方会有一点难以理解。gemini-4-neon生成一份精读版需要约20min。

### 划线批注（目前只有精读版做了实现）

选中任意正文，工具条会浮出来，可以选择划线或批注。**批注自动保存在存在浏览器本地，无需手动保存**（无痕浏览会失效）。

点击顶栏「批注」拉出右侧抽屉：可以按颜色或「有无笔记」筛选，导出 Markdown 笔记、导出 JSON 备份，或者**保存一份带批注的 HTML**——发给别人，打开就能看到你的标记。

想让批注落到磁盘（`notes.json` + `notes.md`），用 `scripts/reader_server.py` 打开页面即可，边读边存。

**iOS / iPadOS**：不要在「文件」App 里直接双击 HTML。那种 `file://` 打开方式下 Safari 对本地存储限制很严，批注很可能存不住（我没有尝试过）。用 `reader_server.py` 在本机起服务，同一 Wi-Fi 下用 Safari 访问 `http://<电脑局域网IP>:8765` 就行。另外两点提前说明：术语的悬停解释在触摸屏上不触发（这是设计如此，关键术语在正文里都有一句解释）；编辑批注时软键盘会占掉屏幕下半部分，建议先写完再收起键盘。

## 安装

两个 skill 互相独立，但会互相提及，建议一起装。

```bash
git clone https://github.com/Danny-L-Huang/Paper_CloseReading_and_Translation_skills.git
cd Paper_CloseReading_and_Translation_skills
cp -r paper-close-reading    ~/.workbuddy/skills/
cp -r paper-bilingual-reader ~/.workbuddy/skills/
```

Claude Code 等其它 agent 平台把目标目录换成 `~/.claude/skills/`。

## 依赖

```bash
pip install -r requirements.txt
```

`paper-bilingual-reader` 只用标准库，可以跳过。

**命令里的 `python`**：macOS / Linux 上若提示 `command not found: python`，换成 `python3`（Windows 保持 `python`——conda 环境通常没有 `python3.exe`）。

## 怎么用

skill 靠描述里的触发条件自动生效，也可以直接点名：

- 「把这篇论文做成精读版」`https://arxiv.org/html/2501.05855v4`
- 「把这篇翻译成中文，做成中英对照」

精读版默认在**当前论文目录下**建一个 `<paper-slug>/`，产出分文件版和单文件版；翻译版产出单个 `index.html`。两者都自带划线与批注（离线用 `localStorage`，可导出含批注的 HTML / Markdown / JSON）。

要让批注自动落盘成 `notes.json` / `notes.md`：

```bash
python scripts/reader_server.py <论文根目录> --port 8765 --open
```

**macOS 建议始终用它打开**：双击 HTML 走的是 `file://`，Safari 对该协议下 `localStorage` 的限制较严，批注可能存不住。

## 术语标记

精读版的正文里，术语写成两段：

```
{{稀疏自编码器|sparse autoencoder}}
```

构建时自动转成 `<span class="t">`，自动判首次出现、自动补全角括号。页面顶栏可切「中 / 中英」两种模式：

- **中**（默认）：首次出现显示中英，之后只显示中文
- **中英**：所有术语都显示中英文

选择存在 `localStorage`，打印时强制显示中英文。

## 已知限制

- **源格式**：脚本只解析 HTML。PDF 需要先转成 HTML，agent 会协助做这一步，但公式与图片的还原度会明显下降。
- 抓取依赖目标站点的 DOM 结构，站点改版会失效。
- 图注必须逐张看图核对，无法自动化（脚本会把图导出来，判断仍靠人/模型）。
- 公式卡的记号表穷举程度靠 `check_symbols.py` 兜底，脚本只做启发式检查。
- 窄屏（< 1080px）下目录栏隐藏，批注抽屉改为覆盖式，正文无法让位。

## 示例与版权

README 里的截图来自两篇论文的阅读页：

- ConSim — Poché et al., *ConSim: Measuring Concept-Based Explanations' Effectiveness with Automated Simulatability*, ACL 2025, pp. 5594–5615, **CC BY 4.0**。中文精读为衍生作品。
- NLA — 中英对照译文，仅作界面演示。

**仓库不包含任何论文原文或原图**。截图仅展示页面的排版与交互，论文图表与原文摘句的版权归原作者所有。

## License

代码与文档以 [MIT](LICENSE) 发布。

运行时下载的 KaTeX 字体与脚本遵循其自身的 MIT 许可；仓库不包含 KaTeX 代码。
