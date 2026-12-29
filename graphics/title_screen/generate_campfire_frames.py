#!/usr/bin/env python3
"""Convert the title-screen campfire GIF into transparent 4bpp frame PNGs."""

import argparse
import pathlib
import struct
import subprocess
import zlib

CROP_WIDTH, CROP_HEIGHT = 128, 112
SPRITE_WIDTH, SPRITE_HEIGHT = 64, 256
LEFT, TOP = 176, 96
FULL_WIDTH, FULL_HEIGHT = 512, 256
ART_WIDTH, ART_HEIGHT = 416, 156
ART_LEFT, ART_TOP = 48, 50
FRAME_COUNT = 24


def ffmpeg_pixels(ffmpeg, source, filters, frame_count):
    command = [ffmpeg, "-v", "error", "-i", str(source), "-vf", filters,
               "-frames:v", str(frame_count), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    data = subprocess.check_output(command)
    frame_size = CROP_WIDTH * CROP_HEIGHT * 3
    if len(data) != frame_size * frame_count:
        raise RuntimeError(f"Expected {frame_size * frame_count} bytes, got {len(data)}")
    return [data[i:i + frame_size] for i in range(0, len(data), frame_size)]


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)


def save_indexed_png(path, pixels, palette, width, height):
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # PNG filter: none
        row = pixels[y * width:(y + 1) * width]
        for x in range(0, width, 2):
            rows.append((row[x] << 4) | row[x + 1])
    plte = bytearray()
    for color in palette:
        r, g, b = color
        plte.extend((r, g, b))
    png = bytearray(b"\x89PNG\r\n\x1a\n")
    png += png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 4, 3, 0, 0, 0))
    png += png_chunk(b"PLTE", bytes(plte))
    png += png_chunk(b"IDAT", zlib.compress(bytes(rows), 9))
    png += png_chunk(b"IEND", b"")
    path.write_bytes(png)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("gif", type=pathlib.Path)
    parser.add_argument("background", type=pathlib.Path)
    parser.add_argument("palette", type=pathlib.Path)
    parser.add_argument("output", type=pathlib.Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()

    gif_filter = f"fps=10,scale={ART_WIDTH}:{ART_HEIGHT}:flags=bicubic,pad={FULL_WIDTH}:{FULL_HEIGHT}:{ART_LEFT}:{ART_TOP}:black,crop={CROP_WIDTH}:{CROP_HEIGHT}:{LEFT}:{TOP}"
    base_filter = f"crop={CROP_WIDTH}:{CROP_HEIGHT}:{LEFT}:{TOP}"
    frames = ffmpeg_pixels(args.ffmpeg, args.gif, gif_filter, FRAME_COUNT)
    base = ffmpeg_pixels(args.ffmpeg, args.background, base_filter, 1)[0]

    raw_palette = args.palette.read_bytes()
    if len(raw_palette) < 32:
        raise RuntimeError("The background palette must contain 16 RGB555 colors")
    palette = []
    for i in range(0, 32, 2):
        value = raw_palette[i] | (raw_palette[i + 1] << 8)
        palette.append(((value & 31) * 255 // 31,
                        ((value >> 5) & 31) * 255 // 31,
                        ((value >> 10) & 31) * 255 // 31))

    args.output.mkdir(parents=True, exist_ok=True)
    animated_mask = bytearray(CROP_WIDTH * CROP_HEIGHT)
    for frame in frames:
        for p in range(CROP_WIDTH * CROP_HEIGHT):
            offset = p * 3
            if max(abs(frame[offset + c] - base[offset + c]) for c in range(3)) >= 24:
                animated_mask[p] = 1

    for frame_index, frame in enumerate(frames):
        indices = bytearray(CROP_WIDTH * CROP_HEIGHT)
        for p in range(CROP_WIDTH * CROP_HEIGHT):
            offset = p * 3
            if not animated_mask[p]:
                continue
            source = frame if max(abs(frame[offset + c] - base[offset + c]) for c in range(3)) >= 24 else base
            r, g, b = source[offset:offset + 3]
            best = min(range(1, 16), key=lambda i: (palette[i][0] - r) ** 2 + (palette[i][1] - g) ** 2 + (palette[i][2] - b) ** 2)
            indices[p] = best
        sprite_sheet = bytearray(SPRITE_WIDTH * SPRITE_HEIGHT)
        for chunk in range(8):
            chunk_x = (chunk % 2) * 64
            chunk_y = (chunk // 2) * 32
            for y in range(32):
                source_y = chunk_y + y
                if source_y >= CROP_HEIGHT:
                    continue
                for x in range(64):
                    source_x = chunk_x + x
                    sprite_sheet[(chunk * 32 + y) * SPRITE_WIDTH + x] = indices[source_y * CROP_WIDTH + source_x]
        save_indexed_png(args.output / f"{frame_index:02d}.png", sprite_sheet, palette, SPRITE_WIDTH, SPRITE_HEIGHT)
    print(f"Wrote {FRAME_COUNT} frames with a shared {sum(animated_mask)}-pixel animation mask")


if __name__ == "__main__":
    main()
