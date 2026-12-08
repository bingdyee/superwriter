# weread-exporter CLI 完整参考

原始项目：`weread-exporter`（Python 3.13+，Click + Playwright + uv）。
本节完整记录原 CLI 的参数与行为，技能入口 `wr_export.py` 是它的薄封装，参数一一对应。

## 安装

```bash
cd ~/workspaces/weread-exporter
uv sync
uv run playwright install chromium
uv run weread-exporter login
```

已装 Chrome 时可省略 Chromium 安装，给 `login` / `download` 加 `--channel chrome`；
也可用 `--browser-path` 指定浏览器程序路径。Linux 需要 `uv run playwright install --with-deps chromium`。

登录态默认存 `data/user-data/`，后续可用 `--headless`。浏览器在任务结束时自动关闭。
下载直接打开 `/web/reader/<书籍ID>`，不经过详情页。

## 全局

```bash
uv run weread-exporter --help
uv run weread-exporter --version
uv run python -m weread_exporter
```

## login

```bash
uv run weread-exporter login [--config PATH] [--channel chrome|msedge|chromium] [--browser-path PATH] [--user-data-dir PATH]
```

打开浏览器扫码，回到终端确认后保存登录态。会强制 `headless = false`。

技能入口额外提供非交互模式，适合助手/脚本调用：

```bash
python3 scripts/wr_export.py login --wait 180            # 打开浏览器后轮询 .wr_avatar，最多等 180 秒
python3 scripts/wr_export.py login --wait 180 --user-data-dir /path/to/profile
```

`--wait 0`（默认）等价于原交互式 CLI。非交互模式直接复用引擎的 `browser_session`，
登录成功即关闭浏览器，cookie 由持久化上下文写入 `user-data-dir`。

## download

```bash
uv run weread-exporter download [BOOK_ID] \
  [-c/--chapter 章节名]... [-a/--all] \
  [-f/--format epub|pdf|markdown|txt]... \
  [-o/--output DIR] [--cache/--no-cache] [--headless/--headed] \
  [--delay 秒] [--retries 0-10] [--pdf-font TTF] \
  [--config PATH] [--channel ...] [--browser-path ...] [--user-data-dir ...]
```

行为要点：

- 不传 `BOOK_ID` 时优先用配置里的书单，否则提示输入。
- 不传 `-c` 也不传 `-a` 时进入**交互式章节选择**（序号、序号范围或 `all`）。自动化场景必须显式给 `--all` 或 `-c`，否则会卡在终端输入。
- `--all` 与 `--chapter` 互斥，同时给会报 UsageError。
- 章节名支持用 `...` 表示包含两端的范围，也支持开放范围；重名章节会报错，需改用交互序号或 `--all`。
- `-f` 可重复，默认 `txt`；四种格式都直接生成整本文件，不产生单章中间文件。
- `--cache` 复用已完成章节，支持中断续传；默认取自配置（示例配置为 `true`）。
- `--headless` 需要已有登录态。
- `--pdf-font` 指定可嵌入的中文 TTF/TTC；未指定时回退 `STSong-Light`。

## export（离线转换）

```bash
uv run weread-exporter export SOURCE -f epub [-f pdf ...] [-o DIR] [--pdf-font TTF]
```

`SOURCE` 是 `book.json` 或书籍目录。不需要浏览器、不需要登录。
所选章节未全部完成时拒绝生成整本文件。
这是「格式输出」，不是任意 EPUB/PDF 互转 —— 输入必须是本程序生成的 `book.json`。

## 配置文件

参考 `config/config.example.json`，也可保存为 `config/config.json` 自动读取：

```json
{
  "browser": {
    "channel": "chrome",
    "userDataDir": "data/user-data",
    "headless": false,
    "timeout": 30
  },
  "weread": {
    "enableCache": true,
    "formats": ["epub", "pdf", "markdown", "txt"],
    "output": "output",
    "delay": 1,
    "retries": 2,
    "books": [{ "id": "394326d0813abb693g011371", "chapters": ["...", "文化偏至论"] }]
  }
}
```

- 兼容原 TypeScript 配置的 `puppeteer.launch.executablePath`、`weread.books`、`chapters`、`enableCache`。
- 旧配置 `combine` 被忽略；`--combine/--no-combine` 已移除，始终整本输出。
- 命令行参数优先于配置；书籍级 `formats` 优先于全局。
- 路径相对当前工作目录，时间单位为秒。

## 输出格式

| 格式 | 内容 |
| --- | --- |
| EPUB | 每本一个 EPUB，含书名、作者、章节目录、正文、内嵌插图 |
| PDF | 每本一个 PDF，含封面、章节列表、分页正文、页码、插图 |
| Markdown | 每本一个 `.md`，保留标题、列表、表格，插图在 `assets/` |
| TXT | 每本一个 UTF-8 `.txt`，保留章节标题与段落，图片用文字占位 |

## 实现要点

Playwright 拦截阅读器 HTML/JS → tree-sitter 定位并注入状态引用与解密入口 → 在浏览器里调用网页自身解密函数 → 提取已加载的章节分段 → 缓存 HTML 与插图 → 导出。Python 只负责调度与文件生成，网页 JS 继续在浏览器中执行，不需要 Node/Bun。

按书顺序串行下载，避免多页面争抢焦点或同时请求终端输入。
以结构化 HTML 缓存为准，旧 TypeScript 版的 TXT 不被视为完整章节缓存。
文件通过临时文件原子替换写入；缺失分段、空正文、缺失解密入口、下载失败都会报错。

## 开发与测试

```bash
uv run ruff check weread_exporter tests
uv run pytest -m 'not browser'
uv run playwright install chromium
uv run pytest
WEREAD_TEST_BROWSER_CHANNEL=chrome uv run pytest   # 用系统 Chrome
```

测试覆盖配置兼容、章节范围、脚本注入执行、SPA 章节切换、多分段提取、缓存、四种导出格式与插图打包。浏览器测试用本地构造的阅读器页面，不依赖微信账号。

## 获取书籍 ID

打开微信读书网页端 → 进入阅读（必须是第一次进入该书）→ 复制地址栏末尾：
`https://weread.qq.com/web/reader/fa3322105ca0ecfa382cac6` → ID 为 `fa3322105ca0ecfa382cac6`。
用 `https://weread.qq.com/web/bookDetail/<ID>` 可验证是否正确。

注意：书架上展示的 10 位数字（如 `3300107061`）是**商城 bookId**，不是阅读器 slug，
不能直接喂给 `download`。按书名解析时会自动从 `readerLink` 里取到正确的 slug。

## 许可

Python 实现移植自 weread-downloader 的阅读器处理逻辑，MIT 许可，保留原作者版权声明，见项目 `LICENSE`。
仅供学习研究；导出内容版权归原作者与出版方所有。