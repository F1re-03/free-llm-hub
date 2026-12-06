#!/usr/bin/env python3
"""Feishu bridge for Muse — long-connection (WebSocket) mode, after zz's design.

- Receives im.message.receive_v1 events via lark-oapi ws client.
- Appends every message event as one JSON line to inbox.jsonl (store first).
- A sender thread scans outbox.jsonl every 2s and posts new lines back to
  their chat via the IM API; sent line numbers are recorded in
  outbox.jsonl.sent so nothing is sent twice.
- App ID / App Secret come from the process environment only (memory);
  nothing secret is ever written to disk by this script.
- FEISHU_WS_USE_PROXY=1 makes the ws connection honour the environment
  proxy (zz's pitfall #1: lark-oapi defaults to a forced direct connect).
"""
import json
import os
import sys
import threading
import time

import lark_oapi as lark
from lark_oapi.api.im.v1 import (
    CreateMessageRequest,
    CreateMessageRequestBody,
    ReplyMessageRequest,
    ReplyMessageRequestBody,
)

BASE = os.path.dirname(os.path.abspath(__file__))
INBOX = os.path.join(BASE, "inbox.jsonl")
OUTBOX = os.path.join(BASE, "outbox.jsonl")
OUTBOX_SENT = os.path.join(BASE, "outbox.jsonl.sent")

APP_ID = os.environ.get("FEISHU_APP_ID", "")
APP_SECRET = os.environ.get("FEISHU_APP_SECRET", "")
if not APP_ID or not APP_SECRET:
    print("[bridge] FEISHU_APP_ID / FEISHU_APP_SECRET missing in environment", flush=True)
    sys.exit(2)

api_client = (
    lark.Client.builder().app_id(APP_ID).app_secret(APP_SECRET).log_level(lark.LogLevel.WARNING).build()
)


def log(*a):
    print("[bridge]", *a, flush=True)


# ---------------------------------------------------------------- inbox ----
def _append_inbox(record: dict) -> None:
    with open(INBOX, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def on_message(data) -> None:
    """p2 im.message.receive_v1 handler: parse, then store first."""
    try:
        ev = data.event
        msg = ev.message
        sender = ev.sender
        mentions = []
        for m in (msg.mentions or []):
            mid = m.id
            mentions.append(
                {
                    "key": m.key,
                    "name": m.name,
                    "open_id": getattr(mid, "open_id", None),
                    "user_id": getattr(mid, "user_id", None),
                    "union_id": getattr(mid, "union_id", None),
                }
            )
        text = None
        try:
            parsed = json.loads(msg.content) if msg.content else {}
            if isinstance(parsed, dict):
                text = parsed.get("text")
        except Exception:
            parsed = None
        record = {
            "message_id": msg.message_id,
            "chat_id": msg.chat_id,
            "chat_type": msg.chat_type,
            "msg_type": msg.message_type,
            "create_time": msg.create_time,
            "sender_open_id": getattr(sender.sender_id, "open_id", None) if sender and sender.sender_id else None,
            "sender_type": getattr(sender, "sender_type", None),
            "mentions": mentions,
            "text": text,
            "content_raw": msg.content,
            "root_id": getattr(msg, "root_id", None),
            "parent_id": getattr(msg, "parent_id", None),
            "received_at": int(time.time()),
        }
        _append_inbox(record)
        log("inbox <-", msg.message_id, msg.chat_type, (text or "")[:40])
    except Exception as e:  # never let one bad event kill the ws loop
        log("on_message error:", repr(e))


# ---------------------------------------------------------------- outbox ---
def _load_sent() -> set:
    sent = set()
    if os.path.exists(OUTBOX_SENT):
        with open(OUTBOX_SENT, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.isdigit():
                    sent.add(int(line))
    return sent


def _mark_sent(idx: int) -> None:
    with open(OUTBOX_SENT, "a", encoding="utf-8") as f:
        f.write(str(idx) + "\n")


def _send_one(item: dict) -> bool:
    text = item.get("text", "")
    content = json.dumps({"text": text}, ensure_ascii=False)
    reply_to = item.get("reply_to")
    try:
        if reply_to:
            req = (
                ReplyMessageRequest.builder()
                .message_id(reply_to)
                .request_body(
                    ReplyMessageRequestBody.builder().msg_type("text").content(content).build()
                )
                .build()
            )
            resp = api_client.im.v1.message.reply(req)
        else:
            chat_id = item.get("chat_id")
            if not chat_id:
                log("outbox item missing chat_id:", item)
                return False
            req = (
                CreateMessageRequest.builder()
                .receive_id_type("chat_id")
                .request_body(
                    CreateMessageRequestBody.builder()
                    .receive_id(chat_id)
                    .msg_type("text")
                    .content(content)
                    .build()
                )
                .build()
            )
            resp = api_client.im.v1.message.create(req)
        if resp.success():
            log("outbox -> sent:", (text or "")[:40])
            return True
        log("outbox send failed:", resp.code, resp.msg)
        return False
    except Exception as e:
        log("outbox send error:", repr(e))
        return False


def sender_loop() -> None:
    while True:
        try:
            if os.path.exists(OUTBOX):
                sent = _load_sent()
                with open(OUTBOX, encoding="utf-8") as f:
                    lines = f.readlines()
                for idx, line in enumerate(lines):
                    if idx in sent:
                        continue
                    line = line.strip()
                    if not line:
                        _mark_sent(idx)
                        continue
                    try:
                        item = json.loads(line)
                    except Exception:
                        log("outbox line not JSON, skipping:", idx)
                        _mark_sent(idx)
                        continue
                    if _send_one(item):
                        _mark_sent(idx)
                    else:
                        break  # keep order; retry next round
        except Exception as e:
            log("sender_loop error:", repr(e))
        time.sleep(2)


# ------------------------------------------------------------------- main --
def main() -> None:
    handler = (
        lark.EventDispatcherHandler.builder("", "")
        .register_p2_im_message_receive_v1(on_message)
        .build()
    )
    ws_client = lark.ws.Client(
        APP_ID,
        APP_SECRET,
        event_handler=handler,
        log_level=lark.LogLevel.INFO,
    )
    if os.environ.get("FEISHU_WS_USE_PROXY") == "1":
        # zz pitfall #1: this SDK version's module-level _ws_connect_kwargs()
        # forces proxy=None (direct). Monkeypatch it to honour the env proxy.
        import lark_oapi.ws.client as _ws_mod

        _orig_kwargs = _ws_mod._ws_connect_kwargs

        def _patched(connection_headers=None):
            kw = _orig_kwargs(connection_headers)
            kw["proxy"] = True
            return kw

        _ws_mod._ws_connect_kwargs = _patched
        log("ws proxy enabled via monkeypatched _ws_connect_kwargs")
    threading.Thread(target=sender_loop, daemon=True).start()
    log("starting ws client for app", APP_ID)
    ws_client.start()


if __name__ == "__main__":
    main()
