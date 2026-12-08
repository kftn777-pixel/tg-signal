"""Browser replay: MOCKED connect/status only; all real broker connection requests intercepted."""
import json
from pathlib import Path

async def run(page):
    a=json.loads(Path('/app/test_reports/iter44_accounts.json').read_text())[0]
    ids_path=Path('/app/test_reports/iter45_ui_wallet_ids.json')
    ids=json.loads(ids_path.read_text()) if ids_path.exists() else []
    async def record(response):
        if response.request.method=='POST' and response.url.endswith('/pocket/open-wallet/requests') and response.status==200:
            ids.append((await response.json())['request_id']);ids_path.write_text(json.dumps(ids))
    page.on('response',record)
    state={'rid':None,'poll':0,'outcome':'connected'}
    async def intercept(route):
        url=route.request.url
        if url.endswith('/connect'):
            state['rid']=url.split('/')[-2];state['poll']=0
            await route.fulfill(status=202,json={'request_id':state['rid'],'state':'connecting','account':'demo','broker_uid':'454545','error':None})
        elif state['rid'] and url.endswith('/'+state['rid']) and route.request.method=='GET':
            state['poll']+=1
            status='connecting' if state['poll']==1 else state['outcome']
            await route.fulfill(status=200,json={'request_id':state['rid'],'state':status,'account':'demo','broker_uid':'454545','error':'TEST controlled MOCKED connection error' if status=='error' else None})
        else:await route.continue_()
    await page.route('**/api/pocket/open-wallet/**',intercept)
    try:
        await page.set_viewport_size({'width':1920,'height':1080})
        await page.get_by_test_id('auth-email-input').wait_for(timeout=15000)
        await page.get_by_test_id('auth-email-input').fill(a['email'])
        await page.get_by_test_id('auth-password-input').fill(a['password'])
        await page.get_by_test_id('auth-submit-btn').click(force=True)
        await page.get_by_test_id('po-open-wallet-button').wait_for(timeout=20000)
        for outcome in ('connected','error'):
            state['outcome']=outcome;state['rid']=None
            await page.get_by_test_id('po-open-wallet-button').click(force=True)
            await page.get_by_test_id('po-open-wallet-error').wait_for(timeout=8000)
            raw='42'+json.dumps(['auth',{'session':'TEST_FAKE_UI_ONLY_45','uid':454545,'isDemo':1}])
            await page.get_by_test_id('po-open-wallet-ssid').fill(raw)
            await page.get_by_test_id('po-open-wallet-read-ssid').click(force=True)
            await page.get_by_test_id('po-open-wallet-connect').wait_for(timeout=10000)
            await page.get_by_test_id('po-open-wallet-connect').click(force=True)
            await page.get_by_test_id('po-open-wallet-connecting').wait_for(timeout=5000)
            print('PASS MOCKED asynchronous connecting indicator')
            await page.get_by_test_id('po-open-wallet-success' if outcome=='connected' else 'po-open-wallet-connect-error').wait_for(timeout=12000)
            if outcome=='error':
                assert await page.get_by_test_id('po-open-wallet-ssid').input_value()==''
                assert await page.get_by_test_id('po-open-wallet-ssid').get_attribute('type')=='password'
            print('PASS MOCKED outcome:',outcome)
            await page.get_by_test_id('po-open-wallet-close').click(force=True)
            await page.get_by_test_id('po-open-wallet-dialog').wait_for(state='hidden')
        error_text=await page.evaluate('''() => {const errorElements=Array.from(document.querySelectorAll('.error, [class*="error"], [id*="error"]'));return errorElements.map(el=>el.textContent).join(', ');}''')
        print(f'Found error message: {error_text}' if error_text else 'No error messages found on the page')
    except Exception as e:print('FAIL UI replay:',str(e));raise