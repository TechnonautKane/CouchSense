"""TeamSpeak 6 Remote Apps push-to-mute, over localhost only."""
from __future__ import annotations

import json
import os
from pathlib import Path
from threading import Event, Lock, Thread


BUTTON = "couchsense.dictation.mute"
TOKEN_PATH = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "CouchSense" / "teamspeak-remote-key.txt"


class TeamSpeakMute:
    def __init__(self, enabled=False):
        self.enabled = enabled
        self.ready = False
        self.held = False
        self.status = "Not connected"
        self.socket = None
        self.worker = None
        self.stop_event = Event()
        self.lock = Lock()

    def connect(self):
        if self.worker and self.worker.is_alive():
            return
        self.stop_event.clear()
        self.worker = Thread(target=self._run, daemon=True)
        self.worker.start()

    def _run(self):
        import websocket
        sock = None
        try:
            self.status = "Connecting to TeamSpeak…"
            token = TOKEN_PATH.read_text(encoding="utf-8").strip() if TOKEN_PATH.exists() else ""
            sock = websocket.create_connection("ws://127.0.0.1:5899", timeout=2)
            sock.settimeout(0.5)
            self.socket = sock
            sock.send(json.dumps({"type": "auth", "payload": {
                "identifier": "net.couchsense.voice", "version": "1.0.0", "name": "CouchSense",
                "description": "Temporarily mute TeamSpeak while dictating", "content": {"apiKey": token},
            }}))
            self.status = "Approve CouchSense in TeamSpeak → Settings → Remote Apps if requested."
            while not self.stop_event.is_set():
                try:
                    raw = sock.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                if not raw:
                    raise OSError("TeamSpeak closed the connection")
                message = json.loads(raw)
                if message.get("type") == "auth":
                    status = message.get("status", {})
                    if status.get("code", 0) != 0:
                        raise OSError("TeamSpeak did not authorize CouchSense")
                    key = message.get("payload", {}).get("apiKey")
                    if not key:
                        continue
                    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
                    TOKEN_PATH.write_text(key, encoding="utf-8")
                    self.ready = True
                    self.status = "Connected. Bind CouchSense to TeamSpeak Push to Mute."
        except Exception as exc:
            self.status = f"TeamSpeak connection: {type(exc).__name__}. Open TeamSpeak and enable Remote Apps."
        finally:
            self.ready = False
            self.socket = None
            if sock:
                try:
                    sock.close()
                except OSError:
                    pass

    def _send(self, down):
        with self.lock:
            if not self.ready or self.socket is None:
                raise RuntimeError("TeamSpeak is not connected. Connect and approve CouchSense first.")
            try:
                # TeamSpeak 6 uses buttonPress; its bundled Remote Apps.md still calls this keyPress.
                self.socket.send(json.dumps({"type": "buttonPress", "payload": {"button": BUTTON, "state": down}}))
            except Exception as exc:
                self.ready = False
                raise RuntimeError("TeamSpeak connection was lost.") from exc

    def begin(self):
        if not self.enabled:
            return
        self._send(True)
        self.held = True

    def end(self):
        if not self.held:
            return
        try:
            self._send(False)
        finally:
            self.held = False

    def binding_pulse(self):
        if self.held:
            raise RuntimeError("Finish recording before setting up the TeamSpeak binding.")
        self._send(True)
        self._send(False)

    def close(self):
        try:
            self.end()
        except RuntimeError:
            pass
        self.stop_event.set()
        if self.socket:
            try:
                self.socket.close()
            except OSError:
                pass
