"""Tests for the built-in No Man's Sky save container codec."""
from __future__ import annotations

import shutil
import struct
import tempfile
import unittest
from pathlib import Path

from xbox_save_editor.nms_cloud import save_codec


class Lz4BlockTests(unittest.TestCase):
    def test_literal_block_decompresses(self):
        self.assertEqual(save_codec.lz4_decompress_block(b"\x50hello", 5), b"hello")
        self.assertEqual(save_codec.lz4_decompress_block(b"\x50hello"), b"hello")

    def test_roundtrip_sizes_and_patterns(self):
        cases = [
            b"",
            b"a",
            b"hello world",
            b"abcabcabcabcabcabcabcabcabcabc",
            b'{"key":"value","n":123}' * 200,
            bytes(range(256)) * 40,
        ]
        for data in cases:
            with self.subTest(size=len(data)):
                packed = save_codec.lz4_compress_block(data)
                self.assertEqual(save_codec.lz4_decompress_block(packed, len(data)), data)
                self.assertEqual(save_codec.lz4_decompress_block(packed), data)

    def test_bad_blocks_raise_save_format_error(self):
        with self.assertRaises(save_codec.SaveFormatError):
            save_codec.lz4_decompress_block(b"\xf0\x00", 100)
        with self.assertRaises(save_codec.SaveFormatError):
            save_codec.lz4_decompress_block(b"\x10x", 100)
        with self.assertRaises(save_codec.SaveFormatError):
            save_codec.lz4_decompress_block(b"\x00", 5)


class ContainerTests(unittest.TestCase):
    JSON_TEXT = '{"name":"Traveler","units":1234}'

    def _roundtrip(self, fmt, encoding="latin-1", had_nul=True, text=None):
        text = self.JSON_TEXT if text is None else text
        meta = {"format": fmt, "encoding": encoding, "had_nul": had_nul, "label": fmt}
        blob = save_codec.encode_blob(text, meta)
        decoded = save_codec.decode_blob(blob)
        # A JSON file is recognised as JSON by decode_file(); the bare blob is plain text.
        self.assertEqual(decoded["format"], "plain" if fmt == "json" else fmt)
        self.assertEqual(decoded["text"], text)
        expected_encoding = "utf-8" if fmt == "plain" and text.isascii() else encoding
        self.assertEqual(decoded["encoding"], expected_encoding)
        return blob, decoded

    def test_all_formats_roundtrip(self):
        self._roundtrip("hgsv2")
        self._roundtrip("nms_lz4")
        self._roundtrip("raw_lz4")
        self._roundtrip("plain", encoding="latin-1", had_nul=True,
                       text='{"name":"Caf\u00e9"}')
        self._roundtrip("plain", encoding="utf-8", had_nul=False)
        self._roundtrip("json", encoding="utf-8", had_nul=False)
        decoded = save_codec.decode_blob(save_codec.encode_blob(
            self.JSON_TEXT, {"format": "plain", "encoding": "latin-1", "had_nul": True}))
        self.assertEqual(decoded["text"], self.JSON_TEXT)

    def test_hgsv2_header_and_trailing_nul_frame(self):
        blob, decoded = self._roundtrip("hgsv2")
        self.assertTrue(blob.startswith(b"HGSAVEV2\x00"))
        self.assertTrue(decoded["had_nul"])
        # The NUL is stored in its own one-byte LZ4 frame after the main JSON frame.
        self.assertEqual(struct.unpack_from("<II", blob, len(blob) - 10), (1, 2))
        self.assertEqual(save_codec.lz4_decompress_block(blob[-2:], 1), b"\x00")

    def test_nms_lz4_header_and_multi_chunk_payload(self):
        text = '{"blob":"' + "x" * 600_000 + '"}'
        blob, decoded = self._roundtrip("nms_lz4", text=text)
        self.assertEqual(blob[:4], save_codec.NMS_MAGIC)
        self.assertEqual(decoded["text"], text)
        blocks = 0
        pos = 0
        while pos < len(blob):
            self.assertEqual(blob[pos:pos + 4], save_codec.NMS_MAGIC)
            compressed_len, uncompressed_len, reserved = struct.unpack_from("<III", blob, pos + 4)
            self.assertEqual(reserved, 0)
            self.assertLessEqual(uncompressed_len, save_codec.NMS_CHUNK_SIZE)
            pos += 16 + compressed_len
            blocks += 1
        self.assertEqual(blocks, 2)

    def test_latin1_payload_with_nul_and_high_bytes(self):
        text = '{"name":"Caf\u00e9 \u00ff"}'
        meta = {"format": "hgsv2", "encoding": "latin-1", "had_nul": True, "label": "x"}
        blob = save_codec.encode_blob(text, meta)
        self.assertTrue(blob.endswith(b"\x00"))
        self.assertEqual(save_codec.decode_blob(blob)["text"], text)

    def test_unencodable_text_is_rejected(self):
        meta = {"format": "hgsv2", "encoding": "latin-1", "had_nul": True, "label": "x"}
        with self.assertRaises(save_codec.SaveFormatError):
            save_codec.encode_blob('{"name":"\U0001f680"}', meta)

    def test_rejects_bad_inputs(self):
        for raw in (b"", b"not a save", b"\x00\x01\x02\x03", b"   "):
            with self.subTest(raw=raw[:12]):
                with self.assertRaises(save_codec.SaveFormatError):
                    save_codec.decode_blob(raw)
        with self.assertRaises(save_codec.SaveFormatError):
            save_codec.encode_blob("{}", {"format": "unknown"})
        with self.assertRaises(save_codec.SaveFormatError):
            save_codec.decode_blob(b"HGSAVEV2\x00" + b"\x00" * 12)
        with self.assertRaises(save_codec.SaveFormatError):
            save_codec.decode_blob(b"HGSAVEV2\x00" + struct.pack("<II", 100, 2) + b"\x10x")

    def test_json_file_detection(self):
        tmp = Path(tempfile.mkdtemp(prefix="xcse-codec-"))
        try:
            target = tmp / "save.json"
            target.write_text(self.JSON_TEXT, encoding="utf-8")
            info = save_codec.decode_file(target)
            self.assertEqual(info["format"], "json")
            self.assertEqual(info["encoding"], "utf-8")
            self.assertFalse(info["had_nul"])
            self.assertEqual(info["path"], str(target))
            self.assertEqual(len(info["sha256"]), 64)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_guess_meta(self):
        self.assertEqual(save_codec.guess_meta("data")["format"], "nms_lz4")
        self.assertEqual(save_codec.guess_meta("0000-data")["format"], "nms_lz4")
        self.assertEqual(save_codec.guess_meta("slot.hg")["format"], "nms_lz4")
        self.assertTrue(save_codec.guess_meta("slot.hg", "{}")["had_nul"])
        self.assertEqual(save_codec.guess_meta("save.json")["format"], "json")
        self.assertEqual(save_codec.guess_meta("data", '{"name":"\U0001f680"}')["encoding"], "utf-8")


if __name__ == "__main__":
    unittest.main()
