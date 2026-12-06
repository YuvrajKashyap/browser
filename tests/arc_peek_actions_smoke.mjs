// SPDX-License-Identifier: GPL-3.0-only
// Usage: node tests/arc_peek_actions_smoke.mjs BROWSER_EXE SCRATCH_DIR
// Uses an isolated profile and synthetic extensions. The destination is the
// public example.com page because the site-controls panel requires HTTPS.
import assert from 'node:assert/strict';
import {spawn, execFileSync} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [, , executable, scratch] = process.argv;
assert.ok(executable && scratch, 'Supply the browser executable and scratch directory');
const root = await mkdtemp(path.join(path.resolve(scratch), 'browsr-peek-actions-'));
const source = path.join(root, 'source');
const profile = path.join(root, 'profile');
await mkdir(source);
const reports = [];
const server = createServer((req, res) => {
  if (req.url.startsWith('/report?')) {
    reports.push(JSON.parse(new URL(req.url, 'http://localhost').searchParams.get('value')));
    res.writeHead(204, {'Access-Control-Allow-Origin': '*'}).end();
    return;
  }
  res.writeHead(200, {'Content-Type': 'text/html'});
  res.end('<title>Source fixture</title><a id="peek" target="_blank" rel="noopener" href="https://example.com/">Open destination</a>');
});
server.listen(0, '127.0.0.1');
await once(server, 'listening');
const base = `http://127.0.0.1:${server.address().port}`;
const destination = 'https://example.com/';
await writeFile(path.join(source, 'StorableSidebar.json'), JSON.stringify({sidebar:{containers:[{
  spaces:['s',{title:'Test',containerIDs:['pinned','r']}],
  items:['r',{childrenIds:['p']},'p',{data:{tab:{savedURL:base+'/home'}}}],
}]}}));
execFileSync('python', ['-m', 'tools.arc_transfer', source, profile]);
const extensions = [];
for (const kind of ['click', 'popup']) {
  const folder = path.join(root, kind);
  await mkdir(folder);
  const name = kind === 'click' ? 'Peek Click Probe' : 'Peek Popup Probe';
  const manifest = {manifest_version:3, name, version:'1.0',
    permissions:['activeTab','scripting','tabs'], host_permissions:['http://127.0.0.1/*'],
    action:kind === 'popup' ? {default_popup:'popup.html'} : {},
    background:{service_worker:'worker.js'}};
  await writeFile(path.join(folder, 'manifest.json'), JSON.stringify(manifest));
  const body = `async function check(kind, tab) {
    let result;
    try {
      const injected = await chrome.scripting.executeScript({target:{tabId:tab.id},func:() => {
        document.documentElement.dataset['peekProbe' + ${JSON.stringify(kind)}] = location.href;
        return location.href;
      }});
      const lookup = await chrome.tabs.get(tab.id);
      const filtered = await chrome.tabs.query({active:true,currentWindow:true,url:tab.url});
      result = {kind, extensionId:chrome.runtime.id, tabId:tab.id, tabUrl:tab.url,
        lookupUrl:lookup.url, lookupActive:lookup.active, lookupSelected:lookup.selected,
        lookupHighlighted:lookup.highlighted, lookupWindowId:lookup.windowId,
        filteredIds:filtered.map(item => item.id), injected:injected[0].result};
    } catch (e) { result = {kind, extensionId:chrome.runtime.id, tabId:tab?.id, tabUrl:tab?.url, error:String(e)}; }
    await fetch(${JSON.stringify(base + '/report?value=')} + encodeURIComponent(JSON.stringify(result)));
  }`;
  if (kind === 'click') {
    await writeFile(path.join(folder, 'worker.js'), body + `\nchrome.action.onClicked.addListener(tab => check('click', tab));`);
  } else {
    await writeFile(path.join(folder, 'worker.js'), 'chrome.runtime.onInstalled.addListener(() => {});');
    await writeFile(path.join(folder, 'popup.html'), '<title>Peek Popup Probe Result</title><script src="popup.js"></script>');
    await writeFile(path.join(folder, 'popup.js'), body + `\nchrome.tabs.query({active:true,currentWindow:true}).then(tabs => check('popup', tabs[0]));`);
  }
  extensions.push(folder);
}
const child = spawn(path.resolve(executable), [
  `--user-data-dir=${profile}`, '--remote-debugging-port=0', '--no-first-run',
  '--disable-background-mode', '--no-default-browser-check', '--force-renderer-accessibility',
  '--browsr-import-workspace', '--browsr-import-launcher',
  `--load-extension=${extensions.join(',')}`, `--disable-extensions-except=${extensions.join(',')}`,
  'about:blank',
], {stdio:'ignore'});
const exited = once(child, 'exit');
const sockets = [];
let browser;
async function until(check, timeout = 45000) {
  const deadline = Date.now() + timeout;
  let error;
  while (Date.now() < deadline && child.exitCode === null) {
    try { return await check(); } catch (e) { error = e; }
    await delay(150);
  }
  throw error || Error('Browser exited');
}
async function connect(url) {
  const socket = new WebSocket(url);
  sockets.push(socket);
  await once(socket, 'open', {signal:AbortSignal.timeout(10000)});
  let sequence = 0;
  return (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence;
    const timer = setTimeout(() => { socket.removeEventListener('message', listener); reject(Error(`${method} timed out`)); }, 15000);
    function listener(event) {
      const message = JSON.parse(event.data);
      if (message.id !== id) return;
      clearTimeout(timer);
      socket.removeEventListener('message', listener);
      if (message.error) reject(Error(message.error.message)); else resolve(message.result);
    }
    socket.addEventListener('message', listener);
    socket.send(JSON.stringify({id, method, params}));
  });
}
function native(action) {
  execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-STA', '-File',
    path.resolve('tests/arc_peek_actions_input.ps1'), '-BrowserProcessId', String(child.pid),
    '-Action', action, '-ExpectedUrl', destination], {stdio:'inherit', timeout:60000});
}
try {
  const [port, endpoint] = await until(async () => (await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).trim().split(/\r?\n/));
  browser = await connect(`ws://127.0.0.1:${port}${endpoint}`);
  const targets = async () => (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const pin = await until(async () => {
    const tab = (await targets()).find(t => t.type === 'page' && t.url === base + '/home');
    assert.ok(tab, 'Saved source pin missing'); return tab;
  });
  await browser('Target.activateTarget', {targetId:pin.id});
  const page = await connect(pin.webSocketDebuggerUrl);
  await page('Page.navigate', {url:base+'/home'});
  await until(async () => {
    const value = await page('Runtime.evaluate', {expression:'Boolean(document.querySelector("#peek")) && document.readyState === "complete"', returnByValue:true});
    assert.equal(value.result.value, true);
  });
  await page('Runtime.evaluate', {expression:'document.querySelector("#peek").click()', userGesture:true});
  const target = await until(async () => {
    const result = (await targets()).find(t => t.type === 'page' && t.url === destination);
    assert.ok(result, 'Peek destination did not open'); return result;
  });
  const peek = await connect(target.webSocketDebuggerUrl);
  await until(async () => {
    const value = await peek('Runtime.evaluate', {expression:'document.readyState', returnByValue:true});
    assert.equal(value.result.value, 'complete');
  });
  if (!process.argv.includes('--skip-share')) native('Share');
  if (!process.argv.includes('--skip-qr')) native('QRCode');
  native('Save');
  native('Click');
  const clicked = await until(async () => { const report = reports.find(r => r.kind === 'click'); assert.ok(report, 'onClicked did not report'); return report; });
  assert.equal(clicked.error, undefined, JSON.stringify(clicked));
  assert.equal(clicked.tabUrl, destination, 'onClicked received the source URL');
  assert.equal(clicked.lookupUrl, destination, 'tabs.get did not resolve Peek');
  assert.equal(clicked.lookupActive, true, 'tabs.get did not mark Peek active');
  assert.equal(clicked.lookupSelected, true, 'tabs.get did not mark Peek selected');
  assert.equal(clicked.lookupHighlighted, true, 'tabs.get did not mark Peek highlighted');
  assert.ok(clicked.lookupWindowId > 0, 'tabs.get did not provide Peek window');
  assert.deepEqual(clicked.filteredIds, [clicked.tabId], 'URL-filtered active query did not return Peek');
  assert.equal(clicked.injected, destination, 'activeTab injection did not target Peek');
  native('Popup');
  const popup = await until(async () => { const report = reports.find(r => r.kind === 'popup'); assert.ok(report, 'Popup did not report'); return report; });
  assert.equal(popup.error, undefined, JSON.stringify(popup));
  assert.equal(popup.tabId, clicked.tabId, 'Popup and onClicked disagree on active tab');
  assert.equal(popup.tabUrl, destination, 'Popup active tab is the source');
  assert.equal(popup.lookupUrl, destination, 'Popup tabs.get did not resolve Peek');
  assert.equal(popup.lookupActive, true, 'Popup tabs.get did not mark Peek active');
  assert.equal(popup.lookupSelected, true, 'Popup tabs.get did not mark Peek selected');
  assert.equal(popup.lookupHighlighted, true, 'Popup tabs.get did not mark Peek highlighted');
  assert.equal(popup.lookupWindowId, clicked.lookupWindowId, 'Popup reported the wrong Peek window');
  assert.deepEqual(popup.filteredIds, [popup.tabId], 'Popup URL-filtered query did not return Peek');
  assert.equal(popup.injected, destination, 'Popup injection did not target Peek');
  const sourceState = await page('Runtime.evaluate', {expression:'({url:location.href,click:document.documentElement.dataset.peekProbeclick,popup:document.documentElement.dataset.peekProbepopup})',returnByValue:true});
  assert.equal(sourceState.result.value.url, base + '/home');
  assert.equal(sourceState.result.value.click, undefined, 'Click action changed the source');
  assert.equal(sourceState.result.value.popup, undefined, 'Popup action changed the source');
  const workerTarget = await until(async () => {
    const worker = (await targets()).find(t => t.type === 'service_worker' &&
      t.url === `chrome-extension://${clicked.extensionId}/worker.js`);
    assert.ok(worker, 'Click probe worker is unavailable'); return worker;
  });
  const worker = await connect(workerTarget.webSocketDebuggerUrl);
  const queryResults = await worker('Runtime.evaluate', {expression:`(async () => {
    const all = await chrome.tabs.query({});
    const inactive = await chrome.tabs.query({active:false});
    const peekMatches = await chrome.tabs.query({url:${JSON.stringify(destination)} + '*'});
    const sourceMatches = await chrome.tabs.query({url:${JSON.stringify(base + '/home')}});
    return {all:all.map(tab => ({id:tab.id, url:tab.url, active:tab.active})),
      inactiveIds:inactive.map(tab => tab.id), peekIds:peekMatches.map(tab => tab.id), sourceIds:sourceMatches.map(tab => tab.id)};
  })()`, awaitPromise:true, returnByValue:true});
  const allTabs = queryResults.result.value;
  assert.ok(allTabs.all.some(tab => tab.id === clicked.tabId && tab.url === destination && tab.active),
    'Unfiltered query did not expose active Peek');
  assert.ok(allTabs.all.some(tab => tab.url === base + '/home' && !tab.active),
    'Unfiltered query did not expose the inactive source');
  assert.deepEqual(allTabs.peekIds, [clicked.tabId], 'Peek URL filter did not match Peek');
  assert.ok(allTabs.sourceIds.some(id => allTabs.inactiveIds.includes(id)) && !allTabs.inactiveIds.includes(clicked.tabId),
    'Inactive query omitted source or included active Peek');
  assert.ok(allTabs.sourceIds.length && !allTabs.sourceIds.includes(clicked.tabId),
    'Source URL filter matched Peek or omitted source');
  console.log('PASS unfiltered and URL-filtered queries expose Peek and source correctly');
  await page('Runtime.evaluate', {expression:'window.peekSourceReloadSentinel = true'});
  for (const useTabId of [false, true]) {
    await peek('Runtime.evaluate', {expression:'window.peekReloadSentinel = true'});
    const reload = await worker('Runtime.evaluate', {expression: useTabId ?
      `(async () => { await chrome.tabs.reload(${clicked.tabId}); return true; })()` :
      '(async () => { await chrome.tabs.reload(); return true; })()',
      awaitPromise:true, returnByValue:true});
    assert.equal(reload.result.value, true, 'Extension reload failed');
    await until(async () => {
      const result = await peek('Runtime.evaluate', {
        expression:'document.readyState === "complete" && !window.peekReloadSentinel',
        returnByValue:true});
      assert.equal(result.result.value, true, 'Peek was not reloaded');
    });
    const sourceSentinel = await page('Runtime.evaluate', {
      expression:'window.peekSourceReloadSentinel === true', returnByValue:true});
    assert.equal(sourceSentinel.result.value, true, 'Extension reload changed the source tab');
  }
  console.log('PASS extension reload with and without tab ID targets Peek');
  for (const useTabId of [false, true]) {
    const fragment = useTabId ? '#update-by-id' : '#update-active';
    const result = await worker('Runtime.evaluate', {expression: useTabId ?
      `(async () => { const tab = await chrome.tabs.update(${clicked.tabId}, {url:${JSON.stringify(destination)} + ${JSON.stringify(fragment)}, muted:true}); return {id:tab?.id, muted:tab?.mutedInfo?.muted, active:tab?.active, windowId:tab?.windowId}; })()` :
      `(async () => { const tab = await chrome.tabs.update({url:${JSON.stringify(destination)} + ${JSON.stringify(fragment)}, muted:true}); return {id:tab?.id, muted:tab?.mutedInfo?.muted, active:tab?.active, windowId:tab?.windowId}; })()`,
      awaitPromise:true, returnByValue:true});
    assert.equal(result.result.value?.id, clicked.tabId, 'Extension update returned the wrong tab');
    assert.equal(result.result.value?.muted, true, 'Extension update did not mute Peek');
    assert.equal(result.result.value?.active, true, 'Extension update returned Peek as inactive');
    assert.equal(result.result.value?.windowId, clicked.lookupWindowId, 'Extension update returned the wrong window');
    await until(async () => {
      const location = await peek('Runtime.evaluate', {expression:'location.href',returnByValue:true});
      assert.equal(location.result.value, destination + fragment, 'Extension update did not navigate Peek');
    });
    const sourceSentinel = await page('Runtime.evaluate', {
      expression:'({url:location.href, intact:window.peekSourceReloadSentinel === true})', returnByValue:true});
    assert.deepEqual(sourceSentinel.result.value, {url:base + '/home', intact:true}, 'Extension update changed the source tab');
  }
  console.log('PASS extension update with and without tab ID targets Peek');
  const duplicate = await worker('Runtime.evaluate', {expression:`(async () => {
    const tab = await chrome.tabs.duplicate(${clicked.tabId});
    return {id:tab.id, url:tab.url, active:tab.active};
  })()`, awaitPromise:true, returnByValue:true});
  assert.ok(duplicate.result.value?.id, 'Extension duplicate returned no tab ID');
  assert.notEqual(duplicate.result.value.id, clicked.tabId, 'Extension duplicate reused Peek identity');
  assert.equal(duplicate.result.value.url, destination + '#update-by-id', 'Duplicate has the wrong URL');
  await until(async () => {
    const pages = (await targets()).filter(t => t.type === 'page' && t.url === destination + '#update-by-id');
    assert.ok(pages.some(t => t.id !== target.id), 'Duplicate page target is missing');
    assert.ok(pages.some(t => t.id === target.id), 'Original Peek was closed by duplication');
  });
  const sourceAfterDuplicate = await page('Runtime.evaluate', {
    expression:'({url:location.href, intact:window.peekSourceReloadSentinel === true})', returnByValue:true});
  assert.deepEqual(sourceAfterDuplicate.result.value, {url:base + '/home', intact:true}, 'Extension duplicate changed the source tab');
  console.log('PASS extension duplicate creates a separate tab and preserves Peek and source; active=' + duplicate.result.value.active);
  const moveResult = await worker('Runtime.evaluate', {expression:`(async () => {
    const original = await chrome.tabs.get(${clicked.tabId});
    let invalidRejected = false;
    try { await chrome.tabs.move(${clicked.tabId}, {windowId:2147483647, index:0}); } catch { invalidRejected = true; }
    const afterInvalid = await chrome.tabs.get(${clicked.tabId});
    const moved = await chrome.tabs.move(${clicked.tabId}, {index:0});
    const other = await chrome.windows.create({url:'about:blank', focused:false});
    const cross = await chrome.tabs.move(${clicked.tabId}, {windowId:other.id, index:0});
    const restored = await chrome.tabs.move(${clicked.tabId}, {windowId:original.windowId, index:0});
    await chrome.windows.remove(other.id);
    return {id:moved?.id, movedIndex:moved?.index, invalidRejected, invalidIndex:afterInvalid?.index, crossId:cross?.id, crossWindow:cross?.windowId,
      otherWindow:other.id, restoredId:restored?.id, restoredWindow:restored?.windowId,
      originalWindow:original.windowId};
  })()`, awaitPromise:true, returnByValue:true});
  assert.equal(moveResult.result.value?.id, clicked.tabId, 'Same-window move returned the wrong tab');
  assert.equal(moveResult.result.value?.invalidRejected, true, 'Invalid-window Peek move was accepted');
  assert.equal(moveResult.result.value?.invalidIndex, -1, 'Invalid move promoted Peek');
  assert.ok(moveResult.result.value?.movedIndex >= 0, 'Valid move did not promote Peek to a tab');
  native('PeekAbsent');
  assert.equal(moveResult.result.value?.crossId, clicked.tabId, 'Cross-window move changed Peek identity');
  assert.equal(moveResult.result.value?.crossWindow, moveResult.result.value?.otherWindow, 'Peek did not move to the target window');
  assert.equal(moveResult.result.value?.restoredId, clicked.tabId, 'Moving Peek back changed its identity');
  assert.equal(moveResult.result.value?.restoredWindow, moveResult.result.value?.originalWindow, 'Peek did not return to its original window');
  assert.ok((await targets()).some(t => t.id === target.id), 'Moving Peek removed the page');
  const sourceAfterMove = await page('Runtime.evaluate', {
    expression:'({url:location.href, intact:window.peekSourceReloadSentinel === true})', returnByValue:true});
  assert.deepEqual(sourceAfterMove.result.value, {url:base + '/home', intact:true}, 'Extension move changed the source tab');
  console.log('PASS valid moves promote Peek preserving identity and source; invalid window leaves Peek detached');
  const removed = await worker('Runtime.evaluate', {expression:`(async () => { await chrome.tabs.remove(${clicked.tabId}); return true; })()`, awaitPromise:true, returnByValue:true});
  assert.equal(removed.result.value, true, 'Extension could not remove Peek');
  await until(async () => assert.ok(!(await targets()).some(t => t.id === target.id), 'Peek survived extension removal'));
  console.log('PASS extension remove closes Peek without closing its source');
  const stillSource = await page('Runtime.evaluate', {expression:'location.href',returnByValue:true});
  assert.equal(stillSource.result.value, base + '/home');
  const afterClose = await worker('Runtime.evaluate', {expression:`(async () => {
    let staleTabAccessible = false;
    let staleInjectionAllowed = false;
    try { await chrome.tabs.get(${clicked.tabId}); staleTabAccessible = true; } catch {}
    try { await chrome.scripting.executeScript({target:{tabId:${clicked.tabId}}, func:() => location.href}); staleInjectionAllowed = true; } catch {}
    const active = await chrome.tabs.query({active:true,currentWindow:true});
    return {staleTabAccessible, staleInjectionAllowed, activeId:active[0]?.id};
  })()`, awaitPromise:true, returnByValue:true});
  assert.equal(afterClose.result.value.staleTabAccessible, false, 'Closed Peek tab remains accessible');
  assert.equal(afterClose.result.value.staleInjectionAllowed, false, 'Closed Peek retained its activeTab grant');
  assert.notEqual(afterClose.result.value.activeId, clicked.tabId, 'Removed tab remained active');
  assert.ok((await targets()).some(t => t.id === pin.id), 'Source tab disappeared after removal');
  console.log('PASS share copy, onClicked, popup active tab, activeTab injection and dismissal target Peek');
} finally {
  if (browser) await Promise.race([browser('Browser.close').catch(() => {}), delay(5000)]);
  const completed = await Promise.race([exited.then(() => true), delay(15000).then(() => false)]);
  if (!completed) {
    child.kill();
    console.warn('Fixture browser did not exit after Browser.close');
  }
  for (const socket of sockets) socket.close();
  server.close();
  console.log('Synthetic fixture:', root);
}


