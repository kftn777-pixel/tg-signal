"""Register isolated users through the public API and immediately document credentials."""
import json
import uuid
from pathlib import Path
import requests
from dotenv import dotenv_values

base = dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL'].rstrip('/')
out = []
for label in ('primary', 'isolation'):
    body = {'email': f'test_iter44_{label}_{uuid.uuid4().hex[:8]}@example.com', 'password': 'TEST_44_Safe!927', 'name': 'TEST_iter44_' + label}
    r = requests.post(base + '/api/auth/register', json=body, timeout=60)
    r.raise_for_status()
    user = r.json()
    with Path('/app/memory/test_credentials.md').open('a') as f:
        f.write(f"\n- Iter44 isolated {label}: {body['email']} / {body['password']} · uid {user['user_id']} · NO broker/Telegram sessions.\n")
    out.append({**body, 'user_id': user['user_id']})
    print(label, user['user_id'], 'trial', user['active_trial'], 'httpOnly', 'HttpOnly' in r.headers.get('Set-Cookie', ''))
Path('/app/test_reports/iter44_accounts.json').write_text(json.dumps(out))