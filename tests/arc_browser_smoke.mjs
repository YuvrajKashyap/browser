// Tests a synthetic Arc import and a second launch in a fresh desktop profile.
// Usage: node tests/arc_browser_smoke.mjs PATH_TO_CHROME_EXE TEMP_DIRECTORY
// Isolated Windows run: python -m tests.private_desktop node tests/arc_browser_smoke.mjs EXE TEMP --private-keys
import assert from 'node:assert/strict';
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const [executable, scratch, portableImporter] = process.argv.slice(2).filter(arg => arg !== '--private-keys');
const privateKeys = process.argv.includes('--private-keys');
assert.ok(executable && scratch, 'Supply a Browsr executable and a scratch directory.');
const root = await mkdtemp(path.join(path.resolve(scratch), 'browsr-arc-smoke-'));
const source = path.join(root, 'source');
const profile = portableImporter ? path.join(root, 'workspace', 'Profile 1') : path.join(root, 'profile');
await mkdir(source);
const server = createServer((req, res) => {
  res.setHeader('Content-Type', 'text/html');
  res.end('<title>' + (req.url === '/pin' ? 'Pin home' : 'Other space') + '</title>');
});
server.listen(0, '127.0.0.1');
await once(server, 'listening');
const base = 'http://127.0.0.1:' + server.address().port;
const tab = tail => ({data: {tab: {savedURL: base + tail, savedTitle: tail}}});
const container = {
  spaces: ['s1', {title: 'First', containerIDs: ['pinned', 'r1']},
           's2', {title: 'Second', containerIDs: ['unpinned', 'r2']}],
  items: ['r1', {childrenIds: ['p']}, 'p', tab('/pin'),
          'r2', {childrenIds: ['t']}, 't', tab('/today')],
};
await writeFile(path.join(source, 'StorableSidebar.json'), JSON.stringify({sidebar: {containers: [container]}}));
await writeFile(path.join(source, 'StorableWindows.json'), JSON.stringify({
  windows: [{id: 'w1', focusedSpaceID: 's1', sidebarWidth: 222, sidebarMode: 'anchored'}],
}));

async function until(action, child) {
  const deadline = Date.now() + 45000;
  let last;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw Error('Browser exited with code ' + child.exitCode);
    try { return await action(); } catch (error) { last = error; }
    await delay(250);
  }
  throw last;
}

async function launch(importing) {
  const args = ['--user-data-dir=' + profile, '--remote-debugging-port=0',
    '--no-first-run', '--no-default-browser-check', '--force-renderer-accessibility', '--enable-logging', '--log-file=' + path.join(root, importing ? 'import.log' : 'restart.log')];
  if (privateKeys) args.push('--enable-features=NetworkServiceInProcess2');
  if (process.platform === 'darwin') args.push('--use-mock-keychain');
  if (importing) args.push('--browsr-import-workspace', '--browsr-import-launcher', 'about:blank');
  const child = spawn(path.resolve(executable), args, {stdio: 'ignore'});
  const closed = once(child, 'exit');
  let ws;
  try {
    const endpoint = await until(async () => {
      const [port, token] = (await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).trim().split(/\r?\n/);
      const url = 'http://127.0.0.1:' + port;
      const info = await (await fetch(url + '/json/version', {signal: AbortSignal.timeout(2000)})).json();
      assert.ok(info.webSocketDebuggerUrl.endsWith(token));
      return {url, socket: info.webSocketDebuggerUrl};
    }, child);
    ws = new WebSocket(endpoint.socket);
    await once(ws, 'open', {signal: AbortSignal.timeout(5000)});
    if (importing) await until(async () => {
      const report = await readFile(path.join(profile, 'Browsr import result.txt'), 'utf8');
      assert.match(report, /Opened the expected number/);
    }, child);
    await until(async () => {
      const pages = await (await fetch(endpoint.url + '/json/list',
        {signal: AbortSignal.timeout(2000)})).json();
      for (const route of ['/pin', '/today']) {
        assert.equal(pages.filter(p => p.type === 'page' && p.url === base + route).length, 1, route);
      }
    }, child);
    const pageList = await (await fetch(endpoint.url + '/json/list')).json();
    async function choosePage(route, id) {
      const target = pageList.find(p => p.type === 'page' && p.url === base + route);
      assert.ok(target, 'Missing fixture page ' + route);
      const response = once(ws, 'message', {signal: AbortSignal.timeout(5000)});
      ws.send(JSON.stringify({id, method: 'Target.activateTarget', params: {targetId: target.id}}));
      const [message] = await response;
      const reply = JSON.parse(message.data);
      assert.equal(reply.id, id);
      assert.ok(!reply.error, JSON.stringify(reply.error));
    }
    async function keyboardFixture(extra = []) {
      const check = spawn('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass',
        '-File', path.resolve('tests/arc_window_smoke.ps1'), '-BrowserProcessId', String(child.pid),
        ...(privateKeys ? ['-PrivateDesktop'] : []), ...extra], {stdio: 'inherit', timeout: 65000});
      const [code] = await once(check, 'exit');
      assert.equal(code, 0, 'Native Space fixture ' + extra.join(' '));
    }
    await choosePage('/pin', 7);
    if (process.platform === 'win32') {
      // An unvisited Space may have pins and Today tabs but no selected page.
      // Prime the selection once by doing exactly what a user does.
      if (importing) {
        await keyboardFixture(['-ChooseSpace', 'Second']);
        await choosePage('/today', 8);
        await keyboardFixture(['-ChooseSpace', 'First']);
      }
      await keyboardFixture();
    }
    // Let Chromium flush its debounced session writes before a graceful exit.
    await delay(3500);
    console.log(importing ? 'PASS imported both source tabs' : 'PASS both tabs survived restart');
  } finally {
    const shutdownStarted = Date.now();
    if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({id: 1, method: 'Browser.close'}));
    const timer = setTimeout(() => child.kill(), 45000);
    try {
      const [exitCode, signal] = await closed;
      assert.equal(signal, null, 'Chromium must finish shutdown itself');
      assert.equal(exitCode, 0, 'Chromium must close cleanly before testing restoration');
      console.log('PASS clean shutdown in ' + (Date.now() - shutdownStarted) + ' ms');
    } finally {
      clearTimeout(timer);
      ws?.close();
    }
  }
}

try {
  if (portableImporter) {
    const original = '# First\n## Pinned Tabs\n- [Pin home](' + base + '/pin)\n# Second\n## Today Tabs\n- ' + base + '/today\n';
    const markdown = path.join(root, 'Arc Data Export.md');
    const workspace = path.dirname(profile);
    await writeFile(markdown, original);
    execFileSync(portableImporter, ['stage', '--source', markdown, '--destination', workspace]);
    assert.equal(await readFile(path.join(workspace, 'Arc Data Export.md'), 'utf8'), original);
  } else {
    execFileSync(process.env.BROWSR_TEST_PYTHON || 'python', ['-m', 'tools.arc_transfer', source, profile, '--space', 's1']);
  }
  await launch(true);
  await launch(false);
} finally {
  server.close();
  console.log('Test profile:', profile);
}
