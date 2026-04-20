"""
server.py — SSL/TLS Multi-Client Music Streaming Server
=========================================================
Architecture
------------
  • One main thread listens for new TCP connections.
  • Each accepted connection is handed to a ClientHandler thread.
  • Shared state (music library) uses RLock (see music_library.py).
  • Per-client state (queue, now-playing) lives inside ClientHandler.

Custom Protocol
---------------
  See protocol.py.  Every message is:
    [4-byte big-endian uint32 length][UTF-8 JSON payload]

Command set
-----------
  LIST_CATEGORIES
  LIST_SONGS   <category>
  PLAY         <song_id>
  PAUSE
  RESUME
  STOP
  SEARCH       <query>
  NOW_PLAYING
  QUEUE_ADD    <song_id>
  QUEUE_LIST
  LOGOUT
"""

import os
import ssl
import socket
import threading
import logging
import time
import base64

import auth
import music_library as lib
from protocol import (
    recv_message, send_response, send_error,
    send_auth_response, send_stream_start,
    send_stream_chunk, send_stream_end,
    T_AUTH_REQUEST, T_COMMAND, CHUNK_SIZE,
)

# ── Configuration ─────────────────────────────────────────────────────────────
HOST      = "0.0.0.0"
PORT      = 9443
CERT_FILE = os.path.join(os.path.dirname(__file__), "certs", "server.crt")
KEY_FILE  = os.path.join(os.path.dirname(__file__), "certs", "server.key")

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(threadName)s — %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(
            os.path.join(os.path.dirname(__file__), "server.log"), "a"
        ),
    ],
)
log = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  Per-client handler
# ══════════════════════════════════════════════════════════════════════════════

