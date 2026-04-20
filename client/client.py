"""
client.py — SSL/TLS Music Streaming Client
============================================
Responsibilities
----------------
  1. Establish an SSL-wrapped TCP connection to the server.
  2. Run a background ReceiverThread that reads all inbound messages
     (RESPONSE, STREAM_START, STREAM_CHUNK, STREAM_END, ERROR).
  3. Provide a clean API used by ui.py:
       cmd_list_categories()  → response dict
       cmd_list_songs(cat)    → response dict
       cmd_play(song_id)      → response dict
       send_pause/resume/stop/logout()
       cmd_search(query)      → response dict
       cmd_now_playing()      → response dict
       cmd_queue_add/list()   → response dict
  4. Hand audio data to player.AudioPlayer.
"""

import ssl
import socket
import threading
import queue
import logging
import sys
import os

# Add parent dir so client/ can import its own protocol.py
sys.path.insert(0, os.path.dirname(__file__))

from protocol import (
    recv_message, send_command, send_auth_request,
    T_RESPONSE, T_ERROR, T_AUTH_RESPONSE,
    T_STREAM_START, T_STREAM_CHUNK, T_STREAM_END,
)
from player import AudioPlayer
from ui import AuthWindow, MainWindow

log = logging.getLogger(__name__)

# ── Configuration (edit these if needed) ─────────────────────────────────────
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 9443
CERT_FILE   = os.path.join(os.path.dirname(__file__),
                            "..", "server", "certs", "server.crt")


# ══════════════════════════════════════════════════════════════════════════════
#  MusicClient
# ══════════════════════════════════════════════════════════════════════════════

