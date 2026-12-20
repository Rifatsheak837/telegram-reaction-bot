"""Telegram auto-reaction bot - webhook web service.

Receives Telegram updates by webhook and reacts to new channel posts and group
messages with a random emoji. Runs as a normal web service (e.g. on Render):
bind to $PORT, serve the webhook endpoints, and call the Bot API over HTTPS.
"""

import json
import logging
import os
import queue
import random
import threading
import urllib.error
import urllib.request

from flask import Flask, abort, jsonify, request

from botconfig import BOTS, EMOJI_LIST

# --------------------------------------------------------------------------- #
# setup
# --------------------------------------------------------------------------- #
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("reactionbot")

app = Flask(__name__)

API_BASE = "https://api.telegram.org"
TIMEOUT = 10  # seconds for calls to the Bot API

# Emojis already used on a given chat:message, shared by every bot in this
# process, so several bots react with different emojis to the same post.
_used_lock = threading.Lock()
_used_emojis = {}


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def pick_unique_emoji(key):
    """Return an emoji not yet used for `key`, resetting once all are used."""
    with _used_lock:
        used = _used_emojis.setdefault(key, set())
        pool = [e for e in EMOJI_LIST if e not in used]
        if not pool:
            pool = list(EMOJI_LIST)
            used.clear()
        emoji = random.choice(pool)
        used.add(emoji)
        if len(_used_emojis) > 2000:  # keep memory bounded
            for old_key in list(_used_emojis)[:1000]:
                _used_emojis.pop(old_key, None)
        return emoji


def tg_api(token, method, payload=None, retries=2):
    """Call a Telegram Bot API method. Retries transient network errors.

    Returns the parsed JSON response; on total failure returns
    {"ok": False, "description": ...}.
    """
    url = "%s/bot%s/%s" % (API_BASE, token, method)
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    last = "unknown error"
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(body)
            except ValueError:
                parsed = {"ok": False, "description": "HTTP %s: %s" % (exc.code, body)}
            # 4xx API errors (bad emoji, no rights...) are final; retry only 5xx
            if exc.code < 500:
                return parsed
            last = parsed.get("description", "HTTP %s" % exc.code)
        except Exception as exc:  # noqa: BLE001 - network problem
            last = str(exc)
    return {"ok": False, "description": last}


def react(bot, chat_id, message_id, where):
    """Set a random reaction on a message."""
    key = "%s:%s" % (chat_id, message_id)
    emoji = pick_unique_emoji(key)
    result = tg_api(
        bot["token"],
        "setMessageReaction",
        {
            "chat_id": chat_id,
            "message_id": message_id,
            "reaction": [{"type": "emoji", "emoji": emoji}],
        },
    )
    if result.get("ok"):
        log.info("[%s] reacted %s on #%s in %s", bot["label"], emoji, message_id, where)
    else:
        desc = result.get("description", "unknown error")
        if "CHAT_ADMIN_REQUIRED" in desc or "not enough rights" in desc.lower():
            log.warning("[%s] no rights to react in %s - make the bot an admin", bot["label"], where)
        else:
            log.warning("[%s] reaction failed in %s: %s", bot["label"], where, desc)


def handle_update(bot, update):
    """React to a channel post or a group message; ignore everything else."""
    is_channel = bool(update.get("channel_post"))
    message = update.get("channel_post") or update.get("message")
    if not message:
        return

    chat = message.get("chat") or {}
    chat_type = chat.get("type")
    where = "%s %s" % (chat_type, chat.get("title") or chat.get("id"))

    if not is_channel:
        if chat_type not in ("group", "supergroup"):
            return
        sender = message.get("from") or {}
        if sender.get("is_bot"):
            return

    react(bot, chat.get("id"), message.get("message_id"), where)


# --------------------------------------------------------------------------- #
# background workers — return 200 to Telegram immediately, react in a thread
# --------------------------------------------------------------------------- #
_work = queue.Queue(maxsize=500)


def _worker():
    while True:
        bot, update = _work.get()
        try:
            handle_update(bot, update)
        except Exception:  # noqa: BLE001 - never kill the worker
            log.exception("error handling update")
        finally:
            _work.task_done()


for _ in range(4):
    threading.Thread(target=_worker, name="tg-worker", daemon=True).start()


# --------------------------------------------------------------------------- #
# routes
# --------------------------------------------------------------------------- #
@app.route("/")
@app.route("/health")
def index():
    return jsonify(
        {
            "status": "ok",
            "bots": [b["label"] for b in BOTS.values()],
            "webhooks": ["/webhook/%s" % s for s in BOTS],
        }
    )


@app.route("/status")
def status():
    out = {}
    for slug, bot in BOTS.items():
        info = tg_api(bot["token"], "getWebhookInfo")
        out[slug] = info.get("result", info)
    return jsonify(out)


@app.route("/webhook/<slug>", methods=["POST"])
def webhook(slug):
    bot = BOTS.get(slug)
    if not bot:
        abort(404)

    secret = bot.get("secret")
    if secret and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != secret:
        abort(403)

    update = request.get_json(silent=True) or {}
    try:
        _work.put_nowait((bot, update))
    except queue.Full:
        log.warning("worker queue full; dropping update for %s", slug)
    return "ok", 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
