# Telegram (Account Control)

A skill for Lura: read chats, reply, and send files from YOUR own Telegram account via the official developer API.

1. `pip install telethon`
2. Go to <https://my.telegram.org> → **API development tools** → create an app → copy `api_id` and `api_hash`.
3. Lura → **Skills** → enable the skill → **Telegram** tab → paste `api_id`, `api_hash`, and your phone number → "Send code" → enter the code (and 2FA password, if enabled) → "Sign in".

Keys and the session file are stored in the skill's data directory (`api.data_dir()`), not in the code. Never share your `api_hash` or `session` file with anyone.
Do not send mass messages or automate spam — Telegram may restrict your account. The skill intentionally rate-limits outgoing messages to at most 1 message per second.
