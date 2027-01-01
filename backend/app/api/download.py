"""The answer that carries a file. A header can hold only plain characters, and a file can have any name: the name is sent
twice, once in plain characters for old clients and once in full (RFC 6266, RFC 5987)."""

from __future__ import annotations

from urllib.parse import quote

from fastapi import Response

PDF = "application/pdf"


def disposition(name: str, *, inline: bool = False) -> str:
    name = "".join(c for c in name if c.isprintable()).strip() or "file"
    plain = "".join(c if c.isascii() and c not in '"\\/%;' else "_" for c in name)
    out = f'{"inline" if inline else "attachment"}; filename="{plain}"'
    return out if plain == name else f"{out}; filename*=UTF-8''{quote(name, safe='')}"


def file_response(name: str, data: bytes, media: str = PDF, *, inline: bool = False, headers: dict[str, str] | None = None) -> Response:
    return Response(data, media_type=media, headers={"Content-Disposition": disposition(name, inline=inline), **(headers or {})})
