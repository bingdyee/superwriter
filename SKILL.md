---
name: weread-book-exporter
description: 导出微信读书书籍全文为 EPUB / PDF / Markdown / TXT。当用户要下载、导出、保存微信读书里的整本书，或把某本书转成 epub/pdf/md/txt 文件、离线归档、备份正文章节时使用。支持扫码登录、整本或指定章节、断点续传、离线重复转换。
version: 0.3.0
---

# 微信读书书籍导出

把微信读书网页阅读器里已加载的章节正文，导出成**整本**的 EPUB / PDF / Markdown / TXT。

本仓库就是一个技能：根目录的 `SKILL.md` 是说明书，`scripts/` 是入口，`weread_exporter/`
是真正干活的引擎。你只需要和 `scripts/wr_export.py` 打交道。

## 仓库结构

```text
weread-book-exporter/          # 仓库根 = 技能根
├── SKILL.md                   # 本文件：触发条件与工作流
├── scripts/
│   ├── wr_export.py           # 统一入口（仅标准库）
│   └── install.sh             # 安装到 WorkBuddy 技能目录
├── references/
│   └── cli.md                 # 引擎完整参数与行为
├── weread_exporter/           # 引擎：Playwright 抓取 + 解密 + 四种格式导出
├── tests/                     # 引擎测试（含浏览器集成测试）
├── config/config.example.json
└── pyproject.toml / uv.lock
```

## 适用与不适用

适合：文字型书籍整本归档、指定章节导出、把已有缓存重新转格式。

不适合：
- 微信读书原生扫描版 PDF（无 OCR）
- 还原复杂原书版式、交互内容、尚未加载的分段
- 公众号类条目（没有章节结构，接口层就没有正文）
- 只导出划线/笔记 —— 那是 `weread-skills` 的活

## 环境前提

首次使用先自检，全部 `passed` 才继续：

```bash
cd <SKILL_DIR> && python3 scripts/wr_export.py doctor
```

`ok: false` 时按 `checks` 失败项处理：

| 失败项 | 处理 |
| --- | --- |
| uv 可用 | 安装 https://docs.astral.sh/uv/getting-started/installation/ |
| 项目目录 | 确认在技能根目录执行，或设置 `WEREAD_EXPORTER_HOME` |
| 虚拟环境 / 导出依赖 | `uv sync` |
| Playwright 浏览器 | `uv run playwright install chromium`；或已装 Chrome 时用 `--channel chrome` |
| WEREAD_API_KEY | 只影响按书名解析，缺省时让用户给阅读器链接或书籍 ID |

## 主流程

### 1. 解析书籍

```bash
python3 scripts/wr_export.py resolve "长安的荔枝"
```

入参可以是书名、阅读器链接（`https://weread.qq.com/web/reader/<ID>`）或书籍 ID。书名检索依赖 `WEREAD_API_KEY`。

返回里 `candidates` 有多条近似结果时，**先向用户确认是哪一本**（比对作者与评分），再继续。确认后直接用 `book_id`，不要重复检索。

### 2. 确认范围与格式

- 范围：默认整本（`--all`）；只要某几章用 `-c 章节名`，范围写法 `-c '第一章' -c '...' -c '第五章'`。
- 格式：没指定就 `epub`（最适合归档）；要检索/二次加工加 `markdown`；要打印分享加 `pdf`；纯文本加 `txt`。可多选。
- PDF 中文排版：优先传可嵌入字体 `--pdf-font /path/to/font.ttf`，否则回退 `STSong-Light`，跨设备可能缺字。

### 3. 执行导出

单章或已有缓存转换，可以前台跑：

```bash
python3 scripts/wr_export.py export "长安的荔枝" --all -f epub -f markdown
```

整本下载通常十几分钟到一小时，**必须后台运行**，否则会超时中断：

```bash
python3 scripts/wr_export.py export "<书名>" --all -f epub --job-file /tmp/wr_<book_id>.json
```

后台跑起来后轮询任务文件（`status` 为 `running` / `done` / `failed`）：

```bash
python3 scripts/wr_export.py status --job /tmp/wr_<book_id>.json
```

中断后用同样参数重跑即可，`--cache` 默认开启，已完成章节会跳过；要强制重抓加 `--no-cache`。

### 4. 交付

成功时 JSON 带 `directory` 和 `files[]`（每个含 `path` / `format` / `size`）。用 `present_files` 把产物给用户，回复里说明书名、格式、文件夹位置。

失败时 `error` 是引擎原始报错，按排错表处理，不要静默重试超过一次。

## 常用命令

```bash
# 环境自检
python3 scripts/wr_export.py doctor

# 解析书名/链接/ID
python3 scripts/wr_export.py resolve "三体"

# 整本多格式
python3 scripts/wr_export.py export "<书名>" --all -f epub -f pdf -f markdown -f txt

# 指定章节
python3 scripts/wr_export.py export "<书名>" -c '第一章' -c '...' -c '第五章' -f epub

# 只看会执行什么命令
python3 scripts/wr_export.py export "<书名>" --all -f epub --dry-run

# 从已有缓存离线转换（不需浏览器、不需登录）
python3 scripts/wr_export.py offline "output/<书名>_<ID>" -f pdf -f txt

# 扫码登录（--wait 打开浏览器后自动轮询登录态，不需要回终端按回车）
python3 scripts/wr_export.py login --wait 180

# 最近任务
python3 scripts/wr_export.py status
```

引擎完整参数见 `references/cli.md`。

## 产物结构

```text
output/<书名>_<书籍ID>/
  book.json          # 章节选择、元数据、规范化 HTML（离线转换的输入）
  .cache/<章节UID>.json
  assets/            # 本地插图
  书名.epub / .pdf / .md / .txt
output/.jobs/        # 任务状态与日志
```

## 排错

| 现象 | 原因与处理 |
| --- | --- |
| `登录已失效，请先运行 ... login` | 无界面模式没有登录态。让用户 `login --wait 180` 扫码，或改 `--headed` |
| `未检测到登录状态` | 扫码未完成或未保存，重新 `login` |
| `Executable doesn't exist ... chromium_headless_shell` | Playwright 升级后内置浏览器未装。`uv run playwright install chromium`；入口已内置自动回退到系统 Chrome/Edge，通常无需干预 |
| `未找到章节：xxx` | 章节名与阅读器目录不一致（如「封面」「版权信息」有时不在正文目录）。改用 `--all` 或换一个正文章节名 |
| `无法读取目录：页面结构或初始化脚本可能已改变` | 阅读器前端改版，需适配 `weread_exporter/hooks.py`、`downloader.py`，不要反复重试 |
| `未找到正文解密入口，阅读器脚本可能已更新` | 同上，属上游变更 |
| `正文为空；请检查当前账号是否能阅读本章` | 未购买/无权限/试读，告知用户，别重试 |
| `下载失败，已完成章节保存在 ...` | 网络或风控中断，同参数加 `--cache` 续传 |
| `插图来源不在受支持的微信 CDN 中` | 图片域名变更，需改 `downloader.py` 白名单 |
| PDF 中文变方块 | 指定 `--pdf-font` 后重新 `offline` 转换 |

## 安装到其他位置

```bash
bash scripts/install.sh              # 默认软链到 ~/.workbuddy/skills/，与仓库共用代码和登录态
bash scripts/install.sh --copy       # 复制成独立副本（自带 venv，需重新登录）
```

## 版权

导出内容仅供个人学习研究，版权归原作者与出版方所有。不要协助批量分发或公开传播整本内容。