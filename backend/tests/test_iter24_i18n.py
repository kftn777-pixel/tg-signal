# Iteration 24: RU/EN i18n - profile lang API, backend tr() for Telegram notifications, channel merge regression
import os
import re
import sys
import pytest
import requests

sys.path.insert(0, "/app/backend")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/") or open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].split()[0].rstrip("/")
ADMIN = {"email": "kftn777@gmail.com", "password": "Stk5zSjnoljyOG"}
USER = {"email": "voicetest1@example.com", "password": "Voice12345"}
CYR = re.compile(r"[А-Яа-яЁё]")


def login(creds):
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json=creds)
    if r.status_code != 200:
        pytest.skip(f"login failed {r.status_code}")
    return s


# --- Profile language API ---
class TestLangAPI:
    def test_set_en_and_me(self):
        s = login(USER)
        r = s.put(f"{BASE_URL}/api/auth/lang", json={"lang": "en"})
        assert r.status_code == 200 and r.json()["lang"] == "en"
        assert s.get(f"{BASE_URL}/api/auth/me").json()["lang"] == "en"
        # fresh login also returns lang
        s2 = login(USER)
        assert s2.get(f"{BASE_URL}/api/auth/me").json()["lang"] == "en"

    def test_set_ru(self):
        s = login(USER)
        r = s.put(f"{BASE_URL}/api/auth/lang", json={"lang": "ru"})
        assert r.status_code == 200 and r.json()["lang"] == "ru"
        assert s.get(f"{BASE_URL}/api/auth/me").json()["lang"] == "ru"

    @pytest.mark.parametrize("val", ["de", "", "EN", None])
    def test_invalid_lang(self, val):
        s = login(USER)
        r = s.put(f"{BASE_URL}/api/auth/lang", json={"lang": val})
        assert r.status_code == 422

    def test_unauth(self):
        r = requests.put(f"{BASE_URL}/api/auth/lang", json={"lang": "en"})
        assert r.status_code == 401


# --- backend tr() on notification templates ---
SAMPLES = [
    "✅ ВЫИГРЫШ · Pocket Option ДЕМО\nEURUSD ▲ ВВЕРХ · 60с · перекрытие\nСтавка: $10.00 → +9.20\nКанал: X\nЗа сегодня: +5.00 · Баланс: $100.00",
    "❌ ПРОИГРЫШ · Pocket Option РЕАЛ\nEURUSD ▼ ВНИЗ · 300с",
    "🧪 Демо · EURUSD_otc ▲ 60с\nФикс.: ✅ ВЫИГРЫШ +9.20\n% баланса: ➖ НИЧЬЯ +0.00\nМартингейл: ❌ ПРОИГРЫШ -10.00\nЗа сегодня (все стратегии): +5.00",
    "⛔ Реальные ставки для канала «Chan» выключены: WR за последние 20 сигналов 40.0% < 50%",
    "📊 Отчёт за 2026-01-10\nPocket Option: 3 сд · WR 66.7% · +5.00\n\n• Chan (PO выкл)\n  демо: 5 сиг · WR 60.0% · +2.00\n  PO: 3 сд · WR 66.7% · +5.00",
    "  совет (по истории всех пользователей): ставка 2% · ×2.2 · шагов 3 · стоп −20% · пауза 3 LOSS → прогноз +4.00%, просадка 3.0%\n  ⚠️ на истории убыточен — стоит выключить ставки",
    "⚖️ Сверка с трейдерами за 2026-01-10\n• Chan: отчётов 5, совпало 4, расхождений 1, ждут результата 1 (80%)\n  ✗ 10:00 EURUSD call: трейдер — плюс, бот — loss\nРасхождений нет ✅",
    "⚠️ Опасная волатильность: EUR/USD OTC\n• Chan · Фикс.: ширина Боллинджера 0.1234% ≥ порога 0.1000% (WR выше порога 30% против 60%)\nРеальные ставки по этим связкам на паузе.",
    "✅ Волатильность в норме: EUR/USD\n• Chan · Мартингейл: ATR 0.0100% < порога 0.0200% (WR выше порога 30% против 60%)\nРеальные ставки снова разрешены.",
    "Фильтр выключен — ставки не блокируются.",
    "💬 Поддержка · a@b.c:\nhello",
    "⭐ Отзыв 5/5 · a@b.c:\nok",
]


class TestBackendTr:
    def test_spec_example(self):
        from i18n import tr
        out = tr("✅ ВЫИГРЫШ · Pocket Option ДЕМО\nEURUSD ▲ ВВЕРХ · 60с · перекрытие", "en")
        assert out == "✅ WIN · Pocket Option DEMO\nEURUSD ▲ UP · 60s · overlap"

    def test_ru_passthrough(self):
        from i18n import tr
        for s in SAMPLES:
            assert tr(s, "ru") == s

    def test_samples_no_cyrillic(self):
        from i18n import tr
        left = {s: tr(s, "en") for s in SAMPLES if CYR.search(tr(s, "en"))}
        for k, v in left.items():
            print("LEFTOVER:", repr(v))
        assert not left


# --- Regression: PUT /telegram/channels merges unsent fields ---
class TestChannelMerge:
    def test_merge_keeps_extra_fields(self):
        s = login(ADMIN)
        st = s.get(f"{BASE_URL}/api/settings")
        assert st.status_code == 200
        chans = st.json().get("tg_channels", [])
        if not chans:
            pytest.skip("admin has no tg channels")
        # re-send the same channels with only id/title/real/mult (as UI does) -> extra fields must survive
        body = {"channels": [{"id": c["id"], "title": c.get("title", ""), "real": c.get("real", True), "mult": c.get("mult", 1.0)} for c in chans]}
        r = s.put(f"{BASE_URL}/api/telegram/channels", json=body)
        assert r.status_code == 200
        after = {c["id"]: c for c in r.json()["channels"]}
        for c in chans:
            for k, v in c.items():
                assert after[c["id"]].get(k) == v, f"field {k} lost/changed on channel {c['id']}"
