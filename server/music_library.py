"""
music_library.py — Catalogue + Audio File Resolution
======================================================
All mutation of the in-memory catalogue is protected by a RLock so that
multiple client threads can query safely in parallel.

Song IDs follow the pattern  <genre_slug>_<NNN>  (e.g. pop_001).
Audio files live under  songs/<Genre>/<song_id>.wav
"""

import os
import threading

# ── Path helpers ──────────────────────────────────────────────────────────────
_HERE      = os.path.dirname(os.path.abspath(__file__))
SONGS_ROOT = os.path.join(_HERE, "..", "songs")

_lock = threading.RLock()           # re-entrant: same thread may call helpers

def _scan_library():
    """
    Dynamically scans songs/ directory and builds catalogue.
    """
    catalogue = {}
    id_map = {}

    if not os.path.exists(SONGS_ROOT):
        return catalogue, id_map

    for genre in os.listdir(SONGS_ROOT):
        genre_path = os.path.join(SONGS_ROOT, genre)

        if not os.path.isdir(genre_path):
            continue

        songs = []

        for file in os.listdir(genre_path):
            if not file.endswith(".mp3"):
                continue

            song_id = file.replace(".mp3", "")

            song = {
                "id": song_id,
                "title": song_id.replace("_", " ").title(),
                "artist": "Unknown",
                "genre": genre,
                "duration": 0   # optional
            }

            songs.append(song)
            id_map[song_id] = song

        catalogue[genre] = songs

    return catalogue, id_map




# ══════════════════════════════════════════════════════════════════════════════
#  Public API  (all thread-safe)
# ══════════════════════════════════════════════════════════════════════════════

def get_categories():
    catalogue, _ = _scan_library()
    return list(catalogue.keys())


def get_songs(category):
    catalogue, _ = _scan_library()
    for cat, songs in catalogue.items():
        if cat.lower() == category.lower():
            return songs
    return None


def get_song(song_id):
    _, id_map = _scan_library()
    return id_map.get(song_id)


def search_songs(query):
    _, id_map = _scan_library()
    q = query.lower()

    return [
        song for song in id_map.values()
        if q in song["title"].lower()
        or q in song["artist"].lower()
        or q in song["genre"].lower()
    ]


def get_audio_path(song_id):
    song = get_song(song_id)
    if not song:
        return None

    path = os.path.join(SONGS_ROOT, song["genre"], f"{song_id}.mp3")
    return path if os.path.isfile(path) else None

def all_songs() -> list[dict]:
    """Return every song in the library."""
    _, id_map = _scan_library()
    return [dict(s) for s in id_map.values()]
