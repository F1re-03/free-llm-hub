#!/usr/bin/env bash
# Feishu bridge launcher for Kk: decrypts the App Secret from the local
# encrypted store (~/.feishu-bridge, never synced, never in the workspace)
# into the process environment only, then execs the bridge.
# Replace the App ID below with Kk's Feishu app ID once Peter provides it.
set -euo pipefail
export FEISHU_APP_ID=cli_REPLACE_WITH_KK_APP_ID
export FEISHU_WS_USE_PROXY=1
FEISHU_APP_SECRET="$(openssl enc -d -aes-256-cbc -pbkdf2 -pass file:"$HOME/.feishu-bridge/key" -in "$HOME/.feishu-bridge/secret.enc")"
export FEISHU_APP_SECRET
cd "$HOME/workspace/feishu-bridge"
exec .venv/bin/python bridge.py >> bridge.log 2>&1
