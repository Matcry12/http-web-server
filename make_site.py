#!/usr/bin/env python3
"""Generate the test site in www/: one HTML page with 30 PNG images."""
import colorsys
import os
import random
import struct
import zlib

WWW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "www")


def png(width, height, rgb, rng):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(
        b"\0" + bytes(min(255, max(0, c + rng.randint(-20, 20))) for _ in range(width) for c in rgb)
        for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def main():
    rng = random.Random(1)
    os.makedirs(os.path.join(WWW, "images"), exist_ok=True)
    tags = []
    for i in range(1, 31):
        rgb = [int(c * 255) for c in colorsys.hsv_to_rgb(i / 30, 0.6, 0.85)]
        with open(os.path.join(WWW, "images", f"img{i:02}.png"), "wb") as f:
            f.write(png(96, 96, rgb, rng))
        tags.append(f'    <img src="images/img{i:02}.png" alt="image {i}" width="96" height="96">')
    with open(os.path.join(WWW, "index.html"), "w") as f:
        f.write('<!DOCTYPE html>\n<html lang="en">\n<head>\n  <meta charset="utf-8">\n'
                '  <title>TinyServer test page</title>\n  <link rel="stylesheet" href="style.css">\n'
                '  <link rel="icon" href="images/img01.png">\n</head>\n<body>\n'
                '  <h1>TinyServer: 30 images</h1>\n  <div class="grid">\n'
                + "\n".join(tags) + "\n  </div>\n</body>\n</html>\n")
    with open(os.path.join(WWW, "style.css"), "w") as f:
        f.write("body { font-family: sans-serif; margin: 2rem; }\n"
                ".grid { display: flex; flex-wrap: wrap; gap: 8px; max-width: 640px; }\n")


if __name__ == "__main__":
    main()
