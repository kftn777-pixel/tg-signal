"""Read-only exact-ID verification of this iteration's UI fixture cleanup."""
import json
from pathlib import Path
from dotenv import dotenv_values
from pymongo import MongoClient
env=dotenv_values('/app/backend/.env');client=MongoClient(env['MONGO_URL']);db=client[env['DB_NAME']]
uid=json.loads(Path('/app/test_reports/iter44_accounts.json').read_text())[0]['user_id']
sid=json.loads(Path('/app/test_reports/iter45_ui_fixture.json').read_text())['strategy_id']
ids=json.loads(Path('/app/test_reports/iter45_ui_wallet_ids.json').read_text())
assert not db.own_signals.find_one({'user_id':uid,'id':sid})
assert db.wallet_requests.count_documents({'user_id':uid,'id':{'$in':ids}})==0
s=db.settings.find_one({'_id':uid})
assert s.get('auto_trade') is False and not s.get('po_ssid_demo') and not s.get('po_ssid_real')
print('PASS exact-ID UI strategy/wallet cleanup; isolated auto_trade false and no saved SSIDs')
client.close()