// Exercise browser shortcuts in a native window backed by a disposable profile.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const {spawn, execFileSync} = require('node:child_process');
const [exe, scratch] = process.argv.slice(2);
if (!exe || !scratch) throw Error('Usage: node tests/arc_everyday_keys.cjs BROWSER SCRATCH');
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
async function connect(url) {
  const ws = new WebSocket(url);
  await new Promise((resolve,reject) => { ws.onopen=resolve; ws.onerror=reject; });
  let sequence=0;
  return {ws, send(method,params={}) { return new Promise((resolve,reject) => {
    const id=++sequence, timer=setTimeout(()=>reject(Error(method+' timed out')),10000);
    const listener=e=>{const data=JSON.parse(e.data);if(data.id!==id)return;clearTimeout(timer);ws.removeEventListener('message',listener);data.error?reject(Error(data.error.message)):resolve(data.result);};
    ws.addEventListener('message',listener);ws.send(JSON.stringify({id,method,params}));
  }); }};
}
const server=http.createServer((request,response)=>{response.writeHead(200,{'content-type':'text/html'});response.end('<title>Everyday shortcut fixture</title><p>needleword</p>');});
server.listen(0,'127.0.0.1',async()=>{
 const base='http://127.0.0.1:'+server.address().port, profile=fs.mkdtempSync(path.join(scratch,'browsr-everyday-'));
 const child=spawn(exe,['--user-data-dir='+profile,'--no-first-run',
   '--disable-features=CalculateNativeWinOcclusion', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding',
   '--no-default-browser-check','--force-renderer-accessibility','--remote-debugging-port=0',base],{stdio:'ignore'});
 let browser,page;
 const act=action=>execFileSync('powershell.exe',['-NoProfile','-ExecutionPolicy','Bypass','-File','tests/arc_everyday_keys_input.ps1','-BrowserProcessId',String(child.pid),'-Action',action],{stdio:'inherit',timeout:20000});
 try {
  let port;for(let i=0;i<120&&!port;i++){try{port=fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]}catch{await delay(100)}}
  if(!port)throw Error('Browser endpoint missing');
  const api='http://127.0.0.1:'+port, version=await(await fetch(api+'/json/version')).json();browser=await connect(version.webSocketDebuggerUrl);
  let targets=await(await fetch(api+'/json/list')).json();page=await connect(targets.find(t=>t.url===base+'/').webSocketDebuggerUrl);
  await delay(1200);act('find');act('escape');
  async function width(){return (await page.send('Runtime.evaluate',{expression:'window.innerWidth',returnByValue:true})).result.value}
  const before=await width();act('zoom');await delay(300);const zoom=await width();act('reset');await delay(300);const reset=await width();
  if(!(zoom<before&&reset===before))throw Error(`Zoom mismatch: ${before},${zoom},${reset}`);
  console.log(`PASS zoom in and reset: viewport widths ${before} -> ${zoom} -> ${reset}`);
  act('downloads');
  for(let i=0;i<40;i++){targets=await(await fetch(api+'/json/list')).json();if(targets.some(t=>t.url.startsWith('chrome://downloads')))break;await delay(200)}
  if(!targets.some(t=>t.url.startsWith('chrome://downloads')))throw Error('Downloads target missing');
  console.log('PASS downloads page opened');
  // Return focus to the original local page, keeping other windows untouched.
  await browser.send('Target.activateTarget',{targetId:targets.find(t=>t.url===base+'/').id});
  act('print');
  for(let i=0;i<50;i++){targets=await(await fetch(api+'/json/list')).json();if(targets.some(t=>t.url.startsWith('chrome://print')))break;await delay(200)}
  if(!targets.some(t=>t.url.startsWith('chrome://print')))throw Error('Print preview target missing');
  console.log('PASS print preview opened');act('escape');
  const beforePrivate=await browser.send('Target.getTargets');
  const baseline=beforePrivate.targetInfos.find(t=>t.type==='page' && t.url===base+'/');
  if(!baseline?.browserContextId)throw Error('Original browser context could not be identified');
  const baselineContext=baseline.browserContextId;
  act('private');
  let state;
  for(let i=0;i<50;i++){state=await browser.send('Target.getTargets');if(state.targetInfos.some(t=>t.type==='page' && t.browserContextId && t.browserContextId!==baselineContext))break;await delay(200)}
  if(!state.targetInfos.some(t=>t.type==='page' && t.browserContextId && t.browserContextId!==baselineContext))throw Error('Private browser context missing: '+JSON.stringify(state.targetInfos.map(t=>({url:t.url,context:t.browserContextId}))));
  console.log('PASS private window uses a separate browser context');
 }catch(error){console.error(error);process.exitCode=1}finally{
  page?.ws.close();if(browser){await browser.send('Browser.close').catch(()=>{});browser.ws.close()}
  for(let i=0;i<60&&child.exitCode===null;i++)await delay(100);if(child.exitCode===null)child.kill();server.close();
 }
});
