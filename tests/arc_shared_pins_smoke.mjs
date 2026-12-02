import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [, , executable, scratch] = process.argv;
assert.ok(executable && scratch, 'Supply the Browsr executable and a scratch directory.');
const checkTransfer = process.argv.includes('--transfer');
const profile = await mkdtemp(path.join(path.resolve(scratch), 'browsr-shared-pins-'));
await mkdir(path.join(profile, 'Default'));
const extensionArgs = [];
if (checkTransfer) {
  const probe = path.join(profile, 'probe');
  await mkdir(probe);
  await writeFile(path.join(probe, 'manifest.json'), JSON.stringify({
    manifest_version: 3, name: 'Browsr tab transfer fixture', version: '1',
    permissions: ['tabs'], background: {service_worker: 'fixture.js'},
  }));
  await writeFile(path.join(probe, 'fixture.js'), 'chrome.runtime.onInstalled.addListener(() => {});');
  extensionArgs.push('--headless', '--load-extension=' + probe, '--disable-extensions-except=' + probe);
}
const requests = new Map();
const server = createServer((req, res) => {
  requests.set(req.url, (requests.get(req.url) || 0) + 1);
  res.writeHead(200, {'Content-Type': 'text/html', 'Cache-Control': 'no-store'});
  res.end('<title>Shared pin fixture</title>');
});
server.listen(0, '127.0.0.1');
await once(server, 'listening');
const base = 'http://127.0.0.1:' + server.address().port;
const space = '01234567012345670123456701234567';
const tabs = [
  ['b', 'favorite', '/favorite-current', '/favorite-home'],
  ['z', 'pin', '/current', '/same-home'],
  ['a', 'pin', '/other-current', '/same-home'],
  ['today', 'today', '/today', ''],
].map(([source, kind, url, home]) => ({
  source, kind, space, title: source, url: base + url, home: home && base + home,
}));
await writeFile(path.join(profile, 'Browsr import.json'), JSON.stringify({
  version: 1, spaces: [{id: space, name: 'Test', icon: '', color: -1}],
  active: space, selected: 'today', tabs, sidebar: {},
}));
const child = spawn(path.resolve(executable), [...extensionArgs, '--user-data-dir=' + profile,
  '--remote-debugging-port=0', '--no-first-run', '--disable-background-mode', '--no-default-browser-check',
  '--browsr-import-workspace', '--browsr-import-launcher', 'about:blank'], {stdio: 'ignore'});
