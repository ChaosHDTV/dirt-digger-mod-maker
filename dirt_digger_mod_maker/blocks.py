# SPDX-License-Identifier: GPL-3.0-or-later
"""Building blocks: pieces for the game's construction tool. Shapes from a few numbers, or your own models with collision made by itself."""
import io
import json
import re
import zipfile
from types import SimpleNamespace

import bpy
import numpy as np
from bpy.props import StringProperty
from mathutils import Matrix, Vector

from . import build, glb, importer, live, ops, rules
from .model import GEOMETRY, apply, labels
from .shapes import Builder, attach, world_of

MOST, TRIS, HULLS, COLOURS, BYTES = 64, 20000, 32, 8, 8 * 1024 * 1024
STD = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], "f4")      # x along, y across, z up  ->  the file's axes (+Y up)
DENSITY = {"concrete": 2400, "steel": 7850, "galvanised": 7850, "timber": 600, "stone": 2650, "rubber": 1150, "painted": 7850, "model": 2400}
METAL = ("steel", "galvanised", "painted")
LOOK = {"concrete": ("Concrete", (.40, .39, .37)), "steel": ("Weathered steel", (.16, .085, .05)), "galvanised": ("Galvanised", (.42, .44, .46)), "timber": ("Timber", (.30, .19, .09)), "stone": ("Granite", (.28, .27, .26)),
        "rubber": ("Rubber", (.018, .018, .018))}
KINDS = {"BOX": "block", "RAMP": "ramp", "FENCE": "fence", "BRIDGE": "bridge"}
READY = (("BLOCK", "Block"), ("WALL", "Wall"), ("BARRIER", "Barrier"), ("RAMP", "Ramp"), ("BRIDGE", "Bridge"), ("FENCE", "Fence"), ("POST", "Fence end post"), ("STEPS", "Steps"))


def pieces(scene):
    return sorted((o for o in scene.objects if o.ddm.role == "PIECE"), key=lambda o: (o.matrix_world.translation.y, o.name))


def piece_of(o):
    while o is not None and o.ddm.role != "PIECE":
        o = o.parent
    return o


def below(o):
    out = [o]
    for q in out:
        out += [c for c in q.children]
    return out


def own_hulls(o):
    return [c for c in below(o) if c.ddm.role == "SHAPE" and c.type == "MESH" and len(c.data.vertices)]


# ---------------------------------------------------------------- shapes from numbers
def draw(o):
    """Draws a piece that is made of numbers about the way the game builds it. The game's own model has more detail."""
    d = o.ddm.piece
    if d.shape == "MODEL" or o.type != "MESH":
        return
    n, c = LOOK.get(d.material) or ("Painted", tuple(d.colour))
    steel = (d.material, LOOK["steel"][1])
    b = Builder(o.name, (n, c), ("Weathered steel", steel[1]))
    L, W, H = d.length, d.width, d.height
    x, y = L / 2, W / 2
    if d.shape == "BOX":
        b.box(-x, x, -y, y, 0, H, "Paint", .03 if d.material not in METAL + ("timber",) else .01)
    elif d.shape == "RAMP":
        if d.material in METAL:
            t = min(.06, H * .3)
            b.prism([(-x, 0), (x, H - t), (x, H), (-x, t)], -y, y, "Paint", .004)
            for s in (-1, 1):
                a = sorted((s * y, s * (y - .05)))
                b.prism([(-x, 0), (x, max(0, H - .28)), (x, H - .01), (-x, .04)], *a, "Paint", .004)
                for k in range(1, 5):
                    px, top = -x + L * k / 4 - .06, H * k / 4 - t
                    if top > .12:
                        b.box(px, px + .06, *a, 0, top, "Paint", .004)
            for k in range(1, int(L / .35)):
                px = -x + k * .35
                z = t + (H - t) * (px + x) / L
                b.box(px - .015, px + .015, -y + .06, y - .06, z - .02, z + .015, "Paint", 0)
        else:
            b.prism([(-x, 0), (x, 0), (x, H)], -y, y, "Paint", .015)
    elif d.shape == "FENCE":
        p, t = d.post / 2, d.thick
        b.box(-p, p, -p, p, -.45, H, "Paint", .006)
        if d.kind != "post":
            if d.rails:
                tall = min(.14, H / d.rails * .7)
                for k in range(d.rails):
                    z = H - .08 - tall / 2 - k * (H - .25) / max(1, d.rails - 1 if d.rails > 1 else 1) * (1 if d.rails > 1 else 0)
                    b.box(0, L, p, p + t, max(0, z - tall / 2), z + tall / 2, "Paint", .005)
            else:
                b.box(0, L, p, p + t, .05, H - .03, "Paint", .005)
    else:
        k, e = d.kerb, d.deck
        g = min(.5, max(.2, L / 24))
        b.box(-x, x, -y, y, 0, e, "Paint", .02)
        if k:
            for s in (-1, 1):
                b.box(-x, x, *sorted((s * y, s * (y - .25))), e, e + k, "Paint", .02)
        for q in np.linspace(-y + .4, y - .4, max(2, round(W / 1.6))):
            b.box(-x + .05, x - .05, q - .12, q + .12, -g, 0, "Second", .004)
        for s in (-1, 1):
            b.box(*sorted((s * x, s * (x - .7))), -y, y, -g - .35, -g, "Paint", .02)
    b.write(o.data)


