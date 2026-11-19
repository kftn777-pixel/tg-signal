# SIGNAL//TRADER — PRD
## Problem
Web app reads Telegram channel signals (personal account) and YouTube live streams, and bets on Pocket Option. Auth (email+Google, admin kftn777@gmail.com), multi-tenant SaaS with USDT subscription (CryptoBot live, TRC20, NOWPayments pending keys), per-channel stats, перекрытие, expiry priority, overlap limit, Telegram notifications, per-channel multiplier, YouTube live sources, recommended channels + rating, support chat, $50k virtual start, history optimizer with presets, referral program, daily TG report, session-based channels (GOODTRADE).

## Architecture
backend: server.py, auth.py, billing.py, engine.py, signal_parser.py (quick_parse regex fast path + LLM), session_parser.py (sessions + parse_report trader reports), tg_client.py, po_client.py, prices.py, hub.py, yt_monitor.py (live detection + chat + voice loop), voice.py (YouTube live captions via yt-dlp + user cookies, per-user trader dialect, AI learning), journal.py (/api/sessions, /api/compare, /api/channels/activity, schedule_block), extras.py (youtube/cookies/dialect/voice endpoints, ratings, support), optimizer.py, reports.py.
frontend: Dashboard with Telegram/YouTube/Pocket/Bot panels, VirtualDemo, ChannelStats, SessionJournal, TraderCompare, Optimizer, SignalFeed, Trades; ScheduleButton, DialectDialog.

## Implemented (2026-11-19, iteration 13-14)
- Voice from stream: YouTube auto-subtitles → dialect normalization → session pair/open commands (45s max delay). Per-user dictionary (user + AI-learned rules). Cookies.txt upload. NOTE: from preview server YouTube returns 403 / bot-check without cookies; real capture is unverified until user uploads cookies during a live stream.
- Session journal (session_log collection, events timeline, summary).
- Trader comparison (reports «С первого раза», «С перекрытия», «Минус» attached to last trade; match rate).
- Channel schedule: always / auto (activity hours + live session) / custom hours; gates REAL bets only.
- Fixes: PUT channel lists keep unsent fields (auto_disabled_at); deterministic quick_parse; find_live fixed for new YouTube page format; resolve_channel picks correct channel id.

## Backlog
- P1: Verify voice capture with real cookies on a live stream (may need PO-token provider if 403 persists).
- P1: On-screen text (OCR) from streams.
- P2: NOWPayments keys; draw handling in price fallback.