const exited = once(child, 'exit');
let socket;
let nextId = 0;
const pending = new Map();
async function command(method, params = {}, sessionId) {
  const id = ++nextId;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { pending.delete(id); reject(Error('Timed out in ' + method)); }, 7000);
    pending.set(id, message => {
      clearTimeout(timer);
      if (message.error) reject(Error(method + ': ' + message.error.message));
      else resolve(message.result);
    });
    socket.send(JSON.stringify({id, method, params, sessionId}));
  });
}
async function until(check) {
  const deadline = Date.now() + 45000;
  let error;
  while (child.exitCode === null && Date.now() < deadline) {
    try { return await check(); } catch (cause) { error = cause; }
    await delay(150);
  }
  throw error || Error('Browser exited during check');
}
async function pagesInWindow(windowId) {
  const {targetInfos} = await command('Target.getTargets');
  const result = [];
  for (const target of targetInfos.filter(t => t.type === 'page')) {
    const owning = await command('Browser.getWindowForTarget', {targetId: target.targetId});
    if (owning.windowId === windowId) result.push(target);
  }
  return result;
}
try {
  socket = await until(async () => {
    const [port, endpoint] = (await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).trim().split(/\r?\n/);
    const candidate = new WebSocket('ws://127.0.0.1:' + port + endpoint);
    await once(candidate, 'open', {signal: AbortSignal.timeout(2500)});
    return candidate;
  });
  socket.addEventListener('message', event => {
    const value = JSON.parse(event.data);
    const callback = pending.get(value.id);
    if (callback) { pending.delete(value.id); callback(value); }
  });
  const original = await until(async () => {
    const report = await readFile(path.join(profile, 'Browsr import result.txt'), 'utf8');
    assert.match(report, /Opened the expected number/);
    const {targetInfos} = await command('Target.getTargets');
    const pages = targetInfos.filter(t => t.type === 'page');
    assert.equal(pages.length, 4, 'only the imported window remains');
    return (await command('Browser.getWindowForTarget', {targetId: pages[0].targetId})).windowId;
  });
  const {targetId} = await command('Target.createTarget', {url: 'about:blank', newWindow: true});
  const {windowId} = await command('Browser.getWindowForTarget', {targetId});
  assert.notEqual(original, windowId);
  const mirror = await until(async () => {
    const pages = await pagesInWindow(windowId);
    assert.equal(pages.filter(t => t.url === base + '/favorite-home').length, 1);
    const pins = pages.filter(t => t.url === base + '/same-home');
    assert.equal(pins.length, 2);
    assert.equal(pages.length, 4);
    return pins[0];
  });
  assert.equal(requests.get('/same-home') || 0, 0, 'same-address mirrors stayed unloaded');
  assert.equal(requests.get('/favorite-home') || 0, 0, 'favorite stayed unloaded');
  await command('Target.closeTarget', {targetId: mirror.targetId});
  const replacement = await until(async () => {
    const pages = await pagesInWindow(windowId);
    assert.ok(!pages.some(t => t.targetId === mirror.targetId));
    const pins = pages.filter(t => t.url === base + '/same-home');
    assert.equal(pins.length, 2);
    return pins[0];
  });
  assert.equal(requests.get('/same-home') || 0, 0, 'closing a mirror did not load its replacement');
  const {browserContextId} = await command('Target.createBrowserContext');
  const privateTab = await command('Target.createTarget', {url: 'about:blank', newWindow: true, browserContextId});
  const privateWindow = await command('Browser.getWindowForTarget', privateTab);
  await command('Target.activateTarget', {targetId: replacement.targetId});
  await until(() => assert.equal(requests.get('/same-home'), 1, 'first activation loads one matching pin'));
  assert.deepEqual((await pagesInWindow(privateWindow.windowId)).map(t => t.url), ['about:blank']);
  const originalUrls = (await pagesInWindow(original)).map(t => t.url);
  for (const entry of tabs) assert.ok(originalUrls.includes(entry.url));
  await until(async () => {
    const prefs = JSON.parse(await readFile(path.join(profile, 'Default', 'Preferences'), 'utf8'));
    assert.deepEqual(prefs.browsr.pins.catalog.order, ['arc:b', 'arc:z', 'arc:a']);
  });
  if (checkTransfer) {
    const worker = await until(async () => {
      const {targetInfos} = await command('Target.getTargets');
      const probe = targetInfos.find(t => t.type === 'service_worker' && t.url.endsWith('/fixture.js'));
      assert.ok(probe);
      return probe;
    });
    const {sessionId} = await command('Target.attachToTarget', {targetId: worker.targetId, flatten: true});
    async function extension(expression) {
      const value = await command('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true}, sessionId);
      assert.ok(!value.exceptionDetails, JSON.stringify(value.exceptionDetails));
      return value.result.value;
    }
    async function allTabs() {
      return extension('chrome.tabs.query({})');
    }
    async function move(tab, peer) {
      return extension(`chrome.tabs.move(${tab.id}, {windowId:${peer.windowId},index:-1})`);
    }
    const start = await allTabs();
    const moving = start.find(t => t.url === base + '/favorite-current');
    const cold = start.find(t => t.url === base + '/favorite-home');
    assert.ok(moving.pinned && cold.pinned);
    await move(moving, cold);
    const home = await until(async () => {
      const state = await allTabs();
      assert.ok(!state.some(t => t.id === cold.id), 'unopened duplicate retired');
      assert.equal(state.filter(t => t.pinned && t.windowId === cold.windowId).length, 1);
      assert.ok(state.some(t => t.id === moving.id && t.windowId === cold.windowId && t.pinned));
      const replacement = state.find(t => t.windowId === moving.windowId && t.url === base + '/favorite-home');
      assert.ok(replacement, 'source receives a new sleeping instance');
      return replacement;
    });
    assert.equal(requests.get('/favorite-home') || 0, 0, 'moving a pin does not wake its sleeping instance');

    await extension(`chrome.tabs.update(${home.id}, {active:true})`);
    await until(() => assert.ok(requests.has('/favorite-home')));
    const saved = (await pagesInWindow(original)).find(t => t.url === base + '/favorite-home');
    const {sessionId: page} = await command('Target.attachToTarget', {targetId: saved.targetId, flatten: true});
    for (const route of ['/previous', '/independent']) {
      await command('Page.navigate', {url: base + route}, page);
      await until(async () => assert.equal((await allTabs()).find(t => t.id === home.id)?.url, base + route));
    }
    const beforeHistory = await command('Page.getNavigationHistory', {}, page);
    assert.ok(beforeHistory.entries.some(entry => entry.url === base + '/previous'));
    await move(moving, home);
    await until(async () => {
      const state = await allTabs();
      const retained = state.find(t => t.id === home.id);
      assert.equal(retained?.url, base + '/independent');
      assert.equal(retained?.pinned, false, 'destination retains its independent page as a Today tab');
      assert.equal(retained?.active, true, 'destination keeps the selected page');
      assert.ok(state.some(t => t.id === moving.id && t.windowId === moving.windowId && t.pinned));
      assert.equal(state.filter(t => t.windowId === moving.windowId && t.pinned).length, 1);
    });
    const afterHistory = await command('Page.getNavigationHistory', {}, page);
    assert.deepEqual(afterHistory, beforeHistory, 'the previously selected page keeps its entire history');
    const prefs = JSON.parse(await readFile(path.join(profile, 'Default', 'Preferences'), 'utf8'));
    assert.deepEqual(prefs.browsr.pins.catalog.order, ['arc:b', 'arc:z', 'arc:a']);
    assert.equal(prefs.browsr.pins.catalog.records['arc:b'].home, base + '/favorite-home');
    console.log('PASS native pin transfers retain identity, independent navigation, selection and home');
  }
  console.log('PASS profile-local pin order, duplicate homes, independent navigation, unloaded mirrors, close/reopen, and private isolation');
} finally {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({id: ++nextId, method: 'Browser.close'}));
  const timer = setTimeout(() => child.kill(), 45000);
  try { await exited; } finally { clearTimeout(timer); socket?.close(); server.close(); }
  console.log('Synthetic test profile:', profile);
}
