// Exercise the native split menu and live pane behavior with disposable pages.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const { spawn, execFileSync } = require('node:child_process');

const [executable, evidence] = process.argv.slice(2);
const viaPalette = process.argv.includes('--palette');
const privateMenu = process.argv.includes('--private-menu');
if (!executable || !evidence) throw Error('Usage: node tests/arc_split_smoke.cjs BROWSER EVIDENCE_DIR');
fs.mkdirSync(evidence, { recursive: true });
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function connect(url) {
  const ws = new WebSocket(url);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  let sequence = 0;
  return {
    ws,
    send(method, params = {}) {
      return new Promise((resolve, reject) => {
        const id = ++sequence;
        const timer = setTimeout(() => { ws.removeEventListener('message', listener); reject(Error(method + ' timed out')); }, 10000);
        function listener(event) {
          const message = JSON.parse(event.data);
          if (message.id !== id) return;
          clearTimeout(timer);
          ws.removeEventListener('message', listener);
          if (message.error) reject(Error(message.error.message)); else resolve(message.result);
        }
        ws.addEventListener('message', listener);
        ws.send(JSON.stringify({ id, method, params }));
      });
    },
  };
}

function input(pid, action) {
  execFileSync('powershell.exe', ['-NoProfile', '-File', 'tests/arc_split_drag_input.ps1',
    '-BrowserProcessId', String(pid), '-Action', action], { stdio: 'inherit', timeout: 30000 });
}
function capture(pid, direction, filename) {
  return execFileSync('python', ['-m', 'tests.arc_split_direction_frame', String(pid), direction,
    path.join(evidence, filename)], { encoding: 'utf8', timeout: 60000 }).trim();
}
function archivedItems(value, url) {
  if (!value || typeof value !== 'object') return [];
  const here = value.url === url && value.meta_info?.['browsr.arc.archive'] ? [value] : [];
  return here.concat(...Object.values(value).map(child => archivedItems(child, url)));
}

async function checkDirection(base, direction) {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'browsr-direction-'));
  const process = spawn(executable, ['--user-data-dir=' + profile, '--no-first-run',
    ...(privateMenu ? ['--enable-features=NetworkServiceInProcess2'] : []),
    '--no-default-browser-check', '--remote-debugging-port=0', '--start-maximized',
    '--force-renderer-accessibility', base + '/left'], { stdio: 'ignore' });
  let browser, newPage, original;
  try {
    let port;
    for (let i = 0; i < 150 && !port; i++) {
      try { port = fs.readFileSync(path.join(profile, 'DevToolsActivePort'), 'utf8').split('\n')[0]; }
      catch { await delay(100); }
    }
    if (!port) throw Error('Browser debugging endpoint was not created');
    const api = 'http://127.0.0.1:' + port;
    const version = await (await fetch(api + '/json/version')).json();
    browser = await connect(version.webSocketDebuggerUrl);
    await delay(3000);
    execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
      'tests/arc_split_choose.ps1', '-BrowserProcessId', String(process.pid), '-Direction', direction,
      '-EvidenceDirectory', evidence, ...(viaPalette ? ['-ViaPalette'] : []), ...(privateMenu ? ['-PrivateMenu'] : [])],
      { stdio: 'inherit', timeout: 30000 });
    let targets;
    for (let i = 0; i < 80; i++) {
      targets = await (await fetch(api + '/json/list')).json();
      if (targets.filter(target => target.type === 'page').length >= 2) break;
      await delay(200);
    }
    const second = targets.find(target => target.type === 'page' && target.url !== base + '/left');
    if (!second) throw Error('New split pane was not created');
    newPage = await connect(second.webSocketDebuggerUrl);
    await newPage.send('Page.navigate', { url: base + '/first-fallback' });
    await delay(1300);
    console.log(capture(process.pid, direction, direction + '.png'));
    console.log('PASS direction', direction);
    if (direction !== 'Right' || privateMenu) return;

    original = await connect(targets.find(target => target.url === base + '/left').webSocketDebuggerUrl);
    for (const [side, page] of [['left', original], ['right', newPage]]) {
      input(process.pid, side);
      const result = await page.send('Runtime.evaluate', { expression: 'document.hasFocus()', returnByValue: true });
      if (!result.result.value) throw Error(side + ' pane did not receive focus');
      console.log('PASS focus', side);
    }
    const before = capture(process.pid, 'Boundary', 'drag-before.png');
    input(process.pid, 'drag');
    const after = capture(process.pid, 'Boundary', 'drag-after.png');
    console.log('Divider before:', before, 'after:', after);
    if (Math.abs(Number(after.split(' ')[0]) - Number(before.split(' ')[0])) < 150) throw Error('Divider did not move');
    input(process.pid, 'close');
    await delay(500);
    const remaining = await (await fetch(api + '/json/list')).json();
    if (!remaining.some(target => target.url === base + '/left') ||
        remaining.some(target => target.url === base + '/first-fallback')) throw Error('Wrong split pane closed');
    let saved = false;
    for (let i = 0; i < 50 && !saved; i++) {
      try {
        const bookmarks = JSON.parse(fs.readFileSync(path.join(profile, 'Default', 'Bookmarks'), 'utf8'));
        saved = archivedItems(bookmarks, base + '/first-fallback').length === 1;
      } catch { /* The archive can be written asynchronously. */ }
      if (!saved) await delay(200);
    }
    if (!saved) throw Error('Closed pane was not archived exactly once');
    console.log('PASS close and archive');
  } finally {
    original?.ws.close();
    newPage?.ws.close();
    if (browser) {
      await browser.send('Browser.close').catch(() => {});
      browser.ws.close();
    }
    for (let i = 0; i < 50 && process.exitCode === null; i++) await delay(100);
    if (process.exitCode === null) process.kill();
  }
}

const server = http.createServer((request, response) => {
  const first = request.url === '/left';
  response.writeHead(200, { 'Content-Type': 'text/html' });
  response.end('<title>' + (first ? 'left' : 'first-fallback') + '</title><style>html{background:' +
    (first ? '#307888' : '#b5794b') + '}</style>');
});
server.listen(0, '127.0.0.1', async () => {
  const base = 'http://127.0.0.1:' + server.address().port;
  try {
    for (const direction of ['Right', 'Left', 'Top', 'Bottom']) await checkDirection(base, direction);
  } catch (error) {
    console.error(error);
    process.exitCode = 1;
  } finally {
    server.close();
  }
});
