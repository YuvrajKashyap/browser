// SPDX-License-Identifier: GPL-3.0-only
// Renderer assertion for the disposable window opened by arc_empty_space_smoke.ps1.
import assert from 'node:assert/strict';
import {once} from 'node:events';

const endpoint = new URL(process.argv[2]);
assert.equal(endpoint.protocol, 'ws:');
assert.equal(endpoint.hostname, '127.0.0.1');
const socket = new WebSocket(endpoint);
const deadline = setTimeout(() => { throw Error('Renderer timed out'); }, 10000);
try {
  await once(socket, 'open');
  const reply = once(socket, 'message');
  socket.send(JSON.stringify({id: 1, method: 'Runtime.evaluate', params: {
    returnByValue: true, awaitPromise: true,
    expression: `(async () => {
      if (document.readyState !== 'complete') {
        await new Promise(resolve => addEventListener('load', resolve, {once: true}));
      }
      const root = document.documentElement;
      const color = getComputedStyle(root).backgroundColor;
      const probe = document.createElement('div');
      probe.style.backgroundColor = 'var(--color-toolbar)';
      document.body.append(probe);
      const expected = getComputedStyle(probe).backgroundColor;
      probe.remove();
      return {path: location.pathname, color, expected,
        backdrop: getComputedStyle(root).backgroundImage,
        animation: getComputedStyle(root).animationName,
        blank: document.body.innerText.trim() === '' &&
          !document.querySelector('ntp-app,iframe,input,button,video,canvas'),
        theme: getComputedStyle(root).getPropertyValue('--color-toolbar').trim() !== '',
        forced: matchMedia('(forced-colors:active)').matches};
    })()`,
  }}));
  const [event] = await reply;
  const data = JSON.parse(event.data);
  assert.equal(data.id, 1);
  assert.ok(!data.result?.exceptionDetails);
  const page = data.result.result.value;
  assert.equal(page.path, '/browsr-empty.html');
  assert.equal(page.blank, true);
  assert.equal(page.theme, true);
  assert.notEqual(page.color, 'rgba(0, 0, 0, 0)');
  assert.equal(page.animation, 'none');
  if (page.forced) {
    assert.equal(page.backdrop, 'none');
  } else {
    assert.equal(page.color, page.expected);
    assert.match(page.backdrop, /radial-gradient/);
    assert.match(page.backdrop, /linear-gradient/);
  }
} finally {
  clearTimeout(deadline);
  socket.close();
}
