"""
generate_songs.py — Generate Sample WAV Files for All Songs
=============================================================
Run this ONCE before starting the server:
  python generate_songs.py

Each song gets a unique sine-wave tone (different frequency per genre/track)
so you can actually hear distinct audio for each song.  10 seconds each,
44100 Hz, 16-bit stereo.

No external libraries needed — uses only Python's built-in `wave` and `struct`.
"""

import wave
import struct
import math
import os

# ── Output root ───────────────────────────────────────────────────────────────
SONGS_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs")

# ── Song catalogue (must match server/music_library.py) ──────────────────────
CATALOGUE = {
    "Pop": [
        ("pop_001",  440.0),   # A4
        ("pop_002",  494.0),   # B4
        ("pop_003",  523.25),  # C5
        ("pop_004",  587.33),  # D5
        ("pop_005",  659.25),  # E5
    ],
    "Rock": [
        ("rock_001", 220.0),   # A3
        ("rock_002", 246.94),  # B3
        ("rock_003", 261.63),  # C4
        ("rock_004", 293.66),  # D4
        ("rock_005", 329.63),  # E4
    ],
    "Jazz": [
        ("jazz_001", 311.13),  # Eb4
        ("jazz_002", 349.23),  # F4
        ("jazz_003", 369.99),  # F#4
        ("jazz_004", 415.30),  # Ab4
        ("jazz_005", 466.16),  # Bb4
    ],
    "Classical": [
        ("cls_001",  261.63),  # C4
        ("cls_002",  293.66),  # D4
        ("cls_003",  329.63),  # E4
        ("cls_004",  349.23),  # F4
        ("cls_005",  392.00),  # G4
    ],
    "HipHop": [
        ("hh_001",   110.0),   # A2  (heavy bass)
        ("hh_002",   123.47),  # B2
        ("hh_003",   130.81),  # C3
        ("hh_004",   146.83),  # D3
        ("hh_005",   164.81),  # E3
    ],
    "LoFi": [
        ("lofi_001", 174.61),  # F3
        ("lofi_002", 196.00),  # G3
        ("lofi_003", 207.65),  # Ab3
        ("lofi_004", 233.08),  # Bb3
        ("lofi_005", 261.63),  # C4
    ],
}

# ── WAV parameters ────────────────────────────────────────────────────────────
SAMPLE_RATE  = 44100
DURATION_SEC = 10
NUM_CHANNELS = 2          # stereo
SAMPLE_WIDTH = 2          # 16-bit
AMPLITUDE    = 0.4        # 0.0 – 1.0  (avoid clipping)


def generate_tone(freq: float, duration: int = DURATION_SEC,
                  sample_rate: int = SAMPLE_RATE,
                  channels: int = NUM_CHANNELS,
                  amplitude: float = AMPLITUDE) -> bytes:
    """
    Generate a pure sine-wave tone as raw PCM bytes.
    Applies a short linear fade-in/out (50 ms) to avoid click artefacts.
    """
    total_samples = duration * sample_rate
    fade_samples  = int(0.05 * sample_rate)   # 50 ms fade

    frames = []
    for i in range(total_samples):
        # Envelope
        if i < fade_samples:
            env = i / fade_samples
        elif i > total_samples - fade_samples:
            env = (total_samples - i) / fade_samples
        else:
            env = 1.0

        sample_val = amplitude * env * math.sin(2 * math.pi * freq * i / sample_rate)
        pcm        = int(sample_val * 32767)
        pcm        = max(-32768, min(32767, pcm))

        for _ in range(channels):
            frames.append(struct.pack("<h", pcm))

    return b"".join(frames)


def write_wav(path: str, pcm_bytes: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(NUM_CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm_bytes)


def main():
    total = sum(len(v) for v in CATALOGUE.values())
    done  = 0

    print(f"Generating {total} WAV files ({DURATION_SEC}s each) …\n")

    for genre, songs in CATALOGUE.items():
        genre_dir = os.path.join(SONGS_ROOT, genre)
        os.makedirs(genre_dir, exist_ok=True)

        for song_id, freq in songs:
            path = os.path.join(genre_dir, f"{song_id}.wav")
            if os.path.isfile(path):
                print(f"  [SKIP]  {path} already exists")
                done += 1
                continue

            print(f"  [{done+1:2d}/{total}]  {genre}/{song_id}.wav  "
                  f"(freq={freq:.2f} Hz) … ", end="", flush=True)
            pcm = generate_tone(freq)
            write_wav(path, pcm)
            size_kb = os.path.getsize(path) / 1024
            print(f"done  ({size_kb:.0f} KB)")
            done += 1

    print(f"\n✔  All {total} files ready in '{SONGS_ROOT}/'")


if __name__ == "__main__":
    main()
