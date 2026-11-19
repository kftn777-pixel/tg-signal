# Helper: send a signed CryptoBot invoice_paid webhook for the latest pending cryptopay order of a user
import sys, json, hmac, hashlib, requests
from dotenv import dotenv_values
from pymongo import MongoClient
FE = dotenv_values("/app/frontend/.env"); BE = dotenv_values("/app/backend/.env")
B = FE["REACT_APP_BACKEND_URL"].rstrip("/")
import os; tok = os.environ.get("CRYPTO_PAY_TOKEN") or BE.get("CRYPTO_PAY_TOKEN")
db = MongoClient(BE["MONGO_URL"])[BE["DB_NAME"]]
o = db.orders.find_one({"user_id": sys.argv[1], "method": "cryptopay", "status": "pending"}, sort=[("created_at", -1)])
path = "/api/webhooks/cryptopay/" + hashlib.sha256(("cp-webhook:" + tok).encode()).hexdigest()[:32]
raw = json.dumps({"update_type": "invoice_paid", "payload": {"invoice_id": int(o["invoice_id"]), "payload": o["order_id"],
                  "asset": "USDT", "amount": f"{o['amount']:.2f}", "status": "paid"}}).encode()
s = hmac.new(hashlib.sha256(tok.encode()).digest(), raw, hashlib.sha256).hexdigest()
for i in range(2):
    r = requests.post(B + path, data=raw, headers={"crypto-pay-api-signature": s})
    u = db.users.find_one({"user_id": sys.argv[1]})
    print(i, r.status_code, r.text, db.orders.find_one({"order_id": o["order_id"]})["status"], u.get("sub_until"))
