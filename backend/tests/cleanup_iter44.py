"""Remove only this run's recorded test IDs; retain documented isolated login accounts and audit jobs."""
import json
from pathlib import Path
from dotenv import dotenv_values
from pymongo import MongoClient
import requests

accounts=json.loads(Path('/app/test_reports/iter44_accounts.json').read_text())
created=json.loads(Path('/app/test_reports/iter44_created.json').read_text())
created['ids']=list(set(created['ids']+['f2507167']))
base=dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL'].rstrip('/')
env=dotenv_values('/app/backend/.env')
db=MongoClient(env['MONGO_URL'])[env['DB_NAME']]
user=accounts[0]
s=requests.Session()
r=s.post(base+'/api/auth/login',json={k:user[k] for k in ('email','password')},timeout=60)
r.raise_for_status()
db.settings.update_one({'_id':user['user_id']},{'$set':{'auto_trade':False,'tg_channels':[],'yt_channels':[],'focus':None}})
for sid in created['ids']:
    r=s.delete(base+'/api/own/signals/'+sid,timeout=60)
    assert r.status_code in (200,404),r.text
for pid in created['projects']:
    r=s.delete(base+'/api/special/projects/'+pid,timeout=60)
    assert r.status_code in (200,404),r.text
remaining=s.get(base+'/api/own/signals',timeout=60).json()
assert not any(x['id'] in created['ids'] for x in remaining)
assert not any(x['id'] in created['projects'] for x in s.get(base+'/api/special/projects',timeout=60).json())
Path('/app/test_reports/iter44_cleanup.json').write_text(json.dumps({'removed_ids':created,'remaining_own_count':len(remaining),'test_accounts_retained':True}))
print('PASS exact-ID cleanup',len(created['ids']),'strategies,',len(created['projects']),'projects; isolated accounts retained, no broker sessions')