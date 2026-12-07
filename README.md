# Telegram reaction bot (webhook server)

A bot that reacts with a random emoji to new posts in channels and to messages
in groups, wherever the bot is an administrator.

This is the **server** half: a small Flask web service that receives Telegram
updates by webhook and calls `setMessageReaction`. It is designed to run for
free on [Render](https://render.com).

## Endpoints

| Path | Purpose |
| --- | --- |
| `GET /` or `GET /health` | health check / status JSON |
| `GET /status` | each bot's Telegram `getWebhookInfo` |
| `POST /webhook/<slug>` | receives updates for the bot named `<slug>` |

## Configuration

Bots come from the `BOTS_JSON` environment variable (never committed):

```
BOTS_JSON=[{"slug":"testbot","token":"123:ABC","secret":"random-secret","label":"TEST-BOT"}]
```

`slug` is the last part of the webhook URL. `secret` is passed to Telegram as
`secret_token` so random callers cannot fake updates.

## Deploy on Render

1. Create a **Web Service** from this repo (build: `pip install -r requirements.txt`,
   start: `gunicorn app:app`).
2. Add the `BOTS_JSON` environment variable.
3. Register each bot's webhook:

   ```
   https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://<service>.onrender.com/webhook/<slug>&secret_token=<secret>
   ```

4. Add the bot as an **admin** in every channel/group where it should react.

Free Render web services sleep after ~15 minutes without traffic; Telegram and
the included keep-alive workflow wake it again.