def size(o):
    """(length, width, height) of a piece."""
    d = o.ddm.piece
    if d.shape == "FENCE":
        return (d.length if d.kind != "post" else d.post), d.post + d.thick, d.height
    if d.shape == "BRIDGE":
        return d.length, d.width, d.deck + d.kerb
    if d.shape != "MODEL":
        return d.length, d.width, d.height
    P = shape_of(o)[0].pos
    return tuple(float(x) for x in (P.max(0) - P.min(0))) if len(P) else (0, 0, 0)


def weigh(o):
    """The weight its material gives it."""
    d, q = o.ddm.piece, DENSITY[o.ddm.piece.material]
    L, W, H = d.length, d.width, d.height
    if d.shape == "BOX":
        kg = L * W * H * q if d.material not in METAL else min(L * W * H * q, 2 * (L * W + L * H + W * H) * .012 * q)      # steel ones are hollow
    elif d.shape == "RAMP":
        kg = (L * L + H * H) ** .5 * W * 195 if d.material in METAL else L * W * H / 2 * q
    elif d.shape == "FENCE":
        kg = d.post ** 2 * (H + .45) * q
        if d.kind != "post":
            kg += L * d.thick * (min(.14, H / d.rails * .7) * d.rails if d.rails else H) * q
        if d.material in METAL:
            kg *= .25
    elif d.shape == "BRIDGE":
        kg = (L * W * d.deck + 2 * L * .25 * d.kerb) * (q if d.material not in METAL else 900) + max(2, round(W / 1.6)) * L * 190 + 2 * W * .7 * .9 * 2400
    else:
        if d.material == "model":                            # by what its colours are called
            sh = shape_of(o)[0]
            n = np.bincount(sh.mat, minlength=len(sh.colours)) if len(sh.tri) else []
            name = sh.colours[int(np.argmax(n))][0].lower() if len(n) else ""
            q = DENSITY["timber"] if re.search("wood|timber|plank", name) else DENSITY["steel"] if re.search("steel|metal|galv|iron|paint|yellow|zinc", name) else q
        kg = volume(o) * q
    L, W, H = size(o)
    kg = max(1, min(200000, 7850 * L * W * H * .98, kg))
    return float(round(kg, -1) if kg > 400 else round(kg, 1))


def mass(o):
    return weigh(o) if o.ddm.piece.auto_mass else o.ddm.piece.mass


# ---------------------------------------------------------------- own models
def base(o):
    """Where the game's zero point of a piece lies: the middle of its base, or the foot of the post."""
    d = o.ddm.piece
    M = world_of(o)
    if d.shape != "MODEL" or not d.centre:
        return M.translation.copy()
    P = [world_of(q) @ Vector(c) for q in below(o) if q.type in GEOMETRY and q.ddm.role != "SHAPE" and not q.hide_render for c in q.bound_box]
    if not P:
        return M.translation.copy()
    lo, hi = [min(p[i] for p in P) for i in range(3)], [max(p[i] for p in P) for i in range(3)]
    if d.kind in ("fence", "post"):                          # its post stands at the near end
        w = min(d.post, hi[0] - lo[0]) / 2
        return Vector((lo[0] + w, (lo[1] + hi[1]) / 2, lo[2]))
    return Vector(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]))


_made = {}                                                   # {piece: (what it was made from, (shape, hulls))}


def stamp(o):
    """Changes when anything of the piece changes."""
    out = [tuple(round(x, 5) for x in base(o)), o.ddm.piece.shape, o.ddm.piece.material]
    for q in below(o):
        a = np.empty(len(q.data.vertices) * 3, "f4") if q.type == "MESH" else np.zeros(3, "f4")
        if q.type == "MESH":
            q.data.vertices.foreach_get("co", a)
        mods = tuple((m.name, m.show_viewport, round(getattr(m, "ratio", 0), 3)) for m in q.modifiers)
        out.append((q.name, q.ddm.role, hash(a.tobytes()), len(q.data.polygons) if q.type == "MESH" else 0, tuple(round(x, 5) for r in world_of(q) for x in r), mods,
                    tuple((m.material.name, build.colour(m.material)[1]) for m in q.material_slots if m.material)))
    return tuple(out)


