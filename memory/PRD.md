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

## Implemented (2026-11-19, iteration 15-17)
- Root cause "YouTube channels don't bet": trader signals are spoken, chat = viewers; server blocked from YouTube audio/captions (403). Server-side voice removed.
- Browser listening: /listen page (Chrome Web Speech API, free), auto-opens live stream of voice channels, POST /api/youtube/voice/ingest. Per-channel language (auto-detected from chat/title, EN/RU/UK/ES/PT/HI), English voice phrases.
- Unknown-asset guard for YouTube signals (engine.known_asset).
- Statistics tab /stats (/api/stats/overview, /api/stats/detail): profit curve, daily WR, hours, pairs, overlap series, trader accuracy.
- Ratings "Моя точность" (own data). Daily separate Telegram mismatch report.

## Implemented (2026-11-19, iteration 18)
- Volatility filter (volatility.py): every trade stores Bollinger width (20,2) + ATR14 % on 1m candles (PO candles, Yahoo fallback; OTC needs PO). Per key pair+channel+strategy learns a danger level (WR drop + negative profit), active after 50 trades. Toggle settings.vol_filter blocks REAL bets only; virtual always recorded with vol_blocked flag; walk-forward "with vs without" for virtual, flag-based for real. Backfill 7 days from Yahoo. Dashboard VolatilityPanel. NOWPayments keys connected (invoice + IPN verified in preview).

## Implemented (2026-11-19, iteration 19-20)
- Production RCA: prod had NO YouTube channels configured (preview and production DBs are separate) and /listen never used; prod Telegram session dead (AuthKeyDuplicatedError) -> user must re-login in prod.
- Asset aliases (GOLD->XAUUSD, OIL, BRENT, BTC...), OTC suffix normalization, Yahoo futures prices for commodities; YouTube viewer chat can't create trader reports (staff flag).
- YouTube panel: "Почему нет сделок" line + live banner linking to /listen. TG channel picker: search (ё=е) + alphabetical index.

## Implemented (2026-11-19, iteration 21-23)
- Telegram alerts when a trained pair+channel+strategy enters/leaves the danger volatility zone (volatility.check_zones / zone_loop every 60 s, hysteresis 0.9, 5-min cooldown, db.vol_zones), sent even with filter off.
- Direct tab audio: /listen "Звук вкладки (ИИ)" mode — getDisplayMedia audio -> 6 s webm chunks -> POST /api/youtube/voice/audio -> Whisper whisper-1 (Emergent key, verbose_json, no-speech/junk/prompt-echo filtering) -> voice parser -> signals. Free mode "Микрофон / кабель" with VB-CABLE/BlackHole instructions.

## Implemented (2026-11-19, iteration 24)
- RU/EN switch (header + login page), saved in profile (users.lang, PUT /api/auth/lang), localStorage before login.
- Frontend i18n: lib/i18n.js DOM translator (MutationObserver on text/placeholder/title/aria-label, [data-no-i18n] skips user content), dictionary lib/i18n_en.json (copy of backend/i18n_en.json), en-US number/date format, Routes remount on change.
- Telegram notifications translated in engine.send_tg via backend/i18n.py tr() per user lang (support/feedback admin alerts untranslated).
- Dictionary tooling: scripts/i18n_extract.py + scripts/i18n_translate.py (LLM). After adding new Russian UI strings: run both, then cp backend/i18n_en.json frontend/src/lib/. window.__i18nMissing lists untranslated strings at runtime.
- PUT /telegram/channels now stores defaults for new channels; ref_code cleanup verified.

## Implemented (2026-11-19, iteration 25)
- Voice: spoken currency names (dollar/доллар, euro, pound, yen, rupee, rupiah, lira…) + 50 ISO codes form pairs ("dollar IDR" → USD/IDR); new named pair switches session at once.
- PO: closed market / unknown pair → signal skipped (trade status skipped, not counted in daily limit); pair existing only as OTC → auto _otc.
- Priority toggle (Bot panel, settings.priority signal|manual + manual_stop_losses; per-channel priority on TG/YT rows). Manual = own expiry, immediate entry, own martingale multiplier for overlaps, channel stop after N losses.
- Speed: interim browser speech fires early (peek), tab audio chunks 3s, voice cooldown 8s, volatility candles fetched in background, session open price stored async.
- Video tracking (YT channel flag `video`): /listen tab-capture preview, user draws rectangle, changed frames → POST /api/youtube/video/frame → Gemini 2.5 Flash (~1.4s) → new open trades (count growth of asset+otc+direction) fire trade (origin video); bigger stake within 5 min = overlap; voice+video dedupe 8s.
- Prod RCA (deployer): no YT channels configured in prod, /listen never used, PO not connected, Telegram session revoked → user must reconnect.

## Implemented (2026-11-20, iteration 26)
- Market volatility strip at the very top (TopBar → MarketVol.jsx, GET /api/volatility/markets, 60s cache): Forex, Акции, Крипта, Сырьё, Индексы = mean BBW/ATR of 2–4 Yahoo instruments. Colour by bot history per market category (learn() threshold → loss_series → fallback day percentile ≥80 = red).
- Per-signal volatility: engine.tag_vol stores signals.vol = volatility.zone(threshold(asset,channel,strategy), indicators) → σ number in SignalFeed; VolatilityPanel "Сейчас" column = current level per pair (overview `now`).
- prices.category() + INDICES Yahoo map.

## Implemented (2026-11-20, iteration 26b)
- settings.red_skip (default ON, switch red-skip-switch in Volatility panel): signal with red pair zone at entry is skipped fully (no real/virtual), note "Пропущен: красная зона волатильности"; waits max 4s for candles, else trades and tags late.
- Clicking the top volatility strip opens MarketVolChart dialog (GET /api/volatility/markets/history, 5-min points, red zone area). Strip & chart use the same day-limit (80th pct of the averaged day series) when history is thin.
- Daily Telegram report: "Волатильность: 🟢/🔴 Forex …" line.
- i18n.js doAttrs no longer loops on partially translated attributes (EN freeze fix).

## Implemented (2026-11-20, iteration 27)
- Volatility bars under the virtual equity chart (VolBars.jsx, synced crosshair): 1 bar per signal (fixed strategy trade), height = vol at entry / instrument loss-history limit (fallback market category learn), colour red/green by zone, bright = loss, pale = win; summary red/green loss rates, pattern vs exception (/api/stats → equity[].vr/vz/vres…, vol_link).
- Market strip shows "загрузка…" placeholder while loading.

