"""Minimal Discord Rich Presence client over the local IPC named pipe.

Talks straight to the running Discord desktop client, no third-party
library, so the activity payload can carry newer fields (activity type
"Watching", external image URLs, progress-bar timestamps) that older
wrappers strip out.
"""

import json
import os
import struct
import uuid

OP_HANDSHAKE = 0
OP_FRAME = 1
OP_CLOSE = 2
OP_PING = 3
OP_PONG = 4


class DiscordIPCError(Exception):
    """Pipe unavailable, handshake refused, or payload rejected."""


class DiscordIPC:
    def __init__(self, client_id):
        self.client_id = str(client_id)
        self._pipe = None

    @property
    def connected(self):
        return self._pipe is not None

    def connect(self):
        """Open the first available discord-ipc-N pipe and handshake."""
        last_err = None
        for i in range(10):
            try:
                pipe = open(rf"\\.\pipe\discord-ipc-{i}", "r+b", buffering=0)
            except OSError as e:
                last_err = e
                continue
            self._pipe = pipe
            try:
                self._send(OP_HANDSHAKE, {"v": 1, "client_id": self.client_id})
                op, payload = self._recv()
            except DiscordIPCError:
                self.close(silent=True)
                raise
            if op == OP_CLOSE:
                self.close(silent=True)
                raise DiscordIPCError(
                    f"Discord refused the handshake: {payload!r} "
                    "(is discord_client_id a valid application ID?)"
                )
            return
        raise DiscordIPCError(
            f"no discord-ipc pipe found - is the Discord desktop app running? ({last_err})"
        )

    def set_activity(self, activity):
        """Set (dict) or clear (None) the Rich Presence activity."""
        self._send(OP_FRAME, {
            "cmd": "SET_ACTIVITY",
            "args": {"pid": os.getpid(), "activity": activity},
            "nonce": str(uuid.uuid4()),
        })
        op, resp = self._recv()
        if op == OP_CLOSE:
            self.close(silent=True)
            raise DiscordIPCError(f"Discord closed the connection: {resp!r}")
        if resp.get("evt") == "ERROR":
            # Payload rejected; the connection itself is still usable.
            msg = resp.get("data", {}).get("message", "unknown error")
            raise DiscordIPCError(f"Discord rejected the activity: {msg}")
        return resp

    def clear_activity(self):
        return self.set_activity(None)

    def close(self, silent=False):
        if self._pipe is None:
            return
        if not silent:
            try:
                self._send(OP_CLOSE, {})
            except Exception:
                pass
        try:
            self._pipe.close()
        except Exception:
            pass
        self._pipe = None

    # -- wire format: <u32 opcode><u32 length><json bytes>, little-endian --

    def _send(self, op, payload):
        data = json.dumps(payload).encode("utf-8")
        try:
            self._pipe.write(struct.pack("<II", op, len(data)) + data)
        except OSError as e:
            self.close(silent=True)
            raise DiscordIPCError(f"pipe write failed: {e}") from e

    def _read_exact(self, n):
        buf = b""
        while len(buf) < n:
            try:
                chunk = self._pipe.read(n - len(buf))
            except OSError as e:
                self.close(silent=True)
                raise DiscordIPCError(f"pipe read failed: {e}") from e
            if not chunk:
                self.close(silent=True)
                raise DiscordIPCError("pipe closed by Discord")
            buf += chunk
        return buf

    def _recv(self):
        while True:
            op, length = struct.unpack("<II", self._read_exact(8))
            payload = json.loads(self._read_exact(length) or b"{}")
            if op == OP_PING:
                self._send(OP_PONG, payload)
                continue
            return op, payload
