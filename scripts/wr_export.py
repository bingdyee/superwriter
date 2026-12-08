#!/usr/bin/env python3
"""微信读书书籍导出 —— 技能统一入口。

本脚本是 `weread-exporter` 的**薄封装**：所有下载、解密、排版逻辑仍然由原项目
（`weread_exporter` 包）完成，这里只补三件技能需要的事：

1. 把「书名 / 阅读器链接 / 书籍 ID」统一解析成阅读器 slug；
2. 把长耗时任务写成可轮询的 job 文件，避免调用方超时；
3. 输出稳定 JSON，方便上层直接拿到产物路径。

只依赖标准库，可用系统 python3 直接运行。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlparse

GATEWAY = "https://i.weread.qq.com/api/agent/gateway"
SKILL_VERSION = "0.2.0"
FORMATS = ("epub", "pdf", "markdown", "txt")
CJK = re.compile(r"[\u3400-\u9fff]")


def project_dir() -> Path:
    """技能根目录即项目根目录；软链安装时 resolve() 会回到真实仓库。"""
    raw = os.environ.get("WEREAD_EXPORTER_HOME")
    if raw:
        return Path(raw).expanduser()
    return Path(__file__).resolve().parent.parent


def emit(data: dict) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def fail(message: str, code: int = 1, **extra):
    payload = {"ok": False, "error": message}
    payload.update(extra)
    emit(payload)
    raise SystemExit(code)


# --------------------------------------------------------------------------- 解析书籍


def _id_from_url(text: str) -> str | None:
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"}:
        return None
    if parsed.path:
        parts = [p for p in parsed.path.split("/") if p]
        for marker in ("reader", "bookDetail", "book-detail"):
            if marker in parts:
                index = parts.index(marker)
                if index + 1 < len(parts):
                    return parts[index + 1]
    query = parse_qs(parsed.query)
    if query.get("v"):
        return query["v"][0]
    return None


def _looks_like_id(text: str) -> bool:
    return bool(re.fullmatch(r"[0-9A-Za-z]{6,64}", text)) and not CJK.search(text)


def gateway(api_name: str, **params):
    key = os.environ.get("WEREAD_API_KEY", "").strip()
    if not key:
        fail(
            "未设置 WEREAD_API_KEY，无法按书名解析书籍 ID。"
            "请让用户提供阅读器链接（https://weread.qq.com/web/reader/<ID>）"
            "或直接提供书籍 ID。"
        )
    body = {"api_name": api_name, "skill_version": SKILL_VERSION}
    body.update(params)
    request = urllib.request.Request(
        GATEWAY,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        fail(f"书籍检索接口返回 HTTP {error.code}", api=api_name)
    except (urllib.error.URLError, TimeoutError) as error:
        fail(f"书籍检索接口不可用：{error}", api=api_name)


def search_books(keyword: str, count: int = 5) -> list[dict]:
    data = gateway("/store/search", keyword=keyword, count=count)
    results = []
    for group in data.get("results", []):
        for entry in group.get("books", []):
            info = entry.get("bookInfo") or {}
            link = info.get("readerLink") or ""
            book_id = _id_from_url(link) or info.get("bookId") or ""
            if not book_id:
                continue
            rating = info.get("newRating") or 0
            results.append(
                {
                    "book_id": book_id,
                    "api_book_id": info.get("bookId"),
                    "title": info.get("title"),
                    "author": info.get("author") or "",
                    "rating": round(rating / 10, 1) if rating else None,
                    "rating_count": info.get("newRatingCount") or 0,
                    "reader_url": link,
                    "kind": group.get("title"),
                }
            )
    return results


def resolve(query: str) -> dict:
    """把任意输入解析成阅读器 slug。返回 {"book_id", "title", "source", "candidates"}。"""
    text = (query or "").strip()
    if not text:
        fail("请提供书名、阅读器链接或书籍 ID")

    from_url = _id_from_url(text) if text.lower().startswith("http") else None
    if from_url:
        return {"book_id": from_url, "title": None, "source": "url", "candidates": []}
    if _looks_like_id(text):
        return {"book_id": text, "title": None, "source": "id", "candidates": []}

    candidates = search_books(text)
    if not candidates:
        fail(f"没有搜到《{text}》，请换一个关键词或直接提供阅读器链接")
    best = candidates[0]
    return {
        "book_id": best["book_id"],
        "title": best["title"],
        "author": best["author"],
        "source": "search",
        "candidates": candidates,
    }


# --------------------------------------------------------------------------- 执行原 CLI


def uv_command() -> list[str]:
    if not shutil.which("uv"):
        fail("未找到 uv，请先安装 https://docs.astral.sh/uv/getting-started/installation/")
    home = project_dir()
    if not (home / "pyproject.toml").is_file():
        fail(
            f"找不到 weread-exporter 项目：{home}。"
            "请设置环境变量 WEREAD_EXPORTER_HOME 指向项目目录。"
        )
    return ["uv", "run", "--project", str(home)]


def base_command() -> list[str]:
    return uv_command() + ["weread-exporter"]


BROWSER_CANDIDATES = {
    "chrome": [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ],
    "msedge": [
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/usr/bin/microsoft-edge",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ],
}
_CHANNEL: dict = {}


def detect_channel() -> str | None:
    """内置 Chromium 缺失时回退到系统 Chrome/Edge，避免升级 Playwright 后直接崩溃。"""
    if "value" in _CHANNEL:
        return _CHANNEL["value"]
    _CHANNEL["value"] = None
    probe = subprocess.run(  # noqa: S603
        uv_command()
        + [
            "python",
            "-c",
            "from playwright.sync_api import sync_playwright as s\n"
            "with s() as p: print(p.chromium.executable_path)",
        ],
        cwd=str(project_dir()),
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    bundled = probe.stdout.strip().splitlines()[-1] if probe.stdout.strip() else ""
    if bundled and Path(bundled).exists():
        return None
    for channel, candidates in BROWSER_CANDIDATES.items():
        if any(Path(path).exists() for path in candidates):
            _CHANNEL["value"] = channel
            return channel
    return None


def collect_files(directory: Path, book_id: str) -> list[dict]:
    output = []
    if not directory.is_dir():
        return output
    for path in sorted(directory.iterdir()):
        if path.suffix.lower() in {".epub", ".pdf", ".md", ".txt"} and path.is_file():
            suffix = path.suffix.lstrip(".").lower()
            output.append(
                {
                    "path": str(path),
                    "format": "markdown" if suffix == "md" else suffix,
                    "size": path.stat().st_size,
                }
            )
    return output


def book_directory(output_root: Path, book_id: str) -> Path | None:
    matches = sorted(
        (p for p in output_root.glob(f"*_{book_id}") if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return matches[0] if matches else None


def run_command(command: list[str], job_file: Path | None, meta: dict) -> dict:
    home = project_dir()
    log_path = job_file.with_suffix(".log") if job_file else None
    started = time.time()
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
    log_handle = log_path.open("w", encoding="utf-8") if log_path else None
    state = dict(meta)
    state.update(
        {"status": "running", "started": started, "log": str(log_path) if log_path else None}
    )

    def save():
        if job_file:
            job_file.parent.mkdir(parents=True, exist_ok=True)
            temp = job_file.with_suffix(".tmp")
            temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(job_file)

    save()
    try:
        process = subprocess.Popen(  # noqa: S603
            command,
            cwd=str(home),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        assert process.stdout is not None
        tail = []
        for line in process.stdout:
            sys.stderr.write(line)
            sys.stderr.flush()
            if log_handle:
                log_handle.write(line)
            tail.append(line.rstrip())
            if len(tail) > 40:
                tail.pop(0)
        code = process.wait()
    finally:
        if log_handle:
            log_handle.close()

    state.update(
        {
            "status": "done" if code == 0 else "failed",
            "exit_code": code,
            "finished": time.time(),
            "duration": round(time.time() - started, 1),
        }
    )
    if code != 0:
        state["error"] = next((line for line in reversed(tail) if line.strip()), "命令执行失败")
    save()
    return state


def job_path(output_root: Path, book_id: str) -> Path:
    return output_root / ".jobs" / f"{book_id}-{int(time.time())}.json"


# --------------------------------------------------------------------------- 子命令


def command_resolve(args) -> None:
    result = resolve(args.query)
    result["ok"] = True
    if args.raw:
        emit(result)
        return
    simplified = {
        "ok": True,
        "book_id": result["book_id"],
        "title": result.get("title"),
        "source": result["source"],
        "candidates": [
            {
                "title": c["title"],
                "author": c["author"],
                "rating": c["rating"],
                "book_id": c["book_id"],
            }
            for c in result.get("candidates", [])[:5]
        ],
    }
    emit(simplified)


def command_export(args) -> None:
    resolved = resolve(args.target)
    book_id = resolved["book_id"]
    output_root = (
        Path(args.output).expanduser().resolve() if args.output else project_dir() / "output"
    )
    output_root.mkdir(parents=True, exist_ok=True)

    command = base_command() + ["download", book_id]
    formats = []
    for value in args.format:
        formats.extend(part.strip() for part in value.split(",") if part.strip())
    for value in formats:
        if value not in FORMATS:
            fail(f"不支持的导出格式：{value}（可选 {', '.join(FORMATS)}）")
        command += ["-f", value]
    if args.all:
        command.append("--all")
    for chapter in args.chapter:
        command += ["-c", chapter]
    command += ["-o", str(output_root)]
    command.append("--cache" if args.cache else "--no-cache")
    command.append("--headless" if args.headless else "--headed")
    if args.delay is not None:
        command += ["--delay", str(args.delay)]
    if args.retries is not None:
        command += ["--retries", str(args.retries)]
    if args.pdf_font:
        command += ["--pdf-font", str(Path(args.pdf_font).expanduser())]
    if args.config:
        command += ["--config", str(Path(args.config).expanduser())]
    channel = args.channel or detect_channel()
    if channel:
        command += ["--channel", channel]
        if not args.channel:
            print(f"内置 Chromium 不可用，改用系统浏览器：{channel}", file=sys.stderr)

    job_file = Path(args.job_file).expanduser() if args.job_file else job_path(output_root, book_id)
    meta = {
        "book_id": book_id,
        "title": resolved.get("title"),
        "output": str(output_root),
        "formats": formats,
        "command": command,
    }
    if args.dry_run:
        emit({"ok": True, "dry_run": True, **meta, "job": str(job_file)})
        return

    state = run_command(command, job_file, meta)
    directory = book_directory(output_root, book_id)
    files = collect_files(directory, book_id) if directory else []
    emit(
        {
            "ok": state["status"] == "done",
            "book_id": book_id,
            "title": resolved.get("title"),
            "directory": str(directory) if directory else None,
            "files": files,
            "job": str(job_file),
            "log": state.get("log"),
            "duration": state.get("duration"),
            "error": state.get("error"),
        }
    )
    raise SystemExit(0 if state["status"] == "done" else 1)


def command_offline(args) -> None:
    source = Path(args.source).expanduser()
    if not source.exists():
        fail(f"找不到缓存：{source}")
    command = base_command() + ["export", str(source)]
    formats = []
    for value in args.format:
        formats.extend(part.strip() for part in value.split(",") if part.strip())
    if not formats:
        fail("离线导出需要至少一个 --format（epub/pdf/markdown/txt）")
    for value in formats:
        command += ["-f", value]
    if args.output:
        target_output = Path(args.output).expanduser().resolve()
        target_output.mkdir(parents=True, exist_ok=True)
        command += ["-o", str(target_output)]
    if args.pdf_font:
        command += ["--pdf-font", str(Path(args.pdf_font).expanduser())]
    if args.dry_run:
        emit({"ok": True, "dry_run": True, "command": command})
        return

    job_file = Path(args.job_file).expanduser() if args.job_file else None
    state = run_command(command, job_file, {"source": str(source), "offline": True})
    target = (
        Path(args.output).expanduser()
        if args.output
        else (source if source.is_dir() else source.parent)
    )
    emit(
        {
            "ok": state["status"] == "done",
            "source": str(source),
            "directory": str(target),
            "files": collect_files(target, ""),
            "log": state.get("log"),
            "duration": state.get("duration"),
            "error": state.get("error"),
        }
    )
    raise SystemExit(0 if state["status"] == "done" else 1)


LOGIN_SCRIPT = r"""
import asyncio, os, sys

from weread_exporter.browser import browser_session
from weread_exporter.models import Config

SITE = "https://weread.qq.com"
wait = float(os.environ.get("WRE_WAIT", "0"))
channel = os.environ.get("WRE_CHANNEL") or None
profile = os.environ.get("WRE_PROFILE") or None


async def main():
    settings = Config()
    settings.browser.headless = False
    if channel:
        settings.browser.channel = channel
    if profile:
        from pathlib import Path

        settings.browser.user_data_dir = Path(profile)
    async with browser_session(settings.browser) as context:
        page = context.pages[0] if context.pages else await context.new_page()
        try:
            await page.goto(SITE, wait_until="domcontentloaded")
        except Exception as error:
            print("LOGIN_NAV_FAILED %s" % error, flush=True)
            return 2
        print("LOGIN_BROWSER_READY", flush=True)
        print("请在打开的浏览器窗口中扫码登录微信读书……", flush=True)
        deadline = asyncio.get_running_loop().time() + wait
        while asyncio.get_running_loop().time() < deadline:
            try:
                if await page.locator(".wr_avatar").first.count():
                    await asyncio.sleep(2)
                    print("LOGIN_OK", flush=True)
                    return 0
            except Exception:
                pass
            await asyncio.sleep(1)
        print("LOGIN_TIMEOUT", flush=True)
        return 1