class ClientHandler(threading.Thread):
    """
    Runs in its own thread.  Owns all per-session state:
      - authenticated username
      - play state (STOPPED / PLAYING / PAUSED)
      - song queue (list of song_ids)
      - currently streaming song metadata
      - the stream thread (if active)
    """

    def __init__(self, conn: ssl.SSLSocket, addr):
        super().__init__(daemon=True)
        self.conn          = conn
        self.addr          = addr
        self.username: str | None = None

        # playback state
        self._state        = "STOPPED"   # STOPPED | PLAYING | PAUSED
        self._current_meta = None
        self._queue: list  = []
        self._queue_lock   = threading.Lock()

        # streaming control
        self._stream_thread: threading.Thread | None = None
        self._stop_stream   = threading.Event()
        self._pause_event   = threading.Event()
        self._pause_event.set()           # not paused initially

    # ── Thread entry ──────────────────────────────────────────────────────────

    def run(self):
        log.info("Connection from %s:%d", *self.addr)
        try:
            self._authenticate()
            if self.username:
                self._command_loop()
        except (ConnectionResetError, BrokenPipeError, OSError) as exc:
            log.warning("Connection %s:%d dropped: %s", *self.addr, exc)
        finally:
            self._stop_stream.set()
            try:
                self.conn.close()
            except OSError:
                pass
            log.info("Disconnected %s:%d (user=%s)", *self.addr, self.username)

    # ── Authentication phase ──────────────────────────────────────────────────

    def _authenticate(self):
        """Exchange up to 3 auth attempts before closing the connection."""
        for attempt in range(3):
            msg = recv_message(self.conn)
            if msg is None:
                return
            if msg.get("type") != T_AUTH_REQUEST:
                send_error(self.conn, "Expected AUTH_REQUEST first")
                return

            action   = msg.get("action", "").upper()
            username = msg.get("username", "").strip()
            password = msg.get("password", "")

            if action == "REGISTER":
                ok, text = auth.register(username, password)
            elif action == "LOGIN":
                ok, text = auth.login(username, password)
            else:
                send_auth_response(self.conn, False, "Unknown action")
                continue

            send_auth_response(self.conn, ok, text)
            if ok:
                self.username = username
                log.info("User '%s' authenticated (%s) from %s:%d",
                         username, action, *self.addr)
                return
            log.warning("Auth failure for '%s': %s", username, text)

    # ── Main command loop ─────────────────────────────────────────────────────

    def _command_loop(self):
        while True:
            msg = recv_message(self.conn)
            if msg is None:
                break

            mtype = msg.get("type")
            if mtype != T_COMMAND:
                send_error(self.conn, f"Unexpected message type: {mtype}")
                continue

            command = msg.get("command", "").upper()
            args    = msg.get("args", [])
            log.info("[%s] CMD: %s %s", self.username, command, args)

            self._dispatch(command, args)

    # ── Command dispatcher ────────────────────────────────────────────────────

    def _dispatch(self, command: str, args: list):
        log.info("[%s] CMD: %s %s", self.username, command, args)
        handlers = {
            "LIST_CATEGORIES": self._cmd_list_categories,
            "LIST_SONGS":      self._cmd_list_songs,
            "PLAY":            self._cmd_play,
            "PAUSE":           self._cmd_pause,
            "RESUME":          self._cmd_resume,
            "STOP":            self._cmd_stop,
            "SEARCH":          self._cmd_search,
            "NOW_PLAYING":     self._cmd_now_playing,
            "QUEUE_ADD":       self._cmd_queue_add,
            "QUEUE_LIST":      self._cmd_queue_list,
            "LOGOUT":          self._cmd_logout,
        }
        handler = handlers.get(command)
        if handler:
            handler(args)
        else:
            send_error(self.conn, f"Unknown command: {command}")
        
    # ── Command implementations ───────────────────────────────────────────────

    def _cmd_list_categories(self, _args):
        cats = lib.get_categories()
        send_response(self.conn, "OK",
                      data={"categories": cats},
                      message=f"{len(cats)} categories available")

    def _cmd_list_songs(self, args):
        if not args:
            send_error(self.conn, "Usage: LIST_SONGS <category>")
            return
        songs = lib.get_songs(args[0])
        if songs is None:
            send_error(self.conn, f"Category '{args[0]}' not found")
            return
        send_response(self.conn, "OK",
                      data={"category": args[0], "songs": songs},
                      message=f"{len(songs)} songs")

    def _cmd_play(self, args):
        if not args:
            send_error(self.conn, "Usage: PLAY <song_id>")
            return
        song_id = args[0]
        song    = lib.get_song(song_id)
        if not song:
            send_error(self.conn, f"Song '{song_id}' not found")
            return
        audio_path = lib.get_audio_path(song_id)
        if not audio_path:
            send_error(self.conn,
                       f"Audio file for '{song_id}' not found. "
                       "MP3 file not found in songs directory")
            return

        # stop any current stream
        self._stop_current_stream()

        self._current_meta = song
        self._state        = "PLAYING"
        self._stop_stream.clear()
        self._pause_event.set()

        # ACK to client before streaming starts
        send_response(self.conn, "OK",
                      data={"song": song},
                      message=f"Streaming '{song['title']}'")

        # Launch stream in a background thread so we can keep receiving cmds
        self._stream_thread = threading.Thread(
            target=self._stream_audio,
            args=(song, audio_path),
            daemon=True,
            name=f"stream-{self.username}-{song_id}",
        )
        self._stream_thread.start()

    def _cmd_pause(self, _args):
        if self._state != "PLAYING":
            send_error(self.conn, "Not currently playing")
            return
        self._state = "PAUSED"
        self._pause_event.clear()           # makes stream thread block
        send_response(self.conn, "OK", message="Paused")

    def _cmd_resume(self, _args):
        if self._state != "PAUSED":
            send_error(self.conn, "Not paused")
            return
        self._state = "PLAYING"
        self._pause_event.set()             # unblocks stream thread
        send_response(self.conn, "OK", message="Resumed")

    def _cmd_stop(self, _args):
        self._stop_current_stream()
        self._current_meta = None
        self._state        = "STOPPED"
        send_response(self.conn, "OK", message="Stopped")

    def _cmd_search(self, args):
        query = " ".join(args).strip()
        if not query:
            send_error(self.conn, "Usage: SEARCH <query>")
            return
        results = lib.search_songs(query)
        send_response(self.conn, "OK",
                      data={"query": query, "results": results},
                      message=f"{len(results)} result(s)")

    def _cmd_now_playing(self, _args):
        if self._state == "STOPPED" or not self._current_meta:
            send_response(self.conn, "OK",
                          data={"state": "STOPPED"},
                          message="Nothing is playing")
        else:
            send_response(self.conn, "OK",
                          data={"state": self._state,
                                "song": self._current_meta},
                          message=self._state)

    def _cmd_queue_add(self, args):
        if not args:
            send_error(self.conn, "Usage: QUEUE_ADD <song_id>")
            return
        song_id = args[0]
        if not lib.get_song(song_id):
            send_error(self.conn, f"Song '{song_id}' not found")
            return
        with self._queue_lock:
            self._queue.append(song_id)
            qlen = len(self._queue)
        send_response(self.conn, "OK",
                      data={"queue_length": qlen},
                      message=f"Added to queue (position {qlen})")

    def _cmd_queue_list(self, _args):
        with self._queue_lock:
            queue_copy = list(self._queue)
        songs = [lib.get_song(sid) for sid in queue_copy if lib.get_song(sid)]
        send_response(self.conn, "OK",
                      data={"queue": songs},
                      message=f"{len(songs)} song(s) in queue")

    def _cmd_logout(self, _args):
        self._stop_current_stream()
        send_response(self.conn, "OK", message="Goodbye!")
        raise ConnectionResetError("Client logged out")

    # ── Streaming ─────────────────────────────────────────────────────────────

    def _stream_audio(self, song: dict, path: str):
        """
        Read the WAV file in CHUNK_SIZE blocks and send each as a
        STREAM_CHUNK message.  Respects pause/stop signals.
        """
        try:
            with open(path, "rb") as fh:
                audio_data = fh.read()

            total = (len(audio_data) + CHUNK_SIZE - 1) // CHUNK_SIZE
            send_stream_start(self.conn, song, total)

            for idx in range(total):
                # honour STOP
                if self._stop_stream.is_set():
                    return

                # honour PAUSE  (blocks until _pause_event is set again)
                self._pause_event.wait()
                if self._stop_stream.is_set():
                    return

                chunk = audio_data[idx * CHUNK_SIZE: (idx + 1) * CHUNK_SIZE]
                send_stream_chunk(self.conn, song["id"], idx, chunk)

            send_stream_end(self.conn, song["id"])
            self._state = "STOPPED"

            # Auto-play next in queue
            with self._queue_lock:
                next_id = self._queue.pop(0) if self._queue else None
            if next_id:
                log.info("[%s] Auto-playing next: %s", self.username, next_id)
                self._dispatch("PLAY", [next_id])

        except (BrokenPipeError, OSError) as exc:
            log.warning("[%s] Stream error: %s", self.username, exc)

    def _stop_current_stream(self):
        """Signal the stream thread to stop and wait for it."""
        self._stop_stream.set()
        self._pause_event.set()    # unblock if paused
        if self._stream_thread and self._stream_thread.is_alive():
            self._stream_thread.join(timeout=2)
        self._stop_stream.clear()


