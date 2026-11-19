# SIGNAL//TRADER — PRD
## Problem
"создай web приложение которое читает сообщения из телеграмм канала и делает ставки по этим сигналам на Pocket option"
Later: login (email+password & Google; admin kftn777@gmail.com), per-channel stats, "перекрытие" (repeat last channel bet × multiplier on PO + virtual), many channels, USDT subscription (other users use bot; week/month/3 months; NOWPayments + TRC20 wallet + CryptoBot; no sub = virtual demo only; 3-day trial).
## Architecture
FastAPI: server.py (user-scoped routes, admin), auth.py (JWT cookies access/refresh, Emergent Google session, brute force by email, admin seed), billing.py (plans from app_config, checkout, NOWPayments IPN, CryptoPay webhook+getInvoices reconcile, TRC20 TronGrid unique-amount poller every 30s), engine.py (per-user signal pipeline, overlap, access gate), hub.py (per-user Telegram/PocketOption managers), tg_client.py (Telethon code+QR login, friendly errors, add channel by link), po_client.py, prices.py, signal_parser.py (gpt-5.4-mini).
Mongo: users, settings(_id=user_id), signals, trades, virtual_accounts, orders, app_config, login_attempts, user_sessions.
React: /login, / dashboard, /billing, /admin.
## Implemented
- 2026-06 MVP single-user (iteration_1)
- 2026-06 multi-tenant + auth + subscription + channel stats + overlap + multi-channel + Telegram QR login (iteration_2: backend 18/19 -> lockout fixed, frontend 100%)
## Pending / Notes
- NOWPayments & CryptoBot keys not set yet (NOWPAYMENTS_API_KEY, NOWPAYMENTS_IPN_SECRET, CRYPTO_PAY_TOKEN) -> methods show "не настроено". TRC20 needs wallet in admin.
- Real PO trading & real Telegram login untested (no creds).
## Backlog
P1: Telegram notifications of trade results; referral program; per-channel bet multiplier. P2: CSV export, password reset by email.