def shape_of(o):
    """(what is drawn, [(points, triangles)] of the collision), measured from the piece's zero point."""
    k = stamp(o)
    if o.name in _made and _made[o.name][0] == k:
        return _made[o.name][1]
    sh, dg = build.Shape(), bpy.context.evaluated_depsgraph_get()
    inv = Matrix.Translation(-base(o))
    for q in below(o):
        if q.type in GEOMETRY and q.ddm.role != "SHAPE" and not q.hide_render:
            build.read_object(q, dg, inv, sh)
    sh.done()
    sh.squeeze(COLOURS)
    H = []
    for q in own_hulls(o):
        a = np.empty(len(q.data.vertices) * 3, "f4")
        q.data.vertices.foreach_get("co", a)
        H.append(build.hull(apply(inv @ q.matrix_world, a.reshape(-1, 3)), 64))
    if not H and len(sh.pos) and o.ddm.piece.shape == "MODEL":
        H = wrap_up(sh.pos, sh.tri)
    _made[o.name] = k, (sh, H)
    return sh, H


def volume(o):
    """What is really filled, from the closed surface; an open one counts by its collision."""
    sh, H = shape_of(o)
    if not len(sh.tri):
        return 0
    T = sh.pos[sh.tri].astype("f8")
    solid = abs(np.einsum("ij,ij->i", T[:, 0], np.cross(T[:, 1], T[:, 2])).sum()) / 6
    most = sum(room(*h) for h in H)
    return min(solid, most) if solid > most * .03 else most * .3


def room(P, T):
    P = np.asarray(P, "f8")
    if not len(T):
        return 0.0
    Q = P[np.asarray(T)] - P.mean(0)
    return float(np.abs(np.einsum("ij,ij->i", Q[:, 0], np.cross(Q[:, 1], Q[:, 2]))).sum() / 6)


_dirs = np.array([(x, y, z) for x in range(-2, 3) for y in range(-2, 3) for z in range(-2, 3) if (x, y, z) != (0, 0, 0)], "f4")
_dirs /= np.linalg.norm(_dirs, axis=1, keepdims=True)


def tight(P):
    """The convex block round some points, with as many corners as it needs."""
    P = np.unique(np.round(np.asarray(P, "f4"), 4), axis=0)
    if len(P) > 64:
        P = P[np.unique((P @ _dirs.T).argmax(0))]
    return build.hull(P, 128)


def halves(E, ax, c):
    """Edges (n, 2, 3) cut by a plane into both sides."""
    out = []
    for s in (1, -1):
        d = (E[:, :, ax] - c) * s
        keep, cross = (d <= 1e-6).all(1), (d.min(1) < -1e-6) & (d.max(1) > 1e-6)
        X = E[cross].copy()
        if len(X):
            e = d[cross]
            t = (e[:, 0] / (e[:, 0] - e[:, 1]))[:, None]
            P = X[:, 0] + (X[:, 1] - X[:, 0]) * t
            first = e[:, 0] > 0
            X[first, 0], X[~first, 1] = P[first], P[~first]
        out.append(np.concatenate([E[keep], X]))
    return out


def islands(E, most=26):
    """The edges of a model that is put together from many pieces, one set for each block. Small ones go together with their neighbours."""
    P, inv = np.unique(np.round(E.reshape(-1, 3), 4), axis=0, return_inverse=True)
    ed = inv.reshape(-1, 2)
    lab = labels(P, ed)[ed[:, 0]]
    S = [E[lab == k] for k in np.unique(lab)]
    if not 1 < len(S) <= 600:
        return []
    lo, hi = np.array([s.reshape(-1, 3).min(0) for s in S]), np.array([s.reshape(-1, 3).max(0) for s in S])
    keep = list(range(len(S)))
    for i in sorted(keep, key=lambda i: np.prod(hi[i] - lo[i] + .01)):            # what lies inside another one needs no block
        if any(j != i and (lo[j] - .01 <= lo[i]).all() and (hi[j] + .01 >= hi[i]).all() for j in keep):
            keep.remove(i)
    S, lo, hi = [S[i] for i in keep], lo[keep], hi[keep]
    while len(S) > most:
        v = np.prod(hi - lo + .01, 1)
        U = np.prod(np.maximum(hi[:, None], hi[None]) - np.minimum(lo[:, None], lo[None]) + .01, 2) - v[:, None] - v[None]
        np.fill_diagonal(U, 1e9)
        i, j = sorted(divmod(int(U.argmin()), len(S)))
        S[i], lo[i], hi[i] = np.concatenate([S[i], S[j]]), np.minimum(lo[i], lo[j]), np.maximum(hi[i], hi[j])
        del S[j]
        lo, hi = np.delete(lo, j, 0), np.delete(hi, j, 0)
    return S


