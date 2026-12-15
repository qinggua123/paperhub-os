#!/usr/bin/env bash
# 安装并启用 PaperHub OS 自动采集 systemd timer（默认每 6 小时）。
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_DIR="/etc/systemd/system"

command -v systemctl >/dev/null 2>&1 || { echo "systemctl not found" >&2; exit 1; }
[[ -f "$ROOT/deploy/systemd/paperhub-autocollect.service" ]] || { echo "missing unit template" >&2; exit 1; }

sed "s#@ROOT@#$ROOT#g" "$ROOT/deploy/systemd/paperhub-autocollect.service" > "$UNIT_DIR/paperhub-autocollect.service"
cp "$ROOT/deploy/systemd/paperhub-autocollect.timer" "$UNIT_DIR/paperhub-autocollect.timer"
systemctl daemon-reload
systemctl enable --now paperhub-autocollect.timer
systemctl list-timers --all | grep -E 'paperhub|NEXT' || true
echo "auto collect timer installed (every 6h). Trigger a run: systemctl start paperhub-autocollect.service"
