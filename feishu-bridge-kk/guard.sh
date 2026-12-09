#!/usr/bin/env bash
# Feishu bridge guard for Kk: run every 60s from a hook/cron.
# - Relaunches the bridge via ~/.feishu-bridge/run.sh when it is dead.
# - Enforces a single bridge instance (multiple ws clients for one app kick
#   each other and drop @ mentions).
# - Log watchdog: if bridge.log shows a disconnect newer than the last
#   successful connect for more than 120s, restart the live-but-stuck
#   process instead of trusting pgrep alone.
# Silent when healthy. The pgrep pattern must match run.sh's real command
# line (".venv/bin/python bridge.py"), so use "python bridge[.]py" (the
# bracket form matches the same command line but cannot self-match a
# parent shell whose argv contains the pattern) — do NOT use
# "feishu-bridge/bridge.py", which never matches and would relaunch a
# new bridge every minute.
set -u

BRIDGE_LOG="$HOME/workspace/feishu-bridge/bridge.log"
STATE_FILE="$HOME/.feishu-bridge/watchdog-last-restart"
GUARD_LOG="$HOME/.feishu-bridge/guard.log"
NOW="$(date +%s)"

mkdir -p "$(dirname "$STATE_FILE")"

record_restart() {
  printf '%s\n' "$NOW" > "$STATE_FILE"
  printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" >> "$GUARD_LOG" 2>/dev/null || true
}

last_restart_epoch() {
  local v
  v="$(cat "$STATE_FILE" 2>/dev/null || echo 0)"
  case "$v" in
    ''|*[!0-9]*) echo 0 ;;
    *) echo "$v" ;;
  esac
}

relaunch() {
  nohup "$HOME/.feishu-bridge/run.sh" >/dev/null 2>&1 &
  record_restart "$1"
  exit 0
}

kill_pids() {
  if (($# == 0)); then
    return 0
  fi
  kill "$@" >/dev/null 2>&1 || true
  sleep 2
  local -a left=()
  mapfile -t left < <(pgrep -f "python bridge[.]py" || true)
  if ((${#left[@]} > 0)); then
    kill -9 "${left[@]}" >/dev/null 2>&1 || true
    sleep 1
  fi
}

last_event_epoch() {
  local pattern="$1" line ts
  [[ -f "$BRIDGE_LOG" ]] || { echo 0; return; }
  line="$(tail -n 2000 "$BRIDGE_LOG" 2>/dev/null | grep -E "$pattern" | tail -n 1 || true)"
  [[ -n "$line" ]] || { echo 0; return; }
  ts="$(printf '%s' "$line" | sed -n 's/.*\[\([0-9]\{4\}-[0-9]\{2\}-[0-9]\{2\} [0-9]\{2\}:[0-9]\{2\}:[0-9]\{2\}\).*/\1/p')"
  [[ -n "$ts" ]] || { echo 0; return; }
  date -d "$ts" +%s 2>/dev/null || echo 0
}

pid_age_seconds() {
  local pid="$1" started start_epoch
  started="$(ps -o lstart= -p "$pid" 2>/dev/null | sed 's/^ *//;s/ *$//' || true)"
  [[ -n "$started" ]] || { echo 999999; return; }
  start_epoch="$(date -d "$started" +%s 2>/dev/null || echo 0)"
  if (( start_epoch > 0 && NOW >= start_epoch )); then
    echo $((NOW - start_epoch))
  else
    echo 999999
  fi
}

mapfile -t PIDS < <(pgrep -f "python bridge[.]py" || true)
LAST_RESTART="$(last_restart_epoch)"
COOLDOWN_OK=1
if (( NOW - LAST_RESTART <= 300 )); then
  COOLDOWN_OK=0
fi

if ((${#PIDS[@]} == 0)); then
  relaunch "bridge-relaunched"
fi

if ((${#PIDS[@]} > 1)); then
  if (( COOLDOWN_OK == 1 )); then
    kill_pids "${PIDS[@]}"
    relaunch "bridge-multi-relaunched"
  fi
  exit 0
fi

AGE="$(pid_age_seconds "${PIDS[0]}")"
if (( AGE <= 180 )); then
  exit 0
fi

CONN_EPOCH="$(last_event_epoch 'connected to wss')"
BAD_EPOCH="$(last_event_epoch 'receive message loop exit|disconnected to wss|connect failed')"
if (( BAD_EPOCH > CONN_EPOCH && NOW - BAD_EPOCH > 120 && COOLDOWN_OK == 1 )); then
  kill_pids "${PIDS[@]}"
  relaunch "bridge-watchdog-relaunched"
fi

exit 0
