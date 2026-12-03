#!/usr/bin/env bash
set -euo pipefail
umask 077

LIVE_DIR="$HOME/VSC_guide/marketplace/ipt-bmc-marketplace-live"
IASI_DIR="$HOME/.copilot/installed-plugins/iasiv5-marketplace/iasi"
WORKSPACE="$HOME"
MODE="${1:-install}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
COMPAT_PATCH="$SCRIPT_DIR/marketplace-local.patch"
LOG="/tmp/AI_terminal/$(date +%Y%m%d).log"
case "$MODE" in install|update) ;; *) printf 'Usage: %s [install|update]\n' "$0" >&2; exit 2 ;; esac
mkdir -p "$(dirname "$LOG")" "$(dirname "$LIVE_DIR")"
note() { printf '%s\n' "$1"; printf '%s\n' "$1" >> "$LOG"; }
note "$(date +%d/%m/%Y\ %H:%M.%S) $HOME/VSC_guide/scripts 目的：copilot 双市场同步宏（$MODE）"

STAGE="$(mktemp -d "$(dirname "$LIVE_DIR")/.sync-candidate.XXXXXX")"
NEXT="$STAGE/bmc-next"
IASI_SAVED=0
BMC_SAVED=0
BMC_INSTALLED=0
PREVIOUS=""
finish() {
  local status=$?
  trap - EXIT INT TERM
  if [[ "$status" -ne 0 ]]; then
    if [[ "$BMC_SAVED" -eq 1 ]]; then
      if [[ -e "$LIVE_DIR" ]]; then mv "$LIVE_DIR" "$STAGE/bmc-rejected"; fi
      mv "$PREVIOUS/bmc" "$LIVE_DIR"
    elif [[ "$BMC_INSTALLED" -eq 1 && -e "$LIVE_DIR" ]]; then
      mv "$LIVE_DIR" "$STAGE/bmc-rejected"
    fi
    if [[ "$IASI_SAVED" -eq 1 ]]; then
      if [[ -e "$IASI_DIR" ]]; then mv "$IASI_DIR" "$STAGE/iasi-rejected"; fi
      mv "$PREVIOUS/iasi" "$IASI_DIR"
    fi
    note "同步失败，继续使用更新前的市场版本；未恢复任何退役本地技能"
    note "退出码：$status"
  fi
  rm -rf "$STAGE"
  if [[ -n "$PREVIOUS" ]]; then rmdir "$PREVIOUS" 2>/dev/null || true; fi
  exit "$status"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ "$MODE" == install && -d "$LIVE_DIR/.git" ]]; then
  cp -a "$LIVE_DIR" "$NEXT"
else
  PASS_MD="$HOME/.github/skills/skill-debug-p9000ag7/resources/pass.md"
  [[ -f "$PASS_MD" ]] || { note "停止：未找到访问台账"; exit 1; }
  cell="$(awk -F'|' 'tolower($2) ~ /^[ \t]*gitlab[ \t]*$/ {gsub(/^[ \t]+|[ \t]+$/, "", $4); print $4; exit}' "$PASS_MD")"
  [[ "$cell" == */* && -n "${cell%%/*}" && -n "${cell#*/}" ]] || { note "停止：台账中未解析到有效 Gitlab 账密"; exit 1; }
  export CUSER="${cell%%/*}" CPASS="${cell#*/}"
  printf '%s\n' '#!/bin/sh' 'case "$1" in Username*) printf "%s\n" "$CUSER" ;; *) printf "%s\n" "$CPASS" ;; esac' > "$STAGE/askpass"
  chmod 700 "$STAGE/askpass"
  export GIT_ASKPASS="$STAGE/askpass" GIT_TERMINAL_PROMPT=0 GIT_EDITOR=:
  git -c http.sslVerify=false clone -q --depth 1 \
    https://192.0.2.2:28443/IEC/copilot/ipt-bmc-marketplace.git "$NEXT"
fi

mkdir -p "$HOME/.local/share/copilot-market-versions"
PREVIOUS="$(mktemp -d "$HOME/.local/share/copilot-market-versions/previous.XXXXXX")"
if [[ -d "$IASI_DIR" ]]; then
  cp -a "$IASI_DIR" "$PREVIOUS/iasi"
  IASI_SAVED=1
fi
if [[ "$MODE" == update && -d "$IASI_DIR" ]]; then
  copilot plugin update iasi 2>&1 | tee -a "$LOG"
elif [[ ! -d "$IASI_DIR" ]]; then
  copilot plugin install iasi@iasiv5-marketplace 2>&1 | tee -a "$LOG"
fi

python3 "$SCRIPT_DIR/marketplace_dedup.py" --scope marketplaces --apply \
  --workspace "$WORKSPACE" --extra-plugins-root "$NEXT" \
  --quarantine-root "$STAGE/candidate-duplicates" 2>&1 | tee -a "$LOG"
if git -C "$NEXT" apply --check "$COMPAT_PATCH" 2>/dev/null; then
  git -C "$NEXT" apply "$COMPAT_PATCH"
elif ! git -C "$NEXT" apply --reverse --check "$COMPAT_PATCH" 2>/dev/null; then
  note "停止：候选版本与本地兼容补丁不匹配"
  exit 1
fi
python3 - "$NEXT/plugins/ipt-bmc" "$IASI_DIR" <<'PY'
import json
import sys
from pathlib import Path
for directory, expected in zip(sys.argv[1:], ("ipt-bmc", "iasi")):
    root = Path(directory)
    metadata = json.loads((root / ".github/plugin/plugin.json").read_text())
    if metadata.get("name") != expected or not metadata.get("version"):
        raise SystemExit("candidate plugin metadata invalid")
    if not list((root / "skills").glob("*/SKILL.md")):
        raise SystemExit("candidate plugin has no skills")
PY

if [[ -e "$LIVE_DIR" ]]; then
  mv "$LIVE_DIR" "$PREVIOUS/bmc"
  BMC_SAVED=1
fi
mv "$NEXT" "$LIVE_DIR"
BMC_INSTALLED=1
if ! copilot plugin marketplace list | grep -q 'ipt-bmc-marketplace (Local'; then
  copilot plugin marketplace add "$LIVE_DIR" 2>&1 | tee -a "$LOG"
fi
copilot plugin install ipt-bmc@ipt-bmc-marketplace 2>&1 | tee -a "$LOG"
python3 "$SCRIPT_DIR/marketplace_dedup.py" --link-marketplaces --apply \
  --workspace "$WORKSPACE" --extra-plugins-root "$LIVE_DIR"
note "同步完成：候选版本已检查并切换；市场原文入口保留，未恢复退役本地技能"
note "上一版市场文件保留于：$PREVIOUS"
