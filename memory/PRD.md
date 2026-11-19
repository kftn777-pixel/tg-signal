# SIGNAL//TRADER — PRD
## Problem
"создай web приложение которое читает сообщения из телеграмм канала и делает ставки по этим сигналам на Pocket option"
## Choices
Personal Telegram account (Telethon); demo first, real via switch w/ confirm; AI signal parsing (gpt-5.4-mini, Emergent key); strategies fixed/percent/martingale; internal virtual demo comparing all 3; auto trading.
## Architecture
FastAPI: server.py (routes), engine.py (signal→virtual+real trades, limits, martingale), signal_parser.py (LLM), tg_client.py (Telethon StringSession, NewMessage), po_client.py (BinaryOptionsToolsV2 PocketOptionAsync via SSID), prices.py (PO ticks → Coinbase/Yahoo fallback). Mongo: settings, signals, trades, virtual_accounts.
React dark terminal dashboard (Russian): Telegram, Pocket Option, Bot control, Virtual demo + equity chart, signal feed w/ manual test, trades table.
## Implemented (2026-06)
- All above; tested iteration_1 (backend 18/18), UI fixes (form polling overwrite, TG cancel, prefill, account sync).
## Limitations
- Pocket Option has no official API (unofficial lib, needs user SSID); real trading not tested (no creds).
- Without PO connection, virtual forex/OTC prices from Yahoo (1-min granularity → frequent draws).
- No app login: anyone with URL can control the bot.
## Backlog
P0: app password/login. P1: Telegram notifications of results, signal-specific martingale ("перекрытие"), per-channel stats. P2: regex fast-path parser, CSV export.
