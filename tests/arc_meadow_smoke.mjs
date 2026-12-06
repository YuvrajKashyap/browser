import {connect, openHomeFixture, closeHomeFixture} from './home_fixture.mjs';
// Exercise the installed browser's two new-tab documents in an isolated profile.
import assert from 'node:assert/strict';
import {execFileSync, spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, mkdtemp, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [, , executable, scratch, mode, previous] = process.argv;
assert.ok(executable && scratch);
const profile = previous || await mkdtemp(path.join(scratch, 'browsr-meadow-'));
if (previous) {
  const relative = path.relative(scratch, profile);
  assert.ok(relative && !relative.startsWith('..') && !path.isAbsolute(relative));
}
if (mode === '--existing-yellow') {
  await mkdir(path.join(profile, 'Default'), {recursive:true});
  await writeFile(path.join(profile, 'Default', 'Preferences'), JSON.stringify({
    browsr:{home:{artwork_palette:6}},
  }));
}
const child = spawn(executable, ['--headless', '--no-first-run',
  '--disable-background-networking', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
  '--user-data-dir='+profile, '--remote-debugging-port=0', '--window-size=1280,800',
  '--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1','about:blank'],{stdio:'ignore'});
const exit=once(child,'exit');
let browser;
try {
  const session = await openHomeFixture(profile, child);
  const base = session.base;
  browser = session.browser;

  for (const route of ['new-tab-page','new-tab-page-third-party']) {
    const {webSocketDebuggerUrl} = await (await fetch(base+'/json/new?'+
        encodeURIComponent('chrome://'+route+'/'),{method:'PUT'})).json();
    const tab=await connect(webSocketDebuggerUrl);
    const evalJs=async expr=>(await tab.send('Runtime.evaluate',{
      expression:expr,returnByValue:true,
    })).result.value;
    const inspect=expr=>evalJs("(()=>{const r=document.querySelector('ntp-app')?.shadowRoot||document;"+
       "const f=r.querySelector('.browsr-meadow-frame'),m=r.querySelector('.browsr-artwork-picker select');return "+expr+"})()");
    const select=async index=>{
      assert.ok(await inspect("(()=>{if(!m)return false;m.selectedIndex="+index+
          ";m.dispatchEvent(new Event('change',{bubbles:true}));return true})()"));
    };
    const labels=async state=>{
      const positions=await inspect(`(()=>{
        const name=r.querySelector('.browsr-home-name');
        const customize=r.querySelector('.browsr-artwork-picker summary');
        if(!name || !customize)return [];
        return [name,customize].map(el=>{
          const b=el.getBoundingClientRect(),style=getComputedStyle(el);
          return {left:b.left,top:b.top,right:b.right,bottom:b.bottom,
            color:style.color,background:style.backgroundColor};
        });
      })()`);
      assert.equal(positions.length,2,'wordmark and customize bounds');
      const file=path.join(profile,route+'-'+state+'.png');
      for(const box of positions){
        assert.equal(box.color,'rgb(255, 255, 255)',route+' Meadow foreground');
        assert.ok(box.background.includes('0.76'),route+' Meadow backing');
      }
      const measurements=JSON.parse(execFileSync('python',
          ['-m','tests.arc_meadow_image',file,JSON.stringify(positions)],{encoding:'utf8'}));
      assert.ok(measurements.every(ratio=>ratio>=4.5),
          route+' measured glyph/backing contrast '+JSON.stringify(measurements));
      console.log('PASS '+route+' '+state+' measured label contrast '+measurements.join(', '));
    };
    const capture=async label=>{
      const file=path.join(profile,route+'-'+label+'.png');
      const shot=await tab.send('Page.captureScreenshot',{format:'png'});
      await writeFile(file,Buffer.from(shot.data,'base64'));
      return JSON.parse(execFileSync('python',['-m','tests.arc_meadow_image',file],{encoding:'utf8'}));
    };
    try {
      await tab.send('Emulation.setDeviceMetricsOverride',{
        width:800,height:540,deviceScaleFactor:1,mobile:false});
      const emulated=(color,motion,contrast='none')=>tab.send('Emulation.setEmulatedMedia',{
        features:[{name:'prefers-color-scheme',value:color},
          {name:'prefers-reduced-motion',value:motion},{name:'forced-colors',value:contrast}]});
      await emulated('light','reduce');
      for(let i=0;i<75&&!await inspect("Boolean(m && m.selectedIndex>=0 && r.querySelector('.browsr-artwork-picker input:checked'))");++i)await delay(100);
      assert.ok(await inspect("m.options[4]?.disabled && m.options[4]?.hidden"),'no saved wallpaper is offered on an empty profile');
      assert.equal(await inspect("Boolean(r.querySelector('#oneGoogleBar, #oneGoogleBarScrim, cr-most-visited, ntp-action-chips, ntp-modules'))"),false,'new tabs contain only the search surface and artwork controls');
      assert.equal(await inspect("Boolean(r.querySelector('ntp-searchbox')?.shadowRoot?.querySelector('#voiceSearchButton, #lensSearchButton, #composeButton, [slot=contextual-entrypoint]'))"),false,'search has no extra actions');
      if(mode==='--existing-yellow') {
        assert.equal(await inspect('m?.selectedIndex'),3);
        assert.equal(await inspect("r.querySelector('.browsr-artwork-picker input:checked').value"),'Yellow');
        assert.ok(!await inspect('Boolean(f)')); continue;
      }
      if(mode==='--reopen') {
        assert.equal(await inspect('m?.selectedIndex'),2);
        assert.match(await inspect('f?.src'),/night-still$/);
        continue;
      }
      if(route==='new-tab-page')assert.equal(await inspect('m?.selectedIndex'),0);
      await select(0);
      await delay(800);
      assert.match(await inspect('f?.src'),/day-still$/);
      const daylight=await capture('reduced-day');
      await labels('reduced-day');
      await emulated('dark','reduce');
      await delay(650);
      assert.match(await inspect('f?.src'),/night-still$/);
      const moonlight=await capture('reduced-night');
      await labels('reduced-night');
      assert.ok(daylight.sky[0]-moonlight.sky[0]>65 && moonlight.sky[2]>moonlight.sky[0],JSON.stringify({daylight,moonlight}));
      await emulated('dark','reduce','active'); await delay(100);
      assert.ok(!await inspect('Boolean(f)'),'system contrast hides the scene');
      await emulated('light','no-preference'); await select(1);
      assert.match(await inspect('f?.src'),/day$/);
      if(route==='new-tab-page') {
        let before;
        for(let i=0;i<15;++i) {
          await delay(1500); before=await capture('day');
          if(before.sun && i>2)break;
        }
        assert.ok(before.sun,'painted sun visible');
        const [x,y]=before.sun;
        const accepts=await inspect("r.elementFromPoint("+x+","+y+")?.classList.contains('browsr-meadow-frame')");
        assert.ok(accepts,'the visible sun must accept input on the frame '+JSON.stringify(before));
        const dispatch=(type,x,y,buttons=0)=>tab.send('Input.dispatchMouseEvent',
            {type,x,y,button:type==='mouseMoved'?'none':'left',buttons,clickCount:1});
        await dispatch('mouseMoved',x,y);await dispatch('mousePressed',x,y,1);
        let dark;
        for(let i=1;i<=40;i++){
          await dispatch('mouseMoved',x-i*10,y,1);await delay(45);
          if(i%4===0){
            await delay(160);dark=await capture('dragged');
            if(dark.sky[2]>dark.sky[0]+12 && dark.sky[0]<105)break;
          }
        }
        await labels('dragged');
        await dispatch('mouseReleased',Math.max(1,x-240),y);
        assert.ok(dark.sky[2]>dark.sky[0]+12 && dark.sky[0]<105,'sun drag enters moonlight '+JSON.stringify(dark));
        const inputFocused=await inspect("(()=>{const box=r.querySelector('ntp-searchbox');const el=box?.shadowRoot?.querySelector('cr-searchbox-input')?.shadowRoot?.querySelector('input:not([type=file]),textarea');if(!el)return false;el.focus();return true})()");
        assert.ok(inputFocused);
        await tab.send('Input.insertText',{text:'meadow search'});
        assert.equal(await inspect("r.querySelector('ntp-searchbox').shadowRoot.querySelector('cr-searchbox-input').shadowRoot.querySelector('input:not([type=file]),textarea').value"),'meadow search');
      }
      if (route === 'new-tab-page') {
        const {targetInfos} = await browser.send('Target.getTargets', {filter:[{type:'iframe'}]});
        const childFrame = targetInfos.find(item=>item.url.startsWith('chrome-untrusted://browsr-meadow/'));
        assert.ok(childFrame, 'painting is in its own untrusted frame');
        const renderer = await connect('ws://'+new URL(webSocketDebuggerUrl).host+
            '/devtools/page/'+childFrame.targetId);
        try {
          const run = async expression => (await renderer.send('Runtime.evaluate',
              {expression,returnByValue:true})).result.value;
          await run(`(()=>{
            window.__qaDraws=0;
            for(const key of ['drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced']){
              const ctx=WebGL2RenderingContext.prototype, original=ctx[key];
              ctx[key]=function(...args){window.__qaDraws++;return original.apply(this,args)};
            }
          })()`);
          const count=()=>run('({visibility:document.visibilityState,count:window.__qaDraws})');
          const cover=await (await fetch(base+'/json/new?about:blank',{method:'PUT'})).json();
          await browser.send('Target.activateTarget',{targetId:cover.id});
          await delay(300);
          const hidden=await count();
          await delay(1000);
          assert.equal(hidden.visibility,'hidden');
          assert.equal((await count()).count,hidden.count,'background Meadow must stop drawing');
          await browser.send('Target.activateTarget',{targetId:new URL(webSocketDebuggerUrl).pathname.split('/').at(-1)});
          for(let i=0;i<32 && (await count()).count===hidden.count;i++)await delay(150);
          assert.ok((await count()).count>hidden.count,'foreground Meadow must resume drawing');
          await browser.send('Target.closeTarget',{targetId:cover.id});
        } finally {renderer.close();}
      }
      await select(2);
      assert.match(await inspect('f?.src'),/night$/);
      console.log('PASS '+route+' reduced day/night, picker, contrast and visible scene');
    } finally { tab.close(); }
  }
} finally {
  await closeHomeFixture(browser, child, exit);
}
if (!mode) {
  for(const args of [['--reopen',profile], ['--existing-yellow']]) {
    execFileSync(process.execPath,[process.argv[1],executable,scratch,...args],{stdio:'inherit'});
  }
}
console.log('Meadow verified:', profile);