def wrap_up(pos, tri, most=14):
    """Cuts a model where it has steps, gaps or arches until simple convex blocks fit it closely. The running surface stays where it is."""
    E = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    E = pos[np.unique(np.sort(E, 1), axis=0)].astype("f4")
    whole = tight(E.reshape(-1, 3))
    S = [[E, whole, room(*whole), None]]

    def best(E, v):
        """(how much smaller, both halves) of the best cut."""
        top = (0.0, None)
        P = E.reshape(-1, 3)
        lo, hi = P.min(0), P.max(0)
        for ax in range(3):
            if hi[ax] - lo[ax] < .08:
                continue
            q, n = np.unique(np.round(P[:, ax], 2), return_counts=True)
            ok = (q > lo[ax] + .02) & (q < hi[ax] - .02)
            q, n = q[ok], n[ok]
            q = list(q[np.argsort(-n)[:6]]) + [(lo[ax] + hi[ax]) / 2]
            for c in q:
                A, B = halves(E, ax, float(c))
                if len(A) < 3 or len(B) < 3:
                    continue
                a, b = tight(A.reshape(-1, 3)), tight(B.reshape(-1, 3))
                va, vb = room(*a), room(*b)
                if v - va - vb > top[0]:
                    top = (v - va - vb, ([A, a, va, None], [B, b, vb, None]))
        return top

    def split(S, most):
        total = sum(q[2] for q in S)
        while len(S) < most:
            for q in S:
                if q[3] is None:
                    q[3] = best(q[0], q[2]) if q[2] > .05 * total else (0.0, None)
            i = max(range(len(S)), key=lambda i: S[i][3][0])
            gain, two = S[i][3]
            if two is None or gain < .025 * total:
                break
            S[i:i + 1] = list(two)
        return S
    S = split(S, most)
    I = [[e, h, room(*h), None] for e in islands(E) for h in [tight(e.reshape(-1, 3))]]
    if I and sum(q[2] for q in I) < .9 * sum(q[2] for q in S):                   # put together from beams, plates and posts: one block for each
        S = split(I, 30)
    return [q[1] for q in S if q[2] > 1e-6]


def solids(scene):
    """The collision of every own model, for the see-through view (like solid.blocks)."""
    out = []
    for o in pieces(scene):
        if o.ddm.piece.shape != "MODEL":
            continue
        own, at = own_hulls(o), Matrix.Translation(base(o))
        H = shape_of(o)[1]
        if own and len(own) == len(H):
            out += [(o, q, at, [h], True) for q, h in zip(own, H)]
        else:
            out.append((o, o, at, H, False))
    return out


# ---------------------------------------------------------------- new ones
def free_id(scene, title, me=None):
    a = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:28] or "piece"
    used, n, i = {o.ddm.piece.pid for o in pieces(scene) if o is not me}, a, 2
    while n in used:
        n, i = "%s_%d" % (a, i), i + 1
    return n


def spot(scene, w):
    """Free ground beside the last piece."""
    y = [c.y + size(o)[1] / 2 for o in pieces(scene) for c in [o.matrix_world.translation]]
    return Vector((0, (max(y) + 1.2 + w / 2) if y else 0, 0))


def settle(scene, o, title, keep=False):
    d = o.ddm.piece
    d.ready = False
    d.title = title[:40]
    d.pid = free_id(scene, title, o)
    d.ready = True
    o.ddm.role = "PIECE"


