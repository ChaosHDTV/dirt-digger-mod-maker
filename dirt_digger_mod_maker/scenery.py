# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws the work site of the playtest: ground, water, woods, buildings, sky and sun. Where things are is in land.py and track.py."""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import land, rules, track
from .build import make_material
from .shapes import Builder

HAZE = (.42, .58, .78)
# colours of the ground (linear), and the plain material a face gets for the fast look
GROUND = {"grass": (.085, .115, .030), "dry": (.170, .155, .060), "dirt": (.185, .108, .054), "gravel": (.215, .172, .122), "hard": (.060, .060, .062),
          "rock": (.200, .165, .128), "mud": (.060, .034, .018), "bed": (.100, .084, .056), "concrete": (.270, .255, .225)}
PLAIN = list(GROUND)


# ---------------------------------------------------------------- materials
def node_material(name, rgb, rough=.9, wear=0.0, bump=0.0, size=1.0, metallic=0.0, ground=False):
    """Colour from the mesh, broken up by noise, and paler the further away it is."""
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = bpy.data.materials.new(name)
    m.diffuse_color, m.roughness = (*(min(1, 1.7 * q) for q in rgb), 1), rough
    if m.node_tree is None:
        m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    N.clear()
    out, b = N.new("ShaderNodeOutputMaterial"), N.new("ShaderNodeBsdfPrincipled")
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = rough, metallic
    a = N.new("ShaderNodeAttribute")
    a.attribute_name = "Col"
    c = a.outputs["Color"]
    if wear:
        geo = N.new("ShaderNodeNewGeometry")
        big, small = N.new("ShaderNodeTexNoise"), N.new("ShaderNodeTexNoise")
        big.inputs["Scale"].default_value, big.inputs["Detail"].default_value = .35 * size, 3
        small.inputs["Scale"].default_value, small.inputs["Detail"].default_value = 5.5 * size, 5
        small.inputs["Roughness"].default_value = .7
        add, rng, mul = N.new("ShaderNodeMath"), N.new("ShaderNodeMapRange"), N.new("ShaderNodeVectorMath")
        add.operation, mul.operation = "ADD", "SCALE"
        for q in (big, small):
            L.new(geo.outputs["Position"], q.inputs["Vector"])
        L.new(big.outputs[0], add.inputs[0])
        L.new(small.outputs[0], add.inputs[1])
        rng.inputs["From Min"].default_value, rng.inputs["From Max"].default_value = .65, 1.35
        rng.inputs["To Min"].default_value, rng.inputs["To Max"].default_value = 1 - wear, 1 + wear
        L.new(add.outputs[0], rng.inputs["Value"])
        L.new(c, mul.inputs[0])
        L.new(rng.outputs[0], mul.inputs["Scale"])
        c = mul.outputs[0]
        if bump:
            bu = N.new("ShaderNodeBump")
            bu.inputs["Strength"].default_value, bu.inputs["Distance"].default_value = bump, .06
            L.new(small.outputs[0], bu.inputs["Height"])
            L.new(bu.outputs[0], b.inputs["Normal"])
    L.new(c, b.inputs["Base Color"])
    haze(N, L, b.outputs[0], out)
    return m


def haze(N, L, shader, out):
    cam, rng, air, mix = N.new("ShaderNodeCameraData"), N.new("ShaderNodeMapRange"), N.new("ShaderNodeEmission"), N.new("ShaderNodeMixShader")
    rng.inputs["From Min"].default_value, rng.inputs["From Max"].default_value = 120, 1700
    rng.inputs["To Max"].default_value = .62
    air.inputs["Color"].default_value = (*HAZE, 1)
    L.new(cam.outputs["View Distance"], rng.inputs["Value"])
    L.new(rng.outputs[0], mix.inputs[0])
    L.new(shader, mix.inputs[1])
    L.new(air.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])


def water():
    m = bpy.data.materials.get("DDM water")
    if m is None:
        m = make_material("DDM water", (.030, .075, .080), 0, .06)
        N, L = m.node_tree.nodes, m.node_tree.links
        b = next(n for n in N if n.type == "BSDF_PRINCIPLED")
        t, bu = N.new("ShaderNodeTexNoise"), N.new("ShaderNodeBump")
        g = N.new("ShaderNodeNewGeometry")
        t.inputs["Scale"].default_value = 1.6
        bu.inputs["Strength"].default_value, bu.inputs["Distance"].default_value = .25, .05
        L.new(g.outputs["Position"], t.inputs["Vector"])
        L.new(t.outputs[0], bu.inputs["Height"])
        L.new(bu.outputs[0], b.inputs["Normal"])
        m.diffuse_color = (.06, .14, .17, 1)
    return m


# ---------------------------------------------------------------- meshes from arrays
def raw_mesh(name, co, faces, mats, index=None, col=None, smooth=False):
    """faces: (n, 3) or (n, 4) numbers of points."""
    k = faces.shape[1]
    me = bpy.data.meshes.new(name)
    for m in mats:
        me.materials.append(m)
    me.vertices.add(len(co))
    me.vertices.foreach_set("co", np.asarray(co, "f4").reshape(-1))
    me.loops.add(len(faces) * k)
    me.loops.foreach_set("vertex_index", faces.astype("i4").reshape(-1))
    me.polygons.add(len(faces))
    me.polygons.foreach_set("loop_start", np.arange(len(faces), dtype="i4") * k)
    if index is not None:
        me.polygons.foreach_set("material_index", index.astype("i4"))
    me.polygons.foreach_set("use_smooth", np.full(len(faces), smooth))
    if col is not None:
        a = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
        a.data.foreach_set("color", np.column_stack([col, np.ones(len(col))]).astype("f4").reshape(-1))
    me.update(calc_edges=True)
    return me


def quads(n, m):
    i = np.arange((n - 1) * m).reshape(n - 1, m)[:, :-1].reshape(-1)
    return np.stack([i, i + m, i + m + 1, i + 1], 1)


def ground_materials():
    return [node_material("DDM site " + k, GROUND[k], .95, .30, .55, 1.0) for k in PLAIN]


def mixed(base, other, k):
    return base + (np.asarray(other) - base) * np.clip(k, 0, 1)[..., None]


