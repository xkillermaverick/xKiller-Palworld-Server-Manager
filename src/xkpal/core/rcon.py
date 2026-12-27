"""Sends one console command. Only used by the Console page and repeating commands."""

from __future__ import annotations

import socket
import struct

LOGIN, COMMAND, LOGIN_REPLY = 3, 2, 2
MAX_PACKET = 1024 * 1024


class RconError(RuntimeError):
    pass


def _pack(number: int, kind: int, text: str) -> bytes:
    body = struct.pack("<ii", number, kind) + text.encode("utf-8") + b"\0\0"
    return struct.pack("<i", len(body)) + body


def _exactly(link: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        part = link.recv(size - len(data))
        if not part:
            raise RconError("The server closed the console connection.")
        data += part
    return data


def _read(link: socket.socket) -> tuple[int, int, str]:
    (size,) = struct.unpack("<i", _exactly(link, 4))
    if not 8 <= size <= MAX_PACKET:
        raise RconError("The server sent a console answer this app could not read.")
    body = _exactly(link, size)
    number, kind = struct.unpack("<ii", body[:8])
    return number, kind, body[8:].rstrip(b"\0").decode("utf-8", errors="replace")


def run(port: int, password: str, command: str, *, timeout: float = 8.0) -> str:
    """Returns what the server answered. Some commands answer nothing."""
    command = " ".join(command.split())
    if not command:
        raise RconError("Type a command first.")
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as link:
            link.sendall(_pack(1, LOGIN, password))
            number, kind, _ = _read(link)
            if kind != LOGIN_REPLY:
                number, kind, _ = _read(link)
            if number == -1:
                raise RconError("The server did not accept the admin password.")
            link.sendall(_pack(2, COMMAND, command))
            answer = ""
            try:
                answer = _read(link)[2]
                # Long answers come in parts with nothing to mark the last one.
                link.settimeout(0.3)
                while part := _read(link)[2]:
                    answer += part
            except TimeoutError:
                pass
            return answer.strip()
    except ConnectionError as error:
        raise RconError(
            "The console connection is closed. Turn on RCON in World settings, then restart the server."
        ) from error
    except OSError as error:
        raise RconError("The server did not answer the command.") from error
