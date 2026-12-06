import assert from 'node:assert/strict';
import {spawn, spawnSync} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, mkdtemp, readFile, readdir, unlink, writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {closeHomeFixture, connect, openHomeFixture} from './home_fixture.mjs';

const [, , executable, scratch] = process.argv;
assert.ok(executable && scratch, 'Supply the Browsr executable and a scratch directory.');
const profile = await mkdtemp(path.join(path.resolve(scratch), 'browsr-crash-'));
const defaults = path.join(profile, 'Default');
await mkdir(defaults);
const site = createServer((req, res) => {
  res.writeHead(200, {'Content-Type':'text/html'});
  res.end('<title>Crash fixture</title>');
});
site.listen(0, '127.0.0.1');
await once(site,'listening');
const origin = 'http://127.0.0.1:' + site.address().port;
const space = '01234567012345670123456701234567';
const home = origin + '/pin-home';
const current = origin + '/current-before-loss';
const today = origin + '/today';
const otherWindow = origin + '/separate-window';
await writeFile(path.join(profile,'Browsr import.json'), JSON.stringify({
  version:1, spaces:[{id:space,name:'Crash test',icon:'',color:-1}],active:space,selected:'today',
  tabs:[{source:'pin',kind:'pin',space,url:home,home,title:'Saved pin'},
        {source:'today',kind:'today',space,url:today,title:'Today'}],sidebar:{}
}));

