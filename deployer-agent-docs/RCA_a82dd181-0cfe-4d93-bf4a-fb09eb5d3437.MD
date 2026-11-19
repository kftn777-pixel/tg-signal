# RCA — "YouTube channels do not open trades" (tg-signal-hub, prod)

**Deployment:** tg-signal-hub — https://tg-signal-hub.emergent.host
**Active run:** a82dd181-0cfe-4d93-bf4a-fb09eb5d3437 (prod DB: tg-signal-hub-test_database)
**Admin user:** kftn777@gmail.com → user_id `user_d867dfde2593`
**Reported symptom:** "Почему не открывает сделки youtube каналы" — YouTube channels open no trades in production.

## Verdict
No YouTube trades open in production because **the YouTube pipeline is never fed any input in production.** This is proven at three independent layers — no YouTube channels are configured, the /listen voice ingest endpoints are never called, and consequently zero YouTube signals and zero YouTube trades exist. The preview-found voice/PO bugs (stale session pair, GBPUSD "market closed", BRAT "not found") are real code defects but are *downstream* — they cannot be the production cause because the production pipeline never reaches them.

## Evidence

### 1. No YouTube channels configured (settings.yt_channels absent)
`settings` doc `_id=user_d867dfde2593` has **no `yt_channels` field at all** — only `tg_channels` (2 Telegram channels). So YouTube channel count = 0; no real/voice flags exist.
- `auto_trade: true`, `po_account: "real"`, `po_autoconnect: true`
- `po_ssid_real` present, `po_ssid_demo` present
- `channel_registry` holds only 2 docs, both `kind: "telegram"` — **no `kind: youtube` entries.**

### 2. The /listen voice pipeline is NOT used in production
Backend logs, last 24h:
- `GET /api/youtube/channels` → polled many times (frontend listing), all 200.
- `POST /api/youtube/voice/ingest` → **0 calls**
- `/api/youtube/voice/audio`, `/listen`, `transcript` → **0 calls**

No audio is ever submitted in prod, so no YouTube transcript/signal is ever produced.

### 3. Zero YouTube signals and zero YouTube trades
- `signals` total = 73. `channel_id` distinct = {null, -1002375735479, -1002022960648} — all Telegram or null. Query `channel_id ^= "yt:"` → **count 0**.
- `trades` total = 246. `channel_id` distinct = same Telegram IDs/null. `channel_id ^= "yt:"` → **count 0**.

There has never been a YouTube signal or YouTube trade in this production database.

## Secondary findings (would block ALL trades even if YT signals flowed)

### A. Pocket Option is not connected in prod
Latest Telegram signals (source=telegram, 20:49–20:57) are parsed fine (`parsed.po_asset` e.g. `CHFNOK_otc`, `AUDCAD_otc`, `USDCHF_otc`) but closed with:
- `note: "Pocket Option: не подключен"` (not connected), and
- `note: "Pocket Option: ставки для этого канала выключены"` (bets disabled for this channel).
So even existing Telegram signals place no PO trades. SSIDs exist in settings but no live PO session is established (and/or per-channel trading toggle is off).

### B. Telegram session is dead (matches previous AuthKeyDuplicatedError)
- `settings.tg_session = ""`, `settings.tg_session_error = "Telegram завершил сессию (использовалась с другого IP или была отозвана). Войдите заново — желательно по QR-коду."`
- Backend logs: continuous `telegram - WARNING - tg watchdog: Cannot send requests while disconnected` (every ~60s, 21:32→22:51+). The Telegram client is disconnected. (This affects Telegram ingestion, not YouTube, but confirms session health is degraded.)

### C. Preview-found code defects (downstream, not the prod cause)
From preview the voice pipeline reaches PO and PO rejects with "Asset GBPUSD is not active: its market is closed" and "Asset with symbol BRAT not found", and the voice parser keeps the stale session pair. These are real bugs that will reject voice-driven trades *once signals actually flow*, but in production the pipeline is never exercised (see §2), so they are not the reason no YT trades open today. Not reproduced here (needs live PO + audio; no eph repro attempted).

## Root cause (one line)
In production the YouTube pipeline has no input: no `yt_channels` configured, no `kind:youtube` in channel_registry, and zero `/api/youtube/voice/ingest|audio` calls — so 0 `yt:` signals and 0 `yt:` trades. Secondarily, Pocket Option is not connected ("не подключен") so no trades (TG or YT) are being placed, and the Telegram session is revoked.

## Fixes
1. **User** — In production, actually use the YouTube voice path: open the `/listen` page in prod and run it (it is what calls `/api/youtube/voice/ingest` + `/audio`); and add/enable YouTube channels so `settings.yt_channels` is populated with their real/voice flags. Today neither exists in prod.
2. **User** — Reconnect Pocket Option (verify SSID real/demo valid, confirm autoconnect establishes a session) and enable per-channel bets — current signals log "Pocket Option: не подключен" / "ставки для этого канала выключены", so no trades open at all.
3. **User** — Re-login Telegram (QR) to clear the revoked session (`tg_session` empty, watchdog "Cannot send requests while disconnected").
4. **Code (E1)** — Fix the voice/PO defects found in preview so trades aren't rejected once the pipeline is fed: voice parser retaining the stale session pair; asset mapping for market-closed assets (GBPUSD → OTC fallback) and unknown symbols (BRAT "not found"). These block YT voice trades even after the user enables the pipeline.
