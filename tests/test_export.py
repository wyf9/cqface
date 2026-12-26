import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("cqface_export", ROOT / "export.py")
export = importlib.util.module_from_spec(spec)
sys.modules["cqface_export"] = export
spec.loader.exec_module(export)


def build_gif(path, frames, delay_cs=4, width=2, height=2):
    header = b"GIF89a" + width.to_bytes(2, "little") + height.to_bytes(2, "little")
    header += bytes([0x80, 0, 0])
    header += bytes([0, 0, 0, 255, 255, 255])
    out = bytearray(header)
    for _ in range(frames):
        out += bytes([0x21, 0xF9, 0x04, 0x00]) + delay_cs.to_bytes(2, "little") + b"\x00\x00"
        out += bytes([0x2C]) + (0).to_bytes(2, "little") * 2 + width.to_bytes(2, "little") + height.to_bytes(2, "little") + b"\x00"
        out += bytes([0x02, 0x02, 0x44, 0x01, 0x00])
    out += b"\x3B"
    path.write_bytes(bytes(out))


class ParseTests(unittest.TestCase):
    def test_parse_ids(self):
        self.assertEqual(export.parse_ids("1-3,8, 10-12"), [1, 2, 3, 8, 10, 11, 12])
        self.assertEqual(export.parse_ids("5"), [5])
        self.assertEqual(export.parse_ids("3-1"), [1, 2, 3])
        with self.assertRaises(ValueError):
            export.parse_ids("abc")

    def test_is_face_id(self):
        self.assertTrue(export.is_face_id("123"))
        self.assertFalse(export.is_face_id("abc"))
        self.assertFalse(export.is_face_id("1a"))
        self.assertFalse(export.is_face_id("\u00b2"))

    def test_gif_info(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.gif"
            build_gif(path, frames=3, delay_cs=5)
            info = export.gif_info(path)
            self.assertEqual(info["frames"], 3)
            self.assertEqual(info["ms"], 150)

    def test_gif_info_truncated_never_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "a.gif"
            build_gif(good, frames=4)
            data = good.read_bytes()
            for cut in range(0, len(data), 3):
                broken = Path(tmp) / f"cut{cut}.gif"
                broken.write_bytes(data[:cut])
                export.gif_info(broken)

    def test_asset_info_png_content(self):
        path = ROOT / "dist" / "214.gif"
        if not path.is_file():
            self.skipTest("无样例")
        info = export.asset_info(path)
        self.assertEqual(info["format"], "png")
        self.assertEqual(info["frames"], 1)

    def test_gif_info_real_gif(self):
        path = ROOT / "dist" / "0.gif"
        if not path.is_file():
            self.skipTest("无样例")
        info = export.asset_info(path)
        self.assertEqual(info["format"], "gif")
        self.assertEqual(info["frames"], 41)

    def test_png_info_truncated_never_raises(self):
        src = ROOT / "dist" / "0.gif"
        if not src.is_file():
            self.skipTest("无样例")
        data = src.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "x.png"
            for cut in range(0, len(data), 97):
                broken.write_bytes(data[:cut])
                export.png_info(broken)


if __name__ == "__main__":
    unittest.main()
