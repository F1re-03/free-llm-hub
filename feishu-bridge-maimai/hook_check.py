#!/usr/bin/env python3
"""Feishu inbox filter for the patrol hook.

Reads the bridge inbox, drops already-processed message_ids, and decides
which new messages qualify for waking Muse:
  - p2p (single chat with the bot): always qualifies.
  - group: qualifies only when the bot is @-mentioned. The bot's open_id is
    learned from the first mention whose display name is 缪斯 and persisted
    in the hook state dir; before it is known, a mention named 缪斯 counts.
  - messages sent by the bot itself never qualify.
All scanned message_ids are marked processed (mentioned or not), so group
chatter that is not for the bot is heard once and never re-triggers.
Prints one JSON line: {"wake": bool, "items": [...]}.
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
INBOX = os.path.join(BASE, "inbox.jsonl")
STATE_DIR = os.path.expanduser("~/hooks/state/feishu-inbox-watch")
PROCESSED = os.path.join(STATE_DIR, "processed-ids.txt")
BOT_ID_FILE = os.path.join(STATE_DIR, "bot-open-id.txt")
DRY = os.environ.get("HATCH_HOOK_DRY_RUN") == "1"
BOT_NAME = "缪斯"


def load_lines(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [ln.strip() for ln in f if ln.strip()]


def main():
    processed = set(load_lines(PROCESSED))
    bot_open_id = None
    if os.path.exists(BOT_ID_FILE):
        bot_open_id = load_lines(BOT_ID_FILE)[0] if load_lines(BOT_ID_FILE) else None

    records = []
    if os.path.exists(INBOX):
        with open(INBOX, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except Exception:
                    continue

    new = [r for r in records if r.get("message_id") and r["message_id"] not in processed]
    items = []
    learned_bot_id = bot_open_id
    for r in new:
        mentions = r.get("mentions") or []
        # learn the bot's open_id from a mention that names it
        for m in mentions:
            if m.get("name") == BOT_NAME and m.get("open_id"):
                learned_bot_id = m["open_id"]
        if bot_open_id and r.get("sender_open_id") == bot_open_id and r.get("sender_type") == "app":
            continue  # my own message echoed back
        chat_type = r.get("chat_type")
        qualifies = False
        if chat_type == "p2p":
            qualifies = True
        elif chat_type == "group":
            for m in mentions:
                if bot_open_id and m.get("open_id") == bot_open_id:
                    qualifies = True
                elif not bot_open_id and m.get("name") == BOT_NAME:
                    qualifies = True
        if qualifies:
            items.append(
                {
                    "message_id": r.get("message_id"),
                    "chat_id": r.get("chat_id"),
                    "chat_type": chat_type,
                    "sender_open_id": r.get("sender_open_id"),
                    "text": (r.get("text") or "")[:500],
                }
            )

    if not DRY:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(PROCESSED, "a", encoding="utf-8") as f:
            for r in new:
                f.write(r["message_id"] + "\n")
        if learned_bot_id and learned_bot_id != bot_open_id:
            with open(BOT_ID_FILE, "w", encoding="utf-8") as f:
                f.write(learned_bot_id + "\n")

    print(json.dumps({"wake": bool(items), "items": items}, ensure_ascii=False))


if __name__ == "__main__":
    main()