# ══════════════════════════════════════════════════════════════════════════════
#  SSL context
# ══════════════════════════════════════════════════════════════════════════════

def build_ssl_context() -> ssl.SSLContext:
    """
    Create a TLS 1.2+ server context with mutual-auth disabled
    (server cert only — typical for streaming services).
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(certfile=CERT_FILE, keyfile=KEY_FILE)

    # Disable weak ciphers
    ctx.set_ciphers("HIGH:!aNULL:!eNULL:!RC4:!MD5")
    return ctx


# ══════════════════════════════════════════════════════════════════════════════
#  Entry point
# ══════════════════════════════════════════════════════════════════════════════

def main():
    if not os.path.isfile(CERT_FILE) or not os.path.isfile(KEY_FILE):
        log.error(
            "SSL certificate/key not found at %s / %s\n"
            "Run:  openssl req -x509 -newkey rsa:4096 -keyout server/certs/server.key "
            "-out server/certs/server.crt -days 365 -nodes -subj '/CN=localhost'",
            CERT_FILE, KEY_FILE,
        )
        raise SystemExit(1)

    ssl_ctx = build_ssl_context()

    raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    raw_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    raw_sock.bind((HOST, PORT))
    raw_sock.listen(10)

    log.info("🎵  Music Streaming Server listening on %s:%d (TLS)", HOST, PORT)

    try:
        while True:
            try:
                conn, addr = raw_sock.accept()
                # Wrap accepted socket with TLS
                try:
                    tls_conn = ssl_ctx.wrap_socket(conn, server_side=True)
                except ssl.SSLError as exc:
                    log.warning("TLS handshake failed from %s:%d — %s", *addr, exc)
                    conn.close()
                    continue

                handler = ClientHandler(tls_conn, addr)
                handler.name = f"client-{addr[0]}:{addr[1]}"
                handler.start()
                log.info("Spawned thread for %s:%d (active=%d)",
                         addr[0], addr[1],
                         threading.active_count() - 1)

            except KeyboardInterrupt:
                raise
            except Exception as exc:
                log.exception("Error accepting connection: %s", exc)

    except KeyboardInterrupt:
        log.info("Server shutting down…")
    finally:
        raw_sock.close()


if __name__ == "__main__":
    main()