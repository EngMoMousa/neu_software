/* Existing Jetson signaling protocol: offer/answer/ice, addressed by pcA/pcB. */
class ReceiverSession {
  constructor({ WebSocketClass = globalThis.WebSocket, PeerClass = globalThis.RTCPeerConnection,
                onStatus = () => {}, onStream = () => {}, onLog = () => {}, onState = () => {} } = {}) {
    Object.assign(this, { WebSocketClass, PeerClass, onStatus, onStream, onLog, onState });
    this.generation = 0;
    this.ws = null; this.peer = null; this.pendingIce = [];
  }
  connect(url, receiverId, senderId) {
    if (!/^wss?:\/\//.test(url) || !receiverId.trim() || !senderId.trim() || receiverId === senderId) {
      throw new Error('Serveradresse und zwei unterschiedliche Geräte-IDs angeben.');
    }
    this.stop();
    const generation = this.generation;
    this.receiverId = receiverId; this.senderId = senderId;
    const ws = new this.WebSocketClass(url); this.ws = ws;
    let messages = Promise.resolve();
    ws.onopen = () => {
      if (this.ws !== ws) return;
      this.send({ type: 'register', id: receiverId });
      this.onStatus('Signaling verbunden. Jetzt den Sender auf dem Jetson starten.');
      this.onState('waiting');
    };
    ws.onmessage = (event) => {
      messages = messages.then(async () => {
        if (generation !== this.generation) return;
        await this.accept(JSON.parse(event.data), generation);
      }).catch((error) => {
        if (generation === this.generation) {
          this.onLog(error.message); this.onStatus('Empfangsfehler: ' + error.message); this.onState('error');
        }
      });
    };
    ws.onerror = () => {
      if (this.ws === ws) this.onStatus('Signaling nicht erreichbar. Läuft der Server auf Port 8080?');
    };
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this.stop(); this.onStatus('Signaling getrennt. Neu verbinden und danach den Jetson-Sender neu starten.');
    };
    this.onStatus('Verbindung zum Signaling-Server wird aufgebaut …');
    this.onState('connecting');
  }
  send(message) {
    if (!this.ws || this.ws.readyState !== 1) throw new Error('Signaling-Verbindung ist geschlossen.');
    this.ws.send(JSON.stringify(message));
  }
  async accept(data, generation = this.generation) {
    if (!data || typeof data !== 'object') throw new Error('Ungültige Signaling-Nachricht.');
    if (data.type === 'offer') {
      if (typeof data.sdp !== 'string' || !data.sdp) throw new Error('Videobeschreibung fehlt.');
      if (this.peer) { this.peer.onconnectionstatechange = null; this.peer.close(); this.pendingIce = []; }
      const peer = new this.PeerClass({ iceServers: [{ urls: 'stun:stun.l.google.com:19302' }] });
      this.peer = peer;
      const active = () => generation === this.generation && this.peer === peer;
      peer.ontrack = (event) => {
        if (!active()) return;
        this.onStream(event.streams[0] || new MediaStream([event.track]));
      };
      peer.onicecandidate = (event) => {
        if (active() && event.candidate && this.ws && this.ws.readyState === 1) {
          this.send({ to: this.senderId, type: 'ice', candidate: event.candidate.candidate,
                      sdpMLineIndex: event.candidate.sdpMLineIndex });
        }
      };
      peer.onconnectionstatechange = () => {
        if (!active()) return;
        this.onLog('WebRTC: ' + peer.connectionState);
        if (['failed', 'disconnected', 'closed'].includes(peer.connectionState)) {
          this.onStatus('Videoverbindung unterbrochen. Sender und Netzwerk prüfen.'); this.onState('error');
        }
      };
      this.onStatus('Jetson gefunden. Videoverbindung wird ausgehandelt …');
      await peer.setRemoteDescription({ type: 'offer', sdp: data.sdp });
      if (!active()) return;
      for (const candidate of this.pendingIce.splice(0)) {
        await peer.addIceCandidate(candidate); if (!active()) return;
      }
      const answer = await peer.createAnswer(); if (!active()) return;
      await peer.setLocalDescription(answer); if (!active()) return;
      this.send({ to: this.senderId, type: 'answer', sdp: peer.localDescription.sdp });
      this.onStatus('Videoantwort gesendet. Warte auf Kamerabilder …');
    } else if (data.type === 'ice' && data.candidate) {
      const candidate = { candidate: data.candidate, sdpMLineIndex: data.sdpMLineIndex };
      if (this.peer && this.peer.remoteDescription) await this.peer.addIceCandidate(candidate);
      else if (this.pendingIce.length < 128) this.pendingIce.push(candidate);
    }
  }
  stop() {
    this.generation++;
    const ws = this.ws; const peer = this.peer;
    this.ws = null; this.peer = null; this.pendingIce = [];
    if (ws) { ws.onclose = null; ws.close(); }
    if (peer) { peer.onconnectionstatechange = null; peer.close(); }
    this.onStream(null); this.onState('disconnected');
  }
}
if (typeof module !== 'undefined') module.exports = { ReceiverSession };
if (typeof window !== 'undefined') window.ReceiverSession = ReceiverSession;
