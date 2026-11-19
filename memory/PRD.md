# SIGNAL//TRADER — PRD
## Problem
Web app reads Telegram channel signals and bets on Pocket Option. Later: auth (email+Google, admin kftn777@gmail.com), multi-tenant SaaS with USDT subscription (CryptoBot live, TRC20, NOWPayments pending keys), per-channel stats, перекрытие, many channels, expiry priority, overlap limit, Telegram notifications, per-channel multiplier, YouTube live sources, recommended channels + global rating, support chat + feedback, $50k virtual start, history optimizer with per-channel presets.
## Architecture
backend: server.py, auth.py, billing.py, engine.py, signal_parser.py, tg_client.py, po_client.py, prices.py, hub.py, yt_monitor.py (YouTube live chat via youtubei), extras.py (youtube endpoints, ratings, recommended, support chat, feedback), optimizer.py (grid search per channel, presets). frontend pages: Login, Dashboard, Billing, Admin, Ratings, Support.
## Status (2026-11)
- Iterations 1-10 all passing.
- YouTube: only live CHAT works. Voice & on-screen text NOT possible: YouTube returns 403 on media segments from server IP (needs PO token provider).
- NOWPayments keys not provided.
## Backlog
- YouTube voice/screen via PO-token provider (bgutil) — heavy.
- Daily Telegram report; auto-disable channel by WR; referral program.
