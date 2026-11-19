# Iteration 21: volatility.check_zones Telegram zone notifications (enter/leave, cooldown, hysteresis, grouping)
import asyncio
import sys
import uuid
from datetime import timedelta

sys.path.insert(0, "/app/backend")
import pytest
import volatility
import engine
import hub
from db import db, now, iso

UID = f"TEST_zone_{uuid.uuid4().hex[:8]}"
TH = {"ready": True, "threshold": {"indicator": "bbw", "value": 0.03, "wr_above": 30, "wr_below": 60}}
sent = []
cur = {"bbw": 0.035, "atr": 0.01}
ready_map = {}


async def fake_threshold(uid, asset, ch, strat):
    return ready_map.get((asset, ch, strat), TH)


async def fake_ind(po, a, b):
    return dict(cur)


async def fake_send(uid, msg):
    sent.append(msg)


def run(c):
    return asyncio.get_event_loop().run_until_complete(c)


@pytest.fixture(scope="module", autouse=True)
def setup():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    mp = pytest.MonkeyPatch()
    mp.setattr(volatility, "threshold", fake_threshold)
    mp.setattr(volatility, "indicators", fake_ind)
    mp.setattr(engine, "send_tg", fake_send)
    mp.setattr(hub, "po_for", lambda uid: None)
    t = iso(now() - timedelta(hours=1))
    docs = [{"id": f"TEST_{uuid.uuid4().hex}", "user_id": UID, "kind": "virtual", "status": "closed", "asset": "EURUSD",
             "channel_id": 111, "channel": "TEST_ChanA", "strategy": "fixed", "vol": {"bbw": 0.02}, "opened_at": t, "result": "win", "profit": 1}]
    run(db.trades.insert_many(docs))
    run(db.settings.insert_one({"_id": UID, "vol_filter": False}))
    yield
    run(db.trades.delete_many({"user_id": UID}))
    run(db.settings.delete_one({"_id": UID}))
    run(db.vol_zones.delete_many({"user_id": UID}))
    mp.undo()


def back_cooldown():
    run(db.vol_zones.update_many({"user_id": UID}, {"$inc": {"changed_at": -400}}))


def test_enter_zone_filter_off():
    sent.clear(); cur["bbw"] = 0.035
    n = run(volatility.check_zones(UID))
    assert n == 1 and len(sent) == 1
    m = sent[0]
    assert m.startswith("⚠️ Опасная волатильность: EUR/USD")
    assert "TEST_ChanA" in m and "Фикс." in m and "0.0350" in m and "0.0300" in m
    assert m.endswith("Фильтр выключен — ставки не блокируются.")
    st = run(db.vol_zones.find_one({"user_id": UID, "key": "EURUSD|111|fixed"}))
    assert st["in_zone"] is True and st["value"] == 0.035 and isinstance(st["changed_at"], float)


def test_repeat_no_send():
    sent.clear()
    assert run(volatility.check_zones(UID)) == 0 and sent == []


def test_cooldown_blocks_leave():
    sent.clear(); cur["bbw"] = 0.01
    assert run(volatility.check_zones(UID)) == 0 and sent == []
    assert run(db.vol_zones.find_one({"user_id": UID}))["in_zone"] is True


def test_hysteresis_keeps_zone():
    back_cooldown(); sent.clear(); cur["bbw"] = 0.028
    assert run(volatility.check_zones(UID)) == 0 and sent == []


def test_leave_zone():
    sent.clear(); cur["bbw"] = 0.026
    assert run(volatility.check_zones(UID)) == 1
    assert sent[0].startswith("✅ Волатильность в норме: EUR/USD")
    assert run(db.vol_zones.find_one({"user_id": UID}))["in_zone"] is False


def test_enter_filter_on_and_grouping():
    back_cooldown()
    run(db.settings.update_one({"_id": UID}, {"$set": {"vol_filter": True}}))
    t = iso(now() - timedelta(hours=1))
    run(db.trades.insert_many([
        {"id": f"TEST_{uuid.uuid4().hex}", "user_id": UID, "kind": "virtual", "status": "closed", "asset": "EURUSD",
         "channel_id": 222, "channel": "TEST_ChanB", "strategy": "martingale", "vol": {"bbw": 0.02}, "opened_at": t},
        {"id": f"TEST_{uuid.uuid4().hex}", "user_id": UID, "kind": "virtual", "status": "closed", "asset": "GBPUSD_otc",
         "channel_id": 333, "channel": "TEST_ChanC", "strategy": "fixed", "vol": {"bbw": 0.02}, "opened_at": t},
        {"id": f"TEST_{uuid.uuid4().hex}", "user_id": UID, "kind": "virtual", "status": "closed", "asset": "EURUSD",
         "channel_id": 444, "channel": "TEST_ChanD", "strategy": "fixed", "vol": {"bbw": 0.02}, "opened_at": t},
    ]))
    ready_map[("EURUSD", 444, "fixed")] = {"ready": False, "threshold": TH["threshold"]}
    sent.clear(); cur["bbw"] = 0.04
    n = run(volatility.check_zones(UID))
    assert n == 2 and len(sent) == 2
    eur = [m for m in sent if "EUR/USD" in m][0]
    gbp = [m for m in sent if "GBP/USD OTC" in m][0]
    assert "TEST_ChanA" in eur and "TEST_ChanB" in eur and "Мартингейл" in eur
    assert "TEST_ChanD" not in eur
    assert eur.endswith("Реальные ставки по этим связкам на паузе.")
    assert "TEST_ChanC" in gbp
    assert run(db.vol_zones.find_one({"user_id": UID, "key": "EURUSD|444|fixed"})) is None


def test_no_threshold_never_sends():
    ready_map[("EURUSD", 444, "fixed")] = {"ready": True, "threshold": None}
    sent.clear()
    run(volatility.check_zones(UID))
    assert not any("TEST_ChanD" in m for m in sent)
