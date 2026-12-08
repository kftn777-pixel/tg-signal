# Iter45 encrypted open-wallet staging, fake-only broker connections and placement serialization.
import asyncio
import json
import time
import uuid
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest
from fastapi import BackgroundTasks, HTTPException
import test_iter44_safety as safety_fixtures
import db as store
import open_wallet as ow
import ytext, special, recovery, hub, engine, volatility, placement_gate, elog

# Re-export shared pytest fixtures without shadowing imported names in test arguments.
loop = safety_fixtures.loop
isolated = safety_fixtures.isolated

FAKE = 'TEST_NOT_A_REAL_SESSION_45'
def frame(mode=1, **extra):
    return '42'+json.dumps(['auth',{'session':FAKE,'uid':454545,'isDemo':mode,**extra}])

@pytest.fixture
def wallet(isolated,loop,monkeypatch):
    uid,db,po=isolated
    for mod in (ow,ytext,special,elog): monkeypatch.setattr(mod,'db',db)
    po.connect=AsyncMock();po.disconnect=AsyncMock()
    po.client.buy=AsyncMock(side_effect=AssertionError('FORBIDDEN ACTUAL BUY'))
    po.client.sell=AsyncMock(side_effect=AssertionError('FORBIDDEN ACTUAL SELL'))
    monkeypatch.setattr(elog,'event',AsyncMock())
    yield uid,db,po
    async def clean():
        await db.wallet_requests.delete_many({'user_id':uid})
        await db.users.delete_one({'user_id':uid})
    loop.run_until_complete(clean())
    placement_gate._locks.pop(uid,None)

async def ready(uid,mode=1):
    r=await ow.begin({'user_id':uid})
    return await ow.stage(uid,r.request_id,frame(mode))

def test_01_staging_encrypted_and_tenant(loop,wallet):
    uid,db,po=wallet
    async def run():
        r=await ready(uid)
        assert r.account=='demo' and r.broker_uid=='454545' and FAKE not in r.model_dump_json()
        doc=await db.wallet_requests.find_one({'id':r.request_id,'user_id':uid})
        assert FAKE not in json.dumps(doc,default=str) and ow.cipher().decrypt(doc['sealed'].encode()).decode()==frame()
        with pytest.raises(HTTPException) as e: await ow.status(r.request_id,{'user_id':'TEST_wrong'})
        assert e.value.status_code==404
        with pytest.raises(HTTPException) as e: await ow.stage('TEST_wrong',r.request_id,frame())
        assert e.value.status_code==409
        with pytest.raises(HTTPException): await ow.stage(uid,r.request_id,frame())
        indexes=await db.wallet_requests.index_information()
        assert any(v.get('expireAfterSeconds')==0 and v['key']==[('expires_at',1)] for v in indexes.values())
    loop.run_until_complete(run())

def test_10_unhandled_error_cors_no_reflection(loop):
    import server
    from starlette.requests import Request
    request=Request({'type':'http','method':'GET','path':'/api/TEST_only','headers':[(b'origin',b'https://TEST-unconfigured.invalid')]})
    response=loop.run_until_complete(server.unhandled(request,RuntimeError('TEST synthetic exception')))
    assert response.status_code==500 and 'access-control-allow-origin' not in response.headers
    assert json.loads(response.body)['detail']=='Внутренняя ошибка сервера, попробуйте ещё раз'

def test_02_malformed_missing_mode_graph_and_expiry(loop,wallet):
    uid,db,po=wallet
    async def run():
        r=await ow.begin({'user_id':uid})
        for raw in ('TEST_bad_payload', '42["auth",{"sessionToken":"TEST_fake","currentUrl":"TEST"}]','42["auth",{"session":"TEST_fake","uid":45}]',frame(2)):
            with pytest.raises(HTTPException) as e: await ow.stage(uid,r.request_id,raw)
            assert e.value.status_code==400 and 'TEST_fake' not in e.value.detail
        await db.wallet_requests.update_one({'id':r.request_id,'user_id':uid},{'$set':{'expires_at':store.now()-timedelta(seconds=1)}})
        with pytest.raises(HTTPException):await ow.stage(uid,r.request_id,frame())
        with pytest.raises(HTTPException):await ow.status(r.request_id,{'user_id':uid})
    loop.run_until_complete(run())

def test_03_real_confirmation_and_concurrent_claim(loop,wallet):
    uid,db,po=wallet
    async def run():
        r=await ready(uid,0)
        with pytest.raises(HTTPException) as e:await ow.connect(r.request_id,ow.ConnectInput(),BackgroundTasks(),{'user_id':uid})
        assert e.value.status_code==400
        tasks=[BackgroundTasks(),BackgroundTasks()]
        out=await asyncio.gather(*(ow.connect(r.request_id,ow.ConnectInput(confirm_real=True),t,{'user_id':uid}) for t in tasks),return_exceptions=True)
        assert sum(isinstance(x,ow.WalletView) for x in out)==1
        assert sum(len(t.tasks) for t in tasks)==1
        po.is_demo=False
        await asyncio.gather(*(t() for t in tasks))
        po.connect.assert_awaited_once_with(frame(0),'real')
        d=await db.wallet_requests.find_one({'id':r.request_id,'user_id':uid})
        assert d['state']=='connected' and 'sealed' not in d
        s=await store.get_settings(uid)
        assert s['auto_trade'] is False and s['po_account']=='real'
        # Remove dummy saved credentials before yielding control back to any server task.
        await store.update_settings(uid,{'po_ssid_real':'','po_autoconnect':False})
        with pytest.raises(HTTPException):await ow.connect(r.request_id,ow.ConnectInput(confirm_real=True),BackgroundTasks(),{'user_id':uid})
    loop.run_until_complete(run())