def add(scene, kind):
    """One of the ready pieces. Returns its object."""
    V = {"BLOCK": dict(shape="BOX", kind="block", length=1.5, width=.75, height=.75, material="concrete", grid=.75, price=90), "WALL": dict(shape="BOX", kind="wall", length=2.4, width=.6, height=1.2, material="concrete", grid=.6, price=160),
         "RAMP": dict(shape="RAMP", kind="ramp", length=6, width=3.5, height=1.5, material="painted", grid=.5, price=3800, load_t=40), "BRIDGE": dict(shape="BRIDGE", kind="bridge", length=10, width=4.2, deck=.45, kerb=.3, material="concrete", grid=.5, price=24000, load_t=60),
         "FENCE": dict(shape="FENCE", kind="fence", length=2.4, height=1.2, rails=3, post=.12, thick=.05, material="timber", price=45), "POST": dict(shape="FENCE", kind="post", length=.5, height=1.2, rails=3, post=.12, material="timber", price=15),
         "STEPS": dict(shape="MODEL", kind="block", material="concrete", grid=.6, price=210), "BARRIER": dict(shape="MODEL", kind="barrier", material="concrete", grid=.5, price=140)}[kind]
    title = dict(READY)[kind]
    V["text"] = {"BLOCK": "A block to stack and push against.", "WALL": "A wall unit.", "BARRIER": "A barrier for the edge of a road.", "RAMP": "A ramp to drive up on.", "BRIDGE": "A bridge over a gap.", "FENCE": "A fence bay. Bays snap into a line.",
                 "POST": "The end post of the fence.", "STEPS": "Steps up to a pad."}[kind]
    o = bpy.data.objects.new(title, bpy.data.meshes.new(title))
    scene.collection.objects.link(o)
    d = o.ddm.piece
    d.ready = False
    for k, v in V.items():
        setattr(d, k, v)
    if d.shape == "MODEL":
        b = Builder(title, LOOK["concrete"])
        if kind == "STEPS":
            for k in range(3):
                b.prism([(-.6 + k * .4, 0), (-.2 + k * .4, 0), (-.2 + k * .4, .2 * (k + 1)), (-.6 + k * .4, .2 * (k + 1))], -1.2, 1.2, "Paint", .015)
        else:
            q = [(-.30, 0), (.30, 0), (.30, .08), (.15, .30), (.10, .80), (-.10, .80), (-.15, .30), (-.30, .08)]
            b.prism(q, -1, 1, "Paint", .015)
            b.bm.transform(Matrix.Rotation(np.pi / 2, 4, "Z"))
        b.write(o.data)
        d.centre = True
    w = d.width if d.shape != "MODEL" else 2.4
    settle(scene, o, title)
    o.matrix_basis = Matrix.Translation(spot(scene, w) if len(pieces(scene)) > 1 else Vector())
    draw(o)
    return o


def settled(o):
    """After a number changed: what it is for follows the shape, and it is drawn again."""
    d = o.ddm.piece
    if d.shape in KINDS and (d.kind in ("fence", "post")) != (d.shape == "FENCE") or d.shape in ("RAMP", "BRIDGE") and d.kind != KINDS[d.shape]:
        d.ready = False
        d.kind = KINDS[d.shape]
        d.ready = True
    draw(o)


# ---------------------------------------------------------------- checks
def look(scene, P):
    out, Q = [], pieces(scene)
    stop, warn, tip = ((lambda *a, _k=k, **q: out.append(P(_k, *a, **q))) for k in ("STOP", "WARN", "TIP"))
    if not Q:
        stop("There is no building block yet. Add a ready one, or take a model of your own.", "block", "Add a block")
    if len(Q) > MOST:
        stop("%d pieces, the game takes 64 in one mod." % len(Q))
    ids = [o.ddm.piece.pid for o in Q]
    loose = [o for o in scene.objects if o.type in GEOMETRY and o.ddm.role == "NONE" and piece_of(o) is None and not o.hide_render]
    if loose:
        warn("%s to no piece and will be left out." % ("\"%s\" belongs" % loose[0].name if len(loose) == 1 else "%d objects (\"%s\" ...) belong" % (len(loose), loose[0].name)), "own", "Make it a piece", target=loose[0])
    for o in Q:
        d, n = o.ddm.piece, "\"%s\"" % (o.ddm.piece.title or o.name)
        if not d.title.strip():
            stop("A piece has no name.", "title", "Name it", target=o)
        if not re.fullmatch("[a-z0-9_-]{1,32}", d.pid) or ids.count(d.pid) > 1:
            stop("%s needs an id of its own (1 to 32 small letters, figures, _ or -)." % n, "pid", "Make a new one", target=o)
        for t in (d.title, d.text):
            if rules.filter_trap(t):
                stop("The game's word filter would refuse the words of %s: it finds %s." % (n, rules.filter_trap(t)), target=o)
        L, W, H = size(o)
        if d.shape == "RAMP" and d.height > d.length:
            stop("%s is steeper than 45 degrees. Make it longer or lower." % n, "steep", "Make it longer", target=o)
        elif d.shape == "RAMP" and d.height / d.length > .36:
            warn("%s rises %.0f degrees. Loaded trucks climb about 15 to 20." % (n, np.degrees(np.arctan(d.height / d.length))), target=o)
        most = min(200000, 7850 * L * W * H)
        if not 1 <= mass(o) <= max(1, most):
            stop("%s can't weigh %s kg: solid steel of its size has %s." % (n, "{:,.0f}".format(mass(o)), "{:,.0f}".format(most)), "weight", "Work it out", target=o)
        if d.shape != "MODEL":
            if d.material == "model":
                stop("%s is made of numbers, so it needs a material of the game." % n, "concrete", "Take concrete", target=o)
            continue
        sh, hulls = shape_of(o)
        if not len(sh.tri):
            stop("%s has no model." % n, target=o)
            continue
        if L > 30 or W > 30 or H > 10:
            stop("%s is %.1f x %.1f x %.1f m. The game takes 30 x 30 x 10." % (n, L, W, H), target=o)
        if len(sh.tri) > TRIS:
            stop("%s has %s triangles, the game takes 20,000." % (n, "{:,}".format(len(sh.tri))), "thin", "Make it simpler", target=o)
        if len(hulls) > HULLS:
            stop("%s has %d collision blocks, the game takes 32." % (n, len(hulls)), "autohull", "Let the add-on do it", target=o)
        if abs(float(sh.pos[:, 2].min())) > .5:
            stop("The bottom of %s is %.2f m away from its zero point." % (n, sh.pos[:, 2].min()), "centre", "Stand it on the ground", target=o)
        if own_hulls(o):
            lo, hi = min(h[0][:, 2].min() for h in hulls), max(h[0][:, 2].max() for h in hulls)
            if hi < sh.pos[:, 2].max() - 1.3 or lo > sh.pos[:, 2].min() + .05:
                warn("Your collision blocks don't cover %s from bottom to top. Things would sink in." % n, "autohull", "Let the add-on do it", target=o)
        if d.kind in ("ramp", "bridge") and W < 2.2:
            tip("%s is only %.1f m wide. Trucks need about 3." % (n, W), target=o)
        if any(len(q.material_slots) and any(m.material and build.colour(m.material)[4] for m in q.material_slots) for q in below(o)):
            tip("%s has a picture on it. The game takes only plain colours." % n, target=o)
    return out


