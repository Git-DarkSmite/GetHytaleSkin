#!/usr/bin/env python3
from __future__ import annotations
import argparse
import os
import sys
from typing import List, Tuple
from io import BytesIO
import urllib.request
import urllib.error


def read_ppm_p6(path: str) -> Tuple[int, int, bytes]:
    with open(path, "rb") as f:
        header = f.read(2)
        if header != b"P6":
            raise ValueError("Inte en P6 PPM-fil")

        def read_token():
            token = b""
            while True:
                ch = f.read(1)
                if not ch:
                    break
                if ch.isspace():
                    if token:
                        break
                    else:
                        continue
                if ch == b"#":
                    f.readline()
                    continue
                token += ch
            return token

        width = int(read_token())
        height = int(read_token())
        maxval = int(read_token())
        if maxval != 255:
            raise ValueError("Endast 8-bit PPM (maxval 255) stöds")
        ch = f.read(1)
        if ch.isspace():
            pass
        data = f.read(width * height * 3)
        if len(data) != width * height * 3:
            raise ValueError("PPM-data saknas eller är korrupt")
        return width, height, data


def read_with_tk(path: str) -> Tuple[int, int, bytes]:
    try:
        import tkinter as tk
    except Exception as e:
        raise RuntimeError("tkinter is missing or cannot be imported") from e

    root = tk.Tk()
    root.withdraw()
    try:
        img = tk.PhotoImage(file=path)
    except Exception as e:
        root.destroy()
        raise RuntimeError(f"tkinter kunde inte läsa filen: {path}") from e

    w = img.width()
    h = img.height()
    out = bytearray()
    for y in range(h):
        for x in range(w):
            px = img.get(x, y)
            if isinstance(px, tuple):
                r, g, b = px
            else:
                s = px.lstrip('#')
                r = int(s[0:2], 16)
                g = int(s[2:4], 16)
                b = int(s[4:6], 16)
            out.extend((r, g, b))

    root.destroy()
    return w, h, bytes(out)


def build_332_palette() -> List[Tuple[int, int, int]]:
    pal = []
    for r in range(8):
        for g in range(8):
            for b in range(4):
                rr = int(round(r * 255 / 7))
                gg = int(round(g * 255 / 7))
                bb = int(round(b * 255 / 3))
                pal.append((rr, gg, bb))
    return pal


def rgb_to_index(r: int, g: int, b: int) -> int:
    ri = r >> 5
    gi = g >> 5
    bi = b >> 6
    return (ri << 5) | (gi << 2) | bi


def lzw_compress(indices: bytes, init_code_size: int = 8) -> bytes:
    CLEAR = 1 << init_code_size
    END = CLEAR + 1
    next_code = END + 1
    code_size = init_code_size + 1

    max_code = (1 << code_size) - 1

    dictionary = {bytes([i]): i for i in range(1 << init_code_size)}

    out_bits = []

    bit_buffer = 0
    bit_count = 0

    def emit(code: int):
        nonlocal bit_buffer, bit_count
        bit_buffer |= (code << bit_count)
        bit_count += code_size
        while bit_count >= 8:
            out_bits.append(bit_buffer & 0xFF)
            bit_buffer >>= 8
            bit_count -= 8

    emit(CLEAR)

    w = b""
    for k in indices:
        wk = w + bytes([k])
        if wk in dictionary:
            w = wk
        else:
            emit(dictionary[w])
            if next_code <= 0xFFF:
                dictionary[wk] = next_code
                next_code += 1
            if next_code > max_code and code_size < 12:
                code_size += 1
                max_code = (1 << code_size) - 1
            if next_code > 0xFFF:
                emit(CLEAR)
                dictionary = {bytes([i]): i for i in range(1 << init_code_size)}
                next_code = END + 1
                code_size = init_code_size + 1
                max_code = (1 << code_size) - 1
            w = bytes([k])

    if w:
        emit(dictionary[w])

    emit(END)

    if bit_count:
        out_bits.append(bit_buffer & 0xFF)

    return bytes(out_bits)


