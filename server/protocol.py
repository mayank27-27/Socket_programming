"""
protocol.py — Custom Application Protocol over TCP
====================================================
Message Framing:
  [ 4-byte big-endian uint32 : payload length ][ UTF-8 JSON payload ]

Message Types (field "type"):
  AUTH_REQUEST   – login or register attempt
  AUTH_RESPONSE  – server reply to auth
  COMMAND        – client sends a command (LIST_CATEGORIES, PLAY, etc.)
  RESPONSE       – server reply to a command
  STREAM_START   – server signals audio stream is beginning
  STREAM_CHUNK   – binary audio data encoded as base64
  STREAM_END     – server signals stream is finished
  ERROR          – generic error from either side
"""

import json
import struct
import base64
import socket

HEADER_SIZE   = 4
CHUNK_SIZE    = 4096
MAX_MSG_BYTES = 10_000_000

T_AUTH_REQUEST  = "AUTH_REQUEST"
T_AUTH_RESPONSE = "AUTH_RESPONSE"
T_COMMAND       = "COMMAND"
T_RESPONSE      = "RESPONSE"
T_STREAM_START  = "STREAM_START"
T_STREAM_CHUNK  = "STREAM_CHUNK"
T_STREAM_END    = "STREAM_END"
T_ERROR         = "ERROR"


def _recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        try:
            chunk = sock.recv(n - len(buf))
        except (ConnectionResetError, OSError):
            return None
        if not chunk:
            return None
        buf += chunk
    return buf


def send_message(sock, msg_type, **fields):
    message = {"type": msg_type, **fields}
    payload = json.dumps(message).encode("utf-8")
    header  = struct.pack(">I", len(payload))
    sock.sendall(header + payload)


def recv_message(sock):
    raw_header = _recv_exact(sock, HEADER_SIZE)
    if raw_header is None:
        return None
    msg_len = struct.unpack(">I", raw_header)[0]
    if msg_len > MAX_MSG_BYTES:
        raise ValueError(f"Message too large: {msg_len} bytes")
    raw_payload = _recv_exact(sock, msg_len)
    if raw_payload is None:
        return None
    return json.loads(raw_payload.decode("utf-8"))


def send_auth_response(sock, success, message):
    send_message(sock, T_AUTH_RESPONSE, success=success, message=message)

def send_response(sock, status, data=None, message=""):
    send_message(sock, T_RESPONSE, status=status, data=data or {}, message=message)

def send_error(sock, message):
    send_message(sock, T_ERROR, message=message)

def send_stream_start(sock, song_meta, total_chunks):
    send_message(sock, T_STREAM_START,
                 song_id=song_meta["id"],
                 title=song_meta["title"],
                 artist=song_meta["artist"],
                 genre=song_meta["genre"],
                 duration=song_meta["duration"],
                 total_chunks=total_chunks,
                 chunk_size=CHUNK_SIZE)

def send_stream_chunk(sock, song_id, index, raw_bytes):
    encoded = base64.b64encode(raw_bytes).decode("ascii")
    send_message(sock, T_STREAM_CHUNK,
                 song_id=song_id, chunk_index=index, data=encoded)

def send_stream_end(sock, song_id):
    send_message(sock, T_STREAM_END, song_id=song_id)

def send_command(sock, command, args=None):
    send_message(sock, T_COMMAND, command=command, args=args or [])

def send_auth_request(sock, action, username, password):
    send_message(sock, T_AUTH_REQUEST,
                 action=action, username=username, password=password)
