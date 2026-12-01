// Shared connection for isolated Windows new-tab tests. Multiple events can
// arrive between the request and response on Chromium's debugging socket.
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {readFile} from 'node:fs/promises';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

export async function connect(endpoint) {
  const socket = new WebSocket(endpoint);
  await once(socket, 'open', {signal: AbortSignal.timeout(5000)});
  let id = 0;
  const pending = new Map();
  socket.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    const response = pending.get(message.id);
    if (!response) return;
    pending.delete(message.id);
    clearTimeout(response.timer);
    if (message.error) response.reject(new Error(JSON.stringify(message.error)));
    else response.resolve(message.result);
  });
  function send(method, params = {}) {
    const request = ++id;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pending.delete(request);
        reject(new Error('Browser timed out during ' + method));
      }, 45000);
      pending.set(request, {resolve, reject, timer});
      socket.send(JSON.stringify({id:request, method, params}));
    });
  }
  return {send, close:() => socket.close(), requestClose:() =>
    socket.send(JSON.stringify({id:++id,method:'Browser.close'}))};
}

export async function openHomeFixture(profile, child) {
  let base;
  let version;
  for (let i = 0; i < 100 && !version && child.exitCode === null; ++i) {
    try {
      const port = Number((await readFile(path.join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0]);
      base = 'http://127.0.0.1:' + port;
      version = await (await fetch(base + '/json/version')).json();
    }
    catch { await delay(100); }
  }
  assert.ok(version?.webSocketDebuggerUrl, 'browser must open the fixture profile');
  return {base, browser:await connect(version.webSocketDebuggerUrl)};
}

export async function closeHomeFixture(browser, child, exit) {
  browser?.requestClose();
  // Allow the renderer to release its WebGL context and Windows to flush
  // the disposable profile, including while the Chromium linker is active.
  const timer = setTimeout(() => child.kill(), 45000);
  try {
    const [code, signal] = await exit;
    assert.ok(code === 0 && !signal, 'browser should close cleanly: ' + code + ' ' + signal);
  } finally {
    clearTimeout(timer);
    browser?.close();
  }
}