class MusicClient:

    def __init__(self, host: str = SERVER_HOST, port: int = SERVER_PORT):
        self.host            = host
        self.port            = port
        self.conn            = None
        self.player          = AudioPlayer()

        # RESPONSE messages land here (keyed by a monotonic counter)
        self._resp_queue     = queue.Queue()

        # Local mirror of server "now playing" (set on STREAM_START)
        self._now_playing    = None
        self._np_lock        = threading.Lock()

        self._receiver       = None
        self._running        = False

    # ── Connection ────────────────────────────────────────────────────────────

    def connect(self):
        """Open SSL-wrapped TCP connection."""
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2

        if os.path.isfile(CERT_FILE):
            # Trust our self-signed cert
            ctx.load_verify_locations(cafile=CERT_FILE)
            ctx.check_hostname = False        # CN=localhost may differ
            ctx.verify_mode    = ssl.CERT_REQUIRED
        else:
            # Dev fallback: skip verification
            log.warning("Server cert not found — skipping TLS verification "
                        "(dev mode only!)")
            ctx.check_hostname = False
            ctx.verify_mode    = ssl.CERT_NONE

        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        raw.settimeout(10)
        raw.connect((self.host, self.port))
        self.conn    = ctx.wrap_socket(raw, server_hostname=self.host)
        self.conn.settimeout(None)           # blocking after handshake
        self._running = True

        # Start background receiver
        self._receiver = threading.Thread(
            target=self._receive_loop, daemon=True, name="receiver"
        )
        self._receiver.start()
        log.info("Connected to %s:%d  (TLS: %s)",
                 self.host, self.port, self.conn.version())

    def disconnect(self):
        self._running = False
        self.player.stop()
        try:
            if self.conn:
                self.conn.close()
        except OSError:
            pass

    # ── Background receiver loop ──────────────────────────────────────────────

    def _receive_loop(self):
        """
        Runs in a daemon thread.  Dispatches inbound messages:
          RESPONSE / AUTH_RESPONSE / ERROR → _resp_queue
          STREAM_START / STREAM_CHUNK / STREAM_END → AudioPlayer
        """
        while self._running:
            try:
                msg = recv_message(self.conn)
            except (OSError, ValueError) as exc:
                if self._running:
                    log.error("Receiver error: %s", exc)
                break

            if msg is None:
                if self._running:
                    log.info("Server closed connection")
                break

            mtype = msg.get("type")

            if mtype in (T_RESPONSE, T_AUTH_RESPONSE, T_ERROR):
                self._resp_queue.put(msg)

            elif mtype == T_STREAM_START:
                meta   = {k: msg[k] for k in
                          ("song_id","title","artist","genre","duration")
                          if k in msg}
                meta["id"] = meta.pop("song_id", "")
                total  = msg.get("total_chunks", 1)
                with self._np_lock:
                    self._now_playing = {"state": "PLAYING", "song": meta}
                self.player.on_stream_start(meta, total)

            elif mtype == T_STREAM_CHUNK:
                self.player.on_chunk(
                    msg.get("chunk_index", 0),
                    msg.get("data", ""),
                )

            elif mtype == T_STREAM_END:
                self.player.on_stream_end()
                with self._np_lock:
                    self._now_playing = None

            else:
                log.debug("Unhandled message type: %s", mtype)

    # ── Auth ──────────────────────────────────────────────────────────────────

    def authenticate(self, action: str, username: str,
                     password: str) -> tuple[bool, str]:
        send_auth_request(self.conn, action, username, password)
        resp = self._wait_response(timeout=15)
        if resp is None:
            return False, "No response from server"
        return resp.get("success", False), resp.get("message", "")

    # ── Command helpers ───────────────────────────────────────────────────────

    def _send_cmd(self, command: str, *args) -> dict | None:
        send_command(self.conn, command, list(args))
        return self._wait_response()

    def _wait_response(self, timeout: float = 30) -> dict | None:
        try:
            return self._resp_queue.get(timeout=timeout)
        except queue.Empty:
            log.warning("Timeout waiting for server response")
            return None

    # ── Public command API ────────────────────────────────────────────────────

    def cmd_list_categories(self):   return self._send_cmd("LIST_CATEGORIES")
    def cmd_list_songs(self, cat):   return self._send_cmd("LIST_SONGS", cat)
    def cmd_play(self, song_id):     return self._send_cmd("PLAY", song_id)
    def cmd_search(self, query):     return self._send_cmd("SEARCH", query)
    def cmd_now_playing(self):       return self._send_cmd("NOW_PLAYING")
    def cmd_queue_add(self, sid):    return self._send_cmd("QUEUE_ADD", sid)
    def cmd_queue_list(self):        return self._send_cmd("QUEUE_LIST")

    def send_pause(self):
        send_command(self.conn, "PAUSE")
        self._wait_response(timeout=5)

    def send_resume(self):
        send_command(self.conn, "RESUME")
        self._wait_response(timeout=5)

    def send_stop(self):
        send_command(self.conn, "STOP")
        self._wait_response(timeout=5)

    def send_logout(self):
        try:
            send_command(self.conn, "LOGOUT")
            self._wait_response(timeout=5)
        except OSError:
            pass

    def get_now_playing_local(self) -> dict | None:
        with self._np_lock:
            return dict(self._now_playing) if self._now_playing else None


# ══════════════════════════════════════════════════════════════════════════════
#  Entry point
# ══════════════════════════════════════════════════════════════════════════════

def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    )

    client = MusicClient()

    # ── Auth window ───────────────────────────────────────────────────────────
    auth_win  = AuthWindow(on_auth=lambda a, u, p: None)  # placeholder
    connected = False
    logged_in  = [False]
    username   = [None]

    def on_auth(action, uname, pwd):
        nonlocal connected
        # Connect on first attempt
        if not connected:
            try:
                client.connect()
                connected = True
            except (ConnectionRefusedError, OSError) as exc:
                auth_win.set_status(f"Cannot connect: {exc}", error=True)
                return

        ok, msg = client.authenticate(action, uname, pwd)
        if ok:
            logged_in[0] = True
            username[0]  = uname
            auth_win.set_status(f"✔  {msg}")
            auth_win.root.after(600, auth_win.destroy)
        else:
            auth_win.set_status(f"✘  {msg}", error=True)

    auth_win.on_auth = on_auth
    auth_win.mainloop()       # blocks until window is destroyed

    if not logged_in[0]:
        client.disconnect()
        sys.exit(0)

    # ── Main window ───────────────────────────────────────────────────────────
    try:
        main_win = MainWindow(client, username[0])
        main_win.run()
    finally:
        client.disconnect()


if __name__ == "__main__":
    main()