## Implemented (2026-11-20, iteration 28) — Спецпроекты
- /special page (nav "Спецпроекты"), backend special.py (`projects` collection, own PocketManager per project, trades kind "special" + project_id + latency_ms, excluded from general stats/trade list).
- Copier: tab/screen capture → VideoWatch (generalized: post/minGap/rectKey) → POST /api/special/projects/{id}/frame (Gemini 2.5 Flash reads trades + trader balance, ~1.4s) → new trades copied instantly: same pair/OTC/direction/expiry, stake = trader amount / trader balance × my balance (min/max clamp), no general filters, own daily stop.
- One-button Demo/Real switch per project using stored SSIDs (account saved only after successful connect). Ledger KPIs: trades, WR, P/L, avg latency, table.
- Pydantic errors shown in Russian (api.js ruMsg).

## Implemented (2026-11-21, iteration 29)
- ROOT CAUSE TG reconnects (prod): 2 backend pods ran the same Telethon StringSession. Fix: backend/cluster.py — Mongo lease (db.cluster "leader", 25s, renew 8s); only leader runs Telegram/PO/background loops + cleanup_interrupted; follower proxies all /api to leader (x-cluster-hop). Failover tested.
- Telethon: connection_retries=None, auto_reconnect, watchdog 30s reconnect + catch_up, events.
- backend/elog.py: db.events (14d), db.syslog (WARNING+, 7d), hints for warn/error, diagnose, fix (tg_reconnect/po_reconnect), doctor_loop (2 min; PO only if po_autoconnect). Admin page /logs (Диагностика, События и ошибки, Технический лог).

## Implemented (2026-11-21, iteration 30)
- Спецпроекты reverse: project.reverse_mode off|on|auto; trade.trader_direction/reversed; mirror virtual opposite trade (payout from real win/PO payout/last known); special.analyse latency buckets (0,2,3,4,5,7,10 s), min 20/bucket, threshold & recommendation + "Применить"; auto mode reverses if pre-placement latency ≥ threshold (refreshed after each closed trade).

