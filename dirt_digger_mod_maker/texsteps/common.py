"""Helpers the generic texture steps share. Runs inside the background Blender: only bpy, numpy and the standard library."""
import json
import os
import struct
import sys
import zlib

import numpy as np


def job_path():
    a = sys.argv
    return a[a.index("--") + 1] if "--" in a else a[-1]


def load_job():
    with open(job_path(), "r", encoding="utf-8") as fh:
        return json.load(fh)


def progress(f):
    print("PROGRESS %.3f" % max(0.0, min(1.0, f)), flush=True)


def say(*a):
    print(*a, flush=True)


def scene():
    import bpy
    return bpy.data.scenes[0] if bpy.data.scenes else bpy.context.scene


def mesh_objects(job):
    """The part meshes of the work file."""
    import bpy
    return [o for o in bpy.data.objects if o.type == "MESH" and o.name in {p["object"] for p in job["parts"]}]


def link_all():
    """Objects written by the add-on may sit in no scene yet: link them."""
    import bpy
    sc = scene()
    have = set(sc.collection.all_objects)
    for o in bpy.data.objects:
        if o not in have:
            sc.collection.objects.link(o)
    bpy.context.window.scene = sc if bpy.context.window else None
    return sc


def path(job, name):
    return os.path.join(job["work"], name)


# ---------------------------------------------------------------- colour
def to_srgb(a):
    a = np.clip(a, 0.0, 1.0)
    return np.where(a <= 0.0031308, a * 12.92, 1.055 * np.power(a, 1 / 2.4) - 0.055)


def to_u8(a):
    return np.clip(np.rint(a * 255.0), 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- pictures
def png_bytes(a):
    """a: uint8 H x W x (1, 3 or 4), row 0 = bottom (Blender's order)."""
    a = np.ascontiguousarray(a[::-1])
    h, w, c = a.shape
    ct = {1: 0, 3: 2, 4: 6}[c]
    raw = np.concatenate([np.zeros((h, 1), np.uint8), a.reshape(h, w * c)], axis=1).tobytes()

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ct, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def save_png(p, a):
    with open(p, "wb") as fh:
        fh.write(png_bytes(a))


def save_jpeg(p, a, quality=92):
    """a: uint8 H x W x 3, row 0 = bottom. A real JPEG, written by Blender."""
    import bpy
    h, w = a.shape[:2]
    img = bpy.data.images.new("ddm_jpg", w, h, alpha=False)
    try:
        img.colorspace_settings.name = "Non-Color"
        px = np.ones((h, w, 4), np.float32)
        px[..., :3] = a[..., :3].astype(np.float32) / 255.0
        img.pixels.foreach_set(px.ravel())
        img.file_format = "JPEG"
        img.filepath_raw = p
        try:
            img.save(quality=quality)
        except TypeError:
            img.save()
    finally:
        bpy.data.images.remove(img)


def load_image(p):
    """float32 H x W x 4, raw values (no colour transform), row 0 = bottom."""
    import bpy
    img = bpy.data.images.load(p, check_existing=False)
    try:
        img.colorspace_settings.name = "Non-Color"
        img.alpha_mode = "CHANNEL_PACKED"
        w, h = img.size
        a = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(a)
        return a.reshape(h, w, 4)
    finally:
        bpy.data.images.remove(img)


def shrink(a, to):
    """Box-average a picture down to a smaller power-of-two side."""
    h = a.shape[0]
    if to >= h:
        return a
    k = h // to
    return a.reshape(to, k, to, k, *a.shape[2:]).mean(axis=(1, 3))


def dilate(img, cov, n=12):
    """Pushes the colours of covered texels n texels outward (mean of the covered neighbours): margins don't bleed."""
    img, cov = img.copy(), cov.copy()
    H, W = cov.shape
    offs = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    for _ in range(n):
        nb = np.zeros_like(cov)
        for dy, dx in offs:
            ys = slice(max(dy, 0), H + min(dy, 0))
            yd = slice(max(-dy, 0), H + min(-dy, 0))
            xs = slice(max(dx, 0), W + min(dx, 0))
            xd = slice(max(-dx, 0), W + min(-dx, 0))
            nb[yd, xd] |= cov[ys, xs]
        ys_, xs_ = np.nonzero(nb & ~cov)
        if not len(ys_):
            break
        acc = np.zeros((len(ys_), img.shape[2]), np.float32)
        cnt = np.zeros(len(ys_), np.float32)
        for dy, dx in offs:
            y2, x2 = ys_ + dy, xs_ + dx
            v = (y2 >= 0) & (y2 < H) & (x2 >= 0) & (x2 < W)
            m = np.zeros(len(ys_), bool)
            m[v] = cov[y2[v], x2[v]]
            acc[m] += img[y2[m], x2[m]]
            cnt += m
        img[ys_, xs_] = acc / np.maximum(cnt, 1)[:, None]
        cov[ys_, xs_] = True
    return img, cov