def site_colours(L, x, y, h, slope):
    """Colour of every point, and which plain colour comes closest."""
    G = {k: np.array(v) for k, v in GROUND.items()}
    S = lambda A: L.sample(A, x, y)
    n1, n2 = land.fbm(x, y, 38, 3, 21), land.fbm(x, y, 7, 3, 22)
    c = G["grass"] * np.ones(x.shape + (3,))
    c = mixed(c, G["dry"], .45 + .8 * n1 + .3 * n2)
    c = mixed(c, G["rock"], land.smooth((slope - .62 + .15 * n2) / .3))
    r = S(L.r)
    layer = .5 + .5 * np.sin(h * 2.6 + n1 * 3)
    wall = mixed(G["rock"] * np.ones(x.shape + (3,)), (.30, .19, .10), .60 * layer + .3 * n2)
    c = np.where(((r < 1.02) & (slope > .35))[..., None], wall, c)
    c = mixed(c, G["gravel"] * .95, land.smooth((1.0 - r) * 14) * (slope < .5))
    flat = np.maximum(np.maximum(-222 - x, x + 124), np.maximum(-38 - y, y - 46))
    flat = np.minimum(flat, np.maximum(np.maximum(142 - x, x - 170), np.maximum(294 - y, y - 314)))
    c = mixed(c, G["gravel"], land.smooth((-flat + 1.5 * n2) / 2.5) * .92)
    for k, what in (("plant", "gravel"), ("haul", "gravel"), ("mountain", "hard"), ("forest", "dirt")):
        a, w = np.abs(S(L.side[k])), L.road[k] / 2
        c = mixed(c, G["dirt"] * .95, .8 * land.smooth((w + 2.2 + .9 * n2 - a) / 1.6))
        c = mixed(c, G[what], land.smooth((w + (.35 * n2 if k != "mountain" else 0) - a) / .7))
        if k == "mountain":                                  # white edge lines
            c = mixed(c, (.55, .55, .52), (np.abs(a - w + .45) < .5) * .35)
        else:                                                # two darker tracks where the wheels run
            c = mixed(c, G[what] * .62, .6 * np.exp(-((a - (1.0 if k == "forest" else 2.0)) / .42) ** 2))
    f, t = np.abs(S(L.side["forest"])), S(L.along["forest"])
    c = mixed(c, G["mud"], land.smooth((3.4 + .8 * n2 - f) / 1.2) * land.smooth((t - land.MUD[0] + 4) / 8) * land.smooth((land.MUD[1] + 4 - t) / 8))
    c = mixed(c, G["bed"], land.smooth((3.6 + .6 * n2 - S(L.ds)) / 1.2) * (np.hypot(x - L.bridge[0], y - L.bridge[1]) > 7))
    c = mixed(c, G["bed"], land.smooth((1.12 - S(L.lake)) * 9))
    c = c * (1 + .10 * n2 + .07 * n1)[..., None]
    return np.clip(c, .004, 1)


def plain_index(col, F):
    q = (col[F[:, 0]] + col[F[:, 2]]) / 2
    P = np.array([GROUND[k] for k in PLAIN])
    return np.argmin(((q[:, None] - P[None]) ** 2).sum(2), 1)


def terrain(sc, link):
    L = land.land()
    X, Y = L.X, L.Y
    under = np.hypot(X - L.bridge[0], Y - L.bridge[1]) < 12     # below the bridge you see the stream, not the road
    a = (X - L.bridge[0]) * L.bridge[3] + (Y - L.bridge[1]) * L.bridge[4]
    under &= np.abs(a) < land.BRIDGE - .3
    H = np.where(under, L.wild, L.H)
    C = site_colours(L, X, Y, H, L.slope)
    F = quads(land.NX + 1, land.NY + 1)
    cx, cy = X[:-1, :-1] + .5, Y[:-1, :-1] + .5
    keep = ~((cx > land.RECT[0]) & (cx < land.RECT[1]) & (cy > land.RECT[2]) & (cy < land.RECT[3]))
    for i, j in L.tiles:
        keep[i * land.TILE:(i + 1) * land.TILE, j * land.TILE:(j + 1) * land.TILE] = False
    F = F[keep.reshape(-1)]
    co, col = np.stack([X, Y, H], -1).reshape(-1, 3), C.reshape(-1, 3)
    mats = ground_materials()
    used = np.unique(F)
    new = np.zeros(len(co), "i8")
    new[used] = np.arange(len(used))
    link(sc, bpy.data.objects.new("Site ground", raw_mesh("Site ground", co[used], new[F], mats, plain_index(col, F), col[used], True)))
    # the tiles with ruts, all in one mesh
    x, y, h = L.tx, L.ty, L.th
    n = x.shape[1]
    a = (x - L.bridge[0]) * L.bridge[3] + (y - L.bridge[1]) * L.bridge[4]
    s = (y - L.bridge[1]) * L.bridge[3] - (x - L.bridge[0]) * L.bridge[4]
    h = np.where((np.abs(a) < land.BRIDGE - .3) & (np.abs(s) < 11), L.sample(L.wild, x, y), h)
    c = site_colours(L, x, y, h, L.sample(L.slope, x, y))
    c = c * np.clip(1 + L.td * 2.2, .55, 1.2)[..., None]     # deep ruts are dark and wet
    ex, ey, top = land.DOCK
    deck = (x > ex - .1) & (x < -150) & (np.abs(y - ey) < 6.4) & (h > .05)
    c = np.where(deck[..., None], np.array(GROUND["concrete"]) * (.85 + .1 * land.fbm(x, y, 3, 2, 5))[..., None], c)
    W = (quads(n, n)[None] + np.arange(len(x))[:, None, None] * n * n).reshape(-1, 4)
    P, K = np.stack([x, y, h], -1).reshape(-1, 3), c.reshape(-1, 3)
    link(sc, bpy.data.objects.new("Site roads", raw_mesh("Site roads", P, W, mats, plain_index(K, W), K, True)))


