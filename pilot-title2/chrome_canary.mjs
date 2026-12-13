import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';

const [endpoint, origin, hash] = JSON.parse(readFileSync(0, 'utf8'));
const socket = new WebSocket(endpoint);
try {
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', () => reject(new Error('CDP connection failed')), { once: true });
  });
  let sequence = 0;
  const pending = new Map();
  const finished = new Set();
  let documentResponse;
  socket.addEventListener('message', ({ data }) => {
    const message = JSON.parse(data);
    const response = pending.get(message.id);
    if (response) {
      pending.delete(message.id);
      if (message.error) response.reject(new Error(message.error.message));
      else response.resolve(message.result);
    }
    if (message.method === 'Network.responseReceived' &&
        message.params.type === 'Document' && message.params.response.url === origin) {
      documentResponse = [message.params.requestId, message.params.response.status];
    }
    if (message.method === 'Network.loadingFinished') finished.add(message.params.requestId);
  });
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence;
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
  await call('Network.enable');
  await call('Page.enable');
  await call('Emulation.setScriptExecutionDisabled', { value: true });
  const navigated = await call('Page.navigate', { url: origin });
  assert(!navigated.errorText);
  for (let tries = 0; tries < 100 && !(documentResponse && finished.has(documentResponse[0])); tries++) {
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  assert(documentResponse && finished.has(documentResponse[0]), 'No completed canary response');
  const [requestId, status] = documentResponse;
  assert.equal(status, 200);
  const body = await call('Network.getResponseBody', { requestId });
  const content = Buffer.from(body.body, body.base64Encoded ? 'base64' : 'utf8');
  assert.equal(createHash('sha256').update(content).digest('hex'), hash);
  let heading;
  for (let tries = 0; tries < 60 && !heading; tries++) {
    const { root } = await call('DOM.getDocument');
    ({ nodeId: heading } = await call('DOM.querySelector', { nodeId: root.nodeId, selector: 'h1' }));
    if (!heading) await new Promise(resolve => setTimeout(resolve, 50));
  }
  assert(heading, 'Canary heading not found');
  const { outerHTML } = await call('DOM.getOuterHTML', { nodeId: heading });
  assert.equal(outerHTML, '<h1>Chrome readiness canary</h1>');
  console.log('Canary verified loopback navigation, HTTP 200, exact body and no-JS heading.');
} finally {
  socket.close();
}