def fix(scene, what, o):
    if what == "block":
        ops_show = add(scene, "BLOCK")
        return "Added a block"
    if o is None:
        return None
    d = o.ddm.piece
    if what == "own":
        make_piece(scene, [q for q in scene.objects if q.type in GEOMETRY and q.ddm.role == "NONE" and piece_of(q) is None and not q.hide_render][:1])
    elif what == "title":
        d.title = re.sub(r"\.\d{3}$", "", o.name)[:40]
    elif what == "pid":
        d.pid = free_id(scene, d.title or o.name, o)
    elif what == "steep":
        d.length = min(30, d.height * 4)
    elif what == "weight":
        d.auto_mass = True
    elif what == "concrete":
        d.material = "concrete"
    elif what == "autohull":
        for q in own_hulls(o):
            bpy.data.objects.remove(q, do_unlink=True)
    elif what == "centre":
        d.centre = True
    elif what == "thin":
        n = len(shape_of(o)[0].tri)
        for q in below(o):
            if q.type == "MESH" and q.ddm.role != "SHAPE" and len(q.data.polygons) > 60:
                m = q.modifiers.new("Simpler", "DECIMATE")
                m.ratio = TRIS * .94 / n
    else:
        return None
    return "Done"


# ---------------------------------------------------------------- file
def sheet(o):
    d = o.ddm.piece
    r = lambda x: round(float(x), 4)
    q = {"id": d.pid, "name": d.title.strip(), "kind": d.kind}
    if d.text.strip():
        q["description"] = d.text.strip()
    if d.shape in ("BOX", "RAMP"):
        q["shape"] = {d.shape.lower(): [r(d.length), r(d.width), r(d.height)]}
    elif d.shape == "FENCE":
        q["shape"] = {"fence": {"length": r(d.length), "height": r(d.height), "rails": d.rails, "post": r(d.post), "thickness": r(d.thick)}}
    elif d.shape == "BRIDGE":
        q["shape"] = {"bridge": {"length": r(d.length), "width": r(d.width), "deck": r(d.deck), "kerb": r(d.kerb)}}
    else:
        q["shape"] = {"model": "models/%s.glb" % d.pid}
    q["mass_kg"], q["material"] = round(mass(o), 1), d.material
    if d.material == "painted":
        from .livery import hexed
        q["color"] = hexed(d.colour)
    q["grid_m"], q["price_usd"] = r(d.grid), d.price
    if d.load_t:
        q["load_t"] = r(d.load_t)
    return q


def model_bytes(o):
    """The piece's own .glb: standard axes, no transforms, drawn mesh and UCX_ blocks."""
    sh, H = shape_of(o)
    w, n = glb.Writer(), o.ddm.piece.pid
    prims = []
    for i, (name, rgb, met, ro) in enumerate(sh.colours):
        use, inv = np.unique(sh.tri[sh.mat == i], return_inverse=True)
        if len(use):
            prims.append((w.material(name, rgb, met, ro), sh.pos[use] @ STD.T, sh.nor[use] @ STD.T, inv.reshape(-1, 3)))
    w.node(n, mesh=w.mesh(n, prims))
    for k, (P, T) in enumerate(H[:HULLS]):
        a = "UCX_%s_%02d" % (n, k + 1)
        w.node(a, mesh=w.mesh(a, [(None, np.asarray(P, "f4") @ STD.T, None, T)]))
    return w.data()


