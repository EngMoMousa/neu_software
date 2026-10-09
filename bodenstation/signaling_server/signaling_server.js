const WebSocket = require("ws");

const port = Number(process.env.PORT || 8080);
const host = process.env.HOST || "0.0.0.0";
const wss = new WebSocket.Server({ host, port });
const peers = new Map();

wss.on("listening", () => {
  console.log("Signaling server started:", `ws://${host}:${wss.address().port}`);
});

wss.on("error", (error) => {
  if (error.code === "EADDRINUSE") {
    console.error(`Port ${port} is already in use. The signaling server is probably already running.`);
    console.error("Use the existing server window or stop the old process before starting a new one.");
    process.exit(1);
  }

  console.error("Signaling server error:", error);
  process.exit(1);
});

wss.on("connection", (ws, req) => {
  console.log("Client connected:", req.socket.remoteAddress);

  ws.on("message", (message) => {
    let data;

    try {
      data = JSON.parse(message);
    } catch (error) {
      console.warn("Invalid JSON ignored:", error.message);
      return;
    }

    if (data.type === "register" && data.id) {
      peers.set(data.id, ws);
      ws.id = data.id;
      console.log("Registered:", data.id);
      return;
    }

    if (!data.to) {
      console.warn("Message without target ignored:", data.type);
      return;
    }

    const peer = peers.get(data.to);
    if (!peer || peer.readyState !== WebSocket.OPEN) {
      console.warn("Target not available:", data.to, "type:", data.type);
      return;
    }

    peer.send(JSON.stringify(data));
  });

  ws.on("close", () => {
    if (ws.id) {
      peers.delete(ws.id);
      console.log("Disconnected:", ws.id);
    }
  });
});
