import argparse
import asyncio
import json
import os
import time

import websockets


def env(name, default):
    return os.environ.get(name, default)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Minimaler Dummy-Client fuer den Signaling-Server."
    )
    parser.add_argument("--signaling-url", default=env("SIGNALING_URL", "ws://127.0.0.1:8080"))
    parser.add_argument("--sender-id", default=env("SENDER_ID", "pcA"))
    parser.add_argument("--receiver-id", default=env("RECEIVER_ID", "pcB"))
    parser.add_argument("--interval", type=float, default=float(env("DUMMY_INTERVAL", "2.0")))
    return parser.parse_args()


async def run(args):
    print(f"[dummy-signaling] Connecting to {args.signaling_url}")

    async with websockets.connect(args.signaling_url) as ws:
        await ws.send(json.dumps({"type": "register", "id": args.sender_id}))
        print(f"[dummy-signaling] Registered as {args.sender_id}")
        print(f"[dummy-signaling] Sending test messages to {args.receiver_id}")

        counter = 0
        while True:
            counter += 1
            message = {
                "to": args.receiver_id,
                "type": "dummy-status",
                "from": args.sender_id,
                "counter": counter,
                "timestamp": time.time(),
                "message": "Dummy sender is online. This is not a WebRTC offer.",
            }
            await ws.send(json.dumps(message))
            print(f"[dummy-signaling] Sent dummy-status #{counter}")

            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=args.interval)
                print(f"[dummy-signaling] Received: {raw}")
            except asyncio.TimeoutError:
                pass


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
