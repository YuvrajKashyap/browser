// SPDX-License-Identifier: GPL-3.0-only
// Usage: node tests/arc_library_smoke.mjs BROWSER_EXE EXISTING_SCRATCH_DIR
import assert from 'node:assert/strict';
import {execFile, execFileSync, spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import path from 'node:path';
import {promisify} from 'node:util';
import {setTimeout as delay} from 'node:timers/promises';

const [, , exe, scratch] = process.argv;
const checkClose = process.argv.includes('--live-archive');
const privateKeys = process.argv.includes('--private-keys');
const headless = process.argv.includes('--headless');
assert.ok(!headless || !checkClose, 'Live keyboard checks require a visible synthetic window');
assert.ok(exe && scratch, 'Supply the Browsr executable and a scratch directory');
const root = await mkdtemp(path.join(path.resolve(scratch), 'browsr-library-'));
const profile = path.join(root, 'profile');
const source = path.join(root, 'source');
await mkdir(source);
const sameTab = {data: {tab: {savedURL: 'http://127.0.0.1:1/'}}};
const sourceItems = {
  favorites: {childrenIds: ['favorite']}, favorite: {...sameTab, title: 'Shared favorite'},
  pins: {childrenIds: ['empty', 'notes']}, empty: {title: 'Empty folder', data: {list: {}}},
  notes: {title: 'Notes', data: {list: {}}, childrenIds: ['pair']},
  pair: {data: {splitView: {}}, childrenIds: ['second', 'first']},
  first: {...sameTab, title: 'First'}, second: {...sameTab, title: 'Second'},
};
const section = {
  spaces: ['a', {profile: 'home', title: 'Home', containerIDs: ['pinned', 'pins']},
           'b', {profile: 'home', title: 'Projects'}],
  topAppsContainerIDs: ['home', 'favorites'],
  items: Object.entries(sourceItems).flat(),
};
let archiveRequests = 0;
const server = createServer((request, response) => {
  if (request.url === '/archived') archiveRequests++;
  response.setHeader('Content-Type', 'text/html');
  response.end(request.url === '/today' ? '<title>Archive today</title>' : '<title>Archived fixture</title>');
});
server.listen(0, '127.0.0.1');
await once(server, 'listening');
server.unref();
const archiveUrl = 'http://127.0.0.1:' + server.address().port + '/archived';
const liveUrl = new URL('/today', archiveUrl).href;
if (checkClose) {
  section.spaces[3].containerIDs = ['unpinned', 'ordinary'];
  section.items.push('ordinary', {childrenIds: ['item']}, 'item', {title:'Archive today', data: {tab: {savedURL: liveUrl}}});
}
if (checkClose) {
  // Arc's inactive Spaces are lazily restored. Start in the Space whose live
  // Today tab the close-and-restore sequence will exercise.
  await writeFile(path.join(source, 'StorableWindows.json'), JSON.stringify({windows: [
    {id:'fixture-window',focusedSpaceID:'b',contents:{splitViewState:{
      windowContentIDs:['focused'],focusedContentID:'focused'},
      windowContentSidebarItemMap:{keysToValues:['focused','item']}}}]}));
}
await writeFile(path.join(source, 'StorableSidebar.json'), JSON.stringify({sidebar: {containers: [section]}}));
const archiveItem = (title, space) => ({
  source: {space: {_0: space}}, archivedAt: 321.125, reason: 'manual',
  sidebarItem: {title, data: {tab: {savedURL: archiveUrl}}},
});
await writeFile(path.join(source, 'StorableArchiveItems.json'), JSON.stringify({
  items: ['archive-2', archiveItem('Old second', 'b'), 'archive-1', archiveItem('Old first', 'a')],
}));
execFileSync('python', ['-m', 'tools.arc_transfer', source, profile]);

function verify(library) {
  assert.deepEqual(library.children.map(child => child.name), ['Favorites', 'Home', 'Projects', 'Archive']);
  const [favorites, home] = library.children;
  assert.deepEqual(favorites.children.map(child => child.name), ['Shared favorite']);
  assert.equal(home.children[0].name, 'Pinned');
  const [empty, notes] = home.children[0].children;
  assert.equal(empty.name, 'Empty folder');
  assert.deepEqual(empty.children, []);
  assert.equal(notes.name, 'Notes');
  const [split] = notes.children;
  assert.equal(split.name, 'Split View');
  assert.deepEqual(split.children.map(child => child.name), ['Second', 'First']);
  assert.deepEqual(split.children.map(child => child.meta_info['browsr.arc.source']), ['second', 'first']);
  assert.equal(split.children[0].url, split.children[1].url);
  const archive = library.children[3].children;
  assert.deepEqual(archive.map(child => child.name), ['Old second', 'Old first']);
  assert.deepEqual(archive.map(child => child.meta_info['browsr.arc.source']), ['archive-2', 'archive-1']);
  assert.deepEqual(JSON.parse(archive[0].meta_info['browsr.arc.archive']),
                   {archivedAt: 321.125, reason: 'manual', space: 'b'});
}

const child = spawn(path.resolve(exe), [...(headless ? ['--headless=new'] : []),
  ...(privateKeys ? ['--enable-features=NetworkServiceInProcess2'] : []), '--user-data-dir=' + profile, '--remote-debugging-port=0',
  '--no-first-run', '--no-default-browser-check', '--browsr-import-workspace', '--browsr-import-launcher', 'about:blank'], {stdio: 'ignore'});
const closed = once(child, 'exit');
let socket;
try {
  const deadline = Date.now() + 60000;
  let library;
  while (Date.now() < deadline && child.exitCode === null) {
    if (!socket) {
      try {
        const [port, endpoint] = (await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).trim().split(/\r?\n/);
        const candidate = new WebSocket('ws://127.0.0.1:' + port + endpoint);
        await once(candidate, 'open', {signal: AbortSignal.timeout(2500)});
        socket = candidate;
      } catch { /* The new browser has not opened its debugging endpoint yet. */ }
    }
    try {
      const content = JSON.parse(await readFile(path.join(profile, 'Default', 'Bookmarks'), 'utf8'));
      library = content.roots.other.children.find(child => child.meta_info?.['browsr.arc.library'] === '1');
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
    if (library && socket) break;
    await delay(200);
  }
  assert.equal(child.exitCode, null,
    'Browser exited before saving the native Library. Inspect the synthetic profile Crashpad reports.');
  assert.ok(library, 'New profile did not save the native Arc Library in time');
  verify(library);
  if (checkClose) {
    const [port] = (await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).split(/\r?\n/);
    const targets = async () => (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
    const keys = (title, action) => promisify(execFile)('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass',
      '-File', path.resolve('tests/arc_live_archive_smoke.ps1'), '-BrowserProcessId', String(child.pid),
      '-ExpectedTitle', title, '-Action', action, ...(privateKeys ? ['-PrivateKeys'] : [])], {windowsHide:true, timeout:25000});
    async function until(action) {
      const end = Date.now() + 20000;
      let failure;
      while (Date.now() < end && child.exitCode === null) {
        try { return await action(); } catch (error) { failure = error; }
        await delay(150);
      }
      throw failure || Error('Test browser exited');
    }
    async function send(ws, method, params) {
      const id = 23;
      ws.send(JSON.stringify({id, method, params}));
      for (;;) {
        const [event] = await once(ws, 'message', {signal: AbortSignal.timeout(6000)});
        const message = JSON.parse(event.data);
        if (message.id === id) {
          assert.ok(!message.error, message.error?.message);
          return message.result;
        }
      }
    }
    const live = await until(async () => {
      const target = (await targets()).find(t => t.url === liveUrl && t.title === 'Archive today');
      assert.ok(target); return target;
    });
    await send(socket, 'Target.activateTarget', {targetId:live.id});
    await keys('Archive today', 'Close');
    await until(async () => assert.ok(!(await targets()).some(t => t.id === live.id),
      'Ctrl+W did not close the foreground synthetic Today target'));
    const liveEntry = await until(async () => {
      const tree = JSON.parse(await readFile(path.join(profile, 'Default', 'Bookmarks'), 'utf8'));
      const root = tree.roots.other.children.find(n => n.meta_info?.['browsr.arc.library'] === '1');
      const archive = root.children.find(n => n.meta_info?.['browsr.archive.folder'] === '1');
      const item = archive.children.find(n => n.url === liveUrl);
      assert.ok(item?.meta_info?.['browsr.archive.space']);
      assert.equal(JSON.parse(item.meta_info['browsr.arc.archive']).reason, 'closed');
      return item;
    });
    const remaining = (await targets()).find(t => t.url === sameTab.data.tab.savedURL);
    assert.ok(remaining);
    await send(socket, 'Target.activateTarget', {targetId:remaining.id});
    await keys('*', 'Home');
    await keys('*', 'Library');
    const manager = await until(async () => {
      const pages = await targets();
      const target = pages.find(t => t.url === 'chrome://bookmarks/?id=' + library.id &&
                                                 t.title && !t.title.startsWith('chrome://'));
      assert.ok(target, 'Library did not open the expected folder. Active fixture URLs: ' +
        JSON.stringify(pages.filter(t => t.type === 'page').map(t => t.url))); return target;
    });
    const page = new WebSocket(manager.webSocketDebuggerUrl);
    await once(page, 'open', {signal: AbortSignal.timeout(5000)});
    try {
      const evaluation = await send(page, 'Runtime.evaluate', {
        expression:'chrome.bookmarkManagerPrivate.openInNewTab(' + JSON.stringify(liveEntry.id) +
                   ', {active: true, split: false})', awaitPromise:true});
      assert.ok(!evaluation.exceptionDetails);
    } finally { page.close(); }
    // Wait for the restored document before verifying its native window title.
    await until(async () => assert.ok((await targets()).some(t =>
      t.id !== live.id && t.url === liveUrl && t.title === 'Archive today'),
      'The archive item did not reopen and finish loading'));
    await keys('Archive today', 'Home');
    // A Space can select a shared Favorite or pinned tab when reentered.
    // Assert that the restored Today tab is absent from Home independently.
    await keys('!Archive today', 'Projects');
    await keys('Archive today', 'Observe');
    console.log('PASS ordinary close persisted; Library shortcut opened the collection; restore selected the original Space');
  }
} finally {
  if (socket?.readyState === WebSocket.OPEN)
    socket.send(JSON.stringify({id: 1, method: 'Browser.close'}));
  const timer = setTimeout(() => child.kill(), 5000);
  try { await closed; } finally { clearTimeout(timer); socket?.close(); }
  server.close();
  console.log('Synthetic profile:', profile);
}
assert.equal(archiveRequests, 0, 'Browser requested an archived page during import');
console.log('PASS saved native folders, split groups, Favorites, ordered archive and zero archived page requests');
