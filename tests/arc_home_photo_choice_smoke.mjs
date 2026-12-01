// Verify a photo selected by the native picker survives explicit artwork choices
// and clean restarts in both normal new-tab documents.
import assert from 'node:assert/strict';
import {execFileSync, spawn} from 'node:child_process';
import {once} from 'node:events';
import {createHash} from 'node:crypto';
import {copyFile, mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {closeHomeFixture, connect, openHomeFixture} from './home_fixture.mjs';

const [, , executable, scratch, uploadedProfile, phaseText='0', previous] = process.argv;
const phase = Number(phaseText);
assert.ok(executable && scratch && uploadedProfile && Number.isInteger(phase));
const safeRelative = path.relative(scratch, uploadedProfile);
assert.ok(safeRelative && !safeRelative.startsWith('..') && !path.isAbsolute(safeRelative));
const profile = previous || await mkdtemp(path.join(scratch, 'browsr-photo-choice-'));
const source = path.join(uploadedProfile, 'Default', 'background.jpg');
const saved = path.join(profile, 'Default', 'background.jpg');
const digest = async file => createHash('sha256').update(await readFile(file)).digest('hex');
if (phase === 0) {
  await mkdir(path.join(profile,'Default'));
  await copyFile(source, saved);
  await writeFile(path.join(profile,'Default','Preferences'),JSON.stringify({
    ntp:{custom_background_local_to_device:true},
  }));
}
assert.equal(await digest(saved), await digest(source));
const child = spawn(executable, ['--headless','--no-first-run','--disable-background-networking',
  '--force-prefers-reduced-motion','--user-data-dir='+profile,'--remote-debugging-port=0',
  '--window-size=1280,800','--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1','about:blank'],
{stdio:'ignore'});
const exit=once(child,'exit');
const routes=['new-tab-page','new-tab-page-third-party'];
let browser;
const documents=[];
try {
  const fixture=await openHomeFixture(profile,child);
  browser=fixture.browser;
  for(const route of routes){
    const created=await(await fetch(fixture.base+'/json/new?'+encodeURIComponent('chrome://'+route+'/'),{method:'PUT'})).json();
    const tab=await connect(created.webSocketDebuggerUrl);
    const inspect=async body=>{
      const expression="(()=>{const r=document.querySelector('ntp-app')?.shadowRoot||document;const p=r.querySelector('.browsr-artwork-picker');const m=p?.querySelector('select');return "+body+"})()";
      const result=await tab.send('Runtime.evaluate',{expression,returnByValue:true});
      return result.result.value;
    };
    const activate=()=>browser.send('Target.activateTarget',{targetId:created.id});
    const verify=async (expected, point)=>{
      await activate();
      let state;
      for(let i=0;i<80;i++){
        state=await inspect("m && ({mode:m.selectedIndex,saved:!m.options[4].hidden,frame:!!r.querySelector('.browsr-meadow-frame'),color:p.querySelector('input:checked')?.value})");
        if (state?.saved && state.mode===expected && state.frame===(expected===0)) break;
        await delay(70);
      }
      assert.equal(state?.mode,expected,route+' '+point+' '+JSON.stringify(state));
      assert.ok(state.saved,route+' retains the photo as a selectable option');
      assert.equal(state.frame,expected===0);
      if(expected===3)assert.equal(state.color,'Yellow');
      if(expected===4){
        const file=path.join(profile,route+'-photo-'+point+'.png');
        let coverage=0;
        for(let i=0;i<10 && coverage<.25;i++){
          const png=await tab.send('Page.captureScreenshot',{format:'png'});
          await writeFile(file,Buffer.from(png.data,'base64'));
          coverage=Number(execFileSync('python',['-m','tests.arc_home_image','coverage',file],{encoding:'utf8'}));
          if(coverage<.25)await delay(150);
        }
        assert.ok(coverage>.25,route+' paints the original JPEG '+point+' '+coverage);
      }
    };
    const choose=async action=>{
      await activate();
      assert.ok(await inspect("(()=>{const details=p.querySelector('details');if(!details.open)details.querySelector('summary').click();m.focus();return true})()"));
      const press=async (key,code)=>{
        for(const type of ['keyDown','keyUp'])await tab.send('Input.dispatchKeyEvent',
          {type,key,code:key,windowsVirtualKeyCode:code,nativeVirtualKeyCode:code});
      };
      if(action==='photo')await press('End',35);
      if(action==='meadow')await press('Home',36);
      if(action==='palette'){
        await press('End',35); await press('ArrowUp',38);
        assert.ok(await inspect("(()=>{p.querySelector('input[value=Yellow]').click();return true})()"));
      }
      await inspect("(()=>{const d=p.querySelector('details');if(d.open)d.querySelector('summary').click();return true})()");
    };
    documents.push({tab,verify,choose});
  }
  const initial=[4,0,4,3,4][phase];
  for(const doc of documents)await doc.verify(initial,'start-'+phase);
  const changes=[['meadow',0,0],['photo',1,4],['palette',1,3],['photo',0,4]];
  if(changes[phase]){
    const [choice,index,next]=changes[phase];
    await documents[index].choose(choice);
    for(const doc of documents)await doc.verify(next,'after-'+phase);
  }
  console.log('PASS photo choice phase '+phase+' on both paths');
} finally {
  for(const {tab} of documents)tab.close();
  await closeHomeFixture(browser,child,exit);
}
assert.equal(await digest(saved),await digest(source),'native and original photo bytes survive');
if(phase<4)execFileSync(process.execPath,[process.argv[1],executable,scratch,uploadedProfile,String(phase+1),profile],{stdio:'inherit'});
if(phase===0)console.log('Five native photo/Meadow/palette launches:',profile);
