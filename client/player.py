import base64
import logging
import os
import threading
import time
import tempfile

log = logging.getLogger(__name__)

# Prevent pygame from touching the display — required on macOS with Tkinter
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_pygame_ok = False

def _ensure_pygame():
    global _pygame_ok
    if _pygame_ok:
        return True
    try:
        import pygame.mixer as _m
        _m.pre_init(44100, -16, 2, 2048)
        _m.init()
        _pygame_ok = True
        log.info("pygame.mixer ready: %s", _m.get_init())
        return True
    except Exception as exc:
        log.error("pygame.mixer failed: %s  →  pip install pygame", exc)
        return False


class AudioPlayer:
    """Thread-safe audio player backed by pygame.mixer."""

    def __init__(self):
        self._lock           = threading.Lock()
        self._meta           = None
        self._total_chunks   = 0
        self._chunks         = {}
        self._ready_event    = threading.Event()
        self._stop_event     = threading.Event()
        self._paused         = False
        self._play_thread    = None
        self._duration       = 0.0   # actual MP3 duration in seconds

    # ── Stream lifecycle ──────────────────────────────────────────────────────

    def on_stream_start(self, meta: dict, total_chunks: int):
        with self._lock:
            self._meta         = meta
            self._total_chunks = total_chunks
            self._chunks       = {}
            self._ready_event.clear()
            self._stop_event.clear()
            self._paused       = False
            self._duration     = float(meta.get("duration", 0) or 0)

        log.info("Stream start: %s — %s (%d chunks)",
                 meta['title'], meta['artist'], total_chunks)

        self._play_thread = threading.Thread(
            target=self._playback_worker, daemon=True
        )
        self._play_thread.start()

    def on_chunk(self, index: int, b64_data: str):
        raw = base64.b64decode(b64_data)
        with self._lock:
            self._chunks[index] = raw
            if len(self._chunks) >= self._total_chunks:
                self._ready_event.set()

    def on_stream_end(self):
        self._ready_event.set()

    # ── Controls ─────────────────────────────────────────────────────────────

    def pause(self):
        if not _ensure_pygame():
            return
        import pygame.mixer as _m
        with self._lock:
            if not self._paused:
                _m.music.pause()
                self._paused = True
                log.info("Paused")

    def resume(self):
        if not _ensure_pygame():
            return
        import pygame.mixer as _m
        with self._lock:
            if self._paused:
                _m.music.unpause()
                self._paused = False
                log.info("Resumed")

    def stop(self):
        self._stop_event.set()
        if not _ensure_pygame():
            return
        import pygame.mixer as _m
        _m.music.stop()
        with self._lock:
            self._meta   = None
            self._paused = False

    # ── State queries ─────────────────────────────────────────────────────────

    def now_playing(self):
        with self._lock:
            return dict(self._meta) if self._meta else None

    def is_paused(self):
        with self._lock:
            return self._paused

    def is_playing(self):
        """True while pygame is actively playing or paused (i.e. not finished)."""
        if not _pygame_ok:
            return False
        try:
            import pygame.mixer as _m
            return _m.music.get_busy() or self._paused
        except Exception:
            return False

    def seek(self, seconds: float):
        """Seek to an absolute position in seconds."""
        if not _ensure_pygame():
            return
        import pygame.mixer as _m
        try:
            _m.music.set_pos(seconds)
            log.info("Seeked to %.1f s", seconds)
        except Exception as exc:
            log.error("Seek failed: %s", exc)

    def elapsed_seconds(self):
        """Seconds of audio played so far (from pygame, not wall clock)."""
        if not _pygame_ok:
            return 0.0
        try:
            import pygame.mixer as _m
            pos_ms = _m.music.get_pos()   # ms since play() was called; -1 if stopped
            return max(pos_ms / 1000.0, 0.0) if pos_ms >= 0 else 0.0
        except Exception:
            return 0.0

    def duration(self):
        with self._lock:
            return self._duration

    def progress(self):
        dur = self.duration()
        if dur <= 0:
            return 0.0
        return min(self.elapsed_seconds() / dur, 1.0)

    # ── Internal worker ───────────────────────────────────────────────────────

    def _playback_worker(self):
        while not self._ready_event.wait(timeout=0.1):
            if self._stop_event.is_set():
                return

        if self._stop_event.is_set():
            return

        if not _ensure_pygame():
            log.error("Cannot play: pygame unavailable")
            return

        import pygame.mixer as _m

        with self._lock:
            ordered = [self._chunks[i] for i in sorted(self._chunks.keys())]
        audio_bytes = b"".join(ordered)
        log.info("Assembled %d bytes — starting playback", len(audio_bytes))

        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name

            # Get actual duration from the loaded file via Sound
            try:
                actual_dur = _m.Sound(tmp_path).get_length()
                with self._lock:
                    self._duration = actual_dur
                log.info("Duration: %.1f s", actual_dur)
            except Exception:
                pass   # duration stays as whatever server sent

            _m.music.load(tmp_path)
            _m.music.play()
            log.info("Playback started")

            while _m.music.get_busy():
                if self._stop_event.is_set():
                    _m.music.stop()
                    return
                time.sleep(0.1)

            log.info("Playback finished")

        except Exception as exc:
            log.error("Playback error: %s", exc, exc_info=True)

        finally:
            with self._lock:
                if not self._stop_event.is_set():
                    self._meta = None
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass