#!/usr/bin/env bash
# 把本项目作为技能安装到 WorkBuddy 用户级技能目录。
#
#   bash scripts/install.sh                # 默认软链：与仓库共用代码、venv 和登录态
#   bash scripts/install.sh --copy         # 复制独立副本：自带运行时，需重新登录
#   bash scripts/install.sh --link /path   # 指定目标目录
set -euo pipefail

SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="link"
TARGET=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --link) MODE="link"; shift ;;
    --copy) MODE="copy"; shift ;;
    -h|--help) sed -n '2,7p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) TARGET="$1"; shift ;;
  esac
done

TARGET="${TARGET:-$HOME/.workbuddy/skills/weread-book-exporter}"

# 已有安装先挪走，避免覆盖用户数据
if [[ -e "$TARGET" || -L "$TARGET" ]]; then
  BACKUP="${TARGET}.bak.$(date +%Y%m%d%H%M%S)"
  mv "$TARGET" "$BACKUP"
  echo "已备份原安装：$BACKUP"
fi

mkdir -p "$(dirname "$TARGET")"

if [[ "$MODE" == "link" ]]; then
  ln -s "$SOURCE" "$TARGET"
  echo "已软链：$TARGET -> $SOURCE"
  echo "后续改仓库代码即时生效，无需重装。"
else
  mkdir -p "$TARGET"
  rsync -a \
    --exclude '__pycache__' \
    --exclude '.DS_Store' \
    --exclude '.venv' \
    --exclude 'data' \
    --exclude 'output' \
    --exclude 'tests' \
    --exclude '.git' \
    --exclude '.pytest_cache' \
    --exclude '.ruff_cache' \
    --exclude '.pytest-tmp' \
    "$SOURCE"/ "$TARGET"/
  echo "已复制到：$TARGET"
  echo "首次使用需初始化运行时："
  echo "  cd \"$TARGET\" && uv sync && uv run playwright install chromium"
  echo "  然后 python3 scripts/wr_export.py login 扫码（登录态独立于仓库）"
fi

echo
echo "自检：python3 \"$TARGET/scripts/wr_export.py\" doctor"