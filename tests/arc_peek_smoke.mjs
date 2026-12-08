// SPDX-License-Identifier: GPL-3.0-only
// Usage: node tests/arc_peek_smoke.mjs BROWSER_EXE EXISTING_SCRATCH_DIR
import assert from 'node:assert/strict';
import {spawn, execFileSync} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [, , exe, scratch] = process.argv;
assert.ok(exe && scratch);
const split = process.argv.includes('--split');
const targetBlank = process.argv.includes('--target-blank');
const trace = process.argv.includes('--trace');
const domClick = process.argv.includes('--dom-click');
const securePeek = process.argv.includes('--secure-peek');
const screenCapture = process.argv.includes('--screen-capture');
const captureOnly = process.argv.includes('--capture-only');
const manualPreview = process.argv.includes('--manual-preview');
const redirectsOnly = process.argv.includes('--redirect-only');
const privateDesktop = process.argv.includes('--private-desktop');
const highContrast = process.argv.includes('--high-contrast');
if (privateDesktop) process.env.BROWSR_PRIVATE_FIXTURE = '1';
let visits = 0;
let redirects = 0;
const away = createServer((req, res) => {
  if (req.url === '/away') visits++;
  if (req.url === '/favicon.png' || req.url === '/favicon.ico') {
    if (trace) console.log('Peek favicon requested', req.url);
    res.setHeader('Content-Type', 'image/png');
    res.end(Buffer.from('iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAAJUlEQVR4nGO8qxvwn4ECwESJ5lEDIICJgULANGoAw2gYMFAeBgDJBAJ5K7iGqAAAAABJRU5ErkJggg==', 'base64'));
    return;
  }
  res.setHeader('Content-Type', 'text/html');
  res.end('<link rel="icon" href="/favicon.png"><title>Outside the pin</title><input id="draft">');
});
away.listen(0, '127.0.0.2');
await once(away, 'listening');
const otherUrl = securePeek ? 'https://example.com/' : 'http://127.0.0.2:' + away.address().port + '/away';
const home = createServer((req, res) => {
  if (req.url === '/bounce' || req.url === '/Login') {
    redirects++;
    res.writeHead(302, {Location: req.url === '/Login' ? otherUrl.replace('/away','/signed') : otherUrl});
    res.end();
    return;
  }
  res.setHeader('Content-Type', 'text/html');
  res.end('<title>Peek home pin</title><a id="same" href="/same">Same host</a> ' +
          '<a id="login" href="/Login">Sign in</a> <a id="bounce" href="/bounce">Redirect</a> ' +
          '<a id="other" ' + (targetBlank ? 'target="_blank" rel="noopener" ' : '') +
          'href="' + (targetBlank ? base + '/bounce' : otherUrl) + '">Other host</a>');
});
home.listen(0, '127.0.0.1');
await once(home, 'listening');
home.unref();
away.unref();
const base = 'http://127.0.0.1:' + home.address().port;
const root = await mkdtemp(path.join(path.resolve(scratch), 'browsr-peek-'));
const source = path.join(root, 'source');
const profile = path.join(root, 'profile');
await mkdir(source);
await writeFile(path.join(source, 'StorableSidebar.json'), JSON.stringify({sidebar: {containers: [{
  spaces: ['s', {title: 'Test', containerIDs: ['pinned', 'r']}],
  items: ['r', {childrenIds: ['p']}, 'p', {data: {tab: {savedURL: base + '/home'}}}],
}]}}));
execFileSync('python', ['-m', 'tools.arc_transfer', source, profile]);
const child = spawn(path.resolve(exe), ['--user-data-dir=' + profile, '--remote-debugging-port=0',
  ...(privateDesktop ? ['--enable-features=NetworkServiceInProcess2'] : []),
  ...(highContrast ? ['--force-high-contrast'] : []),
  ...(redirectsOnly ? ['--headless'] : []),
  '--disable-background-timer-throttling','--window-size=1500,850','--no-first-run',
    '--disable-features=CalculateNativeWinOcclusion', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding',
    '--disable-background-mode', '--no-default-browser-check', '--force-renderer-accessibility', '--browsr-import-workspace', '--browsr-import-launcher', 'about:blank'],
  {stdio: trace ? ['ignore', 'ignore', 'inherit'] : 'ignore', env: process.env});
