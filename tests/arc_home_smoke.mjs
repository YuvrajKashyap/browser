// Exercise the installed browser's two new-tab documents in an isolated profile.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdtemp, readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [, , executable, scratch] = process.argv;
assert.ok(executable && scratch);
const profile = await mkdtemp(path.join(scratch, 'browsr-home-'));
const child = spawn(executable, ['--headless', '--no-first-run', '--disable-background-networking',
  '--user-data-dir=' + profile, '--remote-debugging-port=0', '--window-size=1280,800',
  '--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1', 'about:blank'], {stdio:'ignore'});
const exit = once(child, 'exit');

async function connect(endpoint) {
  const socket = new WebSocket(endpoint);
  await once(socket, 'open', {signal: AbortSignal.timeout(5000)});
  let id = 0;
  async function send(method, params = {}) {
    const request = ++id;
    socket.send(JSON.stringify({id:request, method, params}));
    for (;;) {
      const [message] = await once(socket, 'message', {signal:AbortSignal.timeout(10000)});
      const data = JSON.parse(message.data);
      if (data.id !== request) continue;
      if (data.error) throw Error(JSON.stringify(data.error));
      return data.result;
    }
  }
  return {send, close:() => socket.close()};
}

let browser;
try {
  let port;
  for (let i = 0; i < 100 && !port && child.exitCode === null; ++i) {
    try { port = Number((await readFile(path.join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0]); }
    catch { await delay(100); }
  }
  assert.ok(port);
  const base = 'http://127.0.0.1:' + port;
  const version = await (await fetch(base + '/json/version')).json();
  browser = await connect(version.webSocketDebuggerUrl);
  for (const route of ['new-tab-page','new-tab-page-third-party']) {
    const target = await (await fetch(base+'/json/new?'+encodeURIComponent('chrome://'+route+'/'), {method:'PUT'})).json();
    const tab = await connect(target.webSocketDebuggerUrl);
    try {
      const probe = `(() => {
        const root = document.querySelector('ntp-app')?.shadowRoot || document;
        const scene = root.querySelector('.browsr-home-scene');
        if (!scene || !scene.querySelector('.sun')) return null;
        return {width: scene.getBoundingClientRect().width, parts: scene.children.length,
          brand: root.querySelector('.browsr-home-name')?.textContent,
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
        if (state?.width===106) break;
        await delay(100);
      }
      assert.equal(state?.parts,3,route);
      assert.equal(state.brand,'Browsr',route);
      assert.equal(state.width,106,route);
      await tab.send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
      assert.equal((await inspect()).motion,'none');
      const shot=await tab.send('Page.captureScreenshot',{format:'png'});
      await writeFile(path.join(profile,route+'.png'),Buffer.from(shot.data,'base64'));
      await tab.send('Emulation.setEmulatedMedia',{features:[{name:'forced-colors',value:'active'}]});
      assert.equal((await inspect()).display,'none');
      console.log('PASS '+route+' with normal, reduced-motion and high-contrast rendering');
    } finally { tab.close(); }
  }
  console.log('Home captures:',profile);
} finally {
  if (browser) await browser.send('Browser.close').catch(() => {});
  const timer = setTimeout(() => child.kill(),15000);
  try { await exit; } finally { clearTimeout(timer); browser?.close(); }
}