async function until(check, seconds=30) {
  let last;
  for (const end=Date.now()+seconds*1000; Date.now()<end;) {
    try {const result=await check(); if (result) return result;} catch (error) {last=error;}
    await delay(150);
  }
  throw last || Error('Timed out waiting for the fixture');
}
async function start(importing) {
  await unlink(path.join(profile,'DevToolsActivePort')).catch(e=>{if(e.code!=='ENOENT')throw e;});
  const flags=['--user-data-dir='+profile,'--no-default-browser-check','--no-first-run','--lang=en-US',
    '--remote-debugging-port=0','--disable-background-networking','--disable-component-update',
    '--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1'];
  if (process.argv.includes('--private-desktop')) flags.push('--enable-features=NetworkServiceInProcess2');
  if (importing) flags.push('--headless','--browsr-import-workspace','--browsr-import-launcher','about:blank');
  else flags.push('--force-renderer-accessibility');
  const child=spawn(path.resolve(executable),flags,{stdio:'ignore'});
  const exit=once(child,'exit');
  try {
    const {browser,base}=await openHomeFixture(profile,child);
    const processes=await browser.send('SystemInfo.getProcessInfo');
    assert.equal(processes.processInfo.find(p=>p.type==='browser').id,child.pid);
    return {child,exit,browser,pages:async()=>(await (await fetch(base+'/json/list')).json()).filter(t=>t.type==='page')};
  } catch (error) {
    if (child.exitCode === null) child.kill();
    const [code, signal] = await exit;
    throw Error(`Fixture startup failed (exit ${code}, signal ${signal}): ${error.message}`, {cause:error});
  }
}
async function pinCatalog() {
  const prefs=JSON.parse(await readFile(path.join(defaults,'Preferences'),'utf8'));
  const catalog=prefs.browsr?.pins?.catalog;
  assert.equal(catalog?.records?.['arc:pin']?.home,home);
  assert.deepEqual(catalog.order,['arc:pin']);
  return true;
}
let fixture;
try {
  fixture=await start(true);
  const pinned=await until(async()=>(await fixture.pages()).find(p=>p.url===home));
  const tab=await connect(pinned.webSocketDebuggerUrl);
  try {
    await fixture.browser.send('Target.activateTarget',{targetId:pinned.id});
    await tab.send('Page.navigate',{url:current});
    await until(async()=>(await tab.send('Runtime.evaluate',{expression:'location.href === '+JSON.stringify(current)+' && document.visibilityState === "visible"'})).result.value);
  } finally {tab.close();}
  await fixture.browser.send('Target.createTarget',{url:otherWindow,newWindow:true});
  await until(async()=>(await fixture.pages()).some(p=>p.url===otherWindow));
  await until(pinCatalog);
  const sessions=path.join(defaults,'Sessions');
  await until(async()=> (await readdir(sessions)).some(n=>n.startsWith('Session_')));
  await delay(8000); // Native session writes are debounced; locked files can only be inspected after loss.
  assert.equal(fixture.child.exitCode,null);
  // Terminate the handle returned by this fixture's spawn. No name or external PID lookup is used.
  assert.ok(fixture.child.kill());
  await fixture.exit; fixture.browser.close(); fixture=null;
  const journals=(await readdir(sessions)).filter(n=>n.startsWith('Session_')).sort();
  const snapshot=await readFile(path.join(sessions,journals.at(-1)));
  assert.ok(snapshot.includes(Buffer.from(current)) && snapshot.includes(Buffer.from(today)), 'navigation was on disk before relaunch');
  const prefs=JSON.parse(await readFile(path.join(defaults,'Preferences'),'utf8'));
  assert.equal(prefs.profile.exit_type,'Crashed','unclean exit witness');

  // Ordinary shortcut flags. Omit --restore-last-session so this exercises the user's recovery path.
  fixture=await start(false);
  const restored=await until(async()=>{
    const pages=await fixture.pages();
    const selected=pages.find(p=>p.url===current);
    if (!selected) return;
    const owner=async page=>(await fixture.browser.send('Browser.getWindowForTarget',{targetId:page.id})).windowId;
    const restoredWindow=await owner(selected);
    const windows=new Map();
    for (const page of pages.filter(p=>p.url.startsWith(origin))) {
      const id=await owner(page);
      if (!windows.has(id)) windows.set(id,[]);
      windows.get(id).push(page.url);
    }
    assert.deepEqual(windows.get(restoredWindow).sort(),[current,today].sort());
    assert.equal(windows.size,2,'recover only the two original windows');
    const other=[...windows].filter(([id,urls])=>id!==restoredWindow && urls.includes(otherWindow));
    assert.equal(other.length,1,'second window restored separately');
    assert.equal(other[0][1].filter(url=>url===otherWindow).length,1);
    return selected;
  });
  const recoveredTab=await connect(restored.webSocketDebuggerUrl);
  try {
    const history=await recoveredTab.send('Page.getNavigationHistory');
    assert.equal(history.entries[history.currentIndex].url,current);
    assert.ok(history.entries.slice(0,history.currentIndex).some(e=>e.url===home));
    let lastVisibility;
    try {
      await until(async()=>{
        const state=await recoveredTab.send('Runtime.evaluate',{
          expression:'JSON.stringify({visibility:document.visibilityState,hidden:document.hidden,focus:document.hasFocus(),url:location.href})'});
        lastVisibility=state.result.value;
        return JSON.parse(lastVisibility).visibility==='visible';
      });
      console.log('Recovered selected page state:',lastVisibility);
    } catch (error) {
      const target=await fixture.browser.send('Target.getTargetInfo',{targetId:restored.id}).catch(()=>null);
      const windowId=await fixture.browser.send('Browser.getWindowForTarget',{targetId:restored.id}).catch(()=>null);
      const bounds=windowId ? await fixture.browser.send('Browser.getWindowBounds',{windowId:windowId.windowId}).catch(()=>null) : null;
      throw Error(`${error.message}; recovered page state=${lastVisibility}; target=${JSON.stringify(target?.targetInfo)}; window=${JSON.stringify(bounds)}`,{cause:error});
    }
  } finally {recoveredTab.close();}
  await until(pinCatalog);
  const prompt=spawnSync('powershell',['-NoProfile','-ExecutionPolicy','Bypass','-File',
    'tests/arc_crash_restore.ps1',String(fixture.child.pid),'-ExpectAbsent'],{stdio:'inherit',timeout:20000});
  assert.equal(prompt.status,0,'no crash bubble after automatic recovery');
  if (process.argv.includes('--after-stable')) {
    const retryGuard=async()=>{
      const saved=JSON.parse(await readFile(path.join(defaults,'Preferences'),'utf8'));
      return saved.browsr?.session?.recovery_attempted === true;
    };
    await until(retryGuard);
    await until(async()=>!await retryGuard(),95);
    assert.ok(fixture.child.kill());
    await fixture.exit; fixture.browser.close(); fixture=null;
    fixture=await start(false);
    await until(async()=>(await fixture.pages()).some(p=>p.url===current));
    const check=spawnSync('powershell',['-NoProfile','-ExecutionPolicy','Bypass','-File',
      'tests/arc_crash_restore.ps1',String(fixture.child.pid),'-ExpectAbsent'],{stdio:'inherit',timeout:20000});
    assert.equal(check.status,0,'interruption after a stable recovery restores automatically');
    console.log('PASS automatic recovery rearmed after stable use');
  }
  if (process.argv.includes('--repeat-interruption')) {
    assert.ok(fixture.child.kill());
    await fixture.exit; fixture.browser.close(); fixture=null;
    fixture=await start(false);
    const fallback=spawnSync('powershell',['-NoProfile','-ExecutionPolicy','Bypass','-File',
      'tests/arc_crash_restore.ps1',String(fixture.child.pid)],{stdio:'inherit',timeout:20000});
    assert.equal(fallback.status,0,'repeated interruption offers manual recovery');
    await until(async()=>(await fixture.pages()).some(p=>p.url===current));
    console.log('PASS second interruption retains manual recovery');
  }
  console.log('PASS automatic','recovered pin identity, saved home, independent Today tab, active selection and navigation history');
} finally {
  try {if(fixture) await closeHomeFixture(fixture.browser,fixture.child,fixture.exit);}
  finally {site.close();console.log('Synthetic profile:',profile);}
}