const closed = once(child, 'exit');
const sockets = [];
let browser;
async function until(check) {
  const end = Date.now() + 20000;
  let error;
  while (Date.now() < end && child.exitCode === null) {
    try { return await check(); } catch (e) { error = e; }
    await delay(150);
  }
  throw error || Error('Test browser exited');
}
async function connect(url) {
  const socket = new WebSocket(url);
  sockets.push(socket);
  await once(socket, 'open', {signal: AbortSignal.timeout(5000)});
  let seq = 0;
  return (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++seq;
    if (trace) console.log('CDP', method, params.expression?.slice(0, 100) || '');
    const timer = setTimeout(() => {
      socket.removeEventListener('message', listener);
      reject(Error(method + ' timed out'));
    }, 10000);
    function listener(event) {
      const msg = JSON.parse(event.data);
      if (msg.id !== id) return;
      clearTimeout(timer);
      socket.removeEventListener('message', listener);
      if (msg.error) reject(Error(msg.error.message)); else resolve(msg.result);
    }
    socket.addEventListener('message', listener);
    socket.send(JSON.stringify({id, method, params}));
  });
}
try {
  const [port, endpoint] = await until(async () =>
    (await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).trim().split(/\r?\n/));
  browser = await connect('ws://127.0.0.1:' + port + endpoint);
  const targets = async () => (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
  const pin = await until(async () => {
    const t = (await targets()).find(t => t.url === base + '/home'); assert.ok(t); return t;
  });
  const page = await connect(pin.webSocketDebuggerUrl);
  await browser('Target.activateTarget', {targetId: pin.id});
  // Restored pins can retain their saved URL while their renderer is unloaded.
  // Explicitly navigate the active pin before exercising link interactions.
  await page('Page.navigate', {url: base + '/home'});
  async function click(id) {
    if (domClick) {
      await until(async () => {
        const {result} = await page('Runtime.evaluate', {expression: 'Boolean(document.getElementById(' + JSON.stringify(id) + ')) && document.readyState === \"complete\"'});
        assert.equal(result.value, true, 'Link is not ready');
      });
      const outcome = await page('Runtime.evaluate', {expression: 'document.getElementById(' + JSON.stringify(id) + ').click()', userGesture: true});
      assert.equal(outcome.exceptionDetails, undefined);
      return;
    }
    // A restored target reports its saved URL before its renderer leaves
    // about:blank. Wait for a visible, hit-testable link at its final position.
    const position = await until(async () => {
      const {result} = await page('Runtime.evaluate', {expression:
        '(() => {' +
        'const a=document.getElementById(' + JSON.stringify(id) + ');' +
        'if(!a || document.readyState!=="complete") return null;' +
        'const r=a.getBoundingClientRect(), x=r.x+r.width/2, y=r.y+r.height/2;' +
        'return r.width && r.height && document.elementFromPoint(x,y)===a ? {x,y} : null; })()',
        awaitPromise:true, returnByValue:true});
      assert.ok(result.value, 'Restored link is not ready for pointer input');
      return result.value;
    });
    await page('Input.dispatchMouseEvent', {type:'mouseMoved', ...position});
    for (const type of ['mousePressed','mouseReleased'])
      await page('Input.dispatchMouseEvent', {type, ...position, button:'left',
        buttons:type === 'mousePressed' ? 1 : 0, clickCount:1});
  }
  async function pinStayed() {
    assert.equal((await page('Runtime.evaluate', {expression:'location.href'})).result.value, base + '/same');
  }
  async function peekRendered() {
    const target = await until(async () => {
      const candidate = (await targets()).find(t => t.type === 'page' && t.url === otherUrl);
      assert.ok(candidate, 'Cross-host page has no live Peek target');
      return candidate;
    });
    const peek = await connect(target.webSocketDebuggerUrl);
    await until(async () => {
      const {result} = await peek('Runtime.evaluate', {expression:
        '({title:document.title,href:location.href,ready:document.readyState,visible:document.visibilityState})',
        returnByValue:true});
      assert.equal(result.value.href, otherUrl);
      assert.equal(result.value.title, securePeek ? 'Example Domain' : 'Outside the pin');
      assert.equal(result.value.ready, 'complete');
      assert.equal(result.value.visible, 'visible');
    });
    return target;
  }
  function assertPeekIdentity(expectedHost, closed = false) {
    execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
      path.resolve('tests/arc_peek_identity.ps1'), '-BrowserProcessId', String(child.pid),
      '-ExpectedHost', expectedHost, ...(closed ? ['-ExpectClosed'] : [])],
      {stdio:'inherit', timeout:22000});
  }
  function captureWindow(name) {
    execFileSync('python', ['-m', 'tests.arc_peek_capture', String(child.pid), path.join(root, name), ...(screenCapture ? ['--screen'] : [])],
      {stdio:'inherit', timeout:15000});
  }
  function control(action) {
    execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
      path.resolve('tests/arc_peek_controls.ps1'), '-BrowserProcessId', String(child.pid), '-Action', action],
      {stdio:'inherit', timeout:22000});
  }
  await click('same');
  await until(pinStayed);
  if (manualPreview) {
    console.log('Standalone Peek fixture ready; process', child.pid);
    await delay(180000);
  }
  if (redirectsOnly) {
    await click('login');
    await until(async () => assert.equal((await page('Runtime.evaluate', {expression:'location.href'})).result.value,
      otherUrl.replace('/away','/signed')));
    await page('Page.navigate', {url:base+'/same'});
    await click('bounce');
    await until(async () => assert.equal(visits, 1));
    await delay(350);
    await pinStayed();
    assert.equal(redirects, 2, 'A redirect link was requested twice');
    console.log('PASS sign-in redirect stays in the pin and other-site redirect opens a live Peek once');
  } else {
  if (captureOnly) {
    captureWindow('source-before-peek.png');
    await until(async () => {
      const {result} = await page('Runtime.evaluate', {expression: 'document.visibilityState'});
      assert.equal(result.value, 'visible', 'Source page remains hidden after window activation');
    });
    captureWindow('source-visible-before-peek.png');
  }
  await click('other');
  if (!securePeek) await until(async () => assert.equal(visits, 1));
  await peekRendered();
  if (captureOnly) {
    if (trace) console.log('Source state during Peek', JSON.stringify((await page('Runtime.evaluate', {expression: '({hidden: document.hidden, visibility: document.visibilityState})', returnByValue: true})).result.value));
    await delay(3000);
    captureWindow('peek-settled.png');
  } else if (securePeek) {
    execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
      path.resolve('tests/arc_peek_site_controls.ps1'), '-BrowserProcessId', String(child.pid)],
      {stdio: 'inherit', timeout: 45000});
  } else {
  execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
    path.resolve('tests/arc_peek_layout.ps1'), '-BrowserProcessId', String(child.pid)],
    {stdio:'inherit', timeout:16000});
  await delay(240);
  await delay(2000);
  await until(async () => {
    captureWindow('peek-before-dismiss.png');
    execFileSync('python', [path.resolve('tests/arc_peek_badge_assert.py'),
      path.join(root, 'peek-before-dismiss.png'), 'present'], {stdio:'pipe'});
  });
  console.log('PASS Peek badge present');
  assertPeekIdentity('127.0.0.2');
  await pinStayed();
  control('Dismiss');
  if (privateDesktop) {
    await until(async () => assert.equal((await page('Runtime.evaluate', {expression:'document.hasFocus()'})).result.value,
      true, 'Dismissing Peek did not restore focus to its source page'));
  }
  await pinStayed();
  assertPeekIdentity('127.0.0.1', true);
  captureWindow('peek-after-dismiss.png');
  execFileSync('python', [path.resolve('tests/arc_peek_badge_assert.py'),
    path.join(root, 'peek-after-dismiss.png'), 'absent'], {stdio:'inherit'});
  await click('other');
  await until(async () => assert.equal(visits, 2));
  await peekRendered();
  execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
    path.resolve('tests/arc_peek_layout.ps1'), '-BrowserProcessId', String(child.pid)],
    {stdio:'inherit', timeout:16000});
  await delay(240);
  captureWindow(split ? 'peek-before-split.png' : 'peek-before-promote.png');
  control(split ? 'Split' : 'Promote');
  await until(async () => assert.ok((await targets()).some(t => t.type === 'page' && t.url === otherUrl)));
  await pinStayed();
  assert.equal(visits, 2, 'Promotion reloaded the live document');
  if (split) {
    captureWindow('peek-after-split.png');
    const other = (await targets()).find(t => t.type === 'page' && t.url === otherUrl);
    const partner = await connect(other.webSocketDebuggerUrl);
    await until(async () => {
      const states = await Promise.all([page, partner].map(send => send('Runtime.evaluate', {expression:
        '({visible:!document.hidden,width:innerWidth,frame:outerWidth})', returnByValue:true})));
      if (trace) console.log('Split pane state', JSON.stringify(states.map(({result}) => result.value)));
      for (const {result} of states) {
        assert.ok(result.value.visible && result.value.width < result.value.frame * .8, JSON.stringify(result.value));
      }
    });
    console.log('PASS both documents remained visible in the promoted split without reloading');
  }
  console.log('PASS same-site navigation, cross-host Peek, Escape, preserved pin and promotion without reloading');
  }
  }
} finally {
  if (browser) await browser('Browser.close').catch(() => {});
  const timer = setTimeout(() => child.kill(), 45000);
  try { await closed; } finally { clearTimeout(timer); for (const socket of sockets) socket.close(); }
  home.close(); away.close();
  console.log('Synthetic profile:', profile);
}
