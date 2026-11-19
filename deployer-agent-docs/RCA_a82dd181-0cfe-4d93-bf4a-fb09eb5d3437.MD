# RCA — "YouTube channels never place bets" (tg-signal-hub)

**App:** https://tg-signal-hub.emergent.host
**User:** kftn777@gmail.com / user_d867dfde2593
**DB:** tg-signal-hub-test_database (prod, active run a82dd181-0cfe-4d93-bf4a-fb09eb5d3437)
**Mode:** Debug / read-only. No redeploy, no manifest change.

## Problem statement
User reports YouTube-sourced signals never result in a placed bet. Preview investigation suggested: viewer chat → "Не сигнал" (expected), trader signals are voice and need the browser /listen tab POSTing to `/api/youtube/voice/ingest`, and asset "GOLD" was rejected as unknown. We were asked to confirm the actual reason in production.

## What the production data shows

### (1) User settings — collection `settings`, `_id = user_d867dfde2593`
- **yt_channels: ABSENT.** The field does not exist in the document. `count({yt_channels:{$exists:true,$ne:[]}}) = 0` across the whole collection. **No YouTube channels are configured in production at all.**
- **auto_trade: true**
- **po_mode: ABSENT** (no such field). Closest present fields: `po_account: "real"`, `po_autoconnect: true`.
- **vol_filter: ABSENT** (no such field).
- Only Telegram is configured: `tg_channels` = [ {VIP ВЗЛОМЩИК / BREAKER, real:true}, {ВЗЛОМЩИК POCKET OPTION, real:false} ]. `tg_session: ""` with `tg_session_error` = Telegram session killed (used from two IPs / revoked).

### (2) signals where source='youtube', last 3 days
- **Zero.** `count({source:"youtube"}) = 0` (entire DB, not just 3 days). Total signals = 73; `distinct(source) = ["manual","telegram"]` only.
- **origin='voice' count = 0.** `distinct(origin)` returns empty — the `origin` field does not exist on any signal document.
- So there is nothing to group by status+note — no youtube signal has ever been written.

### (3) Last 15 YouTube signals
- **None exist.** Most-recent signals are all `source:"telegram"`, with notes like "Pocket Option: ставки для этого канала выключены" / "Pocket Option: не подключен".

### (4) YouTube monitor / find_live in pod logs (last 24h)
- **No YouTube monitor activity of any kind.** Grepping yt/youtube/find_live/live/"Sign in"/403 over 1440 min returns only frontend polling of `GET /api/youtube/channels` (200/occasional 401) — no backend monitor log lines, no live-stream detection, no "Sign in", no 403.
- The only background-worker warnings present are Telegram's: `telethon ... AuthKeyDuplicatedError`, repeating `tg watchdog: Cannot send requests while disconnected`, and `Telegram session dead: authorization key used under two different IP addresses`. (Telegram-only; separate from the YouTube question but explains why Telegram bets also stall.)
- `channel_registry` contains only the 2 Telegram channels — no YouTube channel entries.

### (5) Errors around /api/youtube/voice/ingest
- **The endpoint was never hit in production.** No `POST /api/youtube/voice/ingest` line appears anywhere in 24h of logs. No errors — because no request ever arrived. The browser /listen tab has never posted voice data to production.

## Root cause
In production the YouTube pipeline is receiving **no input**: the user has configured **no YouTube channels** (`settings.yt_channels` is absent), the backend YouTube monitor shows no `find_live`/live-detection activity, and the browser `/listen` tab has **never POSTed to `/api/youtube/voice/ingest`**. With zero youtube signals ever written, there is nothing to place a bet on. This is a configuration/usage gap in production, not a backend crash or a 5xx on the ingest path.

The preview-observed "GOLD rejected as unknown" asset-parsing issue **cannot be confirmed in production** — no voice signal has ever reached the parser here. It is flagged as a probable code-level issue to fix so that, once input flows, GOLD/XAUUSD signals are not silently dropped.

## Evidence summary
- `settings` doc for user_d867dfde2593: has tg_channels, no yt_channels / po_mode / vol_filter; auto_trade=true.
- `signals`: count source=youtube → 0; distinct source → ["manual","telegram"]; distinct origin → [] (no origin field); total 73.
- `channel_registry`: 2 telegram channels only.
- Pod logs (24h): no youtube monitor lines, no find_live, no "Sign in"/403; no POST /api/youtube/voice/ingest; Telegram session dead (AuthKeyDuplicatedError).

## Suggested fixes
1. **User** — In the production app, add/enable YouTube channels (YouTube settings) and keep the browser **/listen** tab open on https://tg-signal-hub.emergent.host so it streams voice chunks to `/api/youtube/voice/ingest`. Then confirm a youtube signal appears. Currently there are zero configured channels and the /listen tab has never posted to prod.
2. **Code (E1)** — The voice parser rejected asset "GOLD" as unknown in preview. Add GOLD and its aliases (e.g. XAUUSD) to the asset mapping so trader voice signals are not dropped. Not reproducible in prod yet (no youtube signals have reached the parser), so verify after input (#1) is flowing.
3. **User (context, separate)** — The Telegram session is dead (used from two IPs / revoked), which also blocks Telegram bets; re-login via QR if Telegram sourcing is wanted. Not the cause of the YouTube issue.