def test_ground(sc, link):
    """The flat part with the nine stations, fine where the obstacles are."""
    S = track.steps
    xs = S((-95, -22, 1), (-22, 21, .25), (21, 44, 1), (44, 81, .25), (81, 100, 1), (100, 107.5, .5), (107.5, 108.5, .125), (108.5, 166, .5), (166, 235, 1))
    ys = S((-78, -58, 1), (-58, -22, .5), (-22, 22, .5), (22, 32, 1), (32, 48, .25), (48, 78, 1))
    x, y = np.meshgrid(xs, ys, indexing="ij")
    h = np.zeros(x.shape)                                    # flat unless one of the stations is there
    for a0, a1, b0, b1 in ((45, 80, -8, 8), (94, 164, -19, 19), (-21, 21, 32, 48), (44, 75, 32, 48), (99, 166, 22, 58), (-1, 110, -60, -21)):
        for i in np.nonzero((xs >= a0) & (xs <= a1))[0]:
            for j in np.nonzero((ys >= b0) & (ys <= b1))[0]:
                h[i, j] = track.ground(float(xs[i]), float(ys[j]))
    G = {k: np.array(v) for k, v in GROUND.items()}
    n1, n2 = land.fbm(x, y, 38, 3, 21), land.fbm(x, y, 7, 3, 22)
    c = mixed(G["grass"] * np.ones(x.shape + (3,)), G["dry"], .45 + .8 * n1 + .3 * n2)
    lane = np.where(y > 20, track.LANE, np.where(y < -20, -track.LANE, 0))
    v = np.abs(y - lane)

    def patch(x0, x1, y0, y1, soft=1.6):
        d = np.maximum(np.maximum(x0 - x, x - x1), np.maximum(y0 - y, y - y1))
        return land.smooth((.9 * n2 - d) / soft + .5)
    dirt = np.maximum.reduce([patch(-80, 215, q - 7, q + 7) for q in (-track.LANE, 0, track.LANE)] + [patch(-80, -35, -47, 47), patch(185, 215, -47, 47)])
    c = mixed(c, G["dirt"] * 1.05, dirt)
    c = mixed(c, G["gravel"], .9 * np.maximum.reduce([patch(-92, 40, -18.5, 18.5), patch(-62, -52, 40, 79), patch(-96, -78, -5, 5), patch(196, 205, 40, 79)]))
    for q in (-track.LANE, 0, track.LANE):                   # tracks of the wheels along the lanes
        c = mixed(c, G["dirt"] * .62, .45 * np.exp(-((np.abs(y - q) - 1) / .4) ** 2) * (x > 20 if q == 0 else x > -80))
    hard = (lane > 0) & (v <= 5.2) & ((x >= -20) & (x <= 20) | (x >= 45) & (x <= 60) | (x >= 64) & (x <= 74)) | (lane > 0) & (v <= 8) & (x >= 100) & (x <= 165) \
        | (lane < 0) & ((x >= 0) & (x <= 57) & (v <= 5) | (x >= 60) & (x <= track.EDGE + .3) & (v <= 12)) | (lane == 0) & ((x >= 45) & (x <= 80) & (v <= 5) | (x >= 95) & (x <= 163) & (v <= 9))
    slab = .90 + .06 * ((np.floor(x / 4) + np.floor(y / 4)) % 2) + .07 * n2
    c = np.where(hard[..., None], G["concrete"] * slab[..., None], c)
    c = np.clip(c * (1 + .10 * n2)[..., None] * np.clip(1 + h * 1.2, .6, 1.12)[..., None], .004, 1)
    F, col = quads(len(xs), len(ys)), c.reshape(-1, 3)
    link(sc, bpy.data.objects.new("Test ground", raw_mesh("Test ground", np.stack([x, y, h], -1).reshape(-1, 3), F, ground_materials(), plain_index(col, F), col, True)))


def ribbon(C, w, dz=0.0):
    """A band along a line, seen from above."""
    side = np.column_stack([-C[:, 4], C[:, 3]])
    co = np.empty((len(C) * 2, 3))
    co[0::2, :2], co[1::2, :2] = C[:, :2] - side * w, C[:, :2] + side * w
    co[0::2, 2] = co[1::2, 2] = C[:, 2] + dz
    i = np.arange(len(C) - 1) * 2
    return co, np.stack([i, i + 2, i + 3, i + 1], 1)


def waters(sc, link):
    L = land.land()
    co, F = ribbon(L.stream[::4], 3.6, .36)
    link(sc, bpy.data.objects.new("Stream", raw_mesh("Stream", co, F, [water()], smooth=True)))
    x, y, a, b, z = land.LAKE
    t = np.linspace(0, 2 * math.pi, 64, endpoint=False)
    co = np.vstack([[(x, y, z)], np.column_stack([x + np.cos(t) * a * 1.25, y + np.sin(t) * b * 1.35, np.full(64, z)])])
    F = np.array([(0, 1 + i, 1 + (i + 1) % 64) for i in range(64)])
    link(sc, bpy.data.objects.new("Lake", raw_mesh("Lake", co, F, [water()])))


# ---------------------------------------------------------------- plants and stones, thousands in one mesh each
def fir(seed):
    """A fir: a trunk and crooked skirts of branches. Triangles, with a colour for every point."""
    r = np.random.default_rng(seed)
    P, F, C = [], [], []

    def cone(z0, z1, r0, r1, n, col0, col1, jag=0.0):
        k = len(P)
        for i in range(n):
            a = i / n * 2 * math.pi + r.uniform(-.1, .1)
            q = r0 * (1 - (jag if i % 2 else 0) + r.uniform(-.06, .06))
            P.append((q * math.cos(a), q * math.sin(a), z0 + (jag * .55 * r0 if i % 2 else 0)))
            C.append(col0)
        if r1 <= 0:
            P.append((r.uniform(-.06, .06), r.uniform(-.06, .06), z1))
            C.append(col1)
            F.extend((k + i, k + (i + 1) % n, k + n) for i in range(n))
        else:
            for i in range(n):
                a = i / n * 2 * math.pi
                P.append((r1 * math.cos(a), r1 * math.sin(a), z1))
                C.append(col1)
            for i in range(n):
                j = (i + 1) % n
                F.extend([(k + i, k + j, k + n + j), (k + i, k + n + j, k + n + i)])
    cone(-.4, 2.4, .20, .13, 6, (.10, .062, .036), (.10, .062, .036))
    n = 6
    for q in range(n):
        t = q / n
        z, w = 1.1 + 6.6 * t, 1.95 * (1 - t) ** .85 + .32
        dark = np.array((.016, .042, .020)) * (1 + .5 * t)
        cone(z, z + 2.5 - .9 * t, w, 0, 11, tuple(dark * 1.65), tuple(dark), .26)
    return np.array(P), np.array(F), np.array(C)


def leafy(seed):
    """A broad-leaved tree: a trunk and a few lumps of leaves."""
    r = np.random.default_rng(seed)
    P, F, C = [], [], []
    for i in range(7):
        a = i / 7 * 2 * math.pi
        for z, q in ((-.4, .24), (3.2, .13)):
            P.append((q * math.cos(a), q * math.sin(a), z))
            C.append((.13, .095, .065))
    for i in range(7):
        a, b = 2 * i, 2 * ((i + 1) % 7)
        F += [(a, b, b + 1), (a, b + 1, a + 1)]
    for q in range(6):
        c = np.array((r.uniform(-1.2, 1.2), r.uniform(-1.2, 1.2), r.uniform(3.2, 5.8))) if q else np.array((0, 0, 4.6))
        R = r.uniform(1.1, 1.7) if q else 2.0
        k, nu, nv = len(P), 9, 5
        for v in range(nv + 1):
            th = v / nv * math.pi
            for u in range(nu):
                a = (u + .5 * (v % 2)) / nu * 2 * math.pi
                w = R * r.uniform(.84, 1.1)
                p = c + w * np.array((math.sin(th) * math.cos(a), math.sin(th) * math.sin(a), .82 * math.cos(th)))
                P.append(tuple(p))
                C.append(tuple(np.array((.060, .105, .022)) * (.55 + .75 * (math.cos(th) * .5 + .5)) * r.uniform(.85, 1.15)))
        for v in range(nv):
            for u in range(nu):
                a, b = k + v * nu + u, k + v * nu + (u + 1) % nu
                F += [(a, b, b + nu), (a, b + nu, a + nu)]
    return np.array(P), np.array(F), np.array(C)


