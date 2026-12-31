#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "$#" -ne 1 ]; then
    echo "按当前助手选择安装位置。用法：sh setup.sh codex|claude|qoder|workbuddy" >&2
    exit 2
fi
case "$1" in
    codex) skills="${CODEX_HOME:-$HOME/.codex}/skills" ;;
    claude) skills="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills" ;;
    qoder) skills="$HOME/.qoder/skills" ;;
    workbuddy) skills="$HOME/.WorkBuddy/skills" ;;
    *) echo "请选择 codex、claude、qoder 或 workbuddy。" >&2; exit 2 ;;
esac
if [ "$(uname -sm)" != "Darwin arm64" ]; then
    echo "当前版本需要 Apple 芯片 Mac，请在原生 macOS 终端中安装。" >&2
    exit 1
fi

target="$skills/agent-voice"
if [ -e "$target" ] && ! grep -q '^name: agent-voice$' "$target/SKILL.md"; then
    echo "已有同名目录，请先检查 $target，未覆盖任何文件。" >&2
    exit 1
fi
base="$HOME/.local/share/agent-voice"
mkdir -p "$base/bin"
export PATH="$base/bin:$PATH"
if ! command -v uv >/dev/null; then
    echo "正在下载配音工具专用的 uv。"
    archive="$base/uv-aarch64-apple-darwin.tar.gz"
    curl -fLsS -o "$archive" https://github.com/astral-sh/uv/releases/download/0.11.29/uv-aarch64-apple-darwin.tar.gz
    echo "61c04acc52a33ef0f331e494bdfbedcdb6c26c6970c022ed3699e5860f8930e3  $archive" | shasum -a 256 -c -
    tar -xzf "$archive" -C "$base/bin" --strip-components 1 uv-aarch64-apple-darwin/uv
fi
python="$base/.venv/bin/python"
if [ ! -x "$python" ]; then uv venv --python 3.10 "$base/.venv"; fi
uv pip install --python "$python" -r requirements.txt
"$python" install.py "$base" "$target"
