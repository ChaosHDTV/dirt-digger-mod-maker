# SPDX-License-Identifier: GPL-3.0-or-later
"""Paint mods: new body and trim colours and up to four stickers, shown on a vehicle. The vehicle itself isn't exported."""
import io
import json
import math
import os
import re
import struct
import tempfile
import zipfile
import zlib
from types import SimpleNamespace

import bpy
import numpy as np
from bpy.props import EnumProperty, FloatVectorProperty, IntProperty, StringProperty
from mathutils import Vector

from . import build, importer, live, make, ops, rules, templates, view

MOST, PICTURES, PX, BYTES = 16, 4, 1024, 1024 * 1024
#          to the right, up (as you look at that side), the way the side faces
SIDES = {"left": ((-1, 0, 0), (0, 0, 1), (0, 1, 0)), "right": ((1, 0, 0), (0, 0, 1), (0, -1, 0)), "front": ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
         "back": ((0, -1, 0), (0, 0, 1), (-1, 0, 0)), "top": ((0, -1, 0), (1, 0, 0), (0, 0, 1))}
OTHER = {"left": "right", "right": "left"}
GAME = (("ex20", "20 t excavator"), ("exs8", "8 t excavator"), ("exm3", "3 t excavator"), ("ex36", "36 t excavator"), ("ex50", "50 t excavator"), ("dz", "Dozer"))
PAINTS = (("Traffic orange", "#D4581A", "#1B1D1F"), ("Forest green", "#2F5D3A", "#161616"), ("Heritage green", "#1D4633", "#1A1C1B"), ("Petrol", "#13525D", "#25282B"), ("Fleet white", "#E6E4DC", "#2A2A2A"),
          ("Signal yellow", "#E0A010", "#1C1C1C"), ("Deep blue", "#1C3F73", "#20242A"), ("Berry red", "#7A1B2B", "#1E1E20"), ("Sand", "#B79E72", "#33302B"), ("Graphite", "#4A4E52", "#141516"))
READY = (("HAZARD", "Hazard stripe"), ("STRIPE", "Stripe"), ("DOUBLE", "Two stripes"), ("CHECK", "Checkered band"), ("TEXT", "Text or number"))


# ---------------------------------------------------------------- colours
def srgb(c):
    return [12.92 * x if x <= .0031308 else 1.055 * x ** (1 / 2.4) - .055 for x in (min(1, max(0, v)) for v in c[:3])]


def hexed(c):
    return "#%02X%02X%02X" % tuple(round(x * 255) for x in srgb(c))


def linear(h):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(h)):
        raise importer.ModError("This paint mod has a colour that can't be read: %s" % str(h)[:20])
    return tuple(x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)))


NEVER = re.compile("steel|rust|mud|wood|timber|seat|hose|rod|inside|interior|dash|bare|alu|zinc|galvan|leather|belt", re.I)


def guess(name, rgb, metal):
    """What the game most likely makes of a factory colour: body, trim or "" (left alone)."""
    if rules.finish(name)[0] != "PAINT" or metal >= .5 or NEVER.search(name):
        return ""
    c = srgb(rgb)
    hi, lo = max(c), min(c)
    if hi < .36 and hi - lo < .09:
        return "trim"
    return "body" if hi - lo > .10 or hi > .80 else ""


# ---------------------------------------------------------------- the vehicle that is shown
def shown(scene):
    return [o for o in scene.objects if o.ddm.role == "SHOWN"]


def part(scene, name):
    return next((o for o in shown(scene) if o.ddm.part == name), None)


def clear(scene):
    for o in [o for o in scene.objects if o.ddm.role in ("SHOWN", "STICKER")]:
        me = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me and not me.users:
            mats = list(me.materials)
            bpy.data.meshes.remove(me)
            for m in mats:
                if m and not m.users:
                    bpy.data.materials.remove(m)
    _faces.clear()


def put_on(scene, p):
    """Shows the finished parts of a vehicle (build.compile_scene) exactly as the game gets them."""
    clear(scene)
    own = {}
    for n, sh in p.shapes.items():
        if not len(sh.pos):
            continue
        o = build.to_object(n, sh, p.matrix[n])
        scene.collection.objects.link(o)
        o.ddm.role, o.ddm.part = "SHOWN", n
        o.lock_location = o.lock_rotation = o.lock_scale = (True, True, True)
        for i, c in enumerate(sh.colours):
            if c not in own:                                 # colours of its own, so no other scene changes
                m = own[c] = o.data.materials[i].copy()
                m["ddm"], m["rgb"], m["metal"], m["rough"] = guess(*c[:3]), list(c[1]), c[2], c[3]
            o.data.materials[i] = own[c]
    scene.ddm.shown = "%s/%s" % (p.manifest["id"], p.sheet["id"])
    scene.ddm.shown_name = p.sheet["name"]
    bpy.context.view_layer.update()


def helper(fn):
    """Runs something in a scene of its own that is gone afterwards."""
    from .playtest import drop_scene
    sc, w = bpy.data.scenes.new("ddm helper"), bpy.context.window
    was = w.scene if w else None
    live.quiet(True)
    try:
        if w:
            w.scene = sc
        fn(sc)
        bpy.context.view_layer.update()
        build.draw_rams(sc)
        bpy.context.view_layer.update()
        return build.compile_scene(sc)
    finally:
        if was:
            w.scene = was
        drop_scene(sc)
        live.quiet(False)