def stone(seed):
    r = np.random.default_rng(seed)
    P, F, C = [], [], []
    nu, nv = 7, 4
    for v in range(nv + 1):
        th = v / nv * math.pi
        for u in range(nu):
            a = (u + .5 * (v % 2)) / nu * 2 * math.pi
            w = r.uniform(.72, 1.1) if 0 < v < nv else .8
            P.append((w * math.sin(th) * math.cos(a), .8 * w * math.sin(th) * math.sin(a), .62 * w * math.cos(th) + .18))
            C.append(tuple(np.array((.25, .235, .215)) * (.75 + .25 * math.cos(th)) * r.uniform(.85, 1.15)))
    for v in range(nv):
        for u in range(nu):
            a, b = v * nu + u, v * nu + (u + 1) % nu
            F += [(a, b, b + nu), (a, b + nu, a + nu)]
    return np.array(P), np.array(F), np.array(C)


def tuft(seed):
    r = np.random.default_rng(seed)
    P, F, C = [], [], []
    for q in range(9):
        a, d, h, w = r.uniform(0, 6.28), r.uniform(0, .25), r.uniform(.25, .6), .035
        x, y = d * math.cos(a), d * math.sin(a)
        k = len(P)
        P += [(x - w * math.sin(a), y + w * math.cos(a), -.05), (x + w * math.sin(a), y - w * math.cos(a), -.05), (x + .55 * h * math.cos(a), y + .55 * h * math.sin(a), h)]
        C += [(.07, .085, .022)] * 2 + [(.22, .20, .075)]
        F.append((k, k + 1, k + 2))
    return np.array(P), np.array(F), np.array(C)


def scatter(sc, link, name, models, spots, mat, rng, smooth=False, tint=.22):
    """spots: rows of x, y, z, size. Every one turned and coloured a bit differently."""
    if not len(spots):
        return
    which = rng.integers(0, len(models), len(spots))
    PP, FF, CC, base = [], [], [], 0
    for k, (P, F, C) in enumerate(models):
        S = spots[which == k]
        n = len(S)
        if not n:
            continue
        a = rng.uniform(0, 2 * math.pi, n)
        c, s = np.cos(a)[:, None], np.sin(a)[:, None]
        z = S[:, 3, None]
        tall = z * rng.uniform(.85, 1.2, n)[:, None]
        Q = np.stack([(P[None, :, 0] * c - P[None, :, 1] * s) * z + S[:, 0, None], (P[None, :, 0] * s + P[None, :, 1] * c) * z + S[:, 1, None], P[None, :, 2] * tall + S[:, 2, None]], -1)
        shade = rng.uniform(1 - tint, 1 + tint, (n, 1, 1)) * (1 + rng.uniform(-.12, .12, (n, 1, 3)))
        PP.append(Q.reshape(-1, 3))
        CC.append((C[None] * shade).reshape(-1, 3))
        FF.append((F[None] + np.arange(n)[:, None, None] * len(P) + base).reshape(-1, 3))
        base += n * len(P)
    link(sc, bpy.data.objects.new(name, raw_mesh(name, np.concatenate(PP), np.concatenate(FF), [mat], None, np.concatenate(CC), smooth)))


def free_of_roads(L, x, y, gap):
    ok = np.ones(len(x), bool)
    for k in L.side:
        ok &= np.abs(L.sample(L.side[k], x, y)) > L.road[k] / 2 + gap
    return ok


def spots(L, rng, step, lo, hi):
    """A loose grid of places over the whole map: x, y, height, size."""
    gx, gy = np.meshgrid(np.arange(land.X0 + 4, land.X0 + land.NX - 4, step), np.arange(land.Y0 + 4, land.Y0 + land.NY - 4, step), indexing="ij")
    x, y = (gx + rng.uniform(-.48, .48, gx.shape) * step).reshape(-1), (gy + rng.uniform(-.48, .48, gy.shape) * step).reshape(-1)
    return x, y, L.sample(L.H, x, y), rng.uniform(lo, hi, len(x))


def plants(sc, link):
    L = land.land()
    rng = np.random.default_rng(11)
    green = node_material("DDM site plants", (.030, .065, .025), .95)
    pale = node_material("DDM site straw", (.12, .13, .045), .95)
    rocky = node_material("DDM site stones", (.23, .215, .195), .95, .25, .4, 2)
    a, b, c, d = land.RECT

    def out(x, y, m):                                        # away from the stations and the flat places
        return ~((x > a - m) & (x < b + m) & (y > c - m) & (y < d + m)) & ~((x > -222 - m) & (x < -122 + m) & (y > -40 - m) & (y < 48 + m)) & ~((x > 140 - m) & (x < 172 + m) & (y > 292 - m) & (y < 316 + m))
    x, y, z, s = spots(L, rng, 6.4, .75, 1.35)
    wood = .5 + .9 * land.fbm(x, y, 70, 3, 33) + .35 * land.smooth((y - 120) / 120)
    edge = np.minimum(np.minimum(x - land.X0, land.X0 + land.NX - x), np.minimum(y - land.Y0, land.Y0 + land.NY - y))
    wood = np.maximum(wood, 1.1 * land.smooth(1 - edge / 60))
    wood = np.maximum(wood, .95 * (np.abs(L.sample(L.side["forest"], x, y)) < 26))
    ok = out(x, y, 5) & free_of_roads(L, x, y, 4.6) & (L.sample(L.r, x, y) > 1.12) & (L.sample(L.ds, x, y) > 5.5) & (L.sample(L.lake, x, y) > 1.35) & (L.sample(L.slope, x, y) < .95) & (rng.uniform(0, 1, len(x)) < wood)
    # a few round the test track, between the lanes and beside them
    T = [(-88 + 11 * k + 3 * math.sin(k * 2.3), q * (70 + 4 * math.sin(k * 1.7)), 0, .8 + .4 * abs(math.sin(k * 3.1))) for k in range(29) for q in (-1, 1) if not (q > 0 and (abs(-88 + 11 * k + 57) < 10 or abs(-88 + 11 * k - 200) < 10))]
    T += [(x1, q * 22.5, 0, .6 + .1 * (x1 % 3)) for x1 in (66, 78, 139, 176) for q in (-1, 1)]
    A = np.vstack([np.column_stack([x, y, z, s])[ok], T])
    broad = land.noise(A[:, 0], A[:, 1], 45, 51) + rng.uniform(-.5, .5, len(A)) > .42
    scatter(sc, link, "Site firs", [fir(k) for k in range(4)], A[~broad], green, rng)
    scatter(sc, link, "Site trees", [leafy(k) for k in range(3)], A[broad], green, rng, True)
    L.crowns = set()
    for q in A:
        L.thing(q[0], q[1], .28 * q[3])
        L.crowns.add((q[0], q[1]))
    # stones: at the foot of the quarry walls, along the stream, here and there
    x, y, z, s = spots(L, rng, 3.1, .18, .75)
    r, w = L.sample(L.r, x, y), L.sample(L.ds, x, y)
    p = .02 + .30 * ((r > .57) & (r < 1.0)) + .22 * ((w > 2.4) & (w < 6)) + .12 * (L.sample(L.slope, x, y) > .7)
    ok = out(x, y, 1) & free_of_roads(L, x, y, 1.4) & (L.sample(L.lake, x, y) > 1.1) & (r > .56) & (rng.uniform(0, 1, len(x)) < p)
    A = np.column_stack([x, y, z, s * np.where(r < 1.0, 1.35, 1)])[ok]
    T = np.array([(-60 + 14 * k, q * (25 + 3 * math.sin(k)), 0, .25 + .35 * abs(math.sin(k * 2))) for k in range(18) for q in (-1, 1)])
    scatter(sc, link, "Site stones", [stone(k) for k in range(5)], np.vstack([A, T]), rocky, rng, False, .2)
    # grass beside the roads, where the camera is
    x, y, z, s = spots(L, rng, 1.9, .7, 1.5)
    near = np.zeros(len(x), bool)
    for k in L.side:
        near |= np.abs(L.sample(L.side[k], x, y)) < 15
    near |= (x > a) & (x < b) & (y > c) & (y < d) & (np.abs(np.abs(y) - 22) < 5) & (x > 42) | (x > a) & (x < b) & (np.abs(y) > 50) & (np.abs(y) < 76)
    inside = (x > a) & (x < b) & (y > c) & (y < d)
    ok = near & (inside | out(x, y, 1)) & free_of_roads(L, x, y, .5) & (L.sample(L.r, x, y) > 1.05) & (L.sample(L.ds, x, y) > 3) & (rng.uniform(0, 1, len(x)) < .62) & ~((y > 46) & (y < 79) & ((np.abs(x + 57) < 6.5) | (np.abs(x - 200) < 6)))
    z = np.where(inside, 0, z)
    scatter(sc, link, "Site grass", [tuft(k) for k in range(5)], np.column_stack([x, y, z, s])[ok], pale, rng)