## Implemented (2026-11-21, iteration 31)
- Спецпроект: σ at entry per trade (special.vol_zone: volatility fetched in parallel, coloured by the project's own losses at that level — pair history, else whole project, else day percentile); column "σ входа" + red/green loss-rate summary in ledger.

## Backlog
- P1: Live test of /listen (tab audio → Whisper → bets) with the user during a real stream, DEMO account first.
- P2: On-screen text (OCR) — user postponed (paid).
- P2: NOWPayments keys; draw handling in price fallback.

## 2026-06 — Спецпроекты: рамка, пропуск по σ, отчёт
- Захват вкладки привязывается к iframe эфира (Region Capture cropTo, Chrome) — рамка не съезжает при прокрутке; без поддержки — подсказка.
- Переключатель «Пропуск по σ» (vol_skip, по умолчанию вкл): σ в красной зоне на входе → сделка skipped (skip_reason=vol), без виртуального результата.
- Ежедневный TG-отчёт: отдельное сообщение «Спецпроекты» (итого / σ красная / σ зелёная / пропущено по σ), также в /api/reports/send-now.
- Backlog: TG-алерт самодиагностики, счётчик стабильности TG, предупреждение об истечении SSID PO, OCR YouTube (P2), оптимизатор на малых выборках.
- 2026-06: Кнопка «Тестовая ставка 100» в «Управление ботом» → POST /api/pocket/test-trade (EURUSD_otc call 100 60s на подключённый счёт; Real — с подтверждением). Сделка пишется в trades kind="test" (не влияет на статистику), итог закрывается в фоне.
- 2026-06: Блокировка после серии LOSS: N проигрышей подряд в любом канале → блок ВСЕХ каналов на loss_block_hours (общая настройка + своя у канала из оптимизатора, BLOCK_H). Круглая красная мигающая кнопка с таймером (разблокировать всё), разблокировка по каналам. POST /api/bot/unlock.
- 2026-06: ИИ-справочник (assistant.py, gpt-5.4-mini через Emergent key): вкладка /help, кнопка «?» на всех страницах, подсказки при наведении 1.5с (lib/hints.js) + «подробнее у ИИ». Ответы опираются на справочник + свежую аналитику истории пользователя; 👍/👎 учитываются; «Разобрать мою историю» (/api/assistant/insights).
- 2026-06: Автовыкл. канала (WR<% по N) подбирается по истории (optimizer.tune_disable: прибыль×R²/(1+просадка)), авто каждый час + кнопка пересчёта, тумблер «ручные»; свои значения в включённых пресетах каналов. POST /api/optimizer/autotune.
- 2026-06: Спецпроекты: «Мин. выплата пары, %» (min_payout, по умолч. 80) — не входить, если выплата PO ниже; учёт пропусков и строка в TG-отчёте.
- 2026-06 (watch.py): SSID PO проверяется каждые 30 мин (через живые соединения или временное), возраст + прогноз по прошлым SSID (ssid_view, on_ssid_saved), баннер на панели PO + TG; тревога в TG, если самодиагностика не исправила (diag_alert, раз в 6 ч); утренний совет ИИ (advice_hour=7, morning_advice); фото графиков панели и спецпроектов в TG каждые charts_every_h=3 ч + кнопка (/api/reports/charts-now, matplotlib).
- 2026-06 Спецпроекты: авто мин. выплата по истории (payout_auto, payout_rec, /payout-tune), свой SSID другого аккаунта PO (/projects/{pid}/ssid, has_ssid_*), график P/L копии/разворота + волатильность (/projects/{pid}/chart), второй переключатель «Пропуск по σ основной панели» (vol_skip_main, main_zone пара→рынок).
- 2026-06 Графики (chartx.py): линия «Фикс.» делится по каналам при одновременных сигналах (30 мин, переобъединение каждые 60 сделок), подписи и легенда; фон — верх часы суток, низ дни недели (зелёный/красный по WR от среднего), TimeStrip; то же на графике спецпроекта и в фото TG.
- 2026-06 YouTube «только по экрану»: engine.yt_prepare — голос/чат open на YT не торгуют: при «видео» вкл → статус prepared + prep.prepare (прогрев пары), сессия не двигается; без «видео» → ignored. Сделка открывается только сигналом origin=video (prep.confirm, отметка на сигнале подготовки). prep.py: обучение фраз (db.phrases seen/hits/dir), активные фразы готовят вход; GET /api/youtube/prep; кнопка «фразы» у канала.
- 2026-06 delay.py: задержка от входа трейдера (trader_ts по таймеру на экране) и влияние на результат (гипотетическая сделка по тикам PO в момент трейдера) — trade.delay, сводка в /api/stats.delay и в спецпроектах; спецпроекты: lat_parts (кадр/ИИ/фильтры/ставка), speed_tips (до VPS), фильтры выплаты/σ параллельно.
- 2026-06 Сброс демо: только балансы (virtual_reset_at), история сохраняется; аналитика по 30 дням.
- 2026-06 График спецпроекта: линии «Авто по задержке» (порог analyse), «Трейдер (цены PO)» (delay.hyp_result), «Баланс PO» отдельно DEMO/REAL (bal_before/bal_after на сделке), вкладки Все/DEMO/REAL (/chart?account=); фото в TG по каждому счёту.
- 2026-06 Спецпроекты: 4-й режим «Серии по 10» (series.py): направление внутри серии — самое выгодное за последние 30 (копия/разворот/авто), плюс → сразу новая серия (pause_win), минус → пауза base×(1+3×badness), лимит серий/сутки; авто-подбор по истории (≥30 сделок, не хуже базы) каждый час + ручные значения; факт (серий/сутки, ср. паузы после минуса/плюса); сделки на паузе пишутся skipped(series) с виртуальным итогом по тикам PO. API: POST /projects/{pid}/series, /series-tune; series_view в проекте.
- 2026-06 Спецпроекты: тумблер «Авто-стоп в красной зоне фона» (zone_auto) + галочка «применять к реальной PO DEMO/REAL» (zone_real): красный час ИЛИ день → стоп, зелёный → торгуем, нейтрально → как было (zone_now, zone_on). Линия «Виртуал 2 (только зелёное)» на графике; пропуски skip_reason=zone с виртуальным итогом.

## 2026-06 — Диаграмма выплат PO в спецпроекте
- Под графиком спецпроекта: гистограмма средней выплаты PO (по своим сделкам) за 5/15 мин (переключатель, по умолчанию 15).
- Два столбика на слот: текущий актив трейдера (яркий) и среднее по всем активам проекта (бледный); зелёный ≥ порога min_payout, красный < порога; жёлтая линия порога.
- Backend: `chartx.payout_bars`, поле `payout` в `GET /api/special/projects/{pid}/chart?slot=5|15`. Frontend: `components/special/PayoutBars.jsx`.

## 2026-06 — Графики по каждому каналу (главная панель)
- Под общим графиком демо-счёта — отдельный график на каждый канал, один под другим (сортировка по числу сделок).
- 3 линии: Фиксированная / % от баланса / Мартингейл = стартовый баланс + P/L сделок только этого канала.
- Фон красный/зелёный по часам и дням — по истории только этого канала (30 дней, fixed, ≥8 сделок на ячейку) + полоска часов/дней.
- Backend: `chartx.per_channel`, поле `per_channel` в `GET /api/stats`. Frontend: `components/chart/ChannelCharts.jsx`; `TimeStrip` получил `prefix` для testid.

## 2026-06 — ИИ-модель канала (память + исправления)
- Кнопка «ИИ» у каждого TG-канала → окно: «Распознать и запомнить» (ИИ изучает 80 последних сообщений + исправления → памятка стиля; перераспознаёт 30 последних, без сделок), редактируемая памятка, ✗ «неверно» + комментарий «как правильно» у каждого сообщения, список исправлений с удалением.
- Память канала (`ch_memory`: style + до 40 examples) добавляется в системный промпт парсера; при наличии памяти быстрый regex-путь отключается для канала и решает ИИ (is_signal ИИ уважается).
- Backend: `chmodel.py` (`GET /api/chmodel/{cid}`, `POST /learn`, `POST /fix`, `DELETE /fix/{eid}`, `PUT /style`); `signal_parser.parse_signal(text, mem)`; engine передаёт память канала.

## 2026-06 — Удаление спецпроекта из списка
- Кнопка-корзина в каждой строке списка «Спецпроекты» (`special-item-delete-<id>`) с подтверждением; история сделок остаётся.

## 2026-06 — Свои сигналы по картинкам (/own)
- Пользователь создаёт сигнал, загружает до 20 скриншотов (Emergent Object Storage, `storage.py`) + пояснение (общее и к каждой картинке).
- «Обучить»: gpt-5.4 vision → JSON-правила по DSL `candle_rules.py` (colors, rsi, stoch, ema_cross, price_vs_ema, bb, body, wick, breakout, level, trend), направление, экспирация в свечах, ТФ скриншота, увиденные индикаторы.
- `ownsig.scan_loop` (лидер, раз в минуту): 20 валютных пар с лучшей выплатой (`candles_many`, ~16 с на ТФ). Этап 1 — только ТФ скриншотов; после 20 закрытых вирт. сделок — все отмеченные ТФ (M1/M5/M15).
- Срабатывание → `engine.process_signal` как канал `own:<id>` (settings.own_channels) → внутренний демо, статистика, графики терминала; фото свечей в Telegram «Избранное».
- Отбор пара+ТФ: <8 сделок — проверка (только вирт.), WR≥55% — «лучшая» (в PO, если включён переключатель), WR<48% — отсеяна (не сканируется).
- Бэктест по истории убран: PO отдаёт свечи медленно (>60 с на 300 свечей × 20 пар).
- 2026-06: DSL расширен: Stochastic 14/3/3 (%K/%D, сглаживание как в PO), `stoch_double` (второй горб в зоне 80/20), `double` (двойная вершина/впадина цены), `expiry_mode: stoch_halfwave` (экспирация = средняя полуволна %K 80→20 на этой паре, 1–12 свечей). Скан берёт 80 свечей.
- Создан сигнал пользователя «Вторая волна» (M5, вниз, 4 скриншота) — мониторинг выключен, включает пользователь.

## 2026-06 — Проверка своих сигналов на истории
- `ownsig.run_history`: до 900 прошлых свечей (candles + страницы end_time) по 20 парам × отмеченным ТФ → `history.combos`. Запуск: после обучения, кнопка «Проверить сейчас», каждую ночь в 03:00 (signal_tz). ~7 мин.
- Статус `loser_hist`: на истории ≥5 входов и WR<48% → пара не сканируется; сильные всё равно проверяются живьём (8 сделок). При наличии истории сразу сканируются все отмеченные ТФ. Volume ИИ игнорирует.

## 2026-06 — Отдельные счета Pocket Option по каналам
- `poaccounts.py` + settings.po_accounts [{id,name,account,ssid(secret),channels,fixed_amount?,percent?,max_daily_loss?,max_trades_per_day?,mg_step}].
- Канал → один отдельный счёт (выбор у другого снимается). Остальные каналы — основной счёт. Ставки общие, переопределение по счёту. Дневные лимиты и шаг мартингейла — по счёту. keep_loop раз в 5 мин держит счета подключёнными на сервере. SSID не отдаётся в API.
- Вход по логину/паролю PO невозможен (капча) — SSID вводится один раз.

## 2026-06 — Тест системы
- Кнопка «Тест системы» в шапке → `POST /api/tester/run {demo_trade}`: сервер/БД, Telegram и молчащие каналы, PO (подключение, SSID-прогноз, выплаты), автоторговля, подписка, пауза, дневные лимиты, ИИ-разбор, отдельные счета, YouTube cookies, свои сигналы; опционально ставка $1 на DEMO (на REAL не ставит). Ответ: уровень ok/warn/fail, «Что сделать» и «Исправить» (`POST /api/tester/fix`: tg_reconnect, po_reconnect, poacc:<id>).

## 2026-06 — График баланса отдельных счетов
- В карточке каждого отдельного счёта (терминал): белая линия баланса (левая шкала) + пунктир накопленной прибыли каждого его канала (правая шкала), итоги по каналам.
- `GET /api/po-accounts/{aid}/chart`: баланс берётся из `balance_after` (теперь пишется после каждой реальной сделки), более старые точки восстанавливаются назад от текущего баланса; пополнения/снятия не учитываются.

## 2026-06 — Сброс блокировки автоторговли
- Панель бота: «Сбросить и начать торговлю» (`POST /api/bot/reset-limits`): `limits_reset_at` = сейчас (дневные лимиты сделок/убытка считаются с этого момента, для всех счетов), автоторговля включается. Паузы каналов и прочее не трогаются. `/status` отдаёт `daily_block`, `limits_reset_at`.

## 2026-06 — Автозагрузка cookies YouTube (расширение Chrome)
- `ytext.py`: `GET /api/youtube/ext/extension.zip?app=<origin>` — MV3-расширение с личным токеном (хеш в settings.yt_ext_token_hash; повторное скачивание отзывает старое). Расширение раз в 15 мин спрашивает `/need` (нет cookies, старше 6 ч или добавлен новый YouTube-канал → `yt_cookies_need`) и шлёт `/push` (JSON cookies → Netscape). Клик по значку — принудительная отправка.
- В панели YouTube: блок «Автозагрузка» со статусом и инструкцией установки.

## 2026-06 — Авто-SSID Pocket Option через расширение
- То же расширение (v2 «Signal Hub · помощник бота»): content script в MAIN world на pocketoption.com/po.trade перехватывает `WebSocket.send` с `42["auth",...]` → `POST /api/youtube/ext/po-ssid`.
- Сопоставление: isDemo → DEMO/REAL; основной счёт обновляется, если его PO uid совпадает (или не известен); отдельные счета — по совпадению PO uid (uid берётся из сохранённого SSID) или пустому SSID. Переподключение сразу, `watch.on_ssid_saved` ведёт возраст.
- `GET /po-need` (раз в 15 мин, не чаще раза в 50 мин): если SSID скоро истечёт/не работает/счёт без SSID → расширение открывает PO в фоновой вкладке и закрывает её после получения SSID (макс 90 с). Клик по значку — принудительно.
- Telegram-стабильность в production: запрошен RCA у deployer (ожидается).

## 2026-06 — Стабильность Telegram в production (RCA от deployer)
- Причина «отключений»: в production 2 реплики; ведомый под не достучался до лидера по :8001 (30k ошибок) и отвечал сам — из процесса без Telegram → статус мигал «отключён». Сама сессия Telethon стабильна.
- Исправление `cluster.py`: лидер публикует `addrs` (:8001 и nginx :8080), ведомый пробует их по очереди с повтором и запоминает рабочий; при недоступности лидера отвечает 503 + `x-cluster-retry` (без «отключён»), фронтенд (api.js) повторяет запрос до 4 раз (POST — только если запрос не дошёл). Добавлен лёгкий `GET /health`.
- Идеально: 1 реплика backend (настраивается только платформой).

## 2026-06 — Спецпроект: отсев короткой экспирации по истории и волатильности
- `expvol.py`: таблица проекта экспирация (≤30с/≤1м/≤3м/>3м) × σ пары (терции BBW истории проекта). Клетка короткой экспирации (≤3м) с ≥8 сделками и WR<45% → вход пропускается (`skip_reason: exp_vol`, «Пропуск: экспирация … при … волатильности — по истории WR …»).
- Ручной минимум: `exp_min_s` + `exp_min_vol` (всегда / от средней σ / только высокая σ). Настройки и цветная таблица — `ExpVolSettings.jsx` в настройках проекта; счётчик пропусков в статистике. `GET /api/special/projects/{pid}/expvol`.

## 2026-06 — Баг: 403 после долгой работы на спецпроекте (production)
- RCA (deployer): сессия обрывалась при временной ошибке обновления токена (сеть/503 при переключении серверов) → выход на /login → «Войти через Google» → шлюз Emergent OAuth отвечал 403 (платформенная сторона).
- Исправление: `refreshSession()` повторяет обновление при сетевых/5xx ошибках, выход только при настоящем 401; keep-alive обновление каждые 10 мин и при возврате на вкладку; `check()` при старте повторяет /auth/me; подавление необработанных 401 в index.js; подсказка под кнопкой Google (`google-403-hint`). Проверено testing agent (iteration_38) + скриншот.

## 2026-06 — Спецпроект: режим «ИИ-торговля»
- `backend/aitrade.py`: самообучающийся наивный Байес по истории проекта (задержка с учётом пинга, σ, экспирация, направление, выплата, час/день, смены направления и размах на окне робота из скриншота, пинг/разброс). Решение: как у трейдера / разворот / пауза (порог безубыточности по выплате + 3%). Пауза → виртуальный исход (series.virtual) для дообучения. Пинг TCP до PO каждую секунду пока идут кадры/открыт блок.
- `reverse_mode="ai"`, `GET /api/special/projects/{pid}/ai`, линия «ИИ-торговля» на графике (walk-forward), `ai_skipped` в статистике. `video.py` теперь также читает `chart.flips/swing`.
- UI: кнопка «ИИ-торговля» в «Направление сделок», `AiTradeBox.jsx`. Проверено testing agent (iteration_39, 100%).

## 2026-06 — Баг: Pocket Option «missing required field session» / «key must be a string» (production)
- RCA (deployer): в settings сохранены не те SSID — demo: кадр сокета графика `{"sessionToken","uid","lang","currentUrl","isChart"}`; real: двойные скобки `{{ }}`. Верные SSID лежат в projects.ssid_*.
- Исправление: `po_client.fix_ssid()` (убирает кавычки/пробелы/экранирование/`{{}}`, добавляет 42, отклоняет sessionToken-кадр с понятной инструкцией) — при сохранении (settings, проекты, доп. счета) и при подключении; зеркала PO (api-eu/msk/spb/us-south/asia) при таймауте; расширение v2.1 ловит только кадр с "session", `/po-ssid` игнорирует чужие кадры. Обновлена инструкция «Как получить SSID?».

## 2026-11-29 — Вкладка «Сверка» + статистика каналов + вход на закрытии свечи
- `backend/recon.py` (/api/recon): загрузка истории канала из Telegram (iter_messages → ch_history; без Telegram — сохранённые ботом сигналы), разбор (сессионный парсер / LLM ≤400 сообщений), сделки трейдера, проверка по 1-мин свечам PO (REAL-счёт приоритетно, кеш po_candles), сопоставление с нашими входами (точно/поздно/против/пропуск/только мы), статистика (WR по свечам, с 1-го раза, серии, отчёты=свечи, покрытие, наш WR/P&L, сдвиг входа, по часам/парам).
- engine: `run_plan_candle` — для каналов с candle_sync (по умолчанию сессионные, GOODTRADE) план «зайдёт/не зайдёт» решается по тикам PO за 1 с до закрытия свечи и сделка открывается за 0,5 с до новой свечи (gate_branch/fire_wait); опоздавшие «открыли» (>5 с) не торгуются, только обновляют состояние; если пара не объявлена — прошлая пара канала за 24 ч.
- UI: страница /recon (nav «Сверка», ссылка из ленты сигналов). Проверено testing agent iteration_40 (100%), мелкие замечания исправлены (часовой пояс, дни, 404).
- Также исправлена ошибка сборки в PocketPanel (JSX-фигурные скобки в инструкции SSID).

## 2026-11-29 — Вечерний отчёт сверки в Telegram
- `recon.day_report()` (сделки трейдера за день, WR по свечам PO, наши входы точно/поздно/против, пропуски с причиной) добавлен в существующий дневной отчёт `reports.tick` (в report_hour, по умолчанию 21:00). Настройка `recon_report` (вкл. по умолчанию). Эндпоинты GET /api/recon/day-report, POST /api/recon/day-report/send. UI-блок `ReconReport.jsx` на /recon. Сверка теперь берёт причину пропуска из собственного сигнала и для каналов без времени входа сверяет по времени сообщения.

## 2026-11-30 — Баг: сервер перезапускается при бэктесте своих сигналов (production)
- Причина (вероятная): candle_rules.backtest (O(n²), 1–2.5 с на пару × 60) выполнялся синхронно в event loop → сервер переставал отвечать.
- Исправление: окно 200 свечей на точку (результаты те же, ×2 быстрее) + выполнение в отдельном процессе (ProcessPoolExecutor spawn, 1 воркер) — ownsig._pool(). Preview: полный прогон 60 пар/702 с, /health всё время ~1 мс.

## 2026-11-30 — Свои сигналы: самоанализ проигрышей + коррекция (100 итераций)
- `backend/corr_engine.py`: быстрый оценщик правил на кеше свечей (own_candles, сохраняется проверкой на истории), анализ проигрышей по факторам (часы, ТФ, пара, %K, провал между горбами, тело свечи, тренд, экспирация), hill-climbing 100 итераций (пороги, вкл/выкл условий, новые фильтры body/rsi/trend/bb, экспирация, skip_hours_utc), цель — прибыль на 70% истории; применяется только если не хуже на последних 30%.
- `backend/owncorr.py`: GET /api/own/signals/{sid}/losses, GET/POST /correction, POST /correction/rollback; работает в отдельном процессе (ownsig._pool), после ночной проверки повторяется при включённой коррекции. candle_rules: off-условия, expiry_mult; скан учитывает skip_hours_utc. Shutdown убивает воркеры пула (раньше зависал hot-reload).
- UI `OwnCorrection.jsx`. Testing agent iteration_41 (backend 7/7; баг с живым прогрессом исправлен и проверен скриншотом).

## 2026-12-01 — Переключатель «заранее» (чтение сигнала заранее) в каналах Telegram
- Канал: `candle_sync` (переключатель `tg-channel-ahead-<id>` в панели Telegram; по умолчанию вкл. для сессионных). `backend/ahead.py`: ИИ (gpt-5.4-mini) понимает сообщение с контекстом 8 прошлых сообщений канала → open/plan в формате сессии (пара, время, направление, plan_win/plan_loss). Работает для режимов Авто/ИИ/Сессии, когда регулярный разбор сессий не сработал.
- Будущая сделка ставится ровно к объявленной минуте (fire_at = минута − 0,5 с, до 30 мин вперёд); план решается по цвету свечи трейдера (тики PO) за 1 с до закрытия; run_plan_candle окно до 30 мин. Проверено симуляцией: вход 22:00:59.95, ветка «не зайдёт» → перекрытие 22:01:59.68.

## 2026-12-02 — Своя экспирация канала + фиксы «заранее»
- Канал: `exp_override` + `exp_override_s` (5–14400 с), UI `ExpiryOverride.jsx` (таймер, переключатель `tg-channel-exp-on-<id>`, поле `tg-channel-exp-sec-<id>`). В `engine.execute` перекрывает любую экспирацию (сигнал, сессия, план, ручной режим, YouTube). Проверено: сигнал «на 3 минуты» → сделки 30 с.
- «Заранее»: ИИ переводит 12-часовое время и часовой пояс сообщения (Дубай и т.п.) во время канала, читает длительность («на 5 минут» = 300). Сделка без времени или с временем в прошлом >2 мин / дальше 30 мин идёт обычным путём (раньше пропускалась).

## 2026-12-02 — Снимки графика для каналов + свои сигналы в списке каналов
- `backend/snap.py` (/api/snap): снимок PO одной картинкой (matplotlib: свечи+BB20/2, Stoch 14/3/3, RSI14, линия входа, стрелка), хранение в Object Storage (db.snaps). «Изучить проигрышные сделки»: до 8 минусов + 8 плюсов канала → gpt-5.4 vision → уроки (db.ch_snap). Фильтр `snap_guard` + `snap_threshold` (30–95, по умолчанию 70): в run_real перед ставкой снимок → gpt-5.4-mini оценивает p_loss; если выше порога — реальная сделка не открывается (виртуальная идёт), решение в signal.snap. Для веток плана на закрытии свечи фильтр не применяется (нет времени).
- UI: камера `SnapButton.jsx` в строке канала; `OwnChannelsList.jsx` — свои сигналы в панели Telegram с переключателем PO (real). Testing agent iteration_42: 100%.

## 2026-12-02 — Свои сигналы: те же настройки торговли, что у каналов
- `PUT /api/own/channels/{sid}` (mult, priority, schedule/hours, exp_override/exp_override_s), `GET /api/own/channels`; /api/snap/{cid} принимает и id «own:…». UI `OwnChannelsList.jsx` в панели Telegram: множитель, приоритет, расписание, фильтр по снимкам, своя экспирация, PO. MultInput вынесен в `MultInput.jsx`.

## 2026-12-02 — Разбор сессии Goodtrade в Telegram
- `backend/sessrep.py`: сессия = сообщения канала с паузами ≤40 мин; конец — «закончим/на сегодня всё» (+3 мин) или 40 мин тишины. Автоотправка (из report_loop, раз в минуту, дедуп `db.session_reports`): разбор каждой сделки (свеча PO open→close, отчёт трейдера, наш вход/сдвиг/счёт/P&L или причина пропуска) + итог сессии. Настройка `session_report`. API: GET /api/recon/session/{cid}, POST /api/recon/session/{cid}/send. UI: `recon/SessionReport.jsx` на странице «Сверка». Только каналы с «Goodtrade» в названии.

## 2026-12-02 — Ресурсы, VPS, «заранее» везде, сверка по свечам, закрытие виртуальных сделок
- `resmon.py` + `/resources` (админ): CPU/RAM/диск/сеть/цикл сервера/Mongo/пинг PO каждые 15 с, история 7 дней (TTL), watchdog замираний >1 с со стеком, рекомендация VPS.
- Найдено: конструктор PocketOptionAsync держит процессор ~10 с → после неудачного подключения повтор с тем же SSID не раньше чем через 15 мин (`po_client._FAIL`).
- «Сигнал заранее»: спецпроект (`ahead`, экран + голос вкладки, вход ровно в объявленную минуту; `ahead_live.py`, POST /api/special/projects/{pid}/audio), YouTube (`candle_sync`; готовит пару к минуте, вход только по экрану — правило Voice→Video сохранено), Telegram. В ahead.parse часовой пояс сдвигается, только если он назван в тексте.
- `candlecheck.py`: каждая закрытая сделка сверяется со свечой PO (candle_check ✓/✗/≈), знаки в ленте сигналов, таблице сделок, точки на графике демо-счёта и в Статистике (панель stats-candle).
- Виртуальные сделки: цена — живой PO (демо или реал), иначе история свечей PO окна сделки, иначе рыночная цена; выплата — живая с любого подключённого счёта, кэш ≤10 мин, иначе 70%.
- Тест iteration_43: 21/21 backend, UI всё прошло.

## 2026-12-03 — Забыли пароль + вход по ссылке (Emergent managed email)
- `backend/mailer.py` (Emergent managed email, from_name=EMAIL_FROM_NAME, guardrail gate). auth.py: /forgot (код 6 цифр + ссылка /reset?t=, копия кода в Telegram), /reset (код или токен), /login-link, /link-login; токены sha256, 15 мин, одноразовые, лимит 1 письмо/мин.
- UI: LoginPage «Забыли пароль?» / «Войти по ссылке на почту»; страницы /reset и /auth/link (EmailAuthPages.jsx).

## 2026-12-03 — «Фокус на канал»
- `backend/focus.py`: settings.focus {id,title,since}; GET/PUT/DELETE /api/focus. Пока включён: process_signal/process_voice/YT voice+video/спецпроект frame+audio других каналов отклоняются; YouTube-мониторы других каналов остановлены; на паузе отчёты (reports/sessrep), watch (ИИ-совет, фото графиков, SSID-прогноз), автонастройка optimizer, candlecheck, ночное обучение и сканы других «Своих сигналов». Работают: торговля и приём сигналов канала в фокусе, переподключение TG/PO (doctor), зоны волатильности, монитор ресурсов, оплата.
- UI: `FocusButton.jsx` (кнопка в строках TG, своих сигналов, YouTube, спецпроектов) + баннер в TopBar «Снять фокус».

## 2026-12-08 — Восстановление торговли, картинки Telegram, управляемые свои сигналы, подключение открытого кошелька

### Запрос и согласованные ограничения
- Пользователь: кнопка принудительного включения всех каналов и сброса зависших сделок/ошибок; чтение картинок (особенно первой в GOODTRADE SIGNALS); постоянные сигналы 24/7, отдельные настройки интервала и исторического WR строго выше настраиваемых 55%.
- Пользователь выбрал **«Сначала сверить с брокером»**. Дополнительно: собственные стратегии по подробному текстовому ТЗ без картинок; отдельная кнопка подключения SSID открытого кошелька Pocket Option.
- Реальные торговые операции, изменения Railway и публикация НЕ выполнялись. Обновлена текущая сборка. Существующие настройки DEMO/REAL не переводятся в REAL автоматически.

### Реализовано
1. **Восстановление**: `recovery.py`, `trade_reconcile.py`, `placement_gate.py`, `RecoveryButton.jsx`.
   - GET `/api/bot/recovery`, POST `/api/bot/recover`, GET `/api/bot/recovery/{job_id}`. Обязательное подтверждение со списком затрагиваемых счетов, предупреждением о REAL и отчётом; однократный Mongo-lock, журнал операции и сохранение истории.
   - Сначала проверяются подключения и известные ID брокера на исходном DEMO/REAL/дополнительном/проектном счёте. Сверка учитывает identity, asset, amount, статус; missing/NaN/противоречивый результат не превращается в DRAW. Кэш одного snapshot на счёт внутри операции.
   - Открытые сделки сохраняются, неизвестные переводятся в `reconciling`, не повторяются и блокируют новые входы своего канала/проекта до подтверждения. Локальные виртуальные зависания сбрасываются без выдуманных результатов или зачисления денег.
   - Включаются PO-флаги TG/YT/own и enabled спецпроектов, сбрасываются фокус, текущие лимиты/паузы/шаг MG; старые проигрыши больше не вызывают мгновенное повторное auto-disable. Настройки сумм, расписаний и риск-фильтров сохраняются; новые результаты снова учитываются.
   - Leader-local lock защищает окно отправки ордера и сохранения broker ID; повторная проверка паузы непосредственно перед place и в special. Normal/test settlement также больше не подставляет нулевой profit при неизвестном ответе. Перезапуск оставляет брокерские сделки на сверке вместо ложного закрытия.
2. **Изображения Telegram**: `tg_media.py`, `llm_json.py`, tg_client/hub/engine и SignalFeed.
   - Фото без подписи, документы изображений, подпись+изображение и упорядоченные альбомы; обработка по очереди канала, защита от повторов. Первое фото устанавливает пару/OTC сессии до следующего сообщения.
   - Реальное потоковое vision `gpt-5.4-mini`, нормализация Pillow/JPEG в памяти, ограничения размера. Скриншот графика не становится командой входа по кнопке/цвету свечи/старому ордеру. Неоднозначность/ошибка чтения показана в ленте без исполнения. Изображения не складываются в Mongo как Base64.
3. **Свои сигналы**: `ownscan.py`, `ownrules.py`, ownsig и `OwnScanControls.jsx`.
   - Три отдельных органа управления: «Отправлять сигналы 24/7», интервал 1–60 минут, фильтр исторического WR (по умолчанию строго >55%, настраивается 0–100%, можно отключить).
   - Проверяются только закрытые свечи всех выбранных ТФ; нет прежней зависимости от делимости текущей минуты. Минимум 5 исторических входов для каждой пары+ТФ; без истории фильтр не пропускает сигнал. Порог 55 блокирует ровно 55 и пропускает 55.1.
   - Общая лента через engine.process_signal; долговременная дедупликация по user/strategy/asset/TF/candle, Mongo lease, next_check_at, видимые состояния ожидания подключения/истории/свечей, ошибки и счётчики. Текущий существующий рыночный scan_loop сохранён, а не создан новый cron/timer. Skill scheduled-recurring-tasks изучен; platform cron >=15 минут не заменяет существующий 1-минутный рыночный watcher. Будущие регулярные отчёты — по skill отдельно.
   - Текст ТЗ до 20 000 символов при создании/редактировании; обучение без картинок от 20 символов. Проверка схемы машинных условий; непредставимые требования отклоняются, а не молча выбрасываются. После составления/изменения правил мониторинг выключен до подтверждения пользователя; история сбрасывается. Мутации ограничены user_id.
4. **Открытый кошелёк**: `open_wallet.py`, `open_wallet_extension.py`, `OpenWalletButton.jsx`, помощник 2.2 в ytext.
   - Отдельная кнопка в Pocket Option: выбор открытой вкладки через Chrome/Edge-помощник или ручной ввод скрытого SSID; определение DEMO/REAL и UID, явное подтверждение REAL.
   - API `/api/pocket/open-wallet/requests`, `/{id}/manual`, `/capture`, `/{id}`, `/{id}/connect`. Short-lived intent привязан к пользователю, 5 минут TTL, однократное atomic claim; SSID в staging зашифрован Fernet с domain-separated ключом из существующего JWT_SECRET, удаляется после выполнения. Ответы/ошибки не содержат SSID; Pydantic input не отражается в 422.
   - Подключение не разрешает торговлю: auto_trade выключается. Переключение основного кошелька блокируется при живых/неподтверждённых сделках или активной сверке. Нет автоматического переключения DEMO→REAL.
   - Расширение хранит SSID в chrome.storage.session по вкладке; в страницу приложения идут только метаданные. Строгие sender origin/frame/extension ID и HTTPS-host проверки. Закрытая/чужая/устаревшая вкладка не передаёт SSID. Backend дополнительно проверяет пользователя extension-token и intent; фальшивый bridge-ready не принимается без серверного статуса.
   - Helper ZIP генерируется только для явно доверенного origin из **CORS_ORIGINS**. Нельзя указывать произвольный HTTPS upload destination. В текущей среде CORS_ORIGINS настроен на её фактический preview URL. В другой среде переменная должна содержать точный адрес приложения (не `*`); ключ не секретный. Существующие подключения автоматически обновляются помощником только при совпадении ранее подтверждённого UID.
5. **Сопутствующее**: CORS больше не разрешает wildcard с credentials и не отражает любой Origin в 500. Исправлено переполнение MarketVol/TopBar; новые формы и таблица проверены на 320/768/1024/1440. Новые модальные close-кнопки имеют test IDs.

### Проверки и доказательства
- `/app/test_reports/iteration_44.json`: реальные AI text+image вызовы прошли; найдены finite-amount, expiry_seconds, awaited-placement race и мобильное переполнение — исправлены.
- `/app/test_reports/iteration_45.json`: 29/30, единственная оставшаяся проблема — произвольный origin в ZIP. Исправлена allowlist-проверкой ДО генерации токена, конфигурация обновлена, backend штатно перезапущен.
- **Итоговые повторы: 30/30**: `iter44_final.xml` (11), `iter45_wallet_final.xml` (11), `iter45_public_fixed.xml` (8), в `/app/test_reports/pytest/`. Восьмёрка включает реальное text-only AI обучение, проверку исправленного origin и выполнение сформированного worker JS в Node harness.
- Финальные F811-замечания в тестовом файле устранены явным экспортом общих fixtures через модуль; бизнес-код не менялся, wallet suite повторён после правки.
- Browser: отдельные кнопки, парольное поле/очистка SSID, REAL confirmation, интервал/WR с сохранением, state handling, все четыре ширины — прошли. `yarn build` и Python compileall — успешно.
- В приложении интеграции реальные, не заглушки. **В тестах брокер/Telethon/Chrome транспорт и frontend connect outcomes — MOCKED**; реальные ордера/подключения, установленный Chrome helper и production failover не тестировались. Реальные LLM vision/text проверены отдельно. Тестовые пользователи записаны в `memory/test_credentials.md`, реальных/admin учётных данных не меняли.

## 2026-12-08 — Поддержка ВСЕХ медиа-форматов Telegram для всех каналов
- **Что сделано**: Полная переработка `tg_media.py` — поддержка всех 12+ типов медиа Telegram.
- Визуальные (фото, все стикеры, GIF, видео, кружки) → извлечение кадра через ffmpeg/PIL → GPT Vision.
- Аудио (голосовые, аудиофайлы) → конвертация через ffmpeg → транскрипция Whisper.
- Документы: image/* и video/* → как визуальные; audio/* → как аудио; прочие → тип записывается.
- Animated TGS-стикеры → попытка Lottie render через ffmpeg, при неудаче — пометка, сообщение не отбрасывается.
- `tg_client._handler` → `has_media()` вместо `is_image()` — ни один формат не пропускается.
- `Aptfile` создан для установки ffmpeg на Railway.
- UI `SignalFeed.jsx` обновлён: отображение типов медиа, голосовых транскрипций, ошибок.
- **Тесты**: 41/41, frontend build OK.

## 2026-12-08 — Баг: GOODTRADE первый стикер/изображение не читается
- **Причина 1 (критическая)**: `tg_client._handler` проверял только `is_image(message)`, но стикеры Telegram — не photo и не document → **молча отбрасывались**. GOODTRADE отправляет стикер с парой первым сообщением → пара не устанавливается → все входы и перекрытия сессии идут без актива.
- **Причина 2**: `engine.process_signal` при ошибке изображения (`image_status="error"`) возвращал ошибку немедленно, даже если подпись содержала парсируемый текст (напр. «С первого раза» — отчёт о победе). Подпись не парсилась вообще.
- **Причина 3**: LLM-вызов `read_images` выполнялся однократно без retry; транзиентный таймаут API навсегда терял сигнал.
- **Исправления** (`tg_media.py`, `tg_client.py`, `engine.py`, `SignalFeed.jsx`):
  - Добавлены `is_sticker()` / `is_media()` — WebP/WebM стикеры обрабатываются как изображения (animated TGS исключены — не растровые).
  - `tg_client._handler` теперь использует `is_media()` вместо `is_image()`.
  - `tg_media.deliver` обрабатывает стикеры и фото единообразно: скачивает, нормализует, отправляет на GPT vision.
  - `_read_images_with_retry` — 1 повторная попытка через 2 сек при сбое LLM.
  - `engine.process_signal`: при `image_status="error"`, если есть текст подписи — не возвращает error, а продолжает парсинг текста; ошибка записывается в `image_note`.
  - `SignalFeed.jsx`: отображение стикеров, image_note для частичных ошибок.
- **Тесты**: 31/31 (iter44+iter45+iter46), frontend build OK.

## 2026-12-08 — Баг: свои сигналы 24/7 не выдавали сигналы
- **Причина 1**: `run_history` молча завершался при разрыве PO, повторной попытки не было до 03:00. Скан видел `history=None` → блокировал ВСЕ сигналы в `waiting_history`.
- **Причина 2**: у старых сигналов (до добавления фичи) отсутствовали поля `wr_filter`/`min_wr` → неопределённое поведение фильтров.
- **Причина 3**: таймаут одного ТФ свечей помечал весь цикл проверки как ошибку, даже если другие ТФ были доступны.
- **Исправления** (`ownscan.py`, `ownsig.py`, `OwnScanControls.jsx`):
  - `_ensure_history()` автоматически запускает `run_history` при каждом цикле скана, если история отсутствует и PO подключён.
  - `_migrate_defaults()` при старте `scan_loop` проставляет `wr_filter=True, min_wr=55` на сигналы без этих полей.
  - Частичный успех: если один ТФ не загрузился, другие продолжают проверяться.
  - Информативные статусы: «Запущена проверка на истории», «Проверено N пар·ТФ, сетапов нет», «Совпало N · отсеяно по WR M (из K пар·ТФ прошли WR: L)».
  - `run_history` логирует причину молчаливого завершения вместо выхода без следа.
- **Тесты**: 23/23 (iter44+iter45), 66/66 прочих, frontend build OK. В preview PO не подключён → ожидаемый TimeoutError; на Railway (production) с подключённым PO проблема должна быть решена.

### Приоритетный остаток
- **P0 перед следующей публикацией**: остаётся прежняя SSRF-находка для произвольного YouTube URL (не считать устранённой ограничением origin помощника); нужен отдельный URL/IP/redirect guard. CORS-находка исправлена и проверена в текущей сборке.
- **P1 пользовательская проверка**: установить helper 2.2, проверить получение SSID собственной открытой вкладки, затем DEMO-сценарий. REAL включать только осознанно. Подтвердить первую настоящую GOODTRADE-картинку в живом Telegram-сеансе.
- **P1 Railway**: текущая сборка не синхронизирована с отдельно изменённой Railway-версией. Старый `/own/signals/{id}/fire` 500, channel flags и auto-disable в Railway не исправлялись и настройки не менялись; нужен актуальный код/отдельное разрешение. Region/replicas из прежнего handoff не считать подтверждёнными.
- **P1 прежние вопросы**: production 403 и end-to-end доставка reset/magic link не подтверждены; фактическое расписание AI 07:00 и screenshot каждые 3 часа требует проверки через scheduled-recurring-tasks.
- **P2**: проверить multi-pod recovery/leader failover с отдельными нагрузочными тестами; добавить уведомление в Telegram о блокировке канала и точной причине.

## 2026-12-10 — Late «если зайдёт / не зайдёт» plan messages
- Telegram plan message arriving >5 s into the candle: current candle skipped (no extra late entry), plan decides at the close (run_plan_candle) even without candle_sync.
- Skipped row note now updated with the plan outcome ("вход по плану в HH:MM: покупка/продажа").
- Test: backend/tests/test_iter47_late_plan.py

## 2026-12-10 — YouTube: trading from on-screen captions
- /listen → mode «Субтитры (ИИ)»: screen/tab capture, user draws a box over Chrome Live Caption or YouTube CC; frame sent only on change (≥1.2 s).
- POST /api/youtube/voice/caption {channel_id, image}: Gemini 2.5 Flash reads caption text (backend/captions.py), only new words of scrolling captions are kept, then fed to the voice detector (separate listener).
- Caption-origin signals (sig.caption=True) bypass yt_prepare and trade directly through the normal pipeline (auto-trade switch, volatility, overlaps, limits still apply).
- Tests: tests/test_iter48_captions.py; E2E via curl verified pair + «открываю продажу/покупку» detected and routed to execution.
- 2026-12-10: «Следи за видео из области экрана» — button on /listen (screen capture, no audio, independent of sound mode, region per channel) + per-channel link in YouTube panel (/listen?ch=ID, auto-enables «видео»).
- 2026-12-10: Own signals 24/7 fix — run_history crashed on history=null ("$set history.running") outside try → signal stuck in _hist_busy forever (waiting_history). Fixed (whole-object $set inside try). Live candles: candles_many now in batches of 4 with 150 s budget, partial results kept (M5×80 candles timed out every scan since 02.12). Test: tests/test_iter49_own_history_null.py.
