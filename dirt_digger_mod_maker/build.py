# SPDX-License-Identifier: GPL-3.0-or-later
"""Turns the vehicle in the scene into what the game reads: one merged mesh per part, collision blocks, places, spec sheet, manifest, zip."""
import base64
import io
import json
import math
import os
import re
import tempfile
import zipfile

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import belt, engine, glb, kit9, moving, rules
from .model import AX, Vehicle, apply, column, extra, middle, safe, v_owner, wheel_centre

SWAP = Matrix(((0, 1, 0, 0), (0, 0, 1, 0), (1, 0, 0, 0), (0, 0, 0, 1)))           # x forward, y left, z up  ->  the file's axes
SWAP3 = np.array([[0, 1, 0], [0, 0, 1], [1, 0, 0]], "f4")


# ---------------------------------------------------------------- colours
def bsdf(mat):
    if mat is None or mat.node_tree is None:
        return None
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def colour(mat):
    """(name, rgb, metallic, roughness, has a picture) of a material, as the game will see it."""
    if mat is None:
        return "Plain grey", (.5, .5, .5), 0.0, .6, False
    b = bsdf(mat)
    if b is None:
        return mat.name, tuple(mat.diffuse_color[:3]), mat.metallic, mat.roughness, False
    c = b.inputs["Base Color"]
    rgb, pic = tuple(c.default_value[:3]), c.is_linked
    v = tuple(mat.diffuse_color[:3])
    if pic or (all(abs(x - .8) < 1e-3 for x in rgb) and any(abs(x - .8) > 1e-3 for x in v)):
        rgb = v
    return mat.name, rgb, b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value, pic


def make_material(name, rgb, metallic=None, rough=None):
    m = bpy.data.materials.get(name)
    if m is not None and all(abs(a - b) < 2e-3 for a, b in zip(colour(m)[1], rgb)):
        return m
    m = bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    if metallic is None:
        metallic = {"Steel": .8, "Chrome": 1.0, "Dark steel": .5, "Silver": .3}.get(name, 0.0)
    k = rules.finish(name)[0]
    if metallic is None and k in ("MIRROR", "CHROME"):
        metallic = 1.0 if k == "CHROME" else .99
    if rough is None and k in ("MIRROR", "GLASS", "LENS", "CHROME", "RUBBER"):
        rough = {"MIRROR": .02, "GLASS": .05, "LENS": .15, "CHROME": .12, "RUBBER": .9}[k]
    if rough is None:
        rough = {"Chrome": .12, "Rubber": .9, "Wood": .8, "Steel": .4, "Seat": .85}.get(name, .45)
    b = bsdf(m)
    if b is not None:
        b.inputs["Base Color"].default_value = (*rgb, 1)
        b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = metallic, rough
    m.diffuse_color, m.metallic, m.roughness = (*rgb, .38 if k == "GLASS" else 1), metallic, rough
    if k == "GLASS" and b is not None:                       # see-through here too, like in the game
        b.inputs["Alpha"].default_value = .38
        if hasattr(m, "surface_render_method"):
            m.surface_render_method = "BLENDED"
    return m


# ---------------------------------------------------------------- shapes
class Shape:
    """Triangles of one part in its own space: pos (n,3), nor (n,3), tri (m,3), mat (m,) index into colours."""
    def __init__(self):
        self.pos, self.nor, self.tri, self.mat, self.colours = [], [], [], [], []
        self.uvs = []                                        # one (n,2) per add(), or None: only filled when the pictures wrap by the model's UV map
        self.n = 0

    def add(self, pos, nor, tri, mat, colours, uv=None):
        remap = []
        for c in colours:
            key = tuple(c[:4])
            if key not in self.colours:
                self.colours.append(key)
            remap.append(self.colours.index(key))
        self.pos.append(pos)
        self.nor.append(nor)
        self.uvs.append(uv)
        self.tri.append(tri + self.n)
        self.mat.append(np.array(remap, "i4")[np.clip(mat, 0, len(remap) - 1)])
        self.n += len(pos)

    def done(self):
        self.uv = None
        if self.pos:
            if any(u is not None for u in self.uvs):
                self.uv = np.concatenate([u if u is not None else np.zeros((len(p), 2), "f4") for u, p in zip(self.uvs, self.pos)])
            self.pos, self.nor, self.tri, self.mat = (np.concatenate(x) for x in (self.pos, self.nor, self.tri, self.mat))
        else:
            self.pos, self.nor, self.tri, self.mat = np.zeros((0, 3), "f4"), np.zeros((0, 3), "f4"), np.zeros((0, 3), "i8"), np.zeros(0, "i4")
        used = sorted(set(self.mat.tolist()))
        self.colours = [self.colours[i] for i in used]
        self.mat = np.searchsorted(np.array(used or [0]), self.mat)
        return self

    def squeeze(self, most=rules.MAX_COLOURS):
        """Merges the two nearest colours until there are few enough."""
        while len(self.colours) > most:
            n = len(self.colours)
            _, i, j = min((sum((a - b) ** 2 for a, b in zip(self.colours[i][1], self.colours[j][1])) + (9 if rules.finish(self.colours[i][0])[0] != rules.finish(self.colours[j][0])[0] else 0), i, j) for i in range(n) for j in range(i + 1, n))
            if (self.mat == i).sum() < (self.mat == j).sum():
                i, j = j, i
            self.mat[self.mat == j] = i
            self.mat[self.mat > j] -= 1
            del self.colours[j]
        return self


WANT_UV = False                                            # set by compile_scene: the machine's pictures wrap by the UV map


def read_object(o, dg, to_local, shape):
    e = o.evaluated_get(dg)
    try:
        m = e.to_mesh()
    except RuntimeError:
        return
    if m is None or not len(m.polygons):
        e.to_mesh_clear()
        return
    m.calc_loop_triangles()
    nl, nt = len(m.loops), len(m.loop_triangles)
    co = np.empty(len(m.vertices) * 3, "f4")
    m.vertices.foreach_get("co", co)
    vi = np.empty(nl, "i4")
    m.loops.foreach_get("vertex_index", vi)
    no = np.empty(nl * 3, "f4")
    m.corner_normals.foreach_get("vector", no)
    tl, tm = np.empty(nt * 3, "i4"), np.empty(nt, "i4")
    m.loop_triangles.foreach_get("loops", tl)
    m.loop_triangles.foreach_get("material_index", tm)
    uv = None
    if WANT_UV and len(m.uv_layers):
        uv = np.empty(nl * 2, "f4")
        m.uv_layers[0].uv.foreach_get("vector", uv)
        uv = uv.reshape(-1, 2)
    cols = [colour(s.material) for s in o.material_slots] or [colour(None)]
    e.to_mesh_clear()
    M = to_local @ o.matrix_world
    co = apply(M, co.reshape(-1, 3))
    N = np.array(M.to_3x3().inverted_safe().transposed(), "f4")
    no = no.reshape(-1, 3) @ N.T
    no /= np.maximum(np.linalg.norm(no, axis=1, keepdims=True), 1e-9)
    tri = tl.reshape(-1, 3)
    if M.to_3x3().determinant() < 0:
        tri = tri[:, ::-1]
    # corners that share place and normal become one point
    key = np.concatenate([np.round(no * 200).astype("i4"), vi[:, None]] + ([np.round(uv * 4096).astype("i4")] if uv is not None else []), 1)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    shape.add(co[vi[first]], no[first], inv[tri].astype("i8"), tm, cols, uv[first] * np.array([1, -1], "f4") + np.array([0, 1], "f4") if uv is not None else None)      # glTF has v running down