def test_04_failure_is_controlled_and_erases_staging(loop,wallet):
    uid,db,po=wallet
    async def run():
        r=await ready(uid)
        po.connect.side_effect=ValueError('LEAK '+FAKE)
        tasks=BackgroundTasks();await ow.connect(r.request_id,ow.ConnectInput(),tasks,{'user_id':uid});await tasks()
        d=await db.wallet_requests.find_one({'id':r.request_id,'user_id':uid})
        assert d['state']=='error' and 'sealed' not in d and FAKE not in d['error']
        assert not (await store.get_settings(uid)).get('po_ssid_demo')
    loop.run_until_complete(run())

def test_05_active_and_recovery_block_switch(loop,wallet):
    uid,db,po=wallet
    async def run():
        for block in ('open','reconciling','recovery'):
            r=await ready(uid)
            tid='TEST_'+uuid.uuid4().hex
            if block=='recovery':await store.update_settings(uid,{'recovery_running_until':store.iso(store.now()+timedelta(minutes=1))})
            else:await db.trades.insert_one({'id':tid,'user_id':uid,'kind':'pocket','status':block})
            tasks=BackgroundTasks();await ow.connect(r.request_id,ow.ConnectInput(),tasks,{'user_id':uid});await tasks()
            d=await db.wallet_requests.find_one({'id':r.request_id,'user_id':uid})
            assert d['state']=='error' and 'sealed' not in d
            po.connect.assert_not_awaited()
            await db.trades.delete_one({'id':tid,'user_id':uid})
            await store.update_settings(uid,{'recovery_running_until':None})
    loop.run_until_complete(run())

def test_06_capture_token_owner_and_refresh_unknown(loop,wallet):
    uid,db,po=wallet
    async def run():
        token='TEST_TOKEN_'+uuid.uuid4().hex
        await store.update_settings(uid,{'yt_ext_token_hash':ytext._h(token)})
        r=await ow.begin({'user_id':uid})
        with pytest.raises(HTTPException) as e:await ow.capture(ow.ExtensionInput(request_id=r.request_id,ssid=frame()),'TEST_invalid')
        assert e.value.status_code==401
        r2=await ow.capture(ow.ExtensionInput(request_id=r.request_id,ssid=frame()),token)
        assert r2.state=='ready'
        foreign=await ow.begin({'user_id':uid})
        # Temporarily transfer only this test-created staging row; token must not capture it.
        await db.wallet_requests.update_one({'id':foreign.request_id,'user_id':uid},{'$set':{'user_id':'TEST_other45'}})
        try:
            with pytest.raises(HTTPException) as e:await ow.capture(ow.ExtensionInput(request_id=foreign.request_id,ssid=frame()),token)
            assert e.value.status_code==409
        finally:await db.wallet_requests.delete_one({'id':foreign.request_id,'user_id':'TEST_other45'})
        out=await ytext.po_ssid(ytext.SsidIn(ssid=frame()),token)
        assert out['updated']==[] and not (await store.get_settings(uid)).get('po_ssid_demo')
        po.connect.assert_not_awaited()
    loop.run_until_complete(run())

def test_07_special_recovery_race(loop,wallet,monkeypatch):
    uid,db,po=wallet
    monkeypatch.setattr(special,'po_of',lambda _:po)
    monkeypatch.setattr(volatility,'indicators',AsyncMock(return_value=None))
    async def run():
        pid='TEST_'+uuid.uuid4().hex
        p={'id':pid,'user_id':uid,'name':'TEST_race','enabled':True,'min_stake':1,'max_stake':5,'min_payout':0,'vol_skip':False,'vol_skip_main':False,'exp_auto':False}
        await db.projects.insert_one(dict(p))
        async def balance():
            await store.update_settings(uid,{'recovery_running_until':store.iso(store.now()+timedelta(minutes=1))})
            return 100
        po.balance.side_effect=balance
        await special.copy_trade(uid,p,{'asset':'EURUSD','otc':False,'direction':'call','expiry':60},time.time(),None)
        po.client.buy.assert_not_awaited();po.client.sell.assert_not_awaited()
        row=await db.trades.find_one({'user_id':uid,'project_id':pid})
        assert row['status']=='skipped' and row['po_identity']=='TEST_identity'
    loop.run_until_complete(run())