def mountains(sc, link):
    """Far away, only to look at."""
    n, m = 180, 9
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    R = np.array([430, 520, 640, 760, 880, 1000, 1150, 1300, 1500])
    tall = np.array([-4, 18, 62, 110, 150, 185, 205, 190, 120])
    A, Q = np.meshgrid(a, R, indexing="ij")
    x, y = 20 + Q * np.cos(A), 110 + Q * np.sin(A)
    k = .62 + .75 * land.fbm(x, y, 420, 4, 61)
    z = tall[None] * np.maximum(.12, k) + 24 * land.fbm(x, y, 130, 3, 62) * (tall[None] / 150)
    i = np.arange(n)[:, None] * m + np.arange(m - 1)[None]
    j = ((np.arange(n) + 1) % n)[:, None] * m + np.arange(m - 1)[None]
    F = np.stack([i, i + 1, j + 1, j], -1).reshape(-1, 4)
    green, rock, snow = np.array((.040, .062, .028)), np.array((.16, .15, .145)), np.array((.72, .75, .80))
    c = mixed(green * np.ones(x.shape + (3,)), rock, land.smooth((z - 70 + 30 * land.fbm(x, y, 90, 3, 63)) / 60))
    c = mixed(c, snow, land.smooth((z - 165 + 30 * land.fbm(x, y, 70, 3, 64)) / 25))
    mat = node_material("DDM site mountains", (.10, .13, .13), 1, .15, 0, .05)
    link(sc, bpy.data.objects.new("Mountains", raw_mesh("Mountains", np.stack([x, y, z], -1).reshape(-1, 3), F, [mat], None, c.reshape(-1, 3), False)))
    # the meadow between the map and the mountains
    t = np.linspace(0, 2 * math.pi, 72, endpoint=False)
    co = np.vstack([np.column_stack([20 + q * np.cos(t), 110 + q * np.sin(t), np.full(72, h)]) for q, h in ((250, -6), (470, 4))])
    F = np.array([(i, 72 + i, 72 + (i + 1) % 72, (i + 1) % 72) for i in range(72)])
    link(sc, bpy.data.objects.new("Meadow", raw_mesh("Meadow", co, F, [mat], None, np.tile((.07, .09, .03), (144, 1)), True)))


# ---------------------------------------------------------------- things people built
def model(name, make):
    me = bpy.data.meshes.get(name)
    if me is None:
        b = Builder(name)
        make(b)
        me = b.write(bpy.data.meshes.new(name))
    return me


def hall(b):
    """A workshop with three gates, 30 x 14 m. Gates look to +x."""
    b.box(-7, 7, -15, 15, 0, .25, "Silver", 0)
    b.box(-7, 6.8, -15, 15, .2, 6.4, "White", 0)
    for k in range(31):
        b.box(6.8, 6.86, -15 + k, -14.9 + k, .2, 6.4, "Silver", 0)
    b.prism([(-7.4, 6.3), (7.4, 6.3), (7.4, 6.6), (0, 8.3), (-7.4, 6.6)], -15.4, 15.4, "Dark grey", 0)
    for y in (-9.5, 0, 9.5):
        b.box(6.75, 6.95, y - 2.9, y + 2.9, 0, 5.2, "Dark steel", 0)
        for z in range(5):
            b.box(6.9, 7.0, y - 2.6, y + 2.6, .15 + z, 1.05 + z, "Petrol", 0)
        b.box(6.9, 7.3, y - 3.1, y + 3.1, 5.25, 5.4, "Signal orange", 0)
    for y in (-4.75, 4.75):
        b.box(6.8, 6.95, y - 1.0, y + 1.0, 2.6, 4.2, "Cab glass", 0)
    for y in (-12, -4, 4, 12):
        b.cyl((-3, y, 7.2), (-3, y, 8.4), .35, "Silver", 12)


def container(b):
    b.box(-3.03, 3.03, -1.22, 1.22, 0, 2.6, "Paint", .02)
    for k in range(24):
        for s in (-1, 1):
            b.box(-2.9 + k * .25, -2.78 + k * .25, s * 1.22 - .03, s * 1.22 + .03, .15, 2.45, "Paint", 0)
    for x in (-3, 3):
        for y in (-1.2, 1.2):
            b.box(x - .07, x + .07, y - .07, y + .07, 0, 2.62, "Dark steel", 0)


