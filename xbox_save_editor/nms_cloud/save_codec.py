"""Reader and writer for No Man's Sky save containers used by XCSE.

Supported containers (all carry the same JSON payload):

* ``HGSAVEV2\\0`` frames: ``decompressedSize(4) + compressedSize(4) + LZ4 block``.
* NMS LZ4 stream: 16-byte blocks (magic ``0xE5A1EDFE``, packed size, unpacked
  size, 4 zero bytes) with one LZ4 block each.  This is the format the game
  uses for Steam/GOG ``save*.hg`` files and for Xbox cloud data blobs.
* A single raw LZ4 block (Xbox account/settings blobs).
* Plain JSON text, optionally followed by a NUL terminator.

The JSON payload of a No Man's Sky save uses Latin-1 text: bytes >= 0x80 are
valid characters.  The payload is kept as text and decoded with Latin-1 so no
byte is lost.  LZ4 is implemented here in Python; no extra package is needed.
"""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

NMS_MAGIC = b"\xe5\xa1\xed\xfe"
HGSV2_HEADER = b"HGSAVEV2\x00"
MAX_DECOMPRESSED_BYTES = 256 * 1024 * 1024
NMS_CHUNK_SIZE = 512 * 1024
HGSV2_CHUNK_SIZE = 1024 * 1024


class SaveFormatError(ValueError):
    """The file is not a supported save container or is damaged."""


# --------------------------------------------------------------------------- #
# LZ4 block format
# --------------------------------------------------------------------------- #

def _emit_length(out: bytearray, length: int) -> None:
    while length >= 255:
        out.append(255)
        length -= 255
    out.append(length)


def lz4_decompress_block(data: bytes, expected_size: int | None = None) -> bytes:
    """Decompress one raw LZ4 block.  Raises SaveFormatError on bad input."""
    src = data
    n = len(src)
    ip = 0
    out = bytearray()
    limit = MAX_DECOMPRESSED_BYTES
    while ip < n:
        token = src[ip]
        ip += 1
        literal_len = token >> 4
        if literal_len == 15:
            while True:
                if ip >= n:
                    raise SaveFormatError("Damaged LZ4 block: literal length is cut off.")
                extra = src[ip]
                ip += 1
                literal_len += extra
                if extra != 255:
                    break
        if ip + literal_len > n:
            raise SaveFormatError("Damaged LZ4 block: literal bytes are cut off.")
        if literal_len:
            out += src[ip:ip + literal_len]
            ip += literal_len
            if len(out) > limit:
                raise SaveFormatError("LZ4 data is larger than the 256 MB safety limit.")
        if ip >= n:
            break
        if ip + 2 > n:
            raise SaveFormatError("Damaged LZ4 block: match offset is cut off.")
        offset = src[ip] | (src[ip + 1] << 8)
        ip += 2
        if offset == 0 or offset > len(out):
            raise SaveFormatError("Damaged LZ4 block: match offset is out of range.")
        match_len = token & 0x0F
        if match_len == 15:
            while True:
                if ip >= n:
                    raise SaveFormatError("Damaged LZ4 block: match length is cut off.")
                extra = src[ip]
                ip += 1
                match_len += extra
                if extra != 255:
                    break
        match_len += 4
        if len(out) + match_len > limit:
            raise SaveFormatError("LZ4 data is larger than the 256 MB safety limit.")
        start = len(out) - offset
        if offset >= match_len:
            out += out[start:start + match_len]
        else:
            for i in range(match_len):
                out.append(out[start + i])
    if expected_size is not None and len(out) != expected_size:
        raise SaveFormatError(
            f"LZ4 block size mismatch: expected {expected_size} bytes, got {len(out)}."
        )
    return bytes(out)


def lz4_compress_block(data: bytes) -> bytes:
    """Compress bytes as one valid raw LZ4 block (greedy match search)."""
    src = data
    n = len(src)
    out = bytearray()
    if n == 0:
        return b""

    def emit(literals_start: int, literals_end: int, offset: int | None = None,
             match_len: int = 0) -> None:
        nonlocal out
        lit_len = literals_end - literals_start
        token = (15 if lit_len >= 15 else lit_len) << 4
        if offset is not None:
            ml_code = match_len - 4
            token |= 15 if ml_code >= 15 else ml_code
        out.append(token)
        if lit_len >= 15:
            _emit_length(out, lit_len - 15)
        out.extend(src[literals_start:literals_end])
        if offset is not None:
            out += struct.pack("<H", offset)
            ml_code = match_len - 4
            if ml_code >= 15:
                _emit_length(out, ml_code - 15)

    if n < 13:
        emit(0, n)
        return bytes(out)

    table: dict[bytes, int] = {}
    anchor = 0
    i = 0
    last_start = n - 12          # a match must start before this point
    last_end = n - 5             # the last 5 bytes are always literals
    while i < last_start:
        key = src[i:i + 4]
        ref = table.get(key)
        table[key] = i
        if ref is None or i - ref > 65535:
            i += 1
            continue
        max_len = last_end - i
        length = 4
        while length < max_len and src[ref + length] == src[i + length]:
            length += 1
        if length < 4:
            i += 1
            continue
        emit(anchor, i, i - ref, length)
        i += length
        anchor = i
    emit(anchor, n)
    return bytes(out)


