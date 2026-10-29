const assert = require('node:assert/strict');
const { test } = require('node:test');
const { setImmediate: tick } = require('node:timers/promises');
const { ReceiverSession } = require('../browser_receiver/receiver');

class Socket {
  constructor(url) { this.url = url; this.readyState = 1; this.messages = []; }
  send(data) { this.messages.push(JSON.parse(data)); }
  close() { this.readyState = 3; }
}
class Peer {
  constructor() { this.events = []; this.remoteDescription = null; this.connectionState = 'new'; }
  async setRemoteDescription(sdp) { this.events.push('remote'); this.remoteDescription = sdp; }
  async addIceCandidate(candidate) { this.events.push(['ice', candidate]); }
  async createAnswer() { this.events.push('answer'); return { type: 'answer', sdp: 'browser-answer' }; }
  async setLocalDescription(sdp) { this.events.push('local'); this.localDescription = sdp; }
  close() { this.closed = true; }
}
function setup(PeerClass = Peer) {
  const status = [], streams = [], states = [];
  const receiver = new ReceiverSession({ WebSocketClass: Socket, PeerClass,
    onStatus: (value) => status.push(value), onStream: (value) => streams.push(value), onState: (value) => states.push(value) });
  receiver.connect('ws://localhost:8080', 'pcB', 'pcA');
  receiver.ws.onopen();
  return { receiver, status, streams, states };
}
test('GStreamer ICE arriving before offer is applied after remote SDP and answer is addressed to pcA', async () => {
  const { receiver } = setup();
  const early = { type: 'ice', candidate: 'candidate:early', sdpMLineIndex: 0 };
  receiver.ws.onmessage({ data: JSON.stringify(early) });
  receiver.ws.onmessage({ data: JSON.stringify({ type: 'offer', sdp: 'gstreamer-offer' }) });
  await tick();
  assert.deepEqual(receiver.peer.events, ['remote', ['ice', { candidate: 'candidate:early', sdpMLineIndex: 0 }], 'answer', 'local']);
  assert.deepEqual(receiver.ws.messages, [{ type: 'register', id: 'pcB' }, { type: 'answer', to: 'pcA', sdp: 'browser-answer' }]);
});
test('browser ICE uses the existing Jetson string-candidate protocol and remote track is forwarded', async () => {
  const { receiver, streams } = setup();
  await receiver.accept({ type: 'offer', sdp: 'offer' });
  receiver.peer.onicecandidate({ candidate: { candidate: 'candidate:browser', sdpMLineIndex: 0 } });
  assert.deepEqual(receiver.ws.messages.at(-1), { to: 'pcA', type: 'ice', candidate: 'candidate:browser', sdpMLineIndex: 0 });
  const stream = { id: 'remote-camera' };
  receiver.peer.ontrack({ streams: [stream] });
  assert.equal(streams.at(-1), stream);
});
test('disconnect during asynchronous negotiation suppresses stale SDP answers and tracks', async () => {
  let release;
  class SlowPeer extends Peer {
    async setRemoteDescription(sdp) { await new Promise(resolve => { release = resolve; }); this.remoteDescription = sdp; }
  }
  const { receiver, streams } = setup(SlowPeer);
  const socket = receiver.ws;
  const pending = receiver.accept({ type: 'offer', sdp: 'offer' });
  const old = receiver.peer;
  receiver.stop(); release(); await pending;
  old.ontrack({ streams: [{ id: 'stale' }] });
  assert.equal(old.closed, true);
  assert.equal(receiver.peer, null);
  assert.deepEqual(socket.messages, [{ type: 'register', id: 'pcB' }]);
  assert.equal(streams.at(-1), null);
});
test('bad signaling input is reported and does not poison subsequent messages', async () => {
  const { receiver, status } = setup();
  receiver.ws.onmessage({ data: '{invalid' });
  receiver.ws.onmessage({ data: JSON.stringify({ type: 'offer', sdp: 'valid' }) });
  await tick();
  assert.ok(status.some(message => message.startsWith('Empfangsfehler:')));
  assert.equal(receiver.peer.remoteDescription.sdp, 'valid');
});
test('lost signaling closes the video peer and reports disconnected state', async () => {
  const { receiver, states } = setup();
  await receiver.accept({ type: 'offer', sdp: 'offer' });
  const old = receiver.peer;
  receiver.ws.onclose();
  assert.equal(old.closed, true); assert.equal(receiver.ws, null);
  assert.equal(states.at(-1), 'disconnected');
});
test('identical peer IDs are rejected before replacing a working session', () => {
  const { receiver } = setup(); const socket = receiver.ws;
  assert.throws(() => receiver.connect('ws://localhost:8080', 'pcA', 'pcA'), /unterschiedliche/);
  assert.equal(receiver.ws, socket);
});