def part_matrix(v, o):
    """Where a part's own zero point lies: the hinge for parts that turn, the hub for wheels, the ground for the frame."""
    if o is v.frame:
        return Matrix.Identity(4)
    h = v.hinge(o)
    if h is not None:
        return Matrix.Translation(h.matrix_world.translation)
    q = o.matrix_world.to_3x3()
    q = q.to_quaternion().to_matrix().to_4x4() if q.determinant() > 0 else Matrix.Identity(4)
    if o.ddm.role == "STEERWHEEL":                           # its own up runs along the column
        c, n = column(o)
        n = -n if o.ddm.away else n
        return Matrix.Translation(c) @ (q.to_3x3() @ Vector((0, 0, 1))).rotation_difference(n).to_matrix().to_4x4() @ q
    if o.ddm.role in ("WHEEL", "TRACKWHEEL"):
        return Matrix.Translation(wheel_centre(o)) @ q
    if o.ddm.role == "TRACKLINK":                            # the game lays it: its place in the model says nothing
        return Matrix.Identity(4)
    return Matrix.Translation(o.matrix_world.translation) @ q


# ---------------------------------------------------------------- collision
def hull(pts, most=32):
    """Convex block (points, triangles) round some points, kept simple: only the outermost points in a set of directions."""
    pts = np.asarray(pts, "f4")
    if len(pts) > most:
        d = np.array([(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if (x, y, z) != (0, 0, 0)], "f4")
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        pts = pts[sorted(set((pts @ d.T).argmax(0).tolist()))]
    ext = pts.max(0) - pts.min(0)
    if len(pts) < 4 or ext.min() < .004:                     # flat: give it some body
        c, e = (pts.max(0) + pts.min(0)) / 2, np.maximum(ext, .02) / 2
        pts = np.array([c + e * np.array(s) for s in ((x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1))], "f4")
    bm = bmesh.new()
    for p in pts:
        bm.verts.new(p)
    r = bmesh.ops.convex_hull(bm, input=bm.verts[:])
    inner = {g for g in r["geom_interior"] + r["geom_unused"] if isinstance(g, bmesh.types.BMVert)}
    if inner:
        bmesh.ops.delete(bm, geom=list(inner), context="VERTS")
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.verts.index_update()
    P = np.array([tuple(x.co) for x in bm.verts], "f4")
    T = np.array([[x.index for x in f.verts] for f in bm.faces], "i8").reshape(-1, 3)
    bm.free()
    return P, T


def block(x0, x1, y0, y1, z0, z1):
    return np.array([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], "f4")


def track_blocks(v):
    """A block for the room of each moving track, clear of the ground. The tracks are no part of the frame, so its own blocks don't have them."""
    s = v.s
    if s.kind != "tracked" or not v.role("TRACKLINK") or not (s.trk_xe and s.trk_re and s.trk_width):
        return []
    x0, z0 = belt.middle(v)
    r, h = s.trk_re, s.trk_width / 2
    side = [(x0 + a * (s.trk_xe + r * k), z0 + z * r) for a in (-1, 1) for k, z in ((.75, .3), (1, .8), (1, 1.25), (.75, 1.85))]
    return [np.array([(x, y + e, z) for x, z in side for e in (-h, h)], "f4") for y in (s.trk_yc, -s.trk_yc)]


def auto_blocks(v, o):
    """World-space point sets, one per solid block, for a part without shapes of its own."""
    return _auto(v, o) + (track_blocks(v) if o is v.frame else [])


def _auto(v, o):
    P = v.points(o)
    if not len(P):
        return []
    b = v.load_box()
    cut = None
    if b and b[4] is o:                                      # a bed: floor, walls and front as separate blocks, so dirt and buckets fit in
        (x0, y, z0), l, w, h = b[0], b[1], b[2], b[3]
        x1, y0, y1 = x0 + l, y - w / 2, y + w / 2
        t = .06
        if o is v.frame:                                     # a fixed bed: its blocks, and slices of everything else
            Q = v.points(v.bed()) if v.bed() is not o else P
            T = v.corners(o)
            inside = (T[:, :, 0].min(1) > x0 - .15) & (T[:, :, 0].max(1) < x1 + .15) & (T[:, :, 2].min(1) > z0 - .25)
            cut, P = T[~inside], Q if v.bed() is not o or not inside.any() else T[inside].reshape(-1, 3)
        lo, hi = P.min(0), P.max(0)
        ya, yb, xb = min(lo[1], y0 - t), max(hi[1], y1 + t), max(hi[0], x1 + t)
        low = max(lo[2], z0 - .25)
        out = [block(x0, xb, ya, yb, low, z0)]
        for a, c in ((ya, y0), (y1, yb)):
            out.append(block(x0, xb, a, c, z0 - .05, z0 + h))
        out.append(block(x1, xb, ya, yb, z0 - .05, z0 + h))
        if cut is None or not len(cut):
            return out
        P = cut.reshape(-1, 3)
    if (o is v.frame or v.s.kind == "tracked" and o is belt.turntable(v)) and (len(P) > 60 or cut is not None):    # the frame, or the upper body of a tracked machine: slices from back to front
        lo, hi = P[:, 0].min(), P[:, 0].max()
        n = max(1, min(10, int(round((hi - lo) / .8))))
        e = np.linspace(lo, hi, n + 1)
        if cut is None:
            out = []
        else:                                                # no slice may reach from beside the bed into it
            e = np.array(sorted({float(lo), float(hi)} | {x for x in (x0, xb) if lo + .05 < x < hi - .05} | {float(x) for x in e[1:-1] if min(abs(x - x0), abs(x - xb)) > .3}))
        T = v.corners(o) if cut is None else cut                                     # whole triangles, so long beams with points only at their ends count in every slice
        for a, c in zip(e, e[1:]):
            S = T[(T[:, :, 0].max(1) > a + .01) & (T[:, :, 0].min(1) < c - .01)]
            if not len(S):
                continue
            S = S.reshape(-1, 3).copy()
            S[:, 0] = np.clip(S[:, 0], a, c)
            if cut is not None and a < xb - .01 and c > x0 + .01:
                S[:, 2] = np.minimum(S[:, 2], z0 - .01)
            out.append(S)
        return out
    return [P]


def own_shapes(v, o):
    return [x for x in v.role("SHAPE") if v_owner(v, x) is o and x.type == "MESH" and len(x.data.vertices)]


def shapes_for(v, o, inv):
    """[(points, triangles)] in the part's own space."""
    if o.ddm.collision == "MANUAL":
        sets = []
        for x in own_shapes(v, o):
            a = np.empty(len(x.data.vertices) * 3, "f4")
            x.data.vertices.foreach_get("co", a)
            sets.append(apply(inv @ x.matrix_world, a.reshape(-1, 3)))
        if sets:
            return [hull(s, 64) for s in sets]
    return [hull(apply(inv, s)) for s in auto_blocks(v, o)]


# ---------------------------------------------------------------- drawing of cylinders
def ram_plan(v, a):
    """(tube matrix, rod matrix, tube length, thickness) of a drawn cylinder, or None."""
    r = v.ram(a)
    if not r.ok or (r.B - r.A).length < .05:
        return None
    d = r.B - r.A
    L = d.length
    x = d / L
    y = r.hinge.matrix_world.to_3x3() @ AX[r.hinge.ddm.axis]
    y = y.normalized()
    y = y - x * y.dot(x)
    if y.length > .2:                                        # the pins of its ends lie like the hinge
        y.normalize()
        q = Matrix((x, y, x.cross(y))).transposed().to_4x4()
    else:
        q = d.to_track_quat("X", "Z").to_matrix().to_4x4()
    from . import reach
    tube, rod, tail, shown = reach.plan(r)
    n = reach.stages(a.ddm, r.closed, r.stroke)
    return r, Matrix.Translation(r.A) @ q, Matrix.Translation(r.B) @ q, [tube, tail, 0, 1], [rod, 0, shown, n]


def draw_rams(scene, live=False, force=False):
    """Keeps tubes, rods and brackets in step with their ends. Called while you work and before every export. live: in the middle of a drag, so nothing is added or taken away."""
    from . import follow
    from .shapes import attach, world_of
    moving.rest(scene)
    changed, away = follow.run(scene, force, live), set()    # away: only the points were moved, these models stay where they are
    v = Vehicle(scene)
    if not scene.ddm.ram_follow and not force:
        away = {a for a in v.role("RAM_A") if follow.pending(v.ram(a))}
    want = {}
    for a in v.by.get("RAM_A", []):
        if not a.ddm.draw_ram or a.ddm.own_tube or a.ddm.own_rod:
            continue
        s = ram_plan(v, a)
        if s is not None:
            want[(a, "Tube")] = (s[1], s[0].from_part, s[3], a.ddm.tube_r)
            want[(a, "Rod")] = (s[2], s[0].to_part, s[4], a.ddm.tube_r)
    have = {}
    for o in v.by.get("RAMMESH", []):
        k = (o.ddm.partner, o.ddm.made)
        if k in want and k not in have:
            have[k] = o
        elif not live:
            bpy.data.objects.remove(o, do_unlink=True)
    for (a, kind), (M, part, size, t) in want.items():
        o = have.get((a, kind))
        if o is None and live:
            continue
        if a in away and o is not None:
            size = list(o.data.get("ddm_size", size))
        e = (a if kind == "Tube" else a.ddm.partner).ddm
        key = "%.4f %.4f %.4f %d %.4f %.4f %s %.2f %.2f" % (*size, t, a.ddm.rod_r, e.mount, e.mount_size, e.pin_size)
        base = ram_name(v, a)
        if o is None:
            o = bpy.data.objects.new("%s_%s" % (base, kind), bpy.data.meshes.new("%s_%s" % (base, kind)))
            scene.collection.objects.link(o)
            o.ddm.role, o.ddm.partner, o.ddm.made = "RAMMESH", a, kind
            o.hide_select = True
        if o.data.get("ddm_key") != key:
            _ram_mesh(o.data, kind, size, t, a.ddm.rod_r, e)
            o.data["ddm_key"], o.data["ddm_size"] = key, [float(x) for x in size]
            changed = True
        W = world_of(o)
        if a in away and o.parent is part:
            continue
        if o.parent is not part or max(abs(x - y) for p, q in zip(W, M) for x, y in zip(p, q)) > 1e-4:
            attach(o, part, M)
            changed = True
    from . import make, points
    if make.fit(scene, live, away):
        changed = True
    from . import reach
    reach.look(scene)
    if live:
        return changed
    points.sync(scene)
    belt.lay(scene)
    return changed


def _ram_mesh(me, kind, size, t, rod, e):
    """size: length, how far the tube runs on below its pin, how much of the rod shows when it is out, stages. e: the settings of the end it hangs on."""
    from .shapes import Builder
    b = Builder("tmp")
    d = 1 if kind == "Tube" else -1
    long, tail, shown, n = size
    n = int(n)
    if d > 0:
        b.cyl((-tail, 0, 0), (long, 0, 0), t, "Dark grey", 24)
        b.cyl((long - max(.05, t * .5), 0, 0), (long + .02, 0, 0), t * 1.12, "Dark steel", 24)
        if tail:                                             # the band with its two stubs, and the bottom
            b.cyl((-t * .6, 0, 0), (t * .6, 0, 0), t * 1.14, "Dark steel", 24)
            b.cyl((-tail - .02, 0, 0), (-tail + max(.04, t * .4), 0, 0), t * 1.08, "Dark steel", 24)
            b.write(me)
            return
    else:                                                    # thin at its pin, every next stage thicker, the last one fills the tube
        thin = rod if n < 2 else min(rod, t * (.88 - .11 * (n - 1)))
        R = [thin + (t * .88 - thin) * k / (n - 1) for k in range(n)] if n > 1 else [rod]
        at = [shown * k / n for k in range(n)] + [long]
        for k, r in enumerate(R):
            b.cyl((-at[k], 0, 0), (-at[k + 1], 0, 0), r, "Chrome", 24)
            if k:
                w = min(.05, (at[k + 1] - at[k]) * .3)
                b.cyl((-at[k] + w * .3, 0, 0), (-at[k] - w, 0, 0), min(r * 1.05, t * .96), "Dark steel", 24)
    if e.mount == "FIXED":
        R = t * 1.55 * e.mount_size
        b.cyl((-d * .02, 0, 0), (d * .28 * t, 0, 0), R, "Dark steel", 24)
        for k in range(8):
            a = math.pi * (k + .5) / 4
            y, z = R * .82 * math.cos(a), R * .82 * math.sin(a)
            b.cyl((d * .26 * t, y, z), (d * .42 * t, y, z), .13 * t, "Steel", 6)
    elif e.mount == "BALL":
        b.ball((0, 0, 0), t * .92 * e.pin_size, "Steel")
    else:
        b.cyl((0, -t * .8, 0), (0, t * .8, 0), t * max(.85, .58 * e.pin_size), "Dark steel", 20)
    b.write(me)


# ---------------------------------------------------------------- the machine's pictures
# They live inside the .blend as text blocks (the picture as base64), so they survive saving and opening. s.tex_files lists them: {path: [text name, bytes, width, height]}.
def tex_list(scene):
    try:
        d = json.loads(scene.ddm.tex_files) if scene.ddm.tex_files else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def tex_put(scene, path, data):
    """Keeps one picture file with the vehicle (replacing the one of that path)."""
    reg = tex_list(scene)
    t = bpy.data.texts.get(reg[path][0]) if path in reg else None
    if t is None:
        t = bpy.data.texts.new("DDM picture " + path[-45:])
        t.use_fake_user = True
    b = base64.b64encode(data).decode("ascii")
    t.from_string("\n".join(b[i:i + 256] for i in range(0, len(b), 256)))              # short lines: Blender's text block takes minutes on one line of megabytes (it grows with the square of the length)
    w, h = rules.image_size(data) or (0, 0)
    reg[path] = [t.name, len(data), w, h]
    scene.ddm.tex_files = json.dumps(reg)


def tex_get(scene, path):
    """The bytes of a kept picture, or None."""
    e = tex_list(scene).get(path)
    t = bpy.data.texts.get(e[0]) if e else None
    return base64.b64decode(t.as_string()) if t is not None else None


def tex_drop(scene, path):
    reg = tex_list(scene)
    e = reg.pop(path, None)
    t = bpy.data.texts.get(e[0]) if e else None
    if t is not None and not any(x[0] == e[0] for x in reg.values()):
        bpy.data.texts.remove(t)
    scene.ddm.tex_files = json.dumps(reg) if reg else ""


def tex_all(scene):
    """{path: bytes} of every kept picture."""
    return {p: b for p in tex_list(scene) for b in [tex_get(scene, p)] if b is not None}


def tex_block(scene):
    """The sheet's textures block, as it is now ({} when there is none)."""
    try:
        q = json.loads(scene.ddm.source) if scene.ddm.source else {}
    except ValueError:
        q = {}
    b = q.get("textures") if isinstance(q, dict) else None
    return b if isinstance(b, dict) else {}


def tex_set_block(scene, block):
    """Writes the textures block back into the kept sheet. An empty one takes it out."""
    q = json.loads(scene.ddm.source) if scene.ddm.source else {}
    if block:
        q["textures"] = block
    else:
        q.pop("textures", None)
    scene.ddm.source = json.dumps(q) if q else ""
    mine = set(rules.tex_files(block))                       # a picture nothing names any more goes
    for p in list(tex_list(scene)):
        if p not in mine:
            tex_drop(scene, p)


TEX_NAMES = {"color": "colour", "roughness": "roughness", "metallic": "metallic", "normal": "normal"}


def tex_name(scene, filename, kind):
    """A picture's name inside the mod: textures/<a-z 0-9 _ ->.png or .jpg, one nobody uses yet."""
    base, ext = os.path.splitext(os.path.basename(filename))
    ext = ".jpg" if ext.lower() in (".jpg", ".jpeg") else ".png"
    base = re.sub(r"[^a-z0-9_-]+", "_", base.lower()).strip("_")[:40] or kind
    have, n, k = set(tex_list(scene)), "textures/%s%s" % (base, ext), 2
    while n in have:
        n, k = "textures/%s_%d%s" % (base, k, ext), k + 1
    return n


def tex_add(scene, layer, kind, filename, data, index=-1, lid="", title=""):
    """Puts one picture into the machine's textures: layer base, wear, dirt or livery, kind color, roughness, metallic or normal. Raises ValueError with plain words."""
    if rules.image_size(data) is None:
        raise ValueError("That is not a PNG or JPEG picture")
    b = json.loads(json.dumps(tex_block(scene)))
    if layer == "livery":
        L = b.setdefault("liveries", [])
        if index < 0:
            lid, title = lid.strip(), title.strip()
            if not rules.TEX_ID.match(lid):
                raise ValueError("The livery id needs 1 to 20 of a-z 0-9 _ -")
            if not 1 <= len(title) <= 40:
                raise ValueError("The livery needs a name of 1 to 40 letters")
            if any(isinstance(x, dict) and x.get("id") == lid for x in L):
                raise ValueError("There is a livery with the id \"%s\" already" % lid)
            if len(L) >= rules.TEX_MAX_LIVERIES:
                raise ValueError("A machine has %d liveries at most" % rules.TEX_MAX_LIVERIES)
            L.append({"id": lid, "name": title})
            index = len(L) - 1
        elif index >= len(L) or not isinstance(L[index], dict):
            raise ValueError("That livery isn't there")
        d = L[index]
    else:
        if layer != "base" and not isinstance(b.get("base"), dict):
            raise ValueError("Add the machine's own colour picture first")
        if layer == "base" and kind != "color" and not (isinstance(b.get("base"), dict) and b["base"].get("color")):
            raise ValueError("Add the colour picture of the machine first")
        d = b.setdefault(layer, {})
    path = tex_name(scene, filename, kind)
    d[kind] = path
    tex_put(scene, path, data)
    tex_set_block(scene, b)
    return path


def tex_remove(scene, layer, kind="", index=-1):
    """Takes a layer, one picture of it or a livery away. The base colour takes everything with it."""
    b = json.loads(json.dumps(tex_block(scene)))
    if layer == "all" or layer == "base" and (not kind or kind == "color"):
        b = {}
    elif layer == "livery":
        L = b.get("liveries")
        if isinstance(L, list) and 0 <= index < len(L):
            if kind and kind != "color" and isinstance(L[index], dict):
                L[index].pop(kind, None)
            else:
                del L[index]
            if not L:
                b.pop("liveries", None)
    elif isinstance(b.get(layer), dict):
        if kind and kind != "color":
            b[layer].pop(kind, None)
        else:
            b.pop(layer, None)
    tex_set_block(scene, b)


def leg_to_jack(scene, o):
    """Puts the zero point of a mesh object at the support leg place. What you see stays where it is."""
    j = Vehicle(scene).one("JACK")
    if j is None:
        return
    M = o.matrix_world.copy()
    kids = [(c, c.matrix_world.copy()) for c in o.children]
    d = M.inverted() @ j.matrix_world.translation
    if o.data.users > 1:
        o.data = o.data.copy()
    o.data.transform(Matrix.Translation(-d))
    o.data.update()
    o.matrix_world = M @ Matrix.Translation(d)
    for c, m in kids:
        c.matrix_world = m
    bpy.context.view_layer.update()


def carry(dst, src, skip=()):
    """Whatever an opened sheet had in a part that this add-on writes itself: it stays."""
    if isinstance(src, dict):
        for k, x in src.items():
            if k not in dst and k not in skip:
                dst[k] = x
    return dst


def lever_sheet(d):
    """One lever of the sheet's levers, out of its settings."""
    try:
        o = json.loads(d.raw) if d.raw else {}
    except ValueError:
        o = {}
    for k in ("keys", "pad", "invert", "mode", "label"):
        o.pop(k, None)
    if d.plus.strip() or d.minus.strip():
        o["keys"] = [d.plus.strip(), d.minus.strip()]
    if d.pad == "PAIR":
        o["pad"] = [d.pad_a, d.pad_b]
    elif d.pad != "DEFAULT":
        o["pad"] = d.pad
        if d.invert and d.pad != "none":
            o["invert"] = True
    if d.mode != "DEFAULT":
        o["mode"] = d.mode
    if d.label.strip():
        o["label"] = d.label.strip()
    return o


# ---------------------------------------------------------------- the pack
class Pack:
    """The finished vehicle in memory."""
    def __init__(self):
        self.sheet, self.manifest, self.shapes, self.blocks, self.matrix, self.places, self.parent = {}, {}, {}, {}, {}, {}, {}
        self.object, self.names, self.v, self.scene = {}, {}, None, None


def place_name(v, o, prefix):
    n = v.tag(o)
    return n if n.startswith(prefix) else prefix + n


def ram_name(v, a):
    return extra(a).get("name") or re.sub(r"_A(_\d+)?$", r"\1", v.tag(a).removeprefix("CYL_"))


def rnd(x, k=3):
    return round(float(x), k)


def compile_scene(scene, meshes=True, squeeze=True):
    global WANT_UV
    moving.rest(scene)
    from . import blockedit
    blockedit.follow(scene)                                  # what was moved since the last look goes to the other side first
    v = Vehicle(scene)
    s = v.s
    if v.frame is None:
        raise ValueError("There is no frame yet")
    WANT_UV = bool(meshes and tex_block(scene) and tex_block(scene).get("mapping", "uv") == "uv")
    p = Pack()
    p.v, p.scene = v, scene
    src = json.loads(s.source) if s.source else {}
    kit9.follow_tracks(scene)
    names = p.names
    for o in v.parts():
        names[o] = v.tag(o)
    dg = None
    if meshes:
        dg = v.depsgraph()
    bodies, inst = {}, {}
    for o, n in names.items():
        M = part_matrix(v, o)
        p.object[n], p.matrix[n] = o, M
        p.parent[n] = names.get(v.parent_part(o))
        phys = v.physics(o)
        bodies[n] = dict({"mass_kg": round(o.ddm.mass, 1), "parent": p.parent[n]} if phys else {"parent": p.parent[n], "drawn": True})
        if o.ddm.role != "WHEEL":
            bodies[n].update(extra(o))
        if meshes:
            inv = (belt.link_matrix(v, o) if o.ddm.role == "TRACKLINK" else M).inverted()
            det = v.details(o)
            key = None
            if o.ddm.role == "WHEEL" and len(det) == 1 and not o.modifiers and det[0] is o:      # equal wheels share one mesh
                key = (o.data, tuple(round(x, 4) for row in (inv @ o.matrix_world) for x in row), tuple(q.material for q in o.material_slots))
            if key is not None and key in inst:
                p.shapes[n] = inst[key]
            else:
                sh = Shape()
                for q in det:
                    read_object(q, dg, inv, sh)
                sh.done()
                if squeeze:
                    sh.squeeze()
                p.shapes[n] = sh
                if key is not None:
                    inst[key] = sh
            if phys:
                p.blocks[n] = shapes_for(v, o, inv)

    def place(o, name, part, M=None):
        p.places[name] = (part, (M if M is not None else o.matrix_world).copy())
    root = names[v.frame]

    sheet = {"sheet": 1, "id": s.mod_id, "name": s.name.strip(), "kind": s.kind, "shelf": s.shelf, "price": s.price, "mesh": "meshes/%s.glb" % s.mod_id}
    if s.shelf == "OWN":                                     # a shelf this add-on doesn't know, or none at all
        sheet.pop("shelf")
        if "shelf" in src:
            sheet["shelf"] = src["shelf"]
    if rules.has_engine(s.kind):
        sheet["fuel_tank_l"] = round(s.fuel_tank)
        sheet["controls"] = s.controls.strip() or src.get("controls") or ("excavator" if s.kind == "tracked" else "pickup")
    if s.kind == "tracked":
        top, mt, eng = kit9.write_tracks(v, src)
        sheet["tracks"] = top
        sheet["machine"] = tracked_machine(v, src, mt, eng)
    elif s.kind == "attachment":
        sheet["machine"] = src["machine"] if isinstance(src.get("machine"), dict) else {}
    else:
        sheet["machine"] = machine(v, src)
    sheet["bodies"] = bodies

    # hinges
    pins, pin_name = {}, {}
    for o in v.parts():
        h = v.hinge(o)
        if h is None or not v.physics(o) or o is v.frame:
            continue
        n = place_name(v, h, "PIN_")
        pin_name[o] = n
        place(h, n, names[v_owner(v, h) or v.frame])
        x = extra(h)
        x.pop("roll_deg", None)
        was = (src.get("pins") or {}).get(n) or {}
        if h.ddm.motor:
            m = dict(x.get("motor") or was.get("motor") or {}, lever=h.ddm.motor_lever.strip())
            for k, prop in kit9.MOTOR:
                if getattr(h.ddm, prop):
                    m[k] = kit9.kept(getattr(h.ddm, prop), m.get(k))
            x["motor"] = m
        if h.ddm.roll_deg > 1e-4 or "roll_deg" in ((src.get("pins") or {}).get(n) or {}):
            x["roll_deg"] = rnd(h.ddm.roll_deg, 1)
        if o.ddm.ramp:
            x["motor"] = dict(x.get("motor") or {}, **ramp_motor(v, o, h, x.get("motor") or {}))
        elif not h.ddm.motor and (x.get("motor") or {}).get("lever") == "ramps":
            del x["motor"]
        e = {"parent": p.parent[names[o]], "child": names[o], "axis": h.ddm.axis}
        if not h.ddm.all_round:
            e.update(limits_deg=[rnd(h.ddm.lo, 2), rnd(h.ddm.hi, 2)], start_deg=rnd(h.ddm.start, 2))
        elif h.ddm.start or "start_deg" in was:
            e["start_deg"] = rnd(h.ddm.start, 2)
        pins[n] = dict(e, **x)
    if pins or s.kind != "attachment":
        sheet["pins"] = pins
    ramps = [n for o, n in pin_name.items() if o.ddm.ramp]
    if ramps:
        sheet["ramps"] = {"pins": sorted(ramps), "lever": pins[ramps[0]]["motor"]["lever"]}
    sw = v.one("STEERWHEEL")
    if sw is not None and s.kind == "wheeled":
        sheet["steering_wheel"] = {"body": names[sw], "turns": rnd(s.wheel_turns, 2)}

    # cylinders
    cyl, most = {}, 0.0
    for r in v.rams():
        if not r.ok:
            continue
        a, b = r.a, r.b
        base = ram_name(v, a)
        n1, n2 = place_name(v, a, "CYL_"), place_name(v, b, "CYL_")
        place(a, n1, names[r.from_part])
        place(b, n2, names[r.to_part])
        x = extra(a)
        c = {"from": n1, "to": n2}
        tube = a.ddm.own_tube or next((o for o in v.role("RAMMESH") if o.ddm.partner is a and o.ddm.made == "Tube"), None)
        rod = a.ddm.own_rod or next((o for o in v.role("RAMMESH") if o.ddm.partner is a and o.ddm.made == "Rod"), None)
        if tube in names and a.ddm.mount != "FIXED":         # without a moving tube in the sheet it stands still on its part
            c["barrel"] = names[tube]
        if rod in names and b.ddm.mount != "FIXED":
            c["rod_mesh"] = names[rod]
        own = x.pop("lever", None)
        c.update(bore=rnd(r.bore, 4), rod=rnd(r.rod, 4), closed=rnd(r.closed, 4), stroke=rnd(r.stroke, 4), lever=a.ddm.lever_own.strip() or own or a.ddm.lever)
        if r.reverse:
            c["reverse"] = True
        if r.pair:
            c["pair"] = x.pop("pair", r.pair)
        x.pop("pair", None)
        x.pop("name", None)
        if a.ddm.auto_size or "spool_flow" in x:
            c["spool_flow"] = r.flow
            x.pop("spool_flow", None)
            most += r.flow
        c.update(x)
        cyl[base] = c
    if cyl or s.kind != "attachment":
        sheet["cylinders"] = cyl
    motors = [q["motor"] for q in pins.values() if q.get("motor")]
    most += sum(q.get("flow_m3s", 0) for q in motors)
    if cyl or motors:
        sheet["system_pressure"] = round(s.pressure * 1e5)
        keep = src.get("pump_flow") and not any(a.ddm.auto_size for a in v.role("RAM_A"))
        sheet["pump_flow"] = src["pump_flow"] if keep else round(min(rules.MAX_PUMP, max(.0045, most * 4)), 5)
    else:                                                    # nothing hydraulic, but the opened mod said something: keep it
        sheet.update({k: src[k] for k in ("system_pressure", "pump_flow") if k in src})

    # wheels
    wl = []
    for w in v.wheels():
        n = place_name(v, w, "WHL_")
        x = extra(w)
        n = x.pop("node", n)
        part = v.parent_part(w) or v.frame
        place(w, n, names[part], Matrix.Translation(wheel_centre(w)))
        e = {"node": n, "axle": "front" if v.is_front(w) else "rear"}
        if w.ddm.duals:
            x["duals"] = x.get("duals") or True
        elif x.get("duals"):
            del x["duals"]
        if w.ddm.axle_name.strip():
            x["axle"] = w.ddm.axle_name.strip()
        if s.kind == "wheeled":
            e["steer"] = w.ddm.steer
            if w.ddm.drive != "NO":
                e["driven"] = True if w.ddm.drive == "YES" else "4wd"
        e.update(radius=rnd(w.ddm.radius), width=rnd(w.ddm.width))
        if w.ddm.rock > .01:
            e["oscillate_deg"] = rnd(w.ddm.rock, 1)
        e["mesh"] = names[w]
        if part is not v.frame:
            e["frame"] = names[part]
        e.update(x)
        wl.append(e)
    if wl or s.kind != "attachment":
        sheet["wheels"] = wl

    # places
    def spot(o, prefix):
        n = place_name(v, o, prefix)
        place(o, n, names.get(v_owner(v, o), root))
        return n
    if rules.has_seat(s.kind):
        se = {k: spot(v.one(role), pre) for role, k, pre in (("SEAT", "node", "SEAT"), ("CAM", "camera", "CAM_"), ("EXIT", "exit", "EXIT_")) if v.one(role)}
        if se:
            sheet["seat"] = se
    elif s.kind == "trailer" and v.one("HITCH"):
        h = v.one("HITCH")
        sheet["hitch"] = {"node": spot(h, "HITCH_"), "type": h.ddm.hitch}
        j = v.one("JACK")
        old = src.get("hitch") if isinstance(src.get("hitch"), dict) else {}
        if j:
            sheet["hitch"].update(jack=spot(j, "JACK_"), jack_m=extra(j).get("jack_m", rnd(min(1.5, max(0, j.matrix_world.translation.z)), 2)))
            if j.ddm.jack_travel > .001:
                sheet["hitch"]["jack_travel_m"] = rnd(j.ddm.jack_travel, 2)
            if j.ddm.jack_stow > .001 or "jack_stow_m" in old:
                sheet["hitch"]["jack_stow_m"] = rnd(j.ddm.jack_stow, 2)
            if v.one("JACKLEG"):
                sheet["hitch"]["jack_leg"] = names[v.one("JACKLEG")]
        carry(sheet["hitch"], old, ("node", "type", "jack", "jack_m", "jack_travel_m", "jack_stow_m", "jack_leg"))
    w = v.one("WINCH")
    if w:
        sheet["winch"] = {"node": spot(w, "WINCH_"), "pull_kn": rnd(w.ddm.winch_kn, 1), "rope_m": rnd(w.ddm.winch_rope, 1), "speed_mps": rnd(w.ddm.winch_speed, 2)}
    if v.role("TIE"):
        sheet["tiedowns"] = {"rings": [spot(o, "TIE_") for o in v.role("TIE")]}
    lamps = [dict({"node": spot(o, "LAMP_"), "kind": o.ddm.lamp}, **({"group": o.ddm.group.strip()} if o.ddm.group.strip() else {})) for o in v.role("LAMP")]
    if lamps:
        sheet["lamps"] = lamps
    for o in v.role("OTHER"):
        place(o, v.tag(o), names.get(v_owner(v, o), root))
    if v.one("TOW"):
        sheet["tow"] = {"node": spot(v.one("TOW"), "TOW_"), "type": v.one("TOW").ddm.tow}

    kit9.write(sheet, src, v, spot)

    # bed
    b = v.load_box() if rules.has_bed(s.kind) else None
    if b and b[4] is not None:
        box = v.one("LOAD")
        n = place_name(v, box, "BED_")
        place(box, n, names[b[4]], Matrix.Translation(b[0]))
        bed = {"node": n, "body": names[b[4]], "length": rnd(b[1]), "width": rnd(b[2]), "height": rnd(b[3]), "tail_lip": rnd(min(box.ddm.tail_lip, b[3]))}
        if b[4] in pin_name:
            lv = next((c["lever"] for c in cyl.values() if names[b[4]] in (p.places[c["to"]][0], p.places[c["from"]][0]) and c["lever"] != "bucket"), None) or \
                next((c["lever"] for c in cyl.values() if names[b[4]] in (p.places[c["to"]][0], p.places[c["from"]][0])), "tip")
            lim = v.hinge(b[4]).ddm
            mx = max(abs(lim.lo), abs(lim.hi))
            bed["tip"] = {"pin": pin_name[b[4]], "lever": lv, "max_deg": rnd(min(60, max(5, mx)), 1), "tail_open_deg": rnd(min(box.ddm.tail_open, max(1, mx)), 1)}
            oldtip = (src.get("bed") or {}).get("tip") if isinstance(src.get("bed"), dict) else None
            if box.ddm.tip_control != "hold" or isinstance(oldtip, dict) and "control" in oldtip:
                bed["tip"]["control"] = box.ddm.tip_control
            carry(bed["tip"], oldtip, ("pin", "lever", "max_deg", "tail_open_deg", "control"))
        g = next((o for o in v.role("GATE") if o.ddm.gate == "GAME" and v.parent_part(o) is b[4]), None)
        oldbed = src.get("bed") if isinstance(src.get("bed"), dict) else {}
        if g:
            bed["tailgate"] = {"body": names[g], "max_deg": rnd(g.ddm.gate_max, 0)}
            oldgate = oldbed.get("tailgate") if isinstance(oldbed.get("tailgate"), dict) else {}
            if g.ddm.gate_swing != "free" or "swing" in oldgate:
                bed["tailgate"]["swing"] = g.ddm.gate_swing
            if g.ddm.gate_locked or "locked" in oldgate:
                bed["tailgate"]["locked"] = bool(g.ddm.gate_locked)
            carry(bed["tailgate"], oldgate, ("body", "max_deg", "swing", "locked"))
        carry(bed, oldbed, ("node", "body", "length", "width", "height", "tail_lip", "tip", "tailgate"))
        sheet["bed"] = bed
    if s.deck != "AUTO":
        sheet["deck"] = s.deck == "YES"
    if len(s.levers):
        sheet["levers"] = {d.name.strip(): lever_sheet(d) for d in s.levers if d.name.strip()}
    if rules.has_engine(s.kind):
        d = rules.DRIVES.get(s.drive)
        sheet["sound"] = src.get("sound") or {"engine": "pickup", "pitch": d["pitch"] if d else 1.0}
    for k, x in src.items():                                 # whatever an opened mod had that this panel doesn't know
        if k not in sheet and k not in ("pins", "cylinders", "lamps", "tow", "bed", "hitch", "seat", "system_pressure", "pump_flow", "fuel_tank_l", "controls", "sound",
                                           "steering_wheel", "ramps", "winch", "tiedowns",
                                           "actions", "stations", "coupler", "tracks", "tool", "fits", "fifth_wheel", "shelf") and not (k == "deck" and isinstance(x, bool)) and not (k == "levers" and isinstance(x, dict) and all(isinstance(e, dict) for e in x.values())):
            sheet[k] = x
    p.sheet = sheet

    old = json.loads(s.manifest) if s.manifest else {}
    man = {"format": 2, "id": s.mod_id, "name": s.name.strip(), "version": s.version}
    if s.author.strip():
        man["author"] = s.author.strip()
    man.update(description=s.text.strip(), types=["machine"], needs=old.get("needs", []))
    kit9.manifest(man, s, old)
    for k in ("conflicts", "game_min", "game_max", "dependencies"):
        if k in old:
            man[k] = old[k]
    p.manifest = man
    return p


def ramp_need(v, o, h):
    """Nm the ramp's own weight pulls at its hinge when it lies flat."""
    p = h.matrix_world.translation
    return sum(q.ddm.mass * 9.81 * (middle(q) - p).length for q in v.parts() if v.physics(q) and (q is o or o in list(q.parent.children_recursive if q.parent else ()) and v.parent_part(q) is o))


def ramp_motor(v, o, h, old):
    """The motor the game folds a ramp with."""
    nm = o.ddm.ramp_nm or max(1500, math.ceil(ramp_need(v, o, h) * 3 / 500) * 500)
    flow = old.get("flow_m3s") or max(.0001, round(nm * math.radians(o.ddm.ramp_speed) / 8e6, 5))
    return {"lever": old.get("lever", "ramps"), "deg_per_s": rnd(o.ddm.ramp_speed, 1), "torque_nm": rnd(nm, 0), "flow_m3s": flow}


def mass_of(v, old):
    """What the parts weigh together; an opened mod's own number while no part's weight was changed."""
    s = v.s
    if s.mass_given and abs(v.mass() - s.mass_sum) < .5 and "mass" in old:
        return old["mass"]
    return rnd(v.mass(), 1)


def tracked_machine(v, src, tracks, eng):
    """The "machine" numbers of a tracked machine: the opened mod's own, with the weight, the tracks and the engine."""
    old = src.get("machine", {})
    m = dict(old)
    if not old or "mass" in old or abs(v.mass() - v.s.mass_sum) >= .5:      # a mod without one gets it only when a weight was changed
        m["mass"] = mass_of(v, old)
    if v.one("COM") or "com" in old or not old:
        com = v.com()
        m["com"] = [rnd(com.x), rnd(com.y), rnd(com.z)]
    if tracks:
        m["tracks"] = tracks
    if eng:
        m["engine"] = eng
    return m


def machine(v, src):
    """The "machine" numbers of a wheeled machine or a trailer."""
    s, ws = v.s, v.wheels()
    old = src.get("machine", {})
    f, r = v.front_back()
    sf, sr, bf, br = v.ride()
    com = v.com()
    m = {"mass": mass_of(v, old)}
    if v.one("COM") or "com" in old or not old:
        m["com"] = [rnd(com.x), rnd(com.y), rnd(com.z)]
    rad = max([w.ddm.radius for w in ws] or [.5])
    if ws:
        fw = [w for w in ws if v.is_front(w)] or ws
        c = v.com_all()
        m.update(wheel_radius=rnd(fw[0].ddm.radius), tyre_width=rnd(fw[0].ddm.width), wheelbase=rnd(max(.1, f - r)), track=rnd(2 * sum(abs(wheel_centre(w).y) for w in fw) / len(fw)),
                 front_share=.5 if s.kind == "trailer" else rnd(min(.9, max(.1, (c.x - r) / max(.1, f - r))), 2))
    m["brake_nm"] = {"front": rnd(bf, 0), "rear": rnd(br, 0)}
    m["park_brake_nm"] = engine.park_value(s, bf, br)
    m["suspension"] = {"static_front": rnd(sf), "static_rear": rnd(sr), "damping": rnd(s.damping, 2), "travel": rnd(s.travel), "tyre_deflection": rnd(rad * .038), "wheel_inertia": rnd(max(1.5, 22 * (rad / .53) ** 2.7), 1)}
    if s.kind == "trailer":
        m["drag_area"] = 4
    else:
        E = engine.sheet(s, rad)
        if E and s.drive != "OWN":
            m.update(E)
        elif E:                                              # an opened mod: the fields win, but only for the numbers the mod's own sheet has
            for k, x in E.items():
                if k in old and k != "engine":
                    m[k] = x
            if isinstance(old.get("engine"), dict):
                m["engine"] = dict(old["engine"], **{k: x for k, x in E["engine"].items() if k in old["engine"]})
        m.update(road_speed_limit_kmh=rnd(s.top_speed, 0), max_steer_deg=rnd(s.max_steer, 1), steer_ratio=rnd(s.steer_ratio, 1))
        if "reverse" in m and isinstance(old.get("reverse"), (int, float)) and old["reverse"] < 0:
            m["reverse"] = -abs(m["reverse"])
    if not s.auto_ride:                                      # an opened mod keeps its own numbers where the panel has no field for them
        for k in ("front_share", "wheelbase", "track", "wheel_radius", "tyre_width"):
            if k in old:
                m[k] = old[k]
        for k in ("tyre_deflection", "wheel_inertia"):
            if k in old.get("suspension", {}):
                m["suspension"][k] = old["suspension"][k]
    for k, x in old.items():
        if k not in m:
            m[k] = x
    if s.drive == "OWN" and isinstance(m.get("engine"), dict):
        e = dict(m["engine"])
        e["power_w" if "power_w" in e or "power" not in e else "power"] = rnd(s.power_kw * 1000, 0)
        if "peak_torque_nm" in e:
            e["peak_torque_nm"] = rnd(s.torque, 0)
        m["engine"] = e
    return m


# ---------------------------------------------------------------- file
def glb_bytes(p):
    w = glb.Writer()
    node, shared = {}, {}

    def local(M, parent):
        L = (p.matrix[parent].inverted() @ M) if parent else M
        t, q, _ = (SWAP @ L @ SWAP.inverted()).decompose()
        return tuple(t), (q.x, q.y, q.z, q.w)
    for n, sh in p.shapes.items():
        par = p.parent[n]
        if id(sh) not in shared:
            prims = []
            for i, (name, rgb, met, ro) in enumerate(sh.colours):
                tri = sh.tri[sh.mat == i]
                use, inv = np.unique(tri, return_inverse=True)
                prims.append((w.material(name, rgb, met, ro), sh.pos[use] @ SWAP3.T, sh.nor[use] @ SWAP3.T, inv.reshape(-1, 3), sh.uv[use] if getattr(sh, "uv", None) is not None else (np.zeros((len(use), 2), "f4") if WANT_UV else None)))
            shared[id(sh)] = w.mesh(n, prims) if any(len(x[3]) for x in prims) else None
        t, q = local(p.matrix[n], par)
        node[n] = w.node(n, node.get(par), t, q, shared[id(sh)])
    for n, blocks in p.blocks.items():
        for k, (P, T) in enumerate(blocks[:rules.MAX_SHAPES]):
            name = "UCX_%s_%02d" % (n, k + 1)
            w.node(name, node[n], mesh=w.mesh(name, [(None, P @ SWAP3.T, None, T, np.zeros((len(P), 2), "f4") if WANT_UV else None)]))
    for n, (part, M) in p.places.items():
        t, q = local(M, part)
        w.node(n, node.get(part), t, q)
    return w.data()


def to_object(name, sh, M=None):
    """A plain Blender object of a finished part, as the game would show it."""
    me = bpy.data.meshes.new(name)
    n, t = len(sh.pos), len(sh.tri)
    for c in sh.colours:
        me.materials.append(make_material(*c))
    if t:
        me.vertices.add(n)
        me.vertices.foreach_set("co", np.asarray(sh.pos, "f4").reshape(-1))
        me.loops.add(t * 3)
        me.loops.foreach_set("vertex_index", np.asarray(sh.tri, "i4").reshape(-1))
        me.polygons.add(t)
        me.polygons.foreach_set("loop_start", np.arange(t, dtype="i4") * 3)
        me.polygons.foreach_set("material_index", np.asarray(sh.mat, "i4"))
        me.polygons.foreach_set("use_smooth", np.ones(t, dtype=bool))
        me.update(calc_edges=True)
        me.normals_split_custom_set_from_vertices(np.asarray(sh.nor, "f4").tolist())
    o = bpy.data.objects.new(name, me)
    if M is not None:
        o.matrix_world = M
    return o


def picture(p, size=(1024, 512), models=(), plain=False):
    """preview.png: the vehicle from the front left. Uses a small scene of its own, yours isn't touched."""
    sc = bpy.data.scenes.new("DDM picture")
    folder = tempfile.mkdtemp(prefix="ddm_")
    path = os.path.join(folder, "preview.png")
    made = []

    def add(o):
        sc.collection.objects.link(o)
        made.append(o)
        return o
    try:
        lo, hi, cloud = np.full(3, 1e9), np.full(3, -1e9), []
        for o in models:                                     # shown as they are, with the pictures on them
            q = o.copy()
            q.data = o.data.copy()
            add(q)
            c = np.empty(len(o.data.vertices) * 3, "f4")
            o.data.vertices.foreach_get("co", c)
            c = apply(o.matrix_world, c.reshape(-1, 3))
            cloud.append(c)
            lo, hi = np.minimum(lo, c.min(0)), np.maximum(hi, c.max(0))
        for n, sh in p.shapes.items() if p else ():
            if hasattr(p, "object") and p.object[n].ddm.role == "TRACKLINK":          # the track as the game lays it
                one = add(to_object(n, sh))
                P = belt.laid(p.v)
                for i, (x, y, z, a) in enumerate(P):
                    W = Matrix.Translation((x, y, z)) @ Matrix.Rotation(a, 4, "Y")
                    q = one if not i else add(bpy.data.objects.new(n, one.data))
                    q.matrix_world = W
                    c = apply(W, sh.pos)
                    cloud.append(c)
                    lo, hi = np.minimum(lo, c.min(0)), np.maximum(hi, c.max(0))
                continue
            add(to_object(n, sh, p.matrix[n]))
            if len(sh.pos):
                q = apply(p.matrix[n], sh.pos)
                cloud.append(q)
                lo, hi = np.minimum(lo, q.min(0)), np.maximum(hi, q.max(0))
        lo, hi = Vector(lo.tolist()), Vector(hi.tolist())
        mid, r = (lo + hi) / 2, max((hi - lo).length / 2, .1)
        g = r * 12
        me = bpy.data.meshes.new("DDM ground")
        me.from_pydata([(mid.x + x * g, mid.y + y * g, min(0, lo.z) - .004) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))], [], [(0, 1, 2, 3)])
        me.materials.append(make_material("DDM ground", (.30, .25, .19), 0, 1))
        add(bpy.data.objects.new("DDM ground", me))
        cd = bpy.data.cameras.new("DDM cam")
        cd.lens, cd.clip_end = 70, 1000
        cam = add(bpy.data.objects.new("DDM cam", cd))
        d = Vector((1.0, .85, .34)).normalized()
        Q = (-d).to_track_quat("-Z", "Y").to_matrix()
        X, Y = Q @ Vector((1, 0, 0)), Q @ Vector((0, 1, 0))
        tx, ty = 18 / 70, 18 / 70 * size[1] / size[0]        # half the picture, as slopes
        P = np.concatenate(cloud) - np.array(mid, "f4")
        u, w_, k = P @ np.array(X, "f4"), P @ np.array(Y, "f4"), P @ np.array(d, "f4")
        cx = cy = 0.0
        dist = r * 4
        for _ in range(6):                                   # centre it, then go as near as every point allows
            a, b_ = (u - cx) / (dist - k), (w_ - cy) / (dist - k)
            cx, cy = cx + float(a.max() + a.min()) / 2 * dist, cy + float(b_.max() + b_.min()) / 2 * dist
            dist = float(max((np.abs(u - cx) / (tx * .91) + k).max(), (np.abs(w_ - cy) / (ty * .88) + k).max()))
        cam.location = mid + d * dist + X * cx + Y * cy
        cam.rotation_euler = Q.to_euler()
        w = bpy.data.worlds.new("DDM sky")
        w.color = (.45, .56, .68)
        sc.world, sc.camera = w, cam
        rd = sc.render
        rd.engine, rd.resolution_x, rd.resolution_y, rd.resolution_percentage, rd.filepath = "BLENDER_WORKBENCH", size[0], size[1], 100, path
        rd.image_settings.file_format = "PNG"
        sc.view_settings.view_transform, sc.view_settings.exposure = "Standard", 1.15
        sh = sc.display.shading
        sh.light, sh.color_type, sh.show_cavity, sh.cavity_type, sh.show_shadows, sh.shadow_intensity = "STUDIO", "TEXTURE" if models and not plain else "MATERIAL", True, "BOTH", True, .35
        sh.background_type, sh.background_color = "VIEWPORT", (.45, .56, .68)
        sc.display.light_direction = (-.35, -.25, .90)
        bpy.ops.render.render(write_still=True, scene=sc.name)
        with open(path, "rb") as fh:
            return fh.read()
    finally:
        for o in made:
            data = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if data.users == 0:
                (bpy.data.meshes if isinstance(data, bpy.types.Mesh) else bpy.data.cameras).remove(data)
        w = sc.world
        bpy.data.scenes.remove(sc)
        g = bpy.data.materials.get("DDM ground")
        if g is not None and g.users == 0:
            bpy.data.materials.remove(g)
        if w and w.users == 0:
            bpy.data.worlds.remove(w)
        if os.path.exists(path):
            os.remove(path)
        os.rmdir(folder)


