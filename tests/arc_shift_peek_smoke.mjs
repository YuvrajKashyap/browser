// SPDX-License-Identifier: GPL-3.0-only
// Usage: node tests/arc_shift_peek_smoke.mjs BROWSER_EXE EXISTING_SCRATCH_DIR
import assert from 'node:assert/strict';
import {spawn, execFileSync} from 'node:child_process';
import {once} from 'node:events';
import {mkdtemp, readFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [, , exe, scratch] = process.argv;
assert.ok(exe && scratch);
const privateDesktop = process.argv.includes('--private-desktop');
const compact = process.argv.includes('--compact');
if (privateDesktop) process.env.BROWSR_PRIVATE_FIXTURE = '1';
const server = createServer(async (req, res) => {
  if (req.url === '/same-destination') await delay(500);
  const target = req.url === '/blank' ? ' target="_blank"' : '';
  const destination = req.url === '/blank' ? '/blank-destination' : '/same-destination';
  res.setHeader('Content-Type', 'text/html');
  res.end('<title>Shift Peek source</title><a id="link" href="' + destination + '"' + target +
    ' style="display:block;font:40px sans-serif;padding:30px">Open destination</a>');
});
server.listen(0, '127.0.0.1');
await once(server, 'listening');
const base = 'http://127.0.0.1:' + server.address().port;
const root = await mkdtemp(path.join(path.resolve(scratch), 'browsr-shift-peek-'));
const child = spawn(path.resolve(exe), ['--user-data-dir=' + path.join(root, 'profile'),
  '--remote-debugging-port=0', '--no-first-run', '--disable-background-mode',
  ...(privateDesktop ? ['--enable-features=NetworkServiceInProcess2'] : []),
  '--no-default-browser-check', base + '/home'], {stdio:'ignore', env:process.env});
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
    const timer = setTimeout(() => reject(Error(method + ' timed out')), 10000);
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
    (await readFile(path.join(root, 'profile', 'DevToolsActivePort'), 'utf8')).trim().split(/\r?\n/));
  browser = await connect('ws://127.0.0.1:' + port + endpoint);
  const targets = async () => (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
  const source = await until(async () => {
    const target = (await targets()).find(t => t.type === 'page' && t.url === base + '/home');
    assert.ok(target); return target;
  });
  const page = await connect(source.webSocketDebuggerUrl);
  await browser('Target.activateTarget', {targetId:source.id});
  const sourceWindow = (await browser('Browser.getWindowForTarget', {targetId:source.id})).windowId;
  if (compact) {
    await browser('Browser.setWindowBounds', {windowId:sourceWindow,
      bounds:{windowState:'normal',width:720,height:850}});
    await delay(350);
  }
  async function shiftClick(pathname, waitForDestination = true) {
    await page('Page.navigate', {url:base + pathname});
    const point = await until(async () => {
      const {result} = await page('Runtime.evaluate', {expression:
        '(()=>{const a=document.getElementById("link");' +
        'if(!a||document.readyState!=="complete")return null;const r=a.getBoundingClientRect();' +
        'return r.width&&r.height?{x:r.x+r.width/2,y:r.y+r.height/2}:null})()',
        returnByValue:true});
      assert.ok(result.value); return result.value;
    });
    await page('Input.dispatchMouseEvent', {type:'mouseMoved', ...point});
    await page('Input.dispatchMouseEvent', {type:'mousePressed', ...point, button:'left', buttons:1, clickCount:1, modifiers:8});
    await page('Input.dispatchMouseEvent', {type:'mouseReleased', ...point, button:'left', buttons:0, clickCount:1, modifiers:8});
    assert.equal((await page('Runtime.evaluate', {expression:'location.href'})).result.value,
      base + pathname, 'Shift-click navigated the source tab');
    if (!waitForDestination) return;
    const destination = pathname === '/blank' ? '/blank-destination' : '/same-destination';
    const expected = base + destination;
    return await until(async () => {
      const opened = (await targets()).find(t => t.type === 'page' && t.url === expected);
      assert.ok(opened, 'Shift-click did not load the link in a Peek or new window');
      // Peek is an overlay target, not a separate Browser window. If DevTools
      // exposes it as a browser window in the future, it must belong to the
      // source window; a separate ID means Shift-click opened another window.
      try {
        const openedWindow = (await browser('Browser.getWindowForTarget',
          {targetId:opened.id})).windowId;
        assert.equal(openedWindow, sourceWindow,
          'Shift-click opened a separate browser window');
      } catch (error) {
        assert.match(error.message, /Browser window not found/,
          'Peek target was not attached to the source Browser window');
      }
      assert.equal((await page('Runtime.evaluate', {expression:'location.href'})).result.value,
        base + pathname, 'Shift-click navigated the source tab');
      return opened;
    });
  }
  // A prestarted close action interrupts Peek before the delayed destination
  // navigation commits.
  const earlyDismiss = privateDesktop ? startDismissWatcher() : null;
  await shiftClick('/home', false);
  if (earlyDismiss) {
    await earlyDismiss;
  } else {
    execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
      path.resolve('tests/arc_peek_layout.ps1'), '-BrowserProcessId', String(child.pid)],
      {stdio:'inherit', timeout:16000});
    dismissPeek();
  }
  function dismissPeek() {
    execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
      path.resolve('tests/arc_peek_controls.ps1'), '-BrowserProcessId', String(child.pid), '-Action', 'Dismiss'],
      {stdio:'inherit', timeout:22000});
  }
  function startDismissWatcher() {
    const helper = spawn('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
      path.resolve('tests/arc_peek_controls.ps1'), '-BrowserProcessId', String(child.pid), '-Action', 'Dismiss'],
      {stdio:'inherit', env:process.env});
    return once(helper, 'exit').then(([code, signal]) => {
      assert.equal(code, 0, `Peek close watcher failed (signal ${signal})`);
    });
  }
  function captureWindow(name) {
    execFileSync('python', ['-m', 'tests.arc_peek_capture', String(child.pid), path.join(root, name)],
      {stdio:'inherit', timeout:15000});
  }
  function assertPeekClosed() {
    execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
      path.resolve('tests/arc_peek_layout.ps1'), '-BrowserProcessId', String(child.pid), '-ExpectClosed'],
      {stdio:'inherit', timeout:16000});
  }
  await until(async () => {
    assert.equal((await page('Runtime.evaluate', {expression:'document.hasFocus()'})).result.value,
      true, 'Dismissing Peek did not restore focus to its source page');
  });
  await delay(250);
  assertPeekClosed();
  assert.equal((await targets()).some(t => t.type === 'page' &&
    t.url === base + '/same-destination'), false,
    'Closing Peek during its entrance left the delayed navigation alive');
  const blankPeek = await shiftClick('/blank');
  const blankPage = await connect(blankPeek.webSocketDebuggerUrl);
  await until(async () => {
    const {result} = await blankPage('Runtime.evaluate', {expression:
      '({title:document.title,href:location.href,ready:document.readyState,visible:document.visibilityState})',
      returnByValue:true});
    assert.equal(result.value.href, base + '/blank-destination');
    assert.equal(result.value.title, 'Shift Peek source');
    assert.equal(result.value.ready, 'complete');
    assert.equal(result.value.visible, 'visible');
  });
  execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
    path.resolve('tests/arc_peek_layout.ps1'), '-BrowserProcessId', String(child.pid)],
    {stdio:'inherit', timeout:16000});
  await delay(240);
  execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
    path.resolve('tests/arc_peek_layout.ps1'), '-BrowserProcessId', String(child.pid),
    '-FocusButton', 'Close Peek'], {stdio:'inherit', timeout:16000});
  await delay(180);
  captureWindow('peek-control-focused.png');
  captureWindow('peek-target-blank.png');
  execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
    path.resolve('tests/arc_peek_layout.ps1'), '-BrowserProcessId', String(child.pid),
    '-HoverButton', 'Open in tab'], {stdio:'inherit', timeout:16000});
  await delay(180);
  captureWindow('peek-control-hovered.png');
  execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
    path.resolve('tests/arc_peek_layout.ps1'), '-BrowserProcessId', String(child.pid),
    '-PressButton', 'Open in tab'], {stdio:'inherit', timeout:16000});
  await delay(100);
  captureWindow('peek-control-pressed.png');
  execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
    path.resolve('tests/arc_peek_layout.ps1'), '-BrowserProcessId', String(child.pid),
    '-ReleasePointer'], {stdio:'inherit', timeout:16000});
  dismissPeek();
  await until(async () => assert.equal((await page('Runtime.evaluate', {expression:'document.hasFocus()'})).result.value,
    true, 'Dismissing target=_blank Peek did not restore source focus'));
  await delay(250);
  assertPeekClosed();
  console.log('PASS regular Shift-click, target=_blank, Peek render, controls, focus restoration and interrupted transition');
} finally {
  if (browser) await browser('Browser.close').catch(() => {});
  const timer = setTimeout(() => child.kill(), 45000);
  try { await closed; } finally { clearTimeout(timer); for (const socket of sockets) socket.close(); server.close(); }
}