def _raw_lz4_decompress(data: bytes) -> bytes:
    """Try raw block decompression (used to recognise Xbox account blobs)."""
    return lz4_decompress_block(data, None)


# --------------------------------------------------------------------------- #
# Container decode / encode
# --------------------------------------------------------------------------- #

def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _decode_hgsv2(raw: bytes) -> bytes:
    pos = len(HGSV2_HEADER)
    out = bytearray()
    frames = 0
    while pos + 8 <= len(raw):
        decompressed_len, compressed_len = struct.unpack_from("<II", raw, pos)
        if decompressed_len > MAX_DECOMPRESSED_BYTES or compressed_len > MAX_DECOMPRESSED_BYTES:
            raise SaveFormatError("HGSAVEV2 frame size is too large.")
        if pos + 8 + compressed_len > len(raw):
            raise SaveFormatError("HGSAVEV2 frame is cut off.")
        if decompressed_len == 0 and compressed_len == 0:
            break
        block = raw[pos + 8:pos + 8 + compressed_len]
        out += lz4_decompress_block(block, decompressed_len)
        if len(out) > MAX_DECOMPRESSED_BYTES:
            raise SaveFormatError("HGSAVEV2 data is larger than the 256 MB safety limit.")
        pos += 8 + compressed_len
        frames += 1
    if not frames:
        raise SaveFormatError("HGSAVEV2 file has no data frames.")
    return bytes(out)


def _encode_hgsv2(payload: bytes) -> bytes:
    out = bytearray(HGSV2_HEADER)
    # Strict compatibility: the trailing NUL is its own one-byte frame.
    body = payload[:-1] if payload.endswith(b"\x00") else payload
    nul = payload.endswith(b"\x00")
    for start in range(0, len(body), HGSV2_CHUNK_SIZE):
        chunk = body[start:start + HGSV2_CHUNK_SIZE]
        packed = lz4_compress_block(chunk)
        out += struct.pack("<II", len(chunk), len(packed))
        out += packed
    if nul:
        packed = lz4_compress_block(b"\x00")
        out += struct.pack("<II", 1, len(packed))
        out += packed
    return bytes(out)


def _decode_nms_lz4(raw: bytes) -> bytes:
    pos = 0
    out = bytearray()
    blocks = 0
    n = len(raw)
    while pos + 16 <= n:
        if raw[pos:pos + 4] != NMS_MAGIC:
            break
        compressed_len, uncompressed_len = struct.unpack_from("<II", raw, pos + 4)
        if compressed_len > MAX_DECOMPRESSED_BYTES or uncompressed_len > MAX_DECOMPRESSED_BYTES:
            raise SaveFormatError("NMS LZ4 block size is too large.")
        if pos + 16 + compressed_len > n:
            raise SaveFormatError("NMS LZ4 block is cut off.")
        block = raw[pos + 16:pos + 16 + compressed_len]
        out += lz4_decompress_block(block, uncompressed_len)
        if len(out) > MAX_DECOMPRESSED_BYTES:
            raise SaveFormatError("NMS LZ4 data is larger than the 256 MB safety limit.")
        pos += 16 + compressed_len
        blocks += 1
    if not blocks:
        raise SaveFormatError("NMS LZ4 file has no data blocks.")
    if pos != n:
        raise SaveFormatError("Unexpected bytes after the last NMS LZ4 block.")
    return bytes(out)


def _encode_nms_lz4(payload: bytes) -> bytes:
    out = bytearray()
    for start in range(0, len(payload), NMS_CHUNK_SIZE):
        chunk = payload[start:start + NMS_CHUNK_SIZE]
        packed = lz4_compress_block(chunk)
        out += NMS_MAGIC
        out += struct.pack("<III", len(packed), len(chunk), 0)
        out += packed
    if not payload:
        out += NMS_MAGIC
        out += struct.pack("<III", 0, 0, 0)
    return bytes(out)


def _strip_trailing_nul(payload: bytes) -> tuple[bytes, bool]:
    had_nul = payload.endswith(b"\x00")
    while payload.endswith(b"\x00"):
        payload = payload[:-1]
    return payload, had_nul


def _has_json_start(raw: bytes) -> bool:
    stripped = raw.lstrip(b" \t\r\n\x00")
    return stripped[:1] in (b"{", b"[")


def detect_container(raw: bytes) -> str:
    """Return ``hgsv2``, ``nms_lz4``, ``raw_lz4``, ``plain`` or ``json``."""
    if raw.startswith(HGSV2_HEADER):
        return "hgsv2"
    if raw[:4] == NMS_MAGIC:
        return "nms_lz4"
    if raw.startswith(b"\xef\xbb\xbf"):
        return "json"
    if _has_json_start(raw):
        return "plain"
    return "raw_lz4"