def test_08_engine_lock_blocks_and_rechecks(loop,wallet,monkeypatch):
    uid,db,po=wallet
    monkeypatch.setattr(engine,'check_streak',AsyncMock())
    monkeypatch.setattr(engine,'daily_guard',AsyncMock(return_value=None))
    monkeypatch.setattr(engine,'channel_guard',AsyncMock(return_value=None))
    monkeypatch.setattr(engine,'place_any',AsyncMock(side_effect=AssertionError('FORBIDDEN ORDER')))
    reached=asyncio.Event()
    async def waiting(_):reached.set()
    monkeypatch.setattr(engine,'fire_wait',waiting)
    async def run():
        await store.update_settings(uid,{'auto_trade':True,'vol_filter':False})
        await db.users.insert_one({'user_id':uid,'trial_until':store.iso(store.now()+timedelta(days=1))})
        ctx={'uid':uid,'channel_id':-4400,'ch':None,'channel':'TEST','sig_id':'TEST_'+uuid.uuid4().hex,'real_enabled':True,'mult':1}
        p={'asset':'EURUSD','po_asset':'EURUSD','direction':'call','expiry_seconds':60}
        async with placement_gate.lock(uid):
            task=asyncio.create_task(engine.run_real(ctx,p,await store.get_settings(uid)))
            await asyncio.wait_for(reached.wait(),3)
            await asyncio.sleep(.03)
            assert not task.done();engine.place_any.assert_not_awaited()
            await store.update_settings(uid,{'recovery_running_until':store.iso(store.now()+timedelta(minutes=1))})
        await asyncio.wait_for(task,3)
        engine.place_any.assert_not_awaited()
    loop.run_until_complete(run())

@pytest.mark.parametrize('path',['engine','special'])
def test_09_recovery_waits_for_mock_order_and_persist(path,loop,wallet,monkeypatch):
    # MOCKED submission is intentionally paused; no actual broker order can be sent.
    uid,db,po=wallet
    entered=asyncio.Event();release=asyncio.Event();seen=[]
    async def order(*args):
        entered.set();await release.wait()
        return 'TEST_MOCK_BROKER_ID' if path=='engine' else ('TEST_MOCK_BROKER_ID',{})
    monkeypatch.setattr(engine,'place_any',AsyncMock(side_effect=order))
    po.client.buy.side_effect=order
    monkeypatch.setattr(engine,'check_streak',AsyncMock())
    monkeypatch.setattr(engine,'daily_guard',AsyncMock(return_value=None))
    monkeypatch.setattr(engine,'channel_guard',AsyncMock(return_value=None))
    monkeypatch.setattr(engine,'fire_wait',AsyncMock())
    monkeypatch.setattr(special,'po_of',lambda _:po)
    monkeypatch.setattr(volatility,'indicators',AsyncMock(return_value=None))
    monkeypatch.setattr(special,'refresh_threshold',AsyncMock())
    import delay
    monkeypatch.setattr(delay,'track',AsyncMock())
    po.payout=AsyncMock(return_value=0);po.client.check_win=AsyncMock(return_value={})
    async def accounts(u,s):
        row=await db.trades.find_one({'user_id':uid,'po_trade_id':'TEST_MOCK_BROKER_ID'})
        seen.append(bool(row));return []
    monkeypatch.setattr(recovery,'accounts',accounts)
    monkeypatch.setattr(recovery,'reconcile',AsyncMock(return_value='active'))
    async def run():
        await store.update_settings(uid,{'auto_trade':True,'vol_filter':False})
        await db.users.insert_one({'user_id':uid,'trial_until':store.iso(store.now()+timedelta(days=1))})
        job={'id':'TEST_'+uuid.uuid4().hex,'user_id':uid,'state':'running','started_at':store.iso()}
        await db.recovery_jobs.insert_one(dict(job))
        vol=asyncio.create_task(asyncio.Event().wait())
        if path=='engine':
            ctx={'uid':uid,'channel_id':-4400,'ch':None,'channel':'TEST','sig_id':'TEST_'+uuid.uuid4().hex,'real_enabled':True,'mult':1,'vol_task':vol}
            p={'asset':'EURUSD','po_asset':'EURUSD','direction':'call','expiry_seconds':60}
            task=asyncio.create_task(engine.run_real(ctx,p,await store.get_settings(uid)))
        else:
            p={'id':'TEST_'+uuid.uuid4().hex,'name':'TEST_lock','user_id':uid,'enabled':True,'min_stake':1,'max_stake':5,'min_payout':0,'vol_skip':False,'vol_skip_main':False,'exp_auto':False}
            await db.projects.insert_one(dict(p))
            task=asyncio.create_task(special.copy_trade(uid,p,{'asset':'EURUSD','otc':False,'direction':'call','expiry':60},time.time(),None))
        try:
            await asyncio.wait_for(entered.wait(),3)
            recovery_task=asyncio.create_task(recovery.run(uid,job['id']))
            await asyncio.sleep(.03)
            assert not recovery_task.done() and not (await store.get_settings(uid)).get('recovery_running_until')
            release.set()
            await asyncio.wait_for(recovery_task,3)
            assert seen==[True], 'Recovery ran before mocked broker ID was persisted'
        finally:
            release.set();task.cancel();vol.cancel()
            await asyncio.gather(task,vol,return_exceptions=True)
    loop.run_until_complete(run())