def picture(scene):
    """All pieces side by side, big ones in two rows."""
    Q = pieces(scene)[:12]
    p, y = SimpleNamespace(shapes={}, matrix={}), 0.0
    for o in sorted(Q, key=lambda o: -size(o)[0] * size(o)[2]):
        if not len(shape_of(o)[0].pos):
            continue
        sh = shape_of(o)[0]
        lo, hi = sh.pos.min(0), sh.pos.max(0)
        p.shapes[o.name], p.matrix[o.name] = sh, Matrix.Translation((-(lo[0] + hi[0]) / 2, y - lo[1], -min(0, lo[2]) if o.ddm.piece.shape == "BRIDGE" else 0))
        y += float(hi[1] - lo[1]) + .7
    return build.picture(p, (512, 512))


def zip_bytes(scene, man, pic=None):
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(man, indent=1, ensure_ascii=False))
        for o in pieces(scene):
            d = o.ddm.piece
            z.writestr("blocks/%s.json" % d.pid, json.dumps(sheet(o), indent=1, ensure_ascii=False))
            if d.shape == "MODEL":
                g = model_bytes(o)
                if len(g) > BYTES:
                    raise ValueError("The model of \"%s\" has %.1f MB, the game takes 8" % (d.title, len(g) / 1048576))
                z.writestr("models/%s.glb" % d.pid, g)
        if pic:
            z.writestr("preview.png", pic)
    return f.getvalue()


def read(scene, z, pre, names):
    """Fills an empty scene from the blocks of a mod. Returns things worth telling."""
    from .livery import linear
    say, y = [], 0.0
    for n in sorted(n for n in names if re.fullmatch(r"blocks/[^/]+\.json", n))[:MOST]:
        q = json.loads(z.read(pre + n).decode("utf-8-sig"))
        t = str(q.get("name") or q["id"])[:40]
        kind, v = next(iter(q["shape"].items()))
        o = bpy.data.objects.new(t, bpy.data.meshes.new(t))
        scene.collection.objects.link(o)
        d = o.ddm.piece
        d.ready = False
        d.title, d.pid, d.text = t, str(q["id"])[:32], str(q.get("description", ""))[:400]
        d.material = q.get("material", "concrete")
        if q.get("color"):
            d.colour = linear(q["color"])
        d.grid, d.price, d.load_t = q.get("grid_m", .5), int(q.get("price_usd", 0)), q.get("load_t", 0)
        d.auto_mass, d.mass = False, q["mass_kg"]
        o.ddm.role = "PIECE"
        if kind in ("box", "ramp"):
            d.shape = kind.upper()
            d.length, d.width, d.height = v
        elif kind == "fence":
            d.shape, d.length, d.height, d.rails, d.post, d.thick = "FENCE", v["length"], v["height"], v.get("rails", 3), v.get("post", .12), v.get("thickness", .05)
        elif kind == "bridge":
            d.shape, d.length, d.width, d.deck, d.kerb = "BRIDGE", v["length"], v["width"], v.get("deck", .45), v.get("kerb", .3)
        elif kind == "model" and v in names:
            d.shape, d.centre = "MODEL", False
            r = glb.Reader(z.read(pre + v))
            first = True
            for i, e in enumerate(r.nodes):
                if e.get("mesh") is None:
                    continue
                if any(k in e for k in ("matrix", "translation", "rotation", "scale")):
                    say.append("\"%s\": a part of the model is turned or moved in the file. It may stand wrong." % t)
                a = e.get("name", "Part")
                me = importer.mesh_of(r, e["mesh"], a, a.startswith("UCX_"), STD)
                if a.startswith("UCX_"):
                    c = bpy.data.objects.new(a, me)
                    c.ddm.role, c.display_type, c.hide_render = "SHAPE", "WIRE", True
                elif first:
                    was, o.data, first = o.data, me, False
                    bpy.data.meshes.remove(was)
                    continue
                else:
                    c = bpy.data.objects.new(a, me)
                scene.collection.objects.link(c)
                attach(c, o, Matrix())
        else:
            raise importer.ModError("The piece \"%s\" has a shape this add-on doesn't know" % t)
        d.kind = q["kind"]
        d.ready = True
        draw(o)
        bpy.context.view_layer.update()
        w = size(o)[1]
        o.matrix_basis = Matrix.Translation((0, y + w / 2, 0))
        y += w + 1.2
    if not pieces(scene):
        raise importer.ModError("There is no building block in this mod")
    bpy.context.view_layer.update()
    return say