sys.exit(asyncio.run(main()))
"""


def command_login(args) -> None:
    home = project_dir()
    if args.wait:
        environment = os.environ.copy()
        environment.update(
            {
                "WRE_WAIT": str(args.wait),
                "WRE_CHANNEL": args.channel or detect_channel() or "",
                "WRE_PROFILE": str(Path(args.user_data_dir).expanduser())
                if args.user_data_dir
                else "",
            }
        )
        command = uv_command() + ["python", "-c", LOGIN_SCRIPT]
        print(
            f"正在打开浏览器，请在 {int(args.wait)} 秒内完成扫码登录……",
            file=sys.stderr,
        )
        result = subprocess.run(  # noqa: S603
            command, cwd=str(home), env=environment, check=False
        )
        emit(
            {
                "ok": result.returncode == 0,
                "exit_code": result.returncode,
                "message": "登录态已保存"
                if result.returncode == 0
                else "登录未完成：超时或浏览器启动失败",
            }
        )
        raise SystemExit(result.returncode)

    command = base_command() + ["login"]
    channel = args.channel or detect_channel()
    if channel:
        command += ["--channel", channel]
    if args.config:
        command += ["--config", str(Path(args.config).expanduser())]
    print(
        "即将打开浏览器，请在窗口中扫码登录，登录成功后回到终端按回车。",
        file=sys.stderr,
    )
    result = subprocess.run(command, cwd=str(home), check=False)  # noqa: S603
    emit({"ok": result.returncode == 0, "exit_code": result.returncode})
    raise SystemExit(result.returncode)


def command_status(args) -> None:
    if args.job:
        path = Path(args.job).expanduser()
        if not path.is_file():
            fail(f"找不到任务文件：{path}")
        emit({"ok": True, **json.loads(path.read_text(encoding="utf-8"))})
        return
    root = Path(args.output).expanduser() if args.output else project_dir() / "output"
    jobs = sorted((root / ".jobs").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    emit(
        {
            "ok": True,
            "jobs": [json.loads(path.read_text(encoding="utf-8")) for path in jobs[:10]],
        }
    )


def command_doctor(args) -> None:
    home = project_dir()
    report = {"ok": True, "project": str(home), "checks": []}

    def check(name, passed, detail=""):
        report["checks"].append({"name": name, "passed": bool(passed), "detail": detail})
        if not passed:
            report["ok"] = False

    uv = shutil.which("uv")
    check("uv 可用", bool(uv), uv or "未安装 uv")
    check("项目目录", (home / "pyproject.toml").is_file(), str(home))
    venv = home / ".venv"
    check(
        "虚拟环境",
        (venv / "bin" / "python").is_file() or (venv / "Scripts" / "python.exe").is_file(),
    )
    browsers = Path.home() / "Library" / "Caches" / "ms-playwright"
    check(
        "Playwright 浏览器",
        browsers.is_dir() and any(browsers.iterdir()),
        str(browsers),
    )
    profile = home / "data" / "user-data"
    check("登录态目录", profile.is_dir(), str(profile))
    check("WEREAD_API_KEY", bool(os.environ.get("WEREAD_API_KEY")), "用于按书名解析书籍 ID")

    if (venv / "bin" / "python").is_file():
        version = subprocess.run(  # noqa: S603
            [
                str(venv / "bin" / "python"),
                "-c",
                "import playwright, reportlab, ebooklib; print('ok')",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        check("导出依赖", version.stdout.strip() == "ok", version.stderr.strip()[:200])
    emit(report)


# --------------------------------------------------------------------------- 入口


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wr_export",
        description="微信读书书籍导出（wasread-exporter 技能入口）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    resolve_parser = sub.add_parser("resolve", help="解析书名/链接/ID")
    resolve_parser.add_argument("query")
    resolve_parser.add_argument("--raw", action="store_true", help="输出完整候选列表")
    resolve_parser.set_defaults(func=command_resolve)

    export_parser = sub.add_parser("export", help="下载并导出整本书")
    export_parser.add_argument("target", help="书名、阅读器链接或书籍 ID")
    export_parser.add_argument(
        "-f",
        "--format",
        action="append",
        default=[],
        help="epub/pdf/markdown/txt，可重复或逗号分隔",
    )
    export_parser.add_argument("-a", "--all", action="store_true", help="导出全书章节")
    export_parser.add_argument(
        "-c", "--chapter", action="append", default=[], help="章节名，可重复；用 ... 表示范围"
    )
    export_parser.add_argument("-o", "--output", help="输出目录，默认项目 output/")
    export_parser.add_argument(
        "--no-cache", dest="cache", action="store_false", help="不复用章节缓存"
    )
    export_parser.add_argument(
        "--headless",
        dest="headless",
        action="store_true",
        default=True,
        help="无界面运行（需已登录）",
    )
    export_parser.add_argument(
        "--headed", dest="headless", action="store_false", help="显示浏览器窗口"
    )
    export_parser.add_argument("--delay", type=float, help="章节间隔秒数")
    export_parser.add_argument("--retries", type=int, help="失败重试次数")
    export_parser.add_argument("--pdf-font", help="PDF 中文字体 TTF/TTC")
    export_parser.add_argument("--config", help="配置文件路径")
    export_parser.add_argument(
        "--channel", choices=["chrome", "msedge", "chromium"], help="使用已安装的浏览器"
    )
    export_parser.add_argument("--job-file", help="任务状态文件路径")
    export_parser.add_argument("--dry-run", action="store_true", help="只打印将执行的命令")
    export_parser.set_defaults(func=command_export)

    offline_parser = sub.add_parser("offline", help="从 book.json 离线转换")
    offline_parser.add_argument("source", help="book.json 或书籍目录")
    offline_parser.add_argument("-f", "--format", action="append", default=[], help="目标格式")
    offline_parser.add_argument("-o", "--output", help="输出目录，默认与缓存同目录")
    offline_parser.add_argument("--pdf-font", help="PDF 中文字体")
    offline_parser.add_argument("--job-file", help="任务状态文件路径")
    offline_parser.add_argument("--dry-run", action="store_true")
    offline_parser.set_defaults(func=command_offline)

    login_parser = sub.add_parser("login", help="扫码登录并保存登录态")
    login_parser.add_argument("--channel", choices=["chrome", "msedge", "chromium"])
    login_parser.add_argument("--config")
    login_parser.add_argument(
        "--wait",
        type=float,
        default=0,
        help="非交互模式：打开浏览器后轮询登录态，最多等待 N 秒（0 表示用原交互式 CLI）",
    )
    login_parser.add_argument("--user-data-dir", help="登录态保存目录，默认 data/user-data")
    login_parser.set_defaults(func=command_login)

    status_parser = sub.add_parser("status", help="查看任务进度")
    status_parser.add_argument("--job", help="任务文件")
    status_parser.add_argument("--output", help="输出根目录")
    status_parser.set_defaults(func=command_status)

    doctor_parser = sub.add_parser("doctor", help="环境自检")
    doctor_parser.set_defaults(func=command_doctor)

    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