def load(scene, source, value):
    """source: SCENE a scene's name, ZIP a file, READY a ready vehicle."""
    if source == "SCENE":
        sc, w = bpy.data.scenes[value], bpy.context.window
        was = w.scene
        try:
            w.scene = sc
            from . import moving
            moving.rest(sc)
            bpy.context.view_layer.update()
            p = build.compile_scene(sc)
        finally:
            w.scene = was
    elif source == "ZIP":
        p = helper(lambda sc: importer.open_mod(sc, value))
    else:
        p = helper(lambda sc: templates.make(sc, value, "Petrol", "Silver", 1, 2, 5.2, 1.0))
    put_on(scene, p)
    if source == "READY":
        scene.ddm.shown = ""                                 # only a stand-in
    return p


# ---------------------------------------------------------------- pictures
def pixels(im):
    """(height, width, 4) from the top down, colours as they are in a PNG."""
    w, h = im.size
    if not w or not h:
        return None
    a = np.empty(w * h * 4, "f4")
    im.pixels.foreach_get(a)
    a = a.reshape(h, w, 4)[::-1]
    if im.is_float:
        c = np.clip(a[..., :3], 0, 1)
        a = np.concatenate([np.where(c <= .0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - .055), a[..., 3:]], 2)
    return a


def png(a):
    a = (np.clip(a, 0, 1) * 255 + .5).astype("u1")
    h, w = a.shape[:2]
    raw = np.concatenate([np.zeros((h, 1), "u1"), a.reshape(h, -1)], 1).tobytes()
    part_ = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    return b"\x89PNG\r\n\x1a\n" + part_(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + part_(b"IDAT", zlib.compress(raw, 9)) + part_(b"IEND", b"")


def smaller(a, k):
    """Shrinks a picture by averaging; see-through pixels don't bleed their colour."""
    h, w = a.shape[:2]
    H, W = max(1, int(h * k)), max(1, int(w * k))
    q = np.concatenate([a[..., :3] * a[..., 3:], a[..., 3:]], 2).astype("f8")
    for ax, n, m in ((0, h, H), (1, w, W)):
        s = np.concatenate([np.zeros_like(np.take(q, [0], ax)), np.cumsum(q, ax)], ax)
        e = np.linspace(0, n, m + 1)
        i = np.minimum(e.astype(int), n - 1)
        f = (e - i).reshape((-1, 1, 1) if ax == 0 else (1, -1, 1))
        s = np.take(s, i, ax) * (1 - f) + np.take(s, i + 1, ax) * f
        q = np.diff(s, axis=ax) * m / n
    return np.concatenate([q[..., :3] / np.maximum(q[..., 3:], 1e-6), q[..., 3:]], 2).astype("f4")


def file_of(im):
    """The PNG that goes into the mod: untouched when it fits, else made smaller by itself."""
    d = im.packed_file.data if im.packed_file else None
    if d and d[:8] == b"\x89PNG\r\n\x1a\n" and not im.is_dirty and len(d) <= BYTES and max(struct.unpack(">II", d[16:24])) <= PX:
        return d
    a = pixels(im)
    if a is None:
        raise ValueError("The picture \"%s\" can't be read" % im.name)
    if max(a.shape[:2]) > PX:
        a = smaller(a, PX / max(a.shape[:2]))
    d = png(a)
    while len(d) > BYTES:
        a = smaller(a, max(.5, min(.9, math.sqrt(BYTES / len(d)) * .97)))
        d = png(a)
    return d


def load_bytes(name, d):
    f = os.path.join(tempfile.mkdtemp(prefix="ddm_"), re.sub(r"[^A-Za-z0-9_-]", "_", name)[:50] + ".png")
    try:
        with open(f, "wb") as fh:
            fh.write(d)
        im = bpy.data.images.load(f)
        im.name = name
        if not im.size[0]:
            bpy.data.images.remove(im)
            raise importer.ModError("The picture \"%s\" can't be read" % name)
        im.pack()
        im.filepath_raw = ""
        return im
    finally:
        os.remove(f)
        os.rmdir(os.path.dirname(f))


def words(text, rgb, edge=None):
    """A picture of a word or number, cut to its size."""
    import blf
    import imbuf
    n = 220
    blf.size(0, n)
    w, h = blf.dimensions(0, text)
    k = min(1, 960 / max(w, 1))
    n = int(n * k)
    blf.size(0, n)
    w = int(blf.dimensions(0, text)[0]) + 40
    h = int(n * 1.5)
    ib = imbuf.new((w, h))
    with blf.bind_imbuf(0, ib):
        blf.color(0, 1, 1, 1, 1)
        blf.position(0, 20, n * .35, 0)
        blf.draw_buffer(0, text)
    f = os.path.join(tempfile.mkdtemp(prefix="ddm_"), "t.png")
    try:
        imbuf.write(ib, filepath=f)
        im = bpy.data.images.load(f)
        a = pixels(im)[..., 3].copy()
        bpy.data.images.remove(im)
    finally:
        if os.path.exists(f):
            os.remove(f)
        os.rmdir(os.path.dirname(f))
    b = a.copy()
    if edge is not None:                                     # a thin line round the letters
        r = max(2, n // 22)
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dx * dx + dy * dy <= r * r:
                    b = np.maximum(b, np.roll(np.roll(a, dy, 0), dx, 1))
    ys, xs = np.nonzero(b > .02)
    if not len(ys):
        raise ValueError("There is nothing to see in this text")
    y0, y1, x0, x1 = max(0, ys.min() - 3), ys.max() + 4, max(0, xs.min() - 3), xs.max() + 4
    a, b = a[y0:y1, x0:x1, None], b[y0:y1, x0:x1, None]
    c = np.array(srgb(rgb), "f4") * np.ones_like(a)
    if edge is not None:
        c = c * a + np.array(srgb(edge), "f4") * (1 - a)
    return np.concatenate([c, b], 2).astype("f4")


def ready(kind, one, two, text="07"):
    if kind == "TEXT":
        return words(text, one, two)
    w, h = 1024, {"HAZARD": 96, "STRIPE": 64, "DOUBLE": 128, "CHECK": 128}[kind]
    y, x = np.mgrid[0:h, 0:w].astype("f4")
    A, B = np.append(srgb(one), 1), np.append(srgb(two), 1)
    if kind == "HAZARD":
        k = np.clip(np.abs((x + y) % 128 - 64) - 32 + .5, 0, 1)
    elif kind == "CHECK":
        k = ((x // 64 + y // 64) % 2)
    elif kind == "DOUBLE":
        k = np.zeros_like(x)
        B = A * (1, 1, 1, 0)
        k[(y >= 60) & (y < 96)] = 1
        A2 = np.where((y >= 96)[..., None], np.append(srgb(two), 1), A)
        return (A2 * (1 - k[..., None]) + B * k[..., None]).astype("f4")
    else:
        k = np.zeros_like(x)
    return (A * (1 - k[..., None]) + B * k[..., None]).astype("f4")


# ---------------------------------------------------------------- showing it
_faces = {}                                                  # {part: (corners, normals, may be painted)} of the shown model
_lock = False


def faces(o):
    k = o.name, o.data.as_pointer()
    if k not in _faces:
        me = o.data
        n = len(me.polygons)
        co, vi = np.empty(len(me.vertices) * 3, "f4"), np.empty(n * 3, "i4")
        no, mi = np.empty(n * 3, "f4"), np.empty(n, "i4")
        me.vertices.foreach_get("co", co)
        me.loops.foreach_get("vertex_index", vi)
        me.polygons.foreach_get("normal", no)
        me.polygons.foreach_get("material_index", mi)
        ok = np.array([bool(m and m.get("ddm")) for m in me.materials] or [False])
        _faces[k] = co.reshape(-1, 3)[vi].reshape(-1, 3, 3), no.reshape(-1, 3), ok[np.clip(mi, 0, len(ok) - 1)]
    return _faces[k]


def frame_of(o, side):
    """(right, up, outwards, left edge, width, lower edge, height) of one side of a part."""
    T = faces(o)[0].reshape(-1, 3)
    r, u, n = (np.array(x, "f4") for x in SIDES[side])
    a, b = T @ r, T @ u
    return r, u, n, float(a.min()), float(a.max() - a.min()), float(b.min()), float(b.max() - b.min())


def high(k):
    """Width to height of a sticker's picture."""
    w, h = k.image.size if k.image else (1, 1)
    return h / max(1, w)


def cut(P, a, b):
    """A polygon [(x, y, z, u, v)] cut at the picture's edges."""
    for i, s, e in ((3, 1, 0), (3, -1, 1), (4, 1, 0), (4, -1, 1)):
        out = []
        for j, q in enumerate(P):
            p = P[j - 1]
            d0, d1 = (p[i] - e) * s, (q[i] - e) * s
            if (d0 >= 0) != (d1 >= 0):
                t = d0 / (d0 - d1)
                out.append(p + (q - p) * t)
            if d1 >= 0:
                out.append(q)
        P = out
        if len(P) < 3:
            return []
    return P


def print_on(o, side, u, v, width, tall):
    """The surface a sticker covers: [corners of a polygon as (x, y, z, u, v)]. It goes through the part and lands on everything that faces that side."""
    T, N, paint = faces(o)
    r, up, n, a0, aw, b0, bh = frame_of(o, side)
    h = width * tall
    ca, cb = a0 + u * aw, b0 + (1 - v) * bh
    U, V = ((T @ r) - (ca - width / 2)) / width, ((T @ up) - (cb - h / 2)) / h
    ok = paint & (N @ n > .2) & (U.max(1) > 0) & (U.min(1) < 1) & (V.max(1) > 0) & (V.min(1) < 1)
    T, N, U, V = T[ok] + N[ok][:, None] * .004, N[ok], U[ok], V[ok]
    Q = np.concatenate([T, U[..., None], V[..., None]], 2)
    whole = (U.min(1) >= 0) & (U.max(1) <= 1) & (V.min(1) >= 0) & (V.max(1) <= 1)
    return list(Q[whole]) + [np.array(P) for P in (cut(list(q), 0, 1) for q in Q[~whole]) if P]


def paint_at(o, side, width, tall, others=()):
    """(u, v) of a spot on this side where the whole picture lies on paint, the nearest to the middle and not on another sticker."""
    T, N, paint = faces(o)
    r, up, n, a0, aw, b0, bh = frame_of(o, side)
    ok = paint & (N @ n > .7)
    if not ok.any() or aw < .01 or bh < .01:
        return .5, .5
    T = T[ok]
    area = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1) / 2
    best = (-1, .5, .5)
    for u in np.linspace(.08, .92, 15):
        for v in np.linspace(.08, .92, 13):
            U, V = ((T @ r) - (a0 + u * aw)) / (width / 2), ((T @ up) - (b0 + (1 - v) * bh)) / (width * tall / 2)
            hit = (U.max(1) > -1) & (U.min(1) < 1) & (V.max(1) > -1) & (V.min(1) < 1)
            du, dv = np.minimum(U.max(1), 1) - np.maximum(U.min(1), -1), np.minimum(V.max(1), 1) - np.maximum(V.min(1), -1)
            got = min(1.0, float(np.minimum(du * dv / 8, area / (width * width * tall))[hit].sum())) - .15 * (abs(u - .5) + abs(v - .5))
            got -= .4 * any(abs(u - q.u) * aw < (width + q.width) / 2 and abs(v - q.v) * bh < (width * tall + q.width * high(q)) / 2 for q in others)
            if got > best[0]:
                best = got, float(u), float(v)
    return best[1:]


def places(k):
    """[(side, u)] of a sticker; with the other side it is two."""
    return [(k.side, k.u)] + ([(OTHER[k.side], 1 - k.u)] if k.both and k.side in OTHER else [])


def sticker_material(im):
    n = "Sticker %s" % im.name
    m = bpy.data.materials.get(n[:63])
    if m is None:
        m = bpy.data.materials.new(n[:63])
        m.use_nodes = True
        t = m.node_tree.nodes.new("ShaderNodeTexImage")
        b = build.bsdf(m)
        m.node_tree.links.new(t.outputs["Color"], b.inputs["Base Color"])
        m.node_tree.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
        m.node_tree.nodes.active = t
    t = next(x for x in m.node_tree.nodes if x.type == "TEX_IMAGE")
    t.image = im
    return m


def current(scene):
    s = scene.ddm
    return s.liveries[min(s.livery, len(s.liveries) - 1)] if len(s.liveries) else None


def show(scene, only=None):
    """Paints the shown vehicle like the picked livery. only: just this sticker moved."""
    global _lock
    if _lock:
        return
    _lock = True
    try:
        L = current(scene)
        if only is None:
            for m in {m for o in shown(scene) for m in o.data.materials if m}:
                k = m.get("ddm", "")
                rgb, rough, metal = tuple(m.get("rgb", (.5, .5, .5))), m.get("rough", .5), m.get("metal", 0)
                if L and k and getattr(L, k + "_on"):
                    rgb, rough, metal = tuple(getattr(L, k)), getattr(L, k + "_rough"), getattr(L, k + "_metal")
                b = build.bsdf(m)
                if b:
                    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = (*rgb, 1), rough, metal
                m.diffuse_color, m.roughness, m.metallic = (*rgb, m.diffuse_color[3]), rough, metal
        old = {o.name: o for o in scene.objects if o.ddm.role == "STICKER"}
        want = [(i, j, k, side, u) for i, k in enumerate(L.stickers if L else ()) if k.image for j, (side, u) in enumerate(places(k))]
        have = set()
        for i, j, k, side, u in want:
            n = "Sticker %d%s" % (i + 1, " other side" if j else "")
            o = next((q for q in old.values() if q.ddm.index == i and bool(q.ddm.twin) == bool(j)), None)
            if only is not None and i != only and o is not None:
                have.add(o.name)
                continue
            host = part(scene, k.part)
            P = print_on(host, side, u, k.v, k.width, high(k)) if host and k.width else []
            me = bpy.data.meshes.new(n)
            if P:
                C = np.concatenate(P).astype("f4")
                at, F = 0, []
                for p in P:
                    F.append(range(at, at + len(p)))
                    at += len(p)
                me.from_pydata(C[:, :3].tolist(), [], F)
                uv = me.uv_layers.new(name="UVMap")
                uv.data.foreach_set("uv", C[:, 3:].reshape(-1))
            me.materials.append(sticker_material(k.image))
            if o is None:
                o = bpy.data.objects.new(n, me)
                scene.collection.objects.link(o)
                o.ddm.role, o.ddm.index, o.ddm.twin = "STICKER", i, bool(j)
                o.lock_location = o.lock_rotation = o.lock_scale = (True, True, True)
            else:
                was, o.data = o.data, me
                bpy.data.meshes.remove(was)
            if host:
                o.matrix_world = host.matrix_world
            have.add(o.name)
        for n, o in old.items():
            if n not in have:
                me = o.data
                bpy.data.objects.remove(o, do_unlink=True)
                bpy.data.meshes.remove(me)
    finally:
        _lock = False


def spots(scene):
    """[([middle of the sticker], text, number, object)] for the labels."""
    out = []
    L = current(scene)
    for o in scene.objects:
        if o.ddm.role == "STICKER" and L and o.ddm.index < len(L.stickers) and len(o.data.vertices):
            k, host = L.stickers[o.ddm.index], part(scene, L.stickers[o.ddm.index].part)
            if host is None:
                continue
            side, u = places(k)[min(int(o.ddm.twin), len(places(k)) - 1)]
            r, up, n, a0, aw, b0, bh = frame_of(host, side)
            T = faces(host)[0].reshape(-1, 3)
            p = r * (a0 + u * aw) + up * (b0 + (1 - k.v) * bh) + n * float((T @ n).max())
            out.append(([host.matrix_world @ Vector(p.tolist())], "Sticker %d: %s, %s" % (o.ddm.index + 1, k.image.name if k.image else "?", side), o.ddm.index, o))
    return out


def land(scene, k, o, at, n):
    """Puts a sticker where the model was clicked. Returns what is wrong, or ''."""
    if o.ddm.role != "SHOWN":
        return "Click the vehicle"
    M = o.matrix_world
    m = (M.to_3x3().transposed() @ n).normalized()
    side = max(SIDES, key=lambda q: m.dot(Vector(SIDES[q][2])))
    if m.dot(Vector(SIDES[side][2])) < .35:
        return "Nothing can be printed from below"
    p = np.array(M.inverted() @ at, "f4")
    r, up, _, a0, aw, b0, bh = frame_of(o, side)
    global _lock
    _lock = True
    try:
        k.part, k.side = o.ddm.part, side
        k.u, k.v = min(1, max(0, (float(p @ r) - a0) / max(aw, 1e-6))), min(1, max(0, 1 - (float(p @ up) - b0) / max(bh, 1e-6)))
    finally:
        _lock = False
    return ""


# ---------------------------------------------------------------- checks
def count(L):
    return sum(len(places(k)) for k in L.stickers)


def machines(L):
    if L.every:
        return ["*"]
    return list(dict.fromkeys(x for x in re.split(r"[\s,;]+", L.machines.strip()) if x))


def look(scene, P):
    s, out = scene.ddm, []
    stop, warn, tip = ((lambda *a, _k=k, **q: out.append(P(_k, *a, **q))) for k in ("STOP", "WARN", "TIP"))
    if not len(s.liveries):
        stop("There is no paint in this mod yet.", "livery", "Add one")
    if len(s.liveries) > MOST:
        stop("%d paints, the game takes 16 in one mod." % len(s.liveries))
    ids = [L.lid for L in s.liveries]
    for i, L in enumerate(s.liveries):
        n = "\"%s\"" % (L.title or "Paint %d" % (i + 1))
        if not L.title.strip():
            stop("Paint %d has no name." % (i + 1), "titles", "Name it")
        if not re.fullmatch("[a-z0-9_-]{1,20}", L.lid) or ids.count(L.lid) > 1:
            stop("%s needs a short id of its own (1 to 20 small letters, figures, _ or -)." % n, "lids", "Make new ones")
        for t in (L.title, L.text):
            if rules.filter_trap(t):
                stop("The game's word filter would refuse the words of %s: it finds %s." % (n, rules.filter_trap(t)))
        if not (L.body_on or L.trim_on or len(L.stickers)):
            stop("%s changes nothing. Switch on the body or the trim, or add a sticker." % n, "bodyon", "Switch on the body")
        m = machines(L)
        if not m:
            stop("%s isn't made for any machine." % n, "machines", "Use the one you see" if s.shown else "Any machine")
        elif len(m) > 64:
            stop("%s names %d machines, the game takes 64." % (n, len(m)))
        for x in m:
            if x != "*" and not re.fullmatch(r"[a-z0-9_-]{1,40}(/[a-z0-9_-]{1,40})?", x):
                stop("%s: \"%s\" isn't a machine id. It looks like ex20 or my_pack/my_truck." % (n, x[:40]))
        if s.shown and m != ["*"] and s.shown not in m and any("/" in x for x in m):
            warn("%s isn't made for the vehicle you see (%s)." % (n, s.shown), "machines", "Add it")
        if count(L) > PICTURES:
            stop("%s has %d stickers, the game takes 4. One on both sides counts as two." % (n, count(L)))
        for j, k in enumerate(L.stickers):
            w = "Sticker %d of %s" % (j + 1, n)
            if k.image is None:
                stop("%s has no picture." % w, "nosticker", "Take it off", )
                out[-1].target = "%d %d" % (i, j)
            elif not k.image.size[0]:
                stop("The picture of %s can't be read." % w)
            elif not k.part:
                stop("%s isn't on any part yet. Click where it goes." % w)
            elif shown(scene):
                host = part(scene, k.part)
                if host is None:
                    (tip if not s.shown else warn)("%s goes on the part \"%s\", and the vehicle you see has none." % (w, k.part))
                elif not print_on(host, k.side, k.u, k.v, k.width, high(k)):
                    warn("%s hits no paint there. Move it, or make it bigger." % w)
            if k.image and k.image.size[0] and max(k.image.size) > PX:
                tip("The picture \"%s\" is %d x %d. The add-on makes it 1024 at most when it exports." % (k.image.name, *k.image.size))
    if not shown(scene):
        tip("You don't see your paint yet. Show a vehicle in step 1.")
    return out


def fix(scene, what, target):
    s = scene.ddm
    if what == "livery":
        add(scene)
    elif what == "titles":
        for i, L in enumerate(s.liveries):
            L.title = L.title.strip() or "Paint %d" % (i + 1)
    elif what == "lids":
        used = set()
        for L in s.liveries:
            if not re.fullmatch("[a-z0-9_-]{1,20}", L.lid) or L.lid in used:
                L.lid = own_id(L.title, used)
            used.add(L.lid)
    elif what == "bodyon":
        for L in s.liveries:
            if not (L.body_on or L.trim_on or len(L.stickers)):
                L.body_on = True
    elif what == "machines":
        for L in s.liveries:
            m = machines(L)
            if not m and not s.shown:
                L.every = True
            elif m != ["*"] and s.shown and s.shown not in m:
                L.machines = " ".join(m + [s.shown])
    elif what == "nosticker":
        i, j = map(int, target.split())
        s.liveries[i].stickers.remove(j)
    else:
        return None
    show(scene)
    return "Done"


def own_id(title, used):
    a = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:16] or "paint"
    n, i = a, 2
    while n in used:
        n, i = "%s_%d" % (a, i), i + 1
    return n


# ---------------------------------------------------------------- file
def add(scene, like=None):
    """One more paint. Returns it."""
    global _lock
    s = scene.ddm
    used = {L.lid for L in s.liveries}
    _lock = True
    try:
        L = s.liveries.add()
        n = len(s.liveries)
        if like is not None:
            for p in L.bl_rna.properties:
                if not p.is_readonly and p.identifier not in ("rna_type", "name"):
                    setattr(L, p.identifier, getattr(like, p.identifier))
            for k in like.stickers:
                q = L.stickers.add()
                for p in q.bl_rna.properties:
                    if not p.is_readonly and p.identifier not in ("rna_type", "name"):
                        setattr(q, p.identifier, getattr(k, p.identifier))
            L.title = (like.title + " 2")[:40]
        else:
            t, a, b = PAINTS[(n - 1) % len(PAINTS)]
            L.title, L.body, L.trim = t, linear(a), linear(b)
            L.machines, L.every = s.shown, not s.shown
        L.lid = own_id(L.title, used)
        s.livery = n - 1
    finally:
        _lock = False
    return L


def sheet(L, names):
    q = {"id": L.lid, "name": L.title.strip(), "machines": machines(L)}
    if L.text.strip():
        q["description"] = L.text.strip()
    for k in ("body", "trim"):
        if getattr(L, k + "_on"):
            q[k] = {"color": hexed(getattr(L, k)), "roughness": round(getattr(L, k + "_rough"), 3), "metallic": round(getattr(L, k + "_metal"), 3)}
    D = [{"image": names[k.image], "part": k.part, "side": side, "u": round(u, 4), "v": round(k.v, 4), "width_m": round(k.width, 3)} for k in L.stickers for side, u in places(k)]
    if D:
        q["decals"] = D
    return q


def picture(scene):
    """The mod's picture: the painted vehicle, or the colours when no vehicle is shown."""
    O = shown(scene)
    if O:
        return build.picture(None, (512, 512), O + [o for o in scene.objects if o.ddm.role == "STICKER" and len(o.data.vertices)])
    a = np.ones((512, 512, 4), "f4")
    Q = list(scene.ddm.liveries)
    for i, L in enumerate(Q):
        x0, x1 = 512 * i // len(Q), 512 * (i + 1) // len(Q)
        a[:360, x0:x1, :3], a[360:, x0:x1, :3] = srgb(L.body), srgb(L.trim)
    return png(a)


def zip_bytes(scene, man, pic=None):
    names, files = {}, {}
    for L in scene.ddm.liveries:
        for k in L.stickers:
            if k.image and k.image not in names:
                a = re.sub(r"[^a-z0-9_-]+", "_", re.sub(r"(\.\d{3})?(\.png)?$", "", k.image.name.lower())).strip("_")[:50] or "sticker"
                n, i = a, 2
                while n + ".png" in files:
                    n, i = "%s_%d" % (a, i), i + 1
                names[k.image] = n + ".png"
                files[n + ".png"] = file_of(k.image)
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(man, indent=1, ensure_ascii=False))
        for L in scene.ddm.liveries:
            z.writestr("paint/%s.json" % L.lid, json.dumps(sheet(L, names), indent=1, ensure_ascii=False))
        for n, d in files.items():
            z.writestr("paint/" + n, d)
        if pic:
            z.writestr("preview.png", pic)
    return f.getvalue()


def read(scene, z, pre, names):
    """Fills an empty scene from the paint files of a mod. Returns things worth telling."""
    global _lock
    s, pics, say = scene.ddm, {}, []
    _lock = True
    try:
        for n in sorted(n for n in names if re.fullmatch(r"paint/[^/]+\.json", n))[:MOST]:
            q = json.loads(z.read(pre + n).decode("utf-8-sig"))
            L = s.liveries.add()
            L.title, L.lid, L.text = str(q.get("name", ""))[:40], str(q.get("id", ""))[:20], str(q.get("description", ""))[:400]
            m = [str(x) for x in q.get("machines", [])]
            L.every, L.machines = "*" in m, " ".join(x for x in m if x != "*")
            for k in ("body", "trim"):
                c = q.get(k)
                setattr(L, k + "_on", bool(c))
                if c:
                    setattr(L, k, linear(c["color"]))
                    setattr(L, k + "_rough", float(c.get("roughness", .45)))
                    setattr(L, k + "_metal", float(c.get("metallic", 0)))
            for d in q.get("decals", [])[:8]:
                k = L.stickers.add()
                f = "paint/" + str(d["image"])
                if f not in pics:
                    if f not in names:
                        say.append("The picture %s is missing in the mod." % f)
                        continue
                    pics[f] = load_bytes(str(d["image"])[:-4], z.read(pre + f))
                k.image, k.part, k.side = pics[f], str(d["part"])[:60], d["side"] if d.get("side") in SIDES else "left"
                k.u, k.v, k.width = float(d.get("u", .5)), float(d.get("v", .5)), float(d["width_m"])
    finally:
        _lock = False
    if not len(s.liveries):
        raise importer.ModError("There is no paint in this mod")
    s.livery = 0
    return say


def find(scene, near):
    """The vehicle a paint is made for, if its mod is at hand: (file) or ''."""
    for L in scene.ddm.liveries:
        for x in machines(L):
            if "/" in x:
                for d in dict.fromkeys((near, ops.mods_folder(bpy.context))):
                    f = os.path.join(d, x.split("/")[0] + ".zip") if d else ""
                    if f and os.path.isfile(f):
                        return f
    return ""


# ---------------------------------------------------------------- buttons
class Painting(ops.Base):
    @classmethod
    def poll(cls, context):
        return super().poll(context) and context.scene.ddm.active and context.scene.ddm.mod == "PAINT"


def colours_on(context):
    """Solid view with pictures, so the stickers show."""
    for a in context.screen.areas if context.screen else []:
        if a.type == "VIEW_3D" and a.spaces.active.shading.type == "SOLID":
            a.spaces.active.shading.color_type = "TEXTURE"


class DDM_OT_paint_new(ops.Base, bpy.types.Operator):
    """Starts a paint mod: new colours and stickers for a vehicle. It comes in a scene of its own"""
    bl_idname = "ddm.paint_new"
    bl_label = "New paint mod"
    source: EnumProperty(items=[("SCENE", "This vehicle", "The vehicle in this scene"), ("READY", "Any machine", "Shown on a ready truck")], default="READY", options={"HIDDEN"})

    def execute(self, context):
        old = context.scene
        sc = bpy.data.scenes.new("Paint mod")
        sc.unit_settings.system = "METRIC"
        s = sc.ddm
        s.active, s.mod, s.author = True, "PAINT", old.ddm.author
        if context.window:
            context.window.scene = sc
        try:
            load(sc, self.source, old.name if self.source == "SCENE" else "TIPPER")
        except (ValueError, importer.ModError) as e:
            if context.window:
                context.window.scene = old
            bpy.data.scenes.remove(sc)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        s.name = (s.shown_name + " Paint" if s.shown else "My Paint")[:60]
        s.text = "New colours%s." % (" for the " + s.shown_name if s.shown else "")
        add(sc)
        s.step = "PAINTS"
        done(context)
        return {"FINISHED"}


def done(context):
    sc = context.scene
    show(sc)
    ops.refresh(sc)
    ops.look_at(context)
    colours_on(context)
    view.tidy(context)


class DDM_OT_paint_show(Painting, bpy.types.Operator):
    """Shows your paint on another vehicle"""
    bl_idname = "ddm.paint_show"
    bl_label = "Show it on a vehicle"
    source: StringProperty(options={"HIDDEN"})
    value: StringProperty(options={"HIDDEN"})
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.zip", options={"HIDDEN"})

    def invoke(self, context, event):
        if self.source != "ZIP":
            return self.execute(context)
        m = ops.mods_folder(context)
        self.filepath = os.path.join(m, "") if m else ""
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        sc = context.scene
        was = sc.ddm.shown
        try:
            load(sc, self.source, self.filepath if self.source == "ZIP" else self.value)
        except (ValueError, importer.ModError, KeyError) as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        new = sc.ddm.shown
        if new and not was:                                  # started on a stand-in: now it is for this one
            for L in sc.ddm.liveries:
                if not L.every and not L.machines.strip():
                    L.machines = new
        done(context)
        return {"FINISHED"}


class DDM_OT_paint_edit(Painting, bpy.types.Operator):
    """Picks, adds, copies or removes a paint"""
    bl_idname = "ddm.paint_edit"
    bl_label = "Paints"
    what: StringProperty(options={"HIDDEN"})
    index: IntProperty(options={"HIDDEN"})

    def execute(self, context):
        sc, s = context.scene, context.scene.ddm
        if self.what in ("ADD", "COPY"):
            if len(s.liveries) >= MOST:
                self.report({"WARNING"}, "One mod holds 16 paints")
                return {"CANCELLED"}
            add(sc, current(sc) if self.what == "COPY" else None)
        elif self.what == "REMOVE" and len(s.liveries):
            s.liveries.remove(s.livery)
            s.livery = max(0, s.livery - 1)
        elif self.what == "READY":
            L = current(sc)
            t, a, b = PAINTS[self.index]
            L.body, L.trim, L.body_on, L.trim_on = linear(a), linear(b), True, True
        elif self.what == "PICK":
            s.livery = self.index
        elif self.what == "FOR":                             # on or off for this machine
            L, x = current(sc), GAME[self.index][0] if self.index >= 0 else s.shown
            m = [q for q in machines(L) if q != "*"]
            L.every, L.machines = False, " ".join([q for q in m if q != x] if x in m else m + [x])
        show(sc)
        ops.refresh(sc)
        return {"FINISHED"}


class DDM_OT_sticker(Painting, bpy.types.Operator):
    """Adds a sticker and lets you click where it goes"""
    bl_idname = "ddm.sticker"
    bl_label = "Add a sticker"
    kind: StringProperty(options={"HIDDEN"})
    text: StringProperty(name="Text", default="07", maxlen=24)
    one: FloatVectorProperty(name="Colour", subtype="COLOR", size=3, min=0, max=1, default=(.80, .36, .01))
    two: FloatVectorProperty(name="Second colour", subtype="COLOR", size=3, min=0, max=1, default=(.012, .012, .013))
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.png;*.jpg;*.jpeg;*.webp;*.tga;*.tif;*.tiff", options={"HIDDEN"})

    def invoke(self, context, event):
        L = current(context.scene)
        if L is None or count(L) >= PICTURES:
            self.report({"WARNING"}, "A paint holds 4 stickers. One on both sides counts as two")
            return {"CANCELLED"}
        if self.kind == "FILE":
            context.window_manager.fileselect_add(self)
            return {"RUNNING_MODAL"}
        return context.window_manager.invoke_props_dialog(self, width=300, title=dict(READY)[self.kind], confirm_text="Add it")

    def draw(self, context):
        if self.kind != "FILE":
            c = self.layout.column()
            c.use_property_split = True
            if self.kind == "TEXT":
                c.prop(self, "text")
            c.prop(self, "one")
            if self.kind != "STRIPE":
                c.prop(self, "two", text="Outline" if self.kind == "TEXT" else "Second colour")

    def execute(self, context):
        sc = context.scene
        L = current(sc)
        if L is None or count(L) >= PICTURES:
            self.report({"WARNING"}, "A paint holds 4 stickers. One on both sides counts as two")
            return {"CANCELLED"}
        try:
            if self.kind == "FILE":
                im = bpy.data.images.load(bpy.path.abspath(self.filepath), check_existing=False)
                im.name = os.path.splitext(os.path.basename(self.filepath))[0]
                if not im.size[0]:
                    raise ValueError("This picture can't be read")
                im.pack()
            else:
                im = load_bytes("sticker_" + re.sub(r"[^a-z0-9]+", "_", (self.text if self.kind == "TEXT" else self.kind).lower()).strip("_"), png(ready(self.kind, self.one, self.two, self.text)))
        except (ValueError, RuntimeError, importer.ModError) as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        O = shown(sc)
        k = L.stickers.add()
        k.image = im
        k.width = 1.0 if self.kind in ("TEXT", "FILE") else 2.4
        if O:                                                # first on the biggest side, so it is seen at once
            o = max(O, key=lambda q: q.dimensions.x * q.dimensions.z)
            k.part = o.ddm.part
            k.u, k.v = paint_at(o, k.side, k.width, high(k), [q for q in list(L.stickers)[:-1] if q.part == k.part and q.side == k.side])
        L.sticker = len(L.stickers) - 1
        sc.ddm.step = "STICKERS"
        show(sc)
        ops.refresh(sc)
        if O and not bpy.app.background:
            bpy.ops.ddm.sticker_place("INVOKE_DEFAULT")
        return {"FINISHED"}


class DDM_OT_sticker_edit(Painting, bpy.types.Operator):
    """Picks or removes a sticker"""
    bl_idname = "ddm.sticker_edit"
    bl_label = "Stickers"
    what: StringProperty(options={"HIDDEN"})
    index: IntProperty(options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        L = current(sc)
        if L is None or self.index >= len(L.stickers):
            return {"CANCELLED"}
        if self.what == "REMOVE":
            L.stickers.remove(self.index)
            L.sticker = max(0, min(L.sticker, len(L.stickers) - 1))
        else:
            L.sticker = self.index
            ops.only(context, [o for o in sc.objects if o.ddm.role == "STICKER" and o.ddm.index == self.index])
        show(sc)
        ops.refresh(sc)
        return {"FINISHED"}


class DDM_OT_sticker_place(Painting, bpy.types.Operator):
    """The sticker follows the mouse over the vehicle. Click to leave it there. The mouse wheel with Ctrl makes it bigger or smaller, Esc puts it back"""
    bl_idname = "ddm.sticker_place"
    bl_label = "Move it with the mouse"
    index: IntProperty(default=-1, options={"HIDDEN"})

    def invoke(self, context, event):
        sc = context.scene
        L = current(sc)
        if L is None or not len(L.stickers) or not shown(sc):
            self.report({"WARNING"}, "Show a vehicle first" if L and len(L.stickers) else "Add a sticker first")
            return {"CANCELLED"}
        if self.index >= 0:
            L.sticker = min(self.index, len(L.stickers) - 1)
        self.k = min(L.sticker, len(L.stickers) - 1)
        q = L.stickers[self.k]
        self.old, self.scene = (q.part, q.side, q.u, q.v, q.width), sc
        make.hint = "Click where the sticker goes. Ctrl + wheel: bigger or smaller"
        context.window.cursor_modal_set("CROSSHAIR")
        context.window_manager.modal_handler_add(self)
        view.redraw()
        return {"RUNNING_MODAL"}

    def stop(self, context):
        make.hint = ""
        context.window.cursor_modal_restore()
        view.redraw()

    def cancel(self, context):
        self.stop(context)

    def modal(self, context, event):
        if context.scene is not self.scene:
            self.stop(context)
            return {"CANCELLED"}
        L = current(self.scene)
        q = L.stickers[self.k]
        if event.type in ("ESC", "RIGHTMOUSE") and event.value == "PRESS":
            q.part, q.side, q.u, q.v, q.width = self.old
            show(self.scene)
            self.stop(context)
            return {"CANCELLED"}
        if event.ctrl and event.type in ("WHEELUPMOUSE", "WHEELDOWNMOUSE"):
            q.width = min(10, max(.05, q.width * (1.08 if event.type == "WHEELUPMOUSE" else 1 / 1.08)))
            return {"RUNNING_MODAL"}
        if event.type == "MOUSEMOVE" or event.type == "LEFTMOUSE" and event.value == "PRESS":
            h = make.ray(context, event, ("STICKER",))
            bad = "Over the vehicle, please" if h is None else land(self.scene, q, h[2], h[0], h[1])
            if not bad:
                show(self.scene, self.k)
                if not any(len(x.data.polygons) for x in self.scene.objects if x.ddm.role == "STICKER" and x.ddm.index == self.k):
                    bad = "No paint here. The game prints only on painted parts"
            make.hint = bad or "Click where the sticker goes. Ctrl + wheel: bigger or smaller"
            if event.type == "LEFTMOUSE" and not bad:
                self.stop(context)
                ops.refresh(self.scene)
                return {"FINISHED"}
            view.redraw()
            return {"RUNNING_MODAL"}
        return {"PASS_THROUGH"} if event.type in ("MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "INBETWEEN_MOUSEMOVE", "TIMER", "TRACKPADPAN", "TRACKPADZOOM") or event.type.startswith("NUMPAD") else {"RUNNING_MODAL"}


class DDM_MT_paint_on(bpy.types.Menu):
    bl_label = "Show it on ..."

    def draw(self, context):
        l = self.layout
        for c in [c for c in bpy.data.scenes if c.ddm.active and c.ddm.mod == "VEHICLE" and not c.ddm.playtest]:
            q = l.operator("ddm.paint_show", text=c.ddm.name, icon="AUTO")
            q.source, q.value = "SCENE", c.name
        l.operator_context = "INVOKE_DEFAULT"
        l.operator("ddm.paint_show", text="A mod zip ...", icon="FILE_FOLDER").source = "ZIP"
        l.separator()
        for k, n, t in ops.READY:
            q = l.operator("ddm.paint_show", text=n, icon="LINKED" if t else "AUTO")
            q.source, q.value = "READY", k


classes = (DDM_OT_paint_new, DDM_OT_paint_show, DDM_OT_paint_edit, DDM_OT_sticker, DDM_OT_sticker_edit, DDM_OT_sticker_place, DDM_MT_paint_on)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
