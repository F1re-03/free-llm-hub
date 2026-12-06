#!/usr/bin/env bash
# Feishu bridge guard for Kk: run every 60s from a hook/cron.
# Silent when the bridge is alive; relaunches it via run.sh when dead.
if pgrep -f "feishu-bridge/bridge.py" >/dev/null 2>&1; then
  exit 0
fi
nohup "$HOME/.feishu-bridge/run.sh" >/dev/null 2>&1 &
exit 0