def zip_bytes(p, png=None):
    f = io.BytesIO()
    i = p.sheet["id"]
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(p.manifest, indent=1, ensure_ascii=False))
        z.writestr("machines/%s.json" % i, json.dumps(p.sheet, indent=1, ensure_ascii=False))
        z.writestr("meshes/%s.glb" % i, glb_bytes(p))
        if png:
            z.writestr("preview.png", png)
        for path, data in (tex_all(p.scene) if p.scene is not None else {}).items():
            z.writestr(zipfile.ZipInfo(path, (1980, 1, 1, 0, 0, 0)), data, zipfile.ZIP_STORED)
    return f.getvalue()


def export(scene, path, png=True):
    """Writes the mod zip. Nothing is left half written: the file appears only when it is complete."""
    s, other = scene.ddm, None
    if s.mod != "VEHICLE":
        from . import blocks, livery
        other = livery if s.mod == "PAINT" else blocks
        old = json.loads(s.manifest) if s.manifest else {}
        man = {"format": 1, "id": s.mod_id, "name": s.name.strip(), "version": s.version, **({"author": s.author.strip()} if s.author.strip() else {}), "types": ["paint" if s.mod == "PAINT" else "blocks"],
               "description": s.text.strip(), **{k: old[k] for k in ("needs", "conflicts", "game_min", "game_max", "dependencies") if k in old}}
        p = None
    else:
        draw_rams(scene)
        p = compile_scene(scene)
    pic = None
    if png:
        own = bpy.path.abspath(scene.ddm.preview) if scene.ddm.preview else ""
        if own and os.path.isfile(own):
            with open(own, "rb") as fh:
                pic = fh.read()
        elif scene.ddm.keep_picture and scene.ddm.old_picture:
            pic = base64.b64decode(scene.ddm.old_picture)
        else:
            pic = other.picture(scene) if other else picture(p)
    data = other.zip_bytes(scene, man, pic) if other else zip_bytes(p, pic)
    if len(data) > rules.MAX_ZIP:
        raise ValueError("The finished mod is %d MB, the game takes 150 MB at most" % (len(data) // 1048576))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    return p
