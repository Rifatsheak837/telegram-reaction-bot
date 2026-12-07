"""Bot configuration.

Bots are read from the ``BOTS_JSON`` environment variable so tokens are never
stored in the repository. It is a JSON list of objects::

    BOTS_JSON=[{"slug":"testbot","token":"123:ABC","secret":"random","label":"TEST-BOT"}]

The ``slug`` is the last part of that bot's webhook URL:
``https://<service>.onrender.com/webhook/<slug>``.

For local testing you can instead create ``botconfig_local.py`` with a
``BOTS`` dict; it is git-ignored.
"""

import json
import os

EMOJI_LIST = [
    "👍", "🔥", "🥰", "👏", "😁",
    "🤔", "🎉", "🤩", "🙏", "👌",
    "💯", "⚡", "🏆", "😍", "🤗",
    "😎", "💋", "🎅", "🆒", "👀",
]


def _bots_from_env():
    raw = os.environ.get("BOTS_JSON", "").strip()
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise RuntimeError("BOTS_JSON is not valid JSON: %s" % exc)
    bots = {}
    for item in data:
        slug = item["slug"]
        bots[slug] = {
            "token": item["token"],
            "secret": item.get("secret", ""),
            "label": item.get("label", slug.upper()),
        }
    return bots


def _load_bots():
    bots = _bots_from_env()
    if bots is not None:
        return bots
    try:
        from botconfig_local import BOTS  # type: ignore
        return BOTS
    except Exception:  # noqa: BLE001
        return {}


BOTS = _load_bots()