# ---------------------------------------------------------------- buttons
def make_piece(scene, obs):
    """The objects become one piece, the biggest one carries the others."""
    main = max(obs, key=lambda o: o.dimensions.x * o.dimensions.y + o.dimensions.z)
    for q in obs:
        if q is not main and q.parent not in obs:
            attach(q, main)
    d = main.ddm.piece
    d.ready = False
    d.shape, d.centre, d.kind = "MODEL", True, "block"
    if any(m.material for q in obs for m in q.material_slots):
        d.material = "model"
    settle(scene, main, re.sub(r"\.\d{3}$", "", main.name))
    bpy.context.view_layer.update()
    return main


class Building(ops.Base):
    @classmethod
    def poll(cls, context):
        return super().poll(context) and context.scene.ddm.active and context.scene.ddm.mod == "BLOCKS"


class DDM_OT_blocks_new(ops.Base, bpy.types.Operator):
    """Starts a mod with building blocks: walls, ramps, bridges, fences or your own models. It comes in a scene of its own"""
    bl_idname = "ddm.blocks_new"
    bl_label = "New building blocks"

    def execute(self, context):
        a = context.scene.ddm.author
        sc = bpy.data.scenes.new("Building blocks")
        sc.unit_settings.system = "METRIC"
        s = sc.ddm
        s.active, s.mod, s.name, s.author, s.text = True, "BLOCKS", "My Building Blocks", a, "Pieces for the construction tool."
        if context.window:
            context.window.scene = sc
        live.quiet(True)
        try:
            o = add(sc, "BLOCK")
        finally:
            live.quiet(False)
        s.step = "PIECES"
        ops.refresh(sc)
        ops.only(context, [o])
        ops.look_at(context)
        from . import view
        view.tidy(context)
        return {"FINISHED"}


class DDM_OT_block_add(Building, bpy.types.Operator):
    """Adds this piece beside the others. Every size can be changed"""
    bl_idname = "ddm.block_add"
    bl_label = "Add a piece"
    kind: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        if len(pieces(sc)) >= MOST:
            self.report({"WARNING"}, "One mod holds 64 pieces")
            return {"CANCELLED"}
        o = add(sc, self.kind)
        ops.refresh(sc)
        ops.only(context, [o])
        ops.look_at(context)
        return {"FINISHED"}


class DDM_OT_block_own(Building, bpy.types.Operator):
    """The selected objects become one building block. The add-on finds its base, its weight and its collision"""
    bl_idname = "ddm.block_own"
    bl_label = "Selected model is a piece"

    def execute(self, context):
        sc = context.scene
        obs = [o for o in context.selected_objects if o.type in GEOMETRY and o.ddm.role == "NONE"]
        obs = [o for o in obs if piece_of(o) is None]
        if not obs:
            self.report({"WARNING"}, "Select a model that isn't a piece yet")
            return {"CANCELLED"}
        o = make_piece(sc, obs)
        ops.refresh(sc)
        ops.only(context, [o])
        return {"FINISHED"}


class DDM_OT_block_hull(Building, bpy.types.Operator):
    """Collision of the picked piece: made by the add-on, or your own blocks to change"""
    bl_idname = "ddm.block_hull"
    bl_label = "Collision of the piece"
    what: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        sc, o = context.scene, piece_of(context.object)
        if o is None or o.ddm.piece.shape != "MODEL":
            self.report({"WARNING"}, "Click a piece with a model of its own")
            return {"CANCELLED"}
        at = Matrix.Translation(base(o))
        if self.what == "AUTO":
            for q in own_hulls(o):
                bpy.data.objects.remove(q, do_unlink=True)
            out = [o]
        else:
            H = shape_of(o)[1]
            if self.what == "ADD":
                L, W, h = size(o)
                H = [(build.block(-L / 4, L / 4, -W / 4, W / 4, 0, h), None)]
                H = [build.hull(H[0][0])]
            elif own_hulls(o):
                self.report({"INFO"}, "They are yours already: click one and change it")
                return {"CANCELLED"}
            out = []
            for P, T in H:
                me = bpy.data.meshes.new("Block")
                me.from_pydata(np.asarray(P).tolist(), [], np.asarray(T).tolist())
                q = bpy.data.objects.new("Block", me)
                sc.collection.objects.link(q)
                q.ddm.role, q.display_type, q.hide_render = "SHAPE", "WIRE", True
                attach(q, o, at)
                out.append(q)
        bpy.context.view_layer.update()
        ops.refresh(sc)
        ops.only(context, out[:1])
        return {"FINISHED"}


classes = (DDM_OT_blocks_new, DDM_OT_block_add, DDM_OT_block_own, DDM_OT_block_hull)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
