const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const path = require('node:path');
const { test } = require('node:test');
const WebSocket = require('ws');

test('relay SDP/ICE and tolerate invalid messages and reconnection', { timeout: 15000 }, async (t) => {
  const server = spawn(process.execPath, [path.join(__dirname, '..', 'signaling_server.js')], {
    env: { ...process.env, HOST: '127.0.0.1', PORT: '0' },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  const clients = [];
  t.after(async () => {
    for (const client of clients) client.terminate();
    if (server.exitCode === null && server.signalCode === null) {
      const exited = once(server, 'exit');
      server.kill();
      await exited;
    }
  });
  let output = '';
  let errors = '';
  server.stderr.on('data', (chunk) => { errors += chunk; });
  const port = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Server startup timeout: ' + errors)), 5000);
    server.once('error', (error) => { clearTimeout(timer); reject(error); });
    server.once('exit', (code) => { clearTimeout(timer); reject(new Error('Server exited ' + code + ': ' + errors)); });
    server.stdout.on('data', (chunk) => {
      output += chunk;
      const match = output.match(/ws:\/\/127\.0\.0\.1:(\d+)/);
      if (match) { clearTimeout(timer); resolve(Number(match[1])); }
    });
  });
  async function connect(id) {
    const client = new WebSocket('ws://127.0.0.1:' + port);
    clients.push(client);
    await once(client, 'open');
    client.send(JSON.stringify({ type: 'register', id }));
    // Pong confirms that the preceding registration frame was processed.
    const pong = once(client, 'pong');
    client.ping();
    await pong;
    return client;
  }
  async function relay(from, to, message) {
    const received = once(to, 'message');
    from.send(JSON.stringify(message));
    const [data] = await received;
    assert.deepEqual(JSON.parse(data.toString()), message);
  }
  const sender = await connect('jetson');
  const receiver = await connect('ground');
  sender.send('{invalid json');
  sender.send(JSON.stringify({ type: 'offer' }));
  sender.send(JSON.stringify({ type: 'offer', to: 'missing' }));
  await relay(sender, receiver, { type: 'offer', from: 'jetson', to: 'ground', sdp: 'test-offer' });
  await relay(receiver, sender, { type: 'answer', from: 'ground', to: 'jetson', sdp: 'test-answer' });
  await relay(sender, receiver, { type: 'candidate', to: 'ground', candidate: { candidate: 'test-ice' } });
  const closed = once(receiver, 'close');
  receiver.close();
  await closed;
  sender.send(JSON.stringify({ type: 'offer', to: 'ground' }));
  const reconnected = await connect('ground');
  await relay(sender, reconnected, { type: 'offer', to: 'ground', sdp: 'after-reconnect' });
});