def write_subblocks(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(data):
        block = data[i:i+255]
        out.append(len(block))
        out.extend(block)
        i += 255
    out.append(0)
    return bytes(out)


def create_with_pillow(paths: List[str], out_path: str, delay_ms: int, loop: int):
    try:
        from PIL import Image
    except Exception:
        raise

    imgs = [Image.open(p).convert("RGBA") for p in paths]
    bg = imgs[0].getpixel((0, 0))
    bg_rgb = (bg[0], bg[1], bg[2])

    base = imgs[0].convert("P", palette=Image.ADAPTIVE)
    append = [im.convert("P", palette=Image.ADAPTIVE) for im in imgs[1:]]

    palette = base.getpalette() or []
    trans_index = None
    if palette:
        best_i = 0
        best_d = None
        for i in range(0, len(palette)//3):
            r = palette[3*i]
            g = palette[3*i+1]
            b = palette[3*i+2]
            d = (r-bg_rgb[0])**2 + (g-bg_rgb[1])**2 + (b-bg_rgb[2])**2
            if best_d is None or d < best_d:
                best_d = d
                best_i = i
        trans_index = best_i

    save_kwargs = dict(format="GIF", save_all=True, append_images=append,
                       duration=delay_ms, loop=loop, disposal=2)
    if trans_index is not None:
        save_kwargs['transparency'] = trans_index

    base.save(out_path, **save_kwargs)


def fetch_images_and_create(urls: List[str], out_path: str, delay_ms: int, loop: int):
    try:
        from PIL import Image
    except Exception:
        raise

    imgs = []
    headers = {"User-Agent": "Mozilla/5.0 (make_gif.py)"}
    for u in urls:
        u = u.replace(' ?', '?').strip()
        try:
            req = urllib.request.Request(u, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read()
        except Exception as e:
            raise RuntimeError(f"Fel vid hämtning: {u} -> {e}")

        bio = BytesIO(data)
        try:
            im = Image.open(bio).convert("RGBA")
        except Exception as e:
            raise RuntimeError(f"Fel vid öppning av bild från {u}: {e}")
        imgs.append(im)

    if not imgs:
        raise RuntimeError("Inga bilder hämtades")

    base = imgs[0].convert("P", palette=Image.ADAPTIVE)
    append = [im.convert("P", palette=Image.ADAPTIVE) for im in imgs[1:]]
    base.save(out_path, format="GIF", save_all=True, append_images=append,
              duration=delay_ms, loop=loop, disposal=2)


def create_gif(frames: List[Tuple[int, int, bytes]], out_path: str, delay_ms: int, loop: int):
    width, height = frames[0][0], frames[0][1]
    palette = build_332_palette()

    first_pixel = frames[0][2][0:3]
    transparent_index = rgb_to_index(first_pixel[0], first_pixel[1], first_pixel[2])

    with open(out_path, "wb") as f:
        f.write(b"GIF89a")
        f.write(width.to_bytes(2, "little"))
        f.write(height.to_bytes(2, "little"))
        f.write(bytes([0xF7]))
        f.write(b"\x00")
        f.write(b"\x00")
        for (r, g, b) in palette:
            f.write(bytes([r, g, b]))

        f.write(b"\x21\xFF\x0BNETSCAPE2.0\x03\x01")
        f.write(loop.to_bytes(2, "little"))
        f.write(b"\x00")

        for (w, h, data) in frames:
            f.write(b"\x21\xF9\x04")
            packed = ((2 << 2) & 0x1C) | 0x01
            f.write(bytes([packed]))
            delay_cs = max(1, int(round(delay_ms / 10)))
            f.write(delay_cs.to_bytes(2, "little"))
            f.write(bytes([transparent_index & 0xFF]))
            f.write(b"\x00")

            f.write(b"\x2C")
            f.write((0).to_bytes(2, "little"))
            f.write((0).to_bytes(2, "little"))
            f.write(w.to_bytes(2, "little"))
            f.write(h.to_bytes(2, "little"))
            f.write(b"\x00")

            indices = bytearray()
            for i in range(0, len(data), 3):
                r = data[i]
                g = data[i+1]
                b = data[i+2]
                idx = rgb_to_index(r, g, b)
                indices.append(idx)

            compressed = lzw_compress(bytes(indices), init_code_size=8)

            f.write(b"\x08")
            f.write(write_subblocks(compressed))

        f.write(b"\x3B")


def main():
    p = argparse.ArgumentParser(description="Create GIF from PPM (P6) frames using stdlib only")
    p.add_argument("--input-dir", required=False,
                   help="Directory with local images (used if --urls-file not provided)")
    p.add_argument("--urls-file", required=False,
                   help="Textfile with one image URL per line; fetched and used to build GIF")
    p.add_argument("--output", required=True)
    p.add_argument("--delay-ms", type=int, default=60)
    p.add_argument("--loop", type=int, default=0)
    args = p.parse_args()

    # If urls-file is provided, prefer fetching images from URLs
    if getattr(args, 'urls_file', None):
        urls_path = args.urls_file
        if not os.path.isfile(urls_path):
            print(f"urls-fil saknas: {urls_path}")
            sys.exit(2)
        with open(urls_path, 'r', encoding='utf-8') as fh:
            urls = [line.strip() for line in fh if line.strip()]
            if not urls:
                print("urls file is empty")
                sys.exit(3)
        # Try Pillow fetcher
        try:
            fetch_images_and_create(urls, args.output, args.delay_ms, args.loop)
            print(f"GIF created from URLs: {args.output}")
            return
        except Exception as e:
            print("Error fetching/creating from URLs:", e)
            sys.exit(4)

    all_files = sorted(os.listdir(args.input_dir))
    files = [f for f in all_files if f.lower().endswith(('.ppm', '.png', '.jpg', '.jpeg', '.bmp', '.gif'))]
    if not files:
        print("No images found in directory. Place PPM/PNG/JPG files in the folder.")
        sys.exit(3)

    frames = []
    size = None

    try:
        import PIL.Image
        pillow_paths = [os.path.join(args.input_dir, f) for f in files]
        try:
            create_with_pillow(pillow_paths, args.output, args.delay_ms, args.loop)
            print(f"GIF skapad med Pillow: {args.output}")
            return
        except Exception:
            pass
    except Exception:
        pass

    # continue with stdlib path below (tkinter or ppm)
    for fn in files:
        path = os.path.join(args.input_dir, fn)
        ext = os.path.splitext(fn.lower())[1]
        try:
            if ext == '.ppm':
                w, h, data = read_ppm_p6(path)
            else:
                w, h, data = read_with_tk(path)
        except Exception as e:
            print(f"Could not read {fn}: {e}")
            sys.exit(4)

        if size is None:
            size = (w, h)
        else:
            if size != (w, h):
                print("Fel: alla bilder måste ha samma dimensioner")
                sys.exit(5)
        frames.append((w, h, data))

    try:
        create_gif(frames, args.output, args.delay_ms, args.loop)
    except Exception as e:
        print("Error creating GIF:", e)
        sys.exit(5)

    print(f"GIF created: {args.output}")


if __name__ == "__main__":
    main()
