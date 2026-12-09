import struct
from pathlib import Path


PUBLIC_DIR = Path(__file__).resolve().parents[1] / "web" / "public"


def _png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a valid PNG"
    assert data[12:16] == b"IHDR", f"{path.name} missing IHDR chunk"
    return struct.unpack(">II", data[16:24])


def test_og_image_is_1200x630_png():
    assert _png_dimensions(PUBLIC_DIR / "og-image.png") == (1200, 630)


def test_apple_touch_icon_is_180x180_png():
    assert _png_dimensions(PUBLIC_DIR / "apple-touch-icon.png") == (180, 180)


def test_favicon_ico_contains_32x32_entry():
    data = (PUBLIC_DIR / "favicon.ico").read_bytes()
    reserved, ico_type, count = struct.unpack("<HHH", data[:6])
    assert (reserved, ico_type) == (0, 1)
    assert count >= 1

    entries: list[tuple[int, int]] = []
    for i in range(count):
        base = 6 + i * 16
        width, height, _colors, _reserved, _planes, _bpp, size, offset = struct.unpack(
            "<BBBBHHII", data[base : base + 16]
        )
        assert offset + size <= len(data)
        entries.append((width or 256, height or 256))
    assert (32, 32) in entries