def office(b):
    container(b)
    for x in (-1.6, 1.6):
        b.box(x - .6, x + .6, -1.29, -1.2, 1.0, 2.0, "Cab glass", 0)
    b.box(-.45, .45, -1.29, -1.2, .1, 2.1, "White", 0)


def tank(b):
    for x in (-1.6, 1.6):
        b.box(x - .15, x + .15, -1, 1, 0, .8, "Dark steel", 0)
    b.cyl((-2.6, 0, 1.7), (2.6, 0, 1.7), 1.1, "White", 24)
    b.box(-2.0, 2.0, -1.12, -1.06, 1.4, 1.9, "Signal orange", 0)
    b.box(3.2, 3.8, -.35, .35, 0, 1.6, "Petrol", .03)
    b.box(3.15, 3.2, -.25, .25, 1.0, 1.4, "Lens white", 0)


def mast(b):
    b.cyl((0, 0, 0), (0, 0, 11), .13, "Silver", 10, r2=.08)
    b.box(-.1, .1, -1.1, 1.1, 10.8, 11, "Dark steel", 0)
    for y in (-.9, -.3, .3, .9):
        b.box(.05, .35, y - .22, y + .22, 10.7, 11.1, "Lens white", 0)


def silo(b):
    """The loading silo: you drive through under it, along x. The chute is at 0, 0."""
    for x in (-3.2, 3.2):
        for y in (-3.6, 3.6):
            b.box(x - .22, x + .22, y - .22, y + .22, 0, 7.2, "Machine yellow", 0)
            b.box(x - .5, x + .5, y - .5, y + .5, 0, .35, "Silver", 0)
    for x in (-3.2, 3.2):
        b.box(x - .18, x + .18, -3.6, 3.6, 6.6, 7.0, "Machine yellow", 0)
    for y in (-3.6, 3.6):
        b.box(-3.2, 3.2, y - .18, y + .18, 6.6, 7.0, "Machine yellow", 0)
        for s in (-1, 1):
            b.cyl((-3.2 * s, y, .8), (3.2 * s, y, 6.5), .07, "Steel", 8)
    for z0, z1, r0, r1 in ((5.6, 7.4, .6, 2.9), (7.4, 12.4, 3.1, 3.1), (12.4, 13.5, 3.1, .6)):
        b.cyl((0, 0, z0), (0, 0, z1), r0, "Silver", 28, r2=r1)
    for z in (7.5, 9.1, 10.7, 12.3):
        b.cyl((0, 0, z - .08), (0, 0, z + .08), 3.17, "Dark steel", 28)
    b.cyl((0, 0, 5.1), (0, 0, 5.7), .55, "Dark steel", 16)
    for y in (-2.6, 2.6):
        b.box(-3.5, -3.3, y - .25, y + .25, 5.0, 5.9, "Lens amber", .03)


def belt(b):
    """A conveyor, 26 m long, rising to 13 m along x."""
    L, H = 26.0, 12.2
    for y in (-.55, .55):
        b.prism([(0, .6), (0, 1.0), (L, H + 1.0), (L, H + .6)], y - .05, y + .05, "Machine yellow", 0)
    b.prism([(0, .85), (0, .95), (L, H + .95), (L, H + .85)], -.5, .5, "Rubber", 0)
    for k in range(1, 5):
        x = L * k / 5
        for y in (-.7, .7):
            b.box(x - .08, x + .08, y - .08, y + .08, -.5, H * k / 5 + .7, "Dark steel", 0)
        b.box(x - .06, x + .06, -.7, .7, H * k / 10, H * k / 10 + .12, "Dark steel", 0)


def crusher(b):
    """Hopper in front of the ramp (the edge is at x = 0, the hopper behind it), crusher and belts."""
    x0, x1 = -7.9, -.1
    b.box(x0 - .25, x0, -5.7, 5.7, 0, 3.4, "Petrol", 0)
    for y in (-5.7, 5.5):
        b.box(x0, x1, y, y + .2, 0, 3.4, "Petrol", 0)
    b.box(x1 - .1, x1, -5.6, 5.6, 0, 2.4, "Dark steel", 0)
    b.box(-1.5, -1.0, -5.5, 5.5, 2.35, 2.95, "Rubber", .06)
    for y in (-3, 0, 3):
        b.box(-1.05, x1, y - .1, y + .1, 2.2, 2.5, "Machine yellow", 0)
    for k in range(9):
        b.box(x0, x1, -5.0 + k * 1.22, -4.86 + k * 1.22, 1.15, 1.35, "Steel", 0)
    b.box(x0, x1, -5.5, 5.5, .1, .5, "Black", 0)
    for y in (-5.9, 5.9):
        for x in (x0, -4, x1 - .3):
            b.box(x - .12, x + .12, y - .12, y + .12, 0, 3.6, "Machine yellow", 0)
    b.box(-13.5, -8.3, -2.4, 2.4, .8, 4.6, "Machine yellow", .05)
    b.box(-12.8, -9.2, -2.9, 2.9, 1.6, 3.4, "Dark grey", .05)
    b.cyl((-11, -3.1, 2.6), (-11, -2.85, 2.6), 1.1, "Dark steel", 24)
    b.box(-13, -8.8, -2.0, 2.0, 0, .8, "Dark steel", 0)
    b.box(-12.4, -9.8, -1.3, 1.3, 4.6, 5.6, "Silver", .04)


def deck(b):
    """The bridge, along x, its road at 0."""
    n = land.BRIDGE + .6
    b.alias["Paint"] = ("DDM bridge", (.20, .185, .16))
    b.box(-n, n, -4.9, 4.9, -.45, -.02, "Paint", 0)
    for y in (-4.2, -1.4, 1.4, 4.2):
        b.box(-n, n, y - .16, y + .16, -1.1, -.45, "Dark steel", 0)
    for x in (-n + .1, n - .9):
        b.box(x, x + .8, -5.2, 5.2, -4.2, -.45, "Paint", 0)
    for s in (-1, 1):
        for k in range(8):
            x = -n + .2 + k * (2 * n - .4) / 7
            b.box(x - .06, x + .06, s * 4.75 - .06, s * 4.75 + .06, 0, 1.1, "Machine yellow", 0)
        for z in (.55, 1.05):
            b.box(-n, n, s * 4.75 - .04, s * 4.75 + .04, z - .07, z + .07, "Machine yellow", 0)