def decode_blob(raw: bytes) -> dict:
    """Decode a save container to text.

    Returns a dict with ``text``, ``format`` (``hgsv2``, ``nms_lz4``, ``raw_lz4``,
    ``plain`` or ``json``), ``encoding``, ``had_nul``, ``label``, ``size`` and
    ``sha256``.  Raises SaveFormatError if the data cannot be decoded.
    """
    if not raw:
        raise SaveFormatError("The file is empty.")
    fmt = detect_container(raw)
    had_nul = False
    if fmt == "hgsv2":
        payload, had_nul = _strip_trailing_nul(_decode_hgsv2(raw))
        text = payload.decode("latin-1")
        label = "Xbox HGSAVEV2 (LZ4 compressed)"
        encoding = "latin-1"
    elif fmt == "nms_lz4":
        payload, had_nul = _strip_trailing_nul(_decode_nms_lz4(raw))
        text = payload.decode("latin-1")
        label = "NMS LZ4 stream (compressed)"
        encoding = "latin-1"
    elif fmt == "json":
        text = raw.decode("utf-8-sig")
        label = "JSON text"
        encoding = "utf-8"
    elif fmt == "plain":
        payload, had_nul = _strip_trailing_nul(raw)
        try:
            text = payload.decode("utf-8")
            encoding = "utf-8"
        except UnicodeDecodeError:
            text = payload.decode("latin-1")
            encoding = "latin-1"
        label = "Plain JSON" + (" (Latin-1)" if encoding == "latin-1" else "")
        fmt = "plain"
    else:
        try:
            payload = _raw_lz4_decompress(raw)
        except SaveFormatError as exc:
            raise SaveFormatError(
                "This file is not a recognized save container, LZ4 block or JSON text."
            ) from exc
        payload, had_nul = _strip_trailing_nul(payload)
        if not _has_json_start(payload):
            raise SaveFormatError("The compressed block does not hold JSON text.")
        text = payload.decode("latin-1")
        label = "Raw LZ4 block (compressed)"
        encoding = "latin-1"
    if not text.strip():
        raise SaveFormatError("The save container holds no JSON text.")
    # Verify that the text starts like JSON; a full parse happens in save_editor.
    if text.lstrip()[:1] not in ("{", "["):
        raise SaveFormatError("The save container does not hold a JSON object or array.")
    return {
        "text": text,
        "format": fmt,
        "encoding": encoding,
        "had_nul": had_nul,
        "label": label,
        "size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def encode_blob(text: str, meta: dict, *, compact: bool | None = None) -> bytes:
    """Encode JSON text into the same container format as *meta*."""
    fmt = str(meta.get("format", "json"))
    encoding = str(meta.get("encoding", "utf-8" if fmt == "json" else "latin-1"))
    add_nul = bool(meta.get("had_nul")) or fmt in ("hgsv2", "nms_lz4", "raw_lz4") or (
        fmt == "plain" and encoding == "latin-1"
    )
    try:
        payload = text.encode(encoding)
    except UnicodeEncodeError as exc:
        raise SaveFormatError(
            f"The save text contains characters that cannot be stored as {encoding}. "
            "Use only characters that fit the original save encoding."
        ) from exc
    if fmt == "hgsv2":
        return _encode_hgsv2(payload + (b"\x00" if add_nul else b""))
    if fmt == "nms_lz4":
        return _encode_nms_lz4(payload + (b"\x00" if add_nul else b""))
    if fmt == "raw_lz4":
        return lz4_compress_block(payload + (b"\x00" if add_nul else b""))
    if fmt in ("plain", "json"):
        return payload + (b"\x00" if add_nul else b"")
    raise SaveFormatError("Unknown save container format: " + fmt)


def decode_file(path: str | Path) -> dict:
    """Read and decode one save or JSON file.  Returns the decode_blob dict."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SaveFormatError(f"Cannot read {path}: {exc}") from exc
    result = decode_blob(raw)
    # A plain .json file is treated as normal UTF-8 JSON, not a game blob.
    if result["format"] == "plain" and path.suffix.lower() == ".json":
        try:
            result["text"] = raw.decode("utf-8-sig")
            result["encoding"] = "utf-8"
            result["format"] = "json"
            result["had_nul"] = False
            result["label"] = "JSON text"
        except UnicodeDecodeError:
            pass
    result["path"] = str(path)
    return result


def guess_meta(path: str | Path, text: str = "") -> dict:
    """Pick a sensible container when saving a new file (Save As)."""
    path = Path(path)
    suffix = path.suffix.lower()
    lowered = path.name.lower()
    if lowered == "data" or lowered.endswith("-data") or suffix in (".hg", ".dat", ".sav"):
        utf8 = False
        try:
            text.encode("latin-1")
        except UnicodeEncodeError:
            utf8 = True
        return {"format": "nms_lz4", "encoding": "latin-1" if not utf8 else "utf-8",
                "had_nul": True, "label": "NMS LZ4 stream (compressed)"}
    return {"format": "json", "encoding": "utf-8", "had_nul": False, "label": "JSON text"}
