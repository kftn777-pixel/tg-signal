"""Isolated UI fixture with MOCKED history; exact-ID cleanup only, never real broker credentials."""
import json
import sys
from pathlib import Path
import requests
from dotenv import dotenv_values
from pymongo import MongoClient

base=dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL'].rstrip('/')
a=json.loads(Path('/app/test_reports/iter44_accounts.json').read_text())[0]
s=requests.Session();s.post(base+'/api/auth/login',json={k:a[k] for k in ('email','password')},timeout=30).raise_for_status()
env=dotenv_values('/app/backend/.env');client=MongoClient(env['MONGO_URL']);db=client[env['DB_NAME']]
path=Path('/app/test_reports/iter45_ui_fixture.json')
if len(sys.argv)>1 and sys.argv[1]=='cleanup':
    ids=json.loads(path.read_text())
    s.delete(base+'/api/own/signals/'+ids['strategy_id'],timeout=30).raise_for_status()
    wp=Path('/app/test_reports/iter45_ui_wallet_ids.json')
    for rid in json.loads(wp.read_text()) if wp.exists() else []:
        db.wallet_requests.delete_one({'id':rid,'user_id':a['user_id']})
    print('Exact-ID UI cleanup complete')
else:
    r=s.post(base+'/api/own/signals',json={'name':'TEST_iter45_UI','description':'Текстовая стратегия M5 RSI14 < 30 CALL на одну свечу.'},timeout=30);r.raise_for_status()
    sid=r.json()['id'];path.write_text(json.dumps({'strategy_id':sid}))
    rules=json.loads(Path('/app/test_reports/iter44_trained.json').read_text())['rules']
    s.put(base+'/api/own/signals/'+sid,json={'rules':rules},timeout=30).raise_for_status()
    db.own_signals.update_one({'id':sid,'user_id':a['user_id']},{'$set':{'history':{'combos':{'EURUSD_otc|60':{'n':10,'wr':60},'GBPUSD_otc|300':{'n':8,'wr':62.5},'EURUSD_otc|900':{'n':4,'wr':75}}}}})
    print('Created isolated strategy with previously validated rules and MOCKED historical rows',sid)
client.close()