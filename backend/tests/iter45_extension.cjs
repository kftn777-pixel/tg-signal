// Actual generated extension worker exercised with MOCKED Chrome APIs and fetch. No network.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const APP=process.argv[3],listeners=[],removed=[],updated=[],data={},fetches=[];
let tabs=[{id:10,url:'https://pocketoption.com/en/cabinet/',title:'TEST_DEMO'}, {id:11,url:'http://pocketoption.com/'},{id:12,url:'https://pocketoption.com.evil.invalid/'}];
const event=(arr=[])=>({addListener:f=>arr.push(f)});
const chrome={runtime:{id:'TEST_EXT',onMessage:event(listeners),onInstalled:event(),onStartup:event()},
 storage:{session:{set:async o=>Object.assign(data,o),get:async k=>({[k]:data[k]}),remove:async k=>{delete data[k]}}},
 tabs:{query:async()=>tabs,onRemoved:event(removed),onUpdated:event(updated)},
 alarms:{onAlarm:event()},action:{onClicked:event()}};
const ctx={chrome,URL,Date,console,setTimeout,clearTimeout,importScripts:()=>{},APP,TOKEN:'TEST_TOKEN',fetch:async(url,opts)=>{fetches.push({url,opts});return {ok:true,json:async()=>({state:'ready',account:'demo',broker_uid:'45'})}}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),ctx);
const fake='42["auth",{"session":"TEST_FAKE_ONLY","uid":45,"isDemo":1}]';
const sender={id:'TEST_EXT',url:APP+'/own',frameId:0};
async function message(m,s=sender){let reply;for(const f of listeners){const handled=f(m,s,r=>{reply=r});if(handled===true){for(let i=0;i<30 && reply===undefined;i++)await new Promise(r=>setImmediate(r));}}return reply;}
async function main(){
 assert(vm.runInContext('isPocketUrl("https://po.trade/x")',ctx));
 assert(!vm.runInContext('isPocketUrl("http://pocketoption.com/")',ctx));
 ctx.testSender={tab:{id:10},url:tabs[0].url};ctx.testSsid=fake;
 await vm.runInContext('cacheOpenWallet(testSender,testSsid)',ctx);
 assert(data['wallet:10'].ssid===fake);console.log('PASS per-tab session cache');
 let r=await message({action:'wallet-list'});assert(r.wallets.length===1 && r.wallets[0].ready);
 assert(!JSON.stringify(r).includes('TEST_FAKE_ONLY'));console.log('PASS HTTPS allowlist and secret-free metadata');
 for(const bad of [{...sender,frameId:1},{...sender,id:'OTHER'},{...sender,url:'https://TEST-evil.invalid'}])assert(await message({action:'wallet-capture',tab_id:10,request_id:'x'.repeat(32)},bad)===undefined);
 assert(fetches.length===0);console.log('PASS sender identity/origin/frame validation');
 r=await message({action:'wallet-capture',tab_id:99,request_id:'x'.repeat(32),url:'https://TEST-evil.invalid'});assert(r.error && fetches.length===0);
 data['wallet:10'].at=Date.now()-3*3600000;r=await message({action:'wallet-capture',tab_id:10,request_id:'x'.repeat(32)});assert(r.error);
 delete data['wallet:10'];r=await message({action:'wallet-capture',tab_id:10,request_id:'x'.repeat(32)});assert(r.error);console.log('PASS closed tab/missing/stale SSID');
 await vm.runInContext('cacheOpenWallet(testSender,testSsid)',ctx);
 r=await message({action:'wallet-capture',tab_id:10,request_id:'x'.repeat(32),url:'https://TEST-evil.invalid'});
 assert(r.captured && !JSON.stringify(r).includes('TEST_FAKE_ONLY'));
 assert(fetches.length===1 && fetches[0].url===APP+'/api/pocket/open-wallet/capture');
 assert(fetches[0].opts.headers['X-Ext-Token']==='TEST_TOKEN' && JSON.parse(fetches[0].opts.body).ssid===fake);
 assert(!data['wallet:10']);console.log('PASS configured-backend-only credential upload and cache removal');
 await vm.runInContext('cacheOpenWallet(testSender,testSsid)',ctx);await removed[0](10);assert(!data['wallet:10']);
 await vm.runInContext('cacheOpenWallet(testSender,testSsid)',ctx);await updated[0](10,{url:'https://TEST-evil.invalid'});assert(!data['wallet:10']);console.log('PASS closed/navigated tab cache removal');
}
main().catch(e=>{console.error(e);process.exitCode=1});