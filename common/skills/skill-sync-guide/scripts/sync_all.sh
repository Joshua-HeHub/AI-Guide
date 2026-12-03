#!/usr/bin/env bash
set -euo pipefail

SCRIPTS="$HOME/VSC_guide/scripts"
MODE="${1:-report}"

printf '%s\n' "Joshua 定制由 common/ 维护；独立仓库同步待地址确认。旧 Gerrit 同步已停用。"
case "$MODE" in
	check)
		bash -n "$SCRIPTS/copilot-marketplace-sync.sh"
		bash -n "${BASH_SOURCE[0]}"
		PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
			-s "$SCRIPTS" -p 'test_marketplace_dedup.py' -v
		;;
	report)
		python3 "$SCRIPTS/marketplace_dedup.py" --scope marketplaces \
			--workspace "$HOME" \
			--extra-plugins-root "$HOME/VSC_guide/marketplace/ipt-bmc-marketplace-live"
		;;
	install|update)
		bash "$SCRIPTS/copilot-marketplace-sync.sh" "$MODE"
		;;
	*)
		printf 'Usage: %s [report|check|install|update]\n' "$0" >&2
		exit 2
		;;
esac
