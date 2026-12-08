"""Populate only our registered user's test strategy with MOCKED backtest rows for responsive table testing."""
import json
from pathlib import Path
from dotenv import dotenv_values
from pymongo import MongoClient

env=dotenv_values('/app/backend/.env')
db=MongoClient(env['MONGO_URL'])[env['DB_NAME']]
uid=json.loads(Path('/app/test_reports/iter44_accounts.json').read_text())[0]['user_id']
d=db.own_signals.find_one({'user_id':uid,'name':'TEST_UI44_text_RSI'})
assert d and not d.get('active')
db.own_signals.update_one({'user_id':uid,'id':d['id']},{'$set':{'history':{'combos':{'EURUSD_otc|60':{'n':10,'wr':60},'GBPUSD_otc|300':{'n':8,'wr':62.5},'EURUSD_otc|900':{'n':4,'wr':75}}}}})
print('MOCKED backtest rows for responsive UI, strategy',d['id'])