def digger(b):
    """A parked excavator."""
    for y in (-1.25, 1.25):
        b.box(-2.1, 2.1, y - .3, y + .3, .12, .95, "Rubber", .25)
        b.box(-1.7, 1.7, y - .34, y + .34, .35, .72, "Dark steel", .1)
    b.box(-1.0, 1.0, -1.1, 1.1, .5, 1.1, "Dark steel", 0)
    b.box(-2.4, 1.2, -1.4, 1.4, 1.15, 1.45, "Dark grey", .03)
    b.box(-2.5, -.4, -1.4, 1.4, 1.45, 2.6, "Machine yellow", .10)
    b.box(-.3, 1.3, .25, 1.4, 1.45, 3.1, "Machine yellow", .06)
    b.box(-.2, 1.36, .35, 1.43, 2.0, 2.95, "Cab glass", .03)
    b.prism([(.9, 1.6), (1.4, 1.5), (4.1, 4.3), (4.0, 4.9), (3.4, 4.7)], -.6, -.1, "Machine yellow", .04)
    b.prism([(3.6, 4.9), (4.3, 4.8), (5.6, 1.9), (5.2, 1.8)], -.52, -.18, "Machine yellow", .04)
    b.prism([(5.1, 1.9), (5.7, 1.9), (6.0, 1.0), (5.2, .5), (4.6, 1.0)], -.95, .25, "Dark steel", .04)
    b.cyl((1.6, -.35, 1.7), (3.2, -.35, 3.7), .09, "Chrome", 10)


def heap(b):
    b.cyl((0, 0, -.3), (0, 0, 3.4), 5.2, "Sand", 26, r2=.4)


def sign(b):
    for y in (-1.5, 1.5):
        b.box(-.05, .05, y - .05, y + .05, 0, 2.9, "Steel", 0)
    b.box(-.04, .04, -2.1, 2.1, 1.0, 2.95, "Petrol", 0)
    b.box(-.055, -.04, -2.05, 2.05, 1.05, 1.12, "Signal orange", 0)


def rail(b):
    """Four metres of guard rail along x."""
    for x in (-2, 0):
        b.box(x - .05, x + .05, -.06, .06, -.6, .78, "Steel", 0)
    for z in (.48, .68):
        b.box(-2, 2, -.1, -.06, z - .07, z + .07, "Silver", 0)
    b.box(-2, 2, -.085, -.06, .5, .66, "Steel", 0)


def tyres(b):
    for k in range(3):
        b.cyl((0, 0, k * .36), (0, 0, k * .36 + .33), .55, "Rubber", 20, bevel=.06)


def log(b):
    b.cyl((-3, 0, .3), (3, 0, .3), .28, "Wood", 12)


def fence(b):
    for x in (-1.5, 1.5):
        b.box(x - .04, x + .04, -.04, .04, 0, 2.0, "Steel", 0)
    for z in (.15, 1.95):
        b.box(-1.5, 1.5, -.02, .02, z - .03, z + .03, "Steel", 0)
    for k in range(14):
        b.box(-1.5 + k * .22, -1.485 + k * .22, -.01, .01, .15, 1.95, "Silver", 0)


def yards(sc, link):
    L = land.land()

    def put(name, make, x, y, yaw=0.0, z=None, scale=1.0):
        o = link(sc, bpy.data.objects.new(name, model("Site " + name, make)))
        o.matrix_basis = Matrix.Translation((x, y, land.ground(x, y) if z is None else z)) @ Matrix.Rotation(math.radians(yaw), 4, "Z") @ Matrix.Scale(scale, 4)
        return o

    def block(x, y, dx, dy, top=50.0):                       # something square you can run into
        for a, b in (((-dx, -dy), (dx, -dy)), ((dx, -dy), (dx, dy)), ((dx, dy), (-dx, dy)), ((-dx, dy), (-dx, -dy))):
            L.wall(x + a[0], y + a[1], x + b[0], y + b[1], top)
    # the yard
    put("hall", hall, -118, -24, 0)
    block(-118, -24, 7, 15)
    for x, y, yaw, c in ((-88, 26, 90, "Berry red"), (-88, 33, 90, "Petrol"), (-84.8, 30, 90, "Sand"), (4, -23.4, 0, "Signal orange"), (11, -23.4, 0, "Petrol"), (24, 24, 8, "Sand")):
        def box(b, c=c):
            b.alias["Paint"] = (c, rules.COLOUR[c])
            container(b)
        put("container " + c, box, x, y, yaw)
        block(x, y, *((1.2, 3) if yaw == 90 else (3, 1.2)), 2.6)

    def pair(b):
        b.alias["Paint"] = ("White", (.80, .80, .78))
        office(b)
    for z in (0, 2.65):
        put("office", pair, -18, 24.5, 0, z)
    block(-18, 24.5, 3, 1.2)
    put("tank", tank, -2, 25, 0)
    block(-2, 25, 3, 1, 3)
    for x, y, yaw in ((-40, 21.5, -90), (-40, -21.5, 90), (30, 21.5, -90), (30, -21.5, 90), (-150, 42, -90), (-196, -30, 60), (70, 232, -60), (104, 190, 100)):
        put("mast", mast, x, y, yaw)
        L.thing(x, y, .2)
    for k in range(12):
        put("fence", fence, -103 + k * 3, 52.5, 0)
    # the quarry
    x, y, z = land.CHUTE
    g = land.QUARRY[4]
    put("silo", silo, x, y, 0, g)
    for a in (-3.2, 3.2):
        for b in (-3.6, 3.6):
            L.thing(x + a, y + b, .4)
    put("belt", belt, x + 27.5, y + 7, 194, g)
    for a, b, s in ((x + 29, y + 8.5, 1.1), (x + 24, y + 17, .9), (60, 232, 1.2), (72, 238, .8)):
        put("heap", heap, a, b, a * 9, None, s)
        L.thing(a, b, 4.2 * s, 3)
    put("digger", digger, 80, 240, 70)
    L.thing(80, 240, 2)
    put("digger", digger, x + 18, y + 14, 20)
    L.thing(x + 18, y + 14, 2)
    # the crusher
    ex, ey, top = land.DOCK
    put("crusher", crusher, ex, ey, 0, 0)
    L.wall(ex - 8, ey - 5.7, ex - .4, ey - 5.7, 3.4)
    L.wall(ex - 8, ey + 5.7, ex - .4, ey + 5.7, 3.4)
    L.wall(ex - 8, ey - 5.7, ex - 8, ey + 5.7, 3.4)
    L.wall(ex - 1.25, ey - 5.5, ex - 1.25, ey + 5.5, 50, .3)  # the bumper: the tail stops over the hopper
    put("belt", belt, ex - 12, ey - 1, -78, -.4, .62)
    for a, b, s in ((ex - 8.6, ey - 17.8, 1.15), (ex - 20, ey - 22, .9)):
        put("heap", heap, a, b, 0, 0, s)
        L.thing(a, b, 4 * s, 3)
    for k in range(9):
        for s in (-1, 1):
            put("tyres", tyres, ex + 2 + k * 4.4, ey + s * 6.0, k * 40)
    # the bridge
    C = L.bridge
    yaw = math.atan2(C[4], C[3])
    W = L.way["haul"]
    up = math.atan(float(np.interp(C[5] + 4, W[:, 5], W[:, 2]) - np.interp(C[5] - 4, W[:, 5], W[:, 2])) / 8)
    o = put("bridge", deck, C[0], C[1])
    o.matrix_basis = Matrix.Translation((C[0], C[1], C[2])) @ Matrix.Rotation(yaw, 4, "Z") @ Matrix.Rotation(-up, 4, "Y")
    for s in (-1, 1):
        n = land.BRIDGE
        L.wall(*(C[0] + a * n * C[3] - s * 4.75 * C[4] for a in (-1,)), *(C[1] + a * n * C[4] + s * 4.75 * C[3] for a in (-1,)), C[0] + n * C[3] - s * 4.75 * C[4], C[1] + n * C[4] + s * 4.75 * C[3], C[2] + 1.1)
    # guard rails on the outside of the mountain road
    W = L.way["mountain"]
    for q in W[(W[:, 5] > 45) & (W[:, 5] < W[-1, 5] - 30)][::7]:
        for s in (-1, 1):
            x, y = q[0] - s * 4.0 * q[4], q[1] + s * 4.0 * q[3]
            fx, fy = q[0] - s * 10 * q[4], q[1] + s * 10 * q[3]
            if L.height(fx, fy) < q[2] - 1.6:
                o = put("rail", rail, x, y, math.degrees(math.atan2(q[4], q[3])) + (0 if s > 0 else 180), q[2])
                L.thing(x, y, .25, q[2] + .8)
                L.thing(x + 1.8 * q[3], y + 1.8 * q[4], .25, q[2] + .8)
    for a, b, yaw in ((-186, 70, 100), (-196, 112, 108), (-163, 198, 50), (-60, 268, -10)):
        for k in range(3):
            put("log", log, a + (6 + k * .7) * math.cos(math.radians(yaw - 90)), b + (6 + k * .7) * math.sin(math.radians(yaw - 90)), yaw + k * 3)
    for a, b in ((-44, 112), (-32, 145), (-14, 172), (20, 212)):
        put("post", track.post, a, b)


def signs(sc, link):
    paint = make_material("DDM markings", (.80, .78, .70), 0, 1)

    def word(text, M, size):
        c = bpy.data.curves.new("Sign", "FONT")
        c.body, c.size, c.align_x = text, size, "CENTER"
        c.materials.append(paint)
        o = link(sc, bpy.data.objects.new("Sign", c))
        o.matrix_basis = M @ Matrix.Translation((-.07, 0, 0)) @ Matrix.Rotation(-math.pi / 2, 4, "Z") @ Matrix.Rotation(math.pi / 2, 4, "X")

    def stand(x, y, yaw, big, small):
        M = Matrix.Translation((x, y, land.ground(x, y))) @ Matrix.Rotation(math.radians(yaw), 4, "Z")
        link(sc, bpy.data.objects.new("Board", model("Site sign", sign))).matrix_basis = M
        if big:
            word(big, M @ Matrix.Translation((0, 0, 1.75)), 1.1)
        word(small, M @ Matrix.Translation((0, 0, 1.28 if big else 1.75)), .42 if big else .62)
    for k, (x, y, yaw, name, _) in track.STATIONS.items():   # a board at the start of every station
        x = {"EIGHT": 60, "ONE": -14}.get(k, x + 3)
        stand(x, y + (8.5 if k != "ONE" else 15), 0, track.DIGITS[k], name)
    for x, y, yaw, name in ((-49, 66, 90, "Quarry"), (-99, 9, 180, "Crusher"), (-171, 47, 100, "Forest track"), (208, 64, 90, "Mountain road"), (42, 214, 0, "Loading silo"), (-158, 207, 45, "Ford")):
        stand(x, y, yaw, "", name)


def small_things(sc, link):
    def stand(name, make, S):
        for x, y, s in S:
            o = link(sc, bpy.data.objects.new(name, model(name, make)))
            o.location, o.scale, o.rotation_euler = (x, y, land.ground(x, y)), (s, s, s), (0, 0, x * 7.3 + y)
    R, E = track.LANE, track.EDGE
    stand("Test cone", track.cone, [(x, y, 1) for x, y in track.CONES] + [(E - .6, -R + y, 1) for y in (-11, 11)])
    stand("Test post", track.post, [(-70 + 10 * k, s * 19, 1) for k in range(11) for s in (-1, 1)] + [(x, R + s * 6.2, 1) for x in (-20, 0, 20, 45, 62, 76) for s in (-1, 1)] + [(x, s * 6.2, 1) for x in (45, 62, 80) for s in (-1, 1)]
          + [(x, -R + s * 5.6, 1) for x in (0, 24, 33, 57) for s in (-1, 1)])


# ---------------------------------------------------------------- light
def sky(sc, link):
    w = bpy.data.worlds.get("DDM sky")
    if w is None:
        w = bpy.data.worlds.new("DDM sky")
        if w.node_tree is None:
            w.use_nodes = True
        N, L = w.node_tree.nodes, w.node_tree.links
        N.clear()
        out, bg, co, sep, ramp = (N.new(q) for q in ("ShaderNodeOutputWorld", "ShaderNodeBackground", "ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeValToRGB"))
        E = ramp.color_ramp.elements
        E[0].position, E[0].color = .0, (.22, .20, .15, 1)
        E[1].position, E[1].color = 1.0, (.10, .24, .56, 1)
        for p, c in ((.49, (.26, .25, .20)), (.502, (.72, .78, .84)), (.56, (.36, .56, .86)), (.72, (.14, .33, .74))):
            E.new(p).color = (*c, 1)
        ma = N.new("ShaderNodeMapRange")
        ma.inputs["From Min"].default_value = -1
        L.new(co.outputs["Generated"], sep.inputs[0])
        L.new(sep.outputs["Z"], ma.inputs["Value"])
        L.new(ma.outputs[0], ramp.inputs[0])
        L.new(ramp.outputs[0], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = .62
        L.new(bg.outputs[0], out.inputs["Surface"])
    sc.world = w
    for k in ("AgX - Medium High Contrast", "Medium High Contrast"):
        try:
            sc.view_settings.look = k
            break
        except TypeError:
            pass
    s = bpy.data.lights.new("Site sun", "SUN")
    s.energy, s.color, s.angle = 6.0, (1.0, .86, .66), math.radians(.6)
    o = link(sc, bpy.data.objects.new("Site sun", s))
    o.rotation_euler = Vector((.55, .62, -.62)).to_track_quat("-Z", "Y").to_euler()


def build(sc, link):
    L = land.land()
    L.things.clear()
    test_ground(sc, link)
    terrain(sc, link)
    waters(sc, link)
    plants(sc, link)
    mountains(sc, link)
    yards(sc, link)
    signs(sc, link)
    small_things(sc, link)
    sky(sc, link)
