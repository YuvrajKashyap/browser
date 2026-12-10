import {connect, openHomeFixture, closeHomeFixture} from './home_fixture.mjs';
// Exercise the installed browser's two new-tab documents in an isolated profile.
import assert from 'node:assert/strict';
import {execFileSync, spawn} from 'node:child_process';
import {createHash} from 'node:crypto';
import {once} from 'node:events';
import {mkdir, mkdtemp, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [, , executable, scratch, mode, existingProfile] = process.argv;
assert.ok(executable && scratch);
const reopening = mode === '--reopen-palette';
const uploaded = mode === '--wallpaper-profile';
const profile = reopening || uploaded ? existingProfile : await mkdtemp(path.join(scratch, 'browsr-home-'));
if (reopening || uploaded) {
  const relative=path.relative(scratch,profile);
  assert.ok(relative && !path.isAbsolute(relative) && !relative.startsWith('..'),
      'a saved fixture profile must belong to the scratch directory');
}
const wallpaper = mode === '--wallpaper' || uploaded;
if (mode === '--wallpaper') {
  const directory = path.join(profile, 'Default');
  await mkdir(directory);
  // Chromium records a photo picked through Customize Chrome as a local
  // profile image. Exercise those persisted bytes on the next launch.
  await writeFile(path.join(directory, 'Preferences'), JSON.stringify({
    ntp:{custom_background_local_to_device:true},
  }));
  execFileSync('python', ['-m','tests.arc_home_image','create',path.join(directory,'background.jpg')]);
}
const child = spawn(executable, ['--headless', '--disable-background-timer-throttling','--no-first-run',
  '--disable-features=CalculateNativeWinOcclusion', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding',
  '--disable-background-networking',
  '--user-data-dir=' + profile, '--remote-debugging-port=0', '--window-size=1280,800',
  '--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1', 'about:blank'], {stdio:'ignore'});
const exit = once(child, 'exit');

let browser;
try {
  const session = await openHomeFixture(profile, child);
  const base = session.base;
  browser = session.browser;
  for (const route of ['new-tab-page','new-tab-page-third-party']) {
    const target = await (await fetch(base+'/json/new?'+encodeURIComponent('chrome://'+route+'/'), {method:'PUT'})).json();
    const tab = await connect(target.webSocketDebuggerUrl);
    try {
      const probe = `(() => {
        const root = document.querySelector('ntp-app')?.shadowRoot || document;
        const scene = root.querySelector('.browsr-home-scene');
        if (!scene || !scene.querySelector('.sun')) return null;
        const name = root.querySelector('.browsr-home-name');
        const mark = root.querySelector('.browsr-home-mark');
        const palette = document.createElement('span');
        palette.style.color = 'var(--ntp-theme-text-color, var(--color-new-tab-page-most-visited-foreground, CanvasText))';
        name.after(palette);
        const themeColor = getComputedStyle(palette).color;
        palette.remove();
        const background = root.querySelector('#rhsContent') || document.documentElement;
        const bounds = scene.getBoundingClientRect();
        const bar = root.querySelector('#searchboxContainer, #browsrSearch');
        const grain = getComputedStyle(root.querySelector('.browsr-home-grain'));
        const power = getComputedStyle(root.querySelector('.browsr-power-up'));
        const customs = root.querySelector('#customizeButtons');
        return {width: bounds.width, height: bounds.height, x:bounds.x,y:bounds.y,parts: scene.children.length,
          brand: name.textContent, wordmarkColor: getComputedStyle(name).color, themeColor,
          brandMark: mark ? {src: mark.currentSrc, loaded: mark.complete && mark.naturalWidth > 0,
            width: mark.naturalWidth, height: mark.naturalHeight,
            display: getComputedStyle(mark).display} : null,
          gradient: getComputedStyle(background).backgroundImage,
          stockCustomizeVisible: Boolean(customs && customs.getClientRects().length),
          grain: grain.display !== 'none' && grain.backgroundImage.startsWith('url("data:image/png'),
          power: power.animationName, searchVisible: Boolean(bar && bar.getClientRects().length),
          color:root.querySelector('.browsr-artwork-picker input:checked')?.value || '',
          assets: [...scene.children].map(layer => getComputedStyle(layer).backgroundImage),
          layerMotion: [...scene.children].map(layer => getComputedStyle(layer).animationName),
          motion: getComputedStyle(scene.querySelector('.sun')).animationName,
          display: getComputedStyle(scene).display};
      })()`;
      async function inspect() {
        const r = await tab.send('Runtime.evaluate',{expression:probe, returnByValue:true});
        return r.result.value;
      }
      let state;
      for (let i=0;i<75;++i) {
        state=await inspect();
        if ((wallpaper ? state?.display==='none' : state?.width===100) && state.color &&
            state.brandMark?.loaded) break;
        await delay(100);
      }
      if (!wallpaper && !reopening) {
        // The dedicated Meadow fixture checks the shipped default. Here exercise
        // the nine-color alternative through the same picker a person uses.
        await tab.send('Runtime.evaluate', {expression: `(() => {
          const root = document.querySelector('ntp-app')?.shadowRoot || document;
          const mode = root.querySelector('.browsr-artwork-picker select');
          if (mode && mode.selectedIndex !== 3) {
            mode.selectedIndex = 3;
            mode.dispatchEvent(new Event('change', {bubbles:true}));
          }
        })()`});
        state = await inspect();
      }
      assert.equal(state?.parts,3,route);
      assert.equal(state.searchVisible, false, route+' has no central search bar');
      assert.equal(state.brand,'Browsr',route);
      assert.ok(state.brandMark?.loaded, route+' shared Browsr product mark should decode');
      assert.ok(state.brandMark.src.endsWith('/browsr-product-mark.png'),
          route+' should load the mark through its own WebUI resource source');
      assert.ok(state.brandMark.display !== 'none', route+' Browsr mark should be visible');
      const pageFavicon = await tab.send('Runtime.evaluate', {expression: `
        new Promise(resolve => {
          const url = new URL('chrome://favicon2/');
          url.searchParams.set('size', '32');
          url.searchParams.set('scaleFactor', '1x');
          url.searchParams.set('showFallbackMonogram', '');
          url.searchParams.set('pageUrl', location.href);
          const icon = new Image();
          icon.onload = () => resolve({width: icon.naturalWidth, height: icon.naturalHeight});
          icon.onerror = () => resolve({width: 0, height: 0});
          icon.src = url.href;
        })`, awaitPromise: true, returnByValue: true});
      assert.ok(pageFavicon.result.value?.width > 0 && pageFavicon.result.value?.height > 0,
          route+' Browsr page favicon should load');
      assert.equal(state.wordmarkColor,state.themeColor,route+' wordmark follows the page theme');
      assert.equal(state.color, reopening || (!wallpaper && route==='new-tab-page-third-party') ?
          'Neutral' : 'Green', route+' selected profile palette');
      if (reopening) {
        console.log('PASS '+route+' retained Neutral after a browser restart');
        continue;
      }
      if (wallpaper) {
        const destination=path.join(profile,route+'.png');
        let fraction=0;
        for (let i=0;i<10&&fraction<0.25;++i) {
          const frame=await tab.send('Page.captureScreenshot',{format:'png'});
          await writeFile(destination,Buffer.from(frame.data,'base64'));
          fraction=Number(execFileSync('python',['-m','tests.arc_home_image','coverage',destination],{encoding:'utf8'}));
          if (fraction<0.25) await delay(180);
        }
        assert.ok(fraction>.25,route+' did not paint both colors of the actual profile wallpaper; minimum share '+fraction+', '+destination);
        assert.equal(state?.display,'none',route+' should yield the landscape to the chosen wallpaper');
        console.log('PASS '+route+' paints the saved JPEG ('+Math.round(fraction*100)+'% or more of each color)');
        continue;
      }
      assert.equal(state.width,100,route);
      assert.ok(Math.abs(state.height-84.1)<.02);
      assert.match(state.gradient,/linear-gradient\(.*display-p3/,route+' should paint the Ardia color space');
      assert.ok(!state.stockCustomizeVisible && state.grain);
      assert.equal(state.power,'ardia-powerup-fade');
      assert.deepEqual(state.layerMotion,Array(3).fill('browsr-landscape-rise'));
      await tab.send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
      assert.deepEqual((await inspect()).layerMotion,Array(3).fill('none'));
      assert.equal((await inspect()).power,'none');
      if (route === 'new-tab-page') {
        const initial=await tab.send('Page.captureScreenshot',{format:'png'});
        await writeFile(path.join(profile,'default-green.png'),Buffer.from(initial.data,'base64'));
        const appearances=[];
        for (const value of ['light','dark']) {
          await tab.send('Emulation.setEmulatedMedia',{features:[
            {name:'prefers-color-scheme',value},{name:'prefers-reduced-motion',value:'reduce'}]});
          const display=await inspect();
          appearances.push(display.gradient);
          const view=await tab.send('Page.captureScreenshot',{format:'png'});
          await writeFile(path.join(profile,'green-'+value+'.png'),Buffer.from(view.data,'base64'));
        }
        assert.notEqual(appearances[0],appearances[1],'Ardia light and dark backdrop');
        await tab.send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
      }
      async function clickControl(selector) {
        const expression = `(() => {const root = document.querySelector('ntp-app')?.shadowRoot || document;
          const rect = root.querySelector(${JSON.stringify(selector)}).getBoundingClientRect();
          return {x:rect.x + rect.width/2,y:rect.y + rect.height/2};
        })()`;
        const point=(await tab.send('Runtime.evaluate',{expression,returnByValue:true})).result.value;
        assert.ok(point.x>=0&&point.y>=0);
        for (const type of ['mousePressed','mouseReleased']) {
          await tab.send('Input.dispatchMouseEvent',{type,...point,button:'left',clickCount:1});
        }
      }
      await clickControl('.browsr-artwork-picker summary');
      const chooser=await tab.send('Page.captureScreenshot',{format:'png'});
      await writeFile(path.join(profile,route+'-chooser.png'),Buffer.from(chooser.data,'base64'));
      const artHashes = new Set();
      const colors=['Plum','Blue','Purple','Pink','Red','Orange','Yellow','Green','Neutral'];
      for (const color of colors) {
        await clickControl('.browsr-artwork-picker input[value="'+color+'"]');
        state=await inspect();
        assert.equal(state.color,color);
        const filename=color==='Green'?'ntp-mark-':'ntp-mark-'+color.toLowerCase()+'-';
        assert.deepEqual(state.assets.map(url => url.split('/').pop().split('"')[0]),
            ['sun','back','front'].map(layer => filename+layer+'.png'));
        // Wait for all three decoded files. A CSS declaration alone can pass
        // even if the shared resource bundle omitted the images.
        const decoded=await tab.send('Runtime.evaluate',{expression:`Promise.all(${JSON.stringify(state.assets)}.map(async css=>{
          const image=new Image();image.src=css.slice(5,-2);await image.decode();return image.naturalWidth;
        }))`,awaitPromise:true,returnByValue:true});
        assert.ok(decoded.result.value?.every(width=>width>=100),'packed PNG decode '+color);
        await tab.send('Runtime.evaluate',{expression:
            'new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))',awaitPromise:true});
        const crop=await tab.send('Page.captureScreenshot',{format:'png',clip:{
          x:state.x,y:state.y,width:state.width,height:Math.floor(state.height),scale:1}});
        artHashes.add(createHash('sha256').update(Buffer.from(crop.data,'base64')).digest('hex'));
      }
      assert.equal(artHashes.size,9,'nine visually distinct palette renders');
      await tab.send('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
      await tab.send('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
      const closed=await tab.send('Runtime.evaluate',{expression:
          "!(document.querySelector('ntp-app')?.shadowRoot || document).querySelector('.browsr-artwork-picker details').open",
          returnByValue:true});
      assert.equal(closed.result.value,true,'Escape should close the palette sheet');
      const shot=await tab.send('Page.captureScreenshot',{format:'png'});
      await writeFile(path.join(profile,route+'.png'),Buffer.from(shot.data,'base64'));
      await tab.send('Emulation.setEmulatedMedia',{features:[{name:'forced-colors',value:'active'}]});
      const contrast=await inspect();
      assert.equal(contrast.display,'none');
      assert.equal(contrast.gradient,'none');
      assert.equal(contrast.grain,false);
      const contrastShot=await tab.send('Page.captureScreenshot',{format:'png'});
      await writeFile(path.join(profile,route+'-high-contrast.png'),Buffer.from(contrastShot.data,'base64'));
      await tab.send('Emulation.setEmulatedMedia',{features:[]});
      await clickControl('.browsr-artwork-picker summary');
      await clickControl('.browsr-artwork-picker button');
      let panelVisible = false;
      for (let attempt=0; attempt<50 && !panelVisible; ++attempt) {
        const result=await tab.send('Runtime.evaluate',{expression:
            "document.querySelector('ntp-app')?.showCustomize_ === true",returnByValue:true});
        panelVisible = result.result.value === true;
        if (!panelVisible) {
          const {targetInfos}=await browser.send('Target.getTargets');
          panelVisible=targetInfos.some(info=>info.url.startsWith('chrome://customize-chrome-side-panel'));
        }
        if (!panelVisible) await delay(100);
      }
      assert.ok(panelVisible,route+' wallpaper action should open customization');
      let panelInfo;
      for (let attempt=0; attempt<50 && !panelInfo; ++attempt) {
        const {targetInfos}=await browser.send('Target.getTargets');
        panelInfo=targetInfos.find(info=>info.url.startsWith('chrome://customize-chrome-side-panel'));
        if (!panelInfo) await delay(100);
      }
      assert.ok(panelInfo,'browser should expose its real wallpaper panel');
      const panel=await connect('ws://127.0.0.1:'+new URL(base).port+'/devtools/page/'+panelInfo.targetId);
      try {
        await panel.send('Accessibility.enable');
        async function button(name) {
          for (let i=0;i<50;i++) {
            const tree=await panel.send('Accessibility.getFullAXTree');
            const found=tree.nodes.find(n=>!n.ignored&&n.role?.value==='button'&&n.name?.value===name);
            if (found) return found;
            await delay(100);
          }
          throw Error('missing wallpaper panel command '+name);
        }
        const initial=await panel.send('Accessibility.getFullAXTree');
        if (!initial.nodes.some(n=>!n.ignored&&n.role?.value==='button'&&n.name?.value==='Upload an image')) {
          const change=await button('Change theme');
          await delay(1000);  // Wait for the side panel to finish sliding into place.
          const box=await panel.send('DOM.getBoxModel',{backendNodeId:change.backendDOMNodeId});
          const [x1,y1,,,x2,y2]=box.model.border;
          for (const type of ['mousePressed','mouseReleased']) {
            await panel.send('Input.dispatchMouseEvent',{type,button:'left',clickCount:1,
              x:(x1+x2)/2,y:(y1+y2)/2});
          }
        }
        await button('Upload an image');
      } finally { panel.close(); }
      console.log('PASS '+route+' with normal, reduced-motion and high-contrast rendering');
    } finally { tab.close(); }
  }
  console.log('Home captures:',profile);
  const settingsTarget = await (await fetch(base+'/json/new?'+encodeURIComponent('chrome://settings/help'),
      {method:'PUT'})).json();
  await delay(3000);  // Allow the Settings WebUI renderer to replace the initial target.
  const settings = await connect(settingsTarget.webSocketDebuggerUrl);
  try {
    await settings.send('Accessibility.enable');
    let labels = [];
    for (let attempt = 0; attempt < 75; ++attempt) {
      const tree = await settings.send('Accessibility.getFullAXTree');
      labels = tree.nodes.filter(node => !node.ignored).map(node => node.name?.value || '');
      if (labels.some(label => /about browsr/i.test(label))) break;
      await delay(100);
    }
    assert.ok(labels.some(label => /about browsr/i.test(label)), 'Settings should show About Browsr');
    assert.ok(!labels.some(label => /^about (chromium|google chrome)$/i.test(label)));
    console.log('PASS installed Settings exposes About Browsr');
  } finally { settings.close(); }
} finally {
  await closeHomeFixture(browser, child, exit);
}
if (!wallpaper && !reopening) {
  execFileSync(process.execPath,[process.argv[1],executable,scratch,'--reopen-palette',profile],{stdio:'inherit'});
}
