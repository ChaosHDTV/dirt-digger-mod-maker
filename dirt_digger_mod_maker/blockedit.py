# SPDX-License-Identifier: GPL-3.0-or-later
"""Changing collision blocks: the edit mode, the shape tools, the mirror image on the other side and how a ramp meets the deck.
Everything is worked out against the part a block belongs to, so it comes out the same however the vehicle is shown moved."""
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty
from mathutils import Matrix, Vector

from . import build, groups, live, moving, rig, rules, solid, view
from .model import AX, Vehicle, owner

PHYSICS = ("FRAME", "BED", "GATE", "MOVING")
_base = None                                                 # ((scene, part), how its blocks looked)
_quiet = False


# ---------------------------------------------------------------- which part, which blocks
def parts(v):
    return [p for p in v.parts() if v.physics(p) and p.ddm.role in PHYSICS]


def chosen(context):
    """The part the Collision step works on."""
    sc, o = context.scene, context.object
    s = sc.ddm
    v = Vehicle(sc)
    if s.solid_edit is not None and s.solid_edit.name in sc.objects:
        return s.solid_edit
    p = None
    if o is not None and o.select_get():
        p = o.ddm.target if o.ddm.role == "HINGE" else owner(o)
    while p is not None and not v.physics(p):
        p = owner(p.parent) if p.parent else None
    if p is None:
        p = s.solid_part if s.solid_part is not None and s.solid_part.name in sc.objects and v.physics(s.solid_part) else v.frame
    return p


def shapes(v, part):
    return sorted(build.own_shapes(v, part), key=lambda o: o.name) if part.ddm.collision == "MANUAL" else []


def relative(o, part):
    """A block's place as seen from its part: the same however the vehicle is shown."""
    return moving.rest_world(part).inverted() @ moving.rest_world(o)


def raw(me):
    a = np.empty(len(me.vertices) * 3, "f4")
    me.vertices.foreach_get("co", a)
    return a.reshape(-1, 3).astype("f8")


def moved(M, P):
    a = np.array(M, "f8")
    return P @ a[:3, :3].T + a[:3, 3]


def local(o, part):
    """The corners of a block in its part's space."""
    return moved(relative(o, part), raw(o.data))


def tidy(P):
    """The convex block round some corners. Only one with more than 64 corners is simplified."""
    pts, tri = build.hull(np.asarray(P, "f4"), 1 << 30)
    return build.hull(pts, 64) if len(pts) > 64 else (pts, tri)


def write(scene, o, part, P):
    """Gives a block a new convex shape from corners in its part's space."""
    pts, tri = tidy(moved(relative(o, part).inverted(), np.asarray(P, "f8")))
    set_mesh(scene, o, pts.tolist(), tri.tolist())


def set_mesh(scene, o, pts, faces):
    if o.data.users > 1:
        o.data = o.data.copy()
    me = o.data
    me.clear_geometry()
    me.from_pydata(pts, [], faces)
    me.update()
    solid.drop(scene.name, o.name)


def hull_of(P):
    pts, tri = build.hull(np.asarray(P, "f4"), 64)
    return pts.astype("f8"), tri


def normals(P, T):
    """Outward normal and area of every triangle."""
    p, q, r = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    u, w = q - p, r - p
    n = u[:, (1, 2, 0)] * w[:, (2, 0, 1)] - u[:, (2, 0, 1)] * w[:, (1, 2, 0)]
    a = np.sqrt((n * n).sum(1))
    n = n / np.maximum(a, 1e-12)[:, None]
    n[((p - P.sum(0) / len(P)) * n).sum(1) < 0] *= -1
    return n, a


def directions(P, T):
    """The different ways the faces of a block look."""
    out = []
    for n in normals(P, T)[0]:
        if all(abs(n @ m) < .999 for m in out):
            out.append(n)
    return out


# ---------------------------------------------------------------- shape tools (all in the part's space)
def wedge(P, T, out, end, amount):
    """Slopes the side that looks towards out, down to amount less at the end that lies towards end."""
    n, a = normals(P, T)
    face = (n @ out) > .7
    up = (n[face] * a[face][:, None]).sum(0) if face.any() else out.copy()
    up /= np.linalg.norm(up)
    e = end - up * (end @ up)
    if np.linalg.norm(e) < 1e-3:
        return None
    e /= np.linalg.norm(e)
    u, h = P @ e, P @ up
    top = np.zeros(len(P), bool)
    top[np.unique(T[(n @ up) > .7])] = True
    if not top.any():
        top = h > (h.max() + h.min()) / 2
    L = u.max() - u.min()
    near = u > u.max() - .15 * L
    thick = (h[top & near].max() if (top & near).any() else h.max()) - h.min()
    amount = min(amount, max(0.0, thick - .01))
    Q = P.copy()
    Q[top] -= np.outer(amount * (u[top] - u.min()) / max(L, 1e-9), up)
    return Q, amount


def grow(P, d):
    """Longer, wider and thicker by d on every side (smaller by -d), along the way the block lies."""
    a = slope(P)
    R = np.array(((math.cos(a), 0, math.sin(a)), (0, 1, 0), (-math.sin(a), 0, math.cos(a))))
    Q = P @ R.T
    m, size = (Q.max(0) + Q.min(0)) / 2, np.maximum(np.ptp(Q, axis=0), 1e-6)
    f = np.maximum(size + 2 * d, np.minimum(size, .01)) / size
    return ((Q - m) * f + m) @ R


def split(P, T):
    """Two halves, cut across the longest way."""
    n = max(directions(P, T), key=lambda n: np.ptp(P @ n))
    u = P @ n
    mid = (u.max() + u.min()) / 2
    cut = []
    for a, b in {(min(a, b), max(a, b)) for t in T for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))}:
        if (u[a] - mid) * (u[b] - mid) < 0:
            cut.append(P[a] + (P[b] - P[a]) * (mid - u[a]) / (u[b] - u[a]))
    cut = np.array(cut).reshape(-1, 3)
    return np.concatenate([P[u <= mid + 1e-6], cut]), np.concatenate([P[u >= mid - 1e-6], cut])


def slope(P):
    """How the smallest box round some corners is tipped, seen from the side (radians, within a quarter turn)."""
    a = np.radians(np.arange(-45, 45, .25))
    x, z = P[:, 0], P[:, 2]
    U = np.outer(np.cos(a), x) + np.outer(np.sin(a), z)
    H = np.outer(-np.sin(a), x) + np.outer(np.cos(a), z)
    return float(a[np.argmin(np.ptp(U, axis=1) * np.ptp(H, axis=1))])


def turn_to(P, model):
    """Turns a block about its middle until it lies the way the part's model does, seen from the side."""
    d = slope(model) - slope(P)
    d = (d + math.pi / 4) % (math.pi / 2) - math.pi / 4
    c, s = math.cos(d), math.sin(d)
    m = (P.max(0) + P.min(0)) / 2
    Q = P - m
    x, z = Q[:, 0].copy(), Q[:, 2].copy()
    Q[:, 0], Q[:, 2] = c * x - s * z, s * x + c * z
    return Q + m, math.degrees(d)


def model_points(scene, part):
    """The part's model in its own space, at rest."""
    def read():
        return Vehicle(scene).points(part).astype("f8")
    P = moving.resting(scene, read)
    return moved(moving.rest_world(part).inverted(), P) if len(P) else P


def box(lo, hi):
    return np.array([(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])], "f8")


def new_block(scene, part, P):
    """A block from corners in the part's space."""
    o = rig.add_shape(scene, part, box((0, 0, 0), (1, 1, 1)))
    o.parent, o.matrix_parent_inverse = part, Matrix.Identity(4)
    o.matrix_basis = Matrix.Identity(4)
    write(scene, o, part, P)
    return o


def remove(o):
    me = o.data
    for sc in o.users_scene:
        solid.drop(sc.name, o.name)
    bpy.data.objects.remove(o, do_unlink=True)
    if me is not None and not me.users:
        bpy.data.meshes.remove(me)


# ---------------------------------------------------------------- the other side
def across(scene, a, b):
    """From a's space to b's space, through the middle of the pair."""
    H = groups.hinges(scene)
    c = (groups.places(a, H)[-1].y + groups.places(b, H)[-1].y) / 2
    return moving.rest_world(b).inverted() @ Matrix.Translation((0, 2 * c, 0)) @ groups.FLIP @ moving.rest_world(a)


def twin(scene, part):
    """(the group, the part on the other side) of a part in a group, or (None, None)."""
    g, m = groups.of(scene, part)
    if g is None:
        return None, None
    other = groups.partner(scene, part)
    return (g, other) if other in m else (None, None)


def mirror(scene, a, b):
    """b's blocks become the mirror image of a's. Returns True when something changed."""
    v = Vehicle(scene)
    A, B = shapes(v, a), shapes(Vehicle(scene), b)
    if not A:
        if b.ddm.collision != "MANUAL":
            return False
        for o in build.own_shapes(v, b):
            remove(o)
        b.ddm.collision = "AUTO"
        return True
    M, changed = across(scene, a, b), b.ddm.collision != "MANUAL"
    if changed:                                              # old blocks that weren't in use
        for o in build.own_shapes(v, b):
            remove(o)
        B = []
    for i, src in enumerate(A):
        P = moved(M, local(src, a))
        faces = [list(p.vertices)[::-1] for p in src.data.polygons]
        o = B[i] if i < len(B) else None
        if o is not None:
            have = local(o, b)
            if len(have) == len(P) and np.abs(have - P).max() < 1e-5:
                continue
        else:
            o = rig.add_shape(scene, b, box((0, 0, 0), (1, 1, 1)))
            bpy.context.view_layer.update()
        o.parent, o.matrix_parent_inverse, o.matrix_basis = b, Matrix.Identity(4), Matrix.Identity(4)
        set_mesh(scene, o, P.tolist(), faces)
        changed = True
    for o in B[len(A):]:
        remove(o)
        changed = True
    b.ddm.collision = "MANUAL"
    return changed


def alike(scene, a, b):
    """Are the two sides' blocks mirror images? A side that is automatic counts as alike."""
    v = Vehicle(scene)
    A, B = shapes(v, a), shapes(v, b)
    if not A or not B:
        return True
    if len(A) != len(B):
        return False
    M = across(scene, a, b)
    Q = [local(o, b) for o in B]
    for o in A:
        P = moved(M, local(o, a))
        d = [np.linalg.norm(P[:, None] - q[None], axis=2) for q in Q]
        if not any(x.min(1).max() < .01 and x.min(0).max() < .01 for x in d):
            return False
    return True


def copy_over(scene, o):
    """One block to the part on the other side (or, on a part in the middle, to its other half). Returns (what to tell, the block), or (None, None)."""
    p = owner(o.parent)
    q = groups.partner(scene, p) if p.ddm.role != "FRAME" else None
    if q is None:
        if p.ddm.role != "FRAME" and abs(groups.middle_of(p)) > .1:
            return None, None
        q = p
    M = moving.rest_world(q).inverted() @ groups.FLIP @ moving.rest_world(p) if q is p else across(scene, p, q)
    P = moved(M, local(o, p))
    v, said = Vehicle(scene), None
    for x in shapes(v, q):
        have = local(x, q)
        d = np.linalg.norm(P[:, None] - have[None], axis=2)
        if d.min(1).max() < .01 and d.min(0).max() < .01:
            return None, x                                   # it is there already
    if q.ddm.collision != "MANUAL":
        said = "\"%s\" uses only your own blocks now" % q.name
        for x in build.own_shapes(v, q):
            remove(x)
    c = rig.add_shape(scene, q, box((0, 0, 0), (1, 1, 1)))
    c.parent, c.matrix_parent_inverse, c.matrix_basis = q, Matrix.Identity(4), Matrix.Identity(4)
    set_mesh(scene, c, P.tolist(), [list(f.vertices)[::-1] for f in o.data.polygons])
    return said, c


def decide_mirror(scene, g):
    """A new group keeps the two sides alike by itself only when they are alike now."""
    global _quiet
    m = groups.members(scene, g.gid)
    on = len(m) == 2 and groups.kind(m[0]) == "part" and groups.sides(m[0], m[1], groups.hinges(scene)) and alike(scene, m[0], m[1])
    _quiet = True
    try:
        g.mirror = bool(on)
    finally:
        _quiet = False


def signature(v, part):
    return (part.ddm.collision,) + tuple((o.name, tuple(round(x, 5) for r in relative(o, part) for x in r), raw(o.data).tobytes()) for o in shapes(v, part))


def current(scene):
    s = scene.ddm
    if s.solid_edit is not None:
        return s.solid_edit
    vl = bpy.context.view_layer if bpy.context.scene == scene else scene.view_layers[0]
    o = vl.objects.active
    if o is not None and o.ddm.role == "SHAPE" and o.select_get(view_layer=vl):
        return owner(o.parent)
    return s.solid_part


def follow(scene):
    """Keeps the other side the mirror image of what was changed here since the last look. Returns True when it wrote something."""
    global _base
    s = scene.ddm
    p = current(scene) if len(s.groups) and s.mod == "VEHICLE" else None
    g, other = twin(scene, p) if p is not None and p.name in scene.objects else (None, None)
    if g is None or not g.mirror:
        _base = None
        return False
    for o in Vehicle(scene).role("SHAPE"):
        if o.mode == "EDIT":
            o.update_from_editmode()
    key, sig = (scene.name, p.name), signature(Vehicle(scene), p)
    if _base is None or _base[0] != key:
        _base = key, sig
        return False
    if _base[1] == sig:
        return False
    _base = key, sig
    changed = mirror(scene, p, other)
    if changed:
        after(scene, False)                                  # only those blocks are read again
    return changed


def switched(scene, g):
    """The switch "Same on the other side" was turned."""
    global _base
    _base = None
    if _quiet or not g.mirror:
        return
    m = groups.members(scene, g.gid)
    if len(m) < 2 or groups.kind(m[0]) != "part":
        return
    p = current(scene)
    p = p if p in m else m[0]
    other = groups.partner(scene, p)
    if other in m:
        mirror(scene, p, other)
        after(scene)


def after(scene, everything=True):
    """Something in the collision changed: the pictures and the edit mode follow. A shown pose stays."""
    stale()
    if everything:
        solid.forget(scene.ddm.posing)
    moving.blocks_changed()
    if everything:                                           # else only shapes changed: Blender reads them before it draws
        (bpy.context.view_layer if bpy.context.scene == scene else scene.view_layers[0]).update()
    if scene.ddm.solid_edit is not None:
        flags(scene)
    if not scene.ddm.posing:
        live.mark()
    view.redraw()


# ---------------------------------------------------------------- the edit mode
def flags(scene):
    """Only the blocks of the edited part can be selected, the others are out of the way."""
    part = scene.ddm.solid_edit
    if part is None:
        return
    vl = bpy.context.view_layer if bpy.context.scene == scene else scene.view_layers[0]
    v = Vehicle(scene)
    mine = set(build.own_shapes(v, part)) if part.ddm.collision == "MANUAL" else set()
    for o in scene.objects:
        if o.name not in vl.objects:
            continue
        if o in mine:
            if o.ddm.solid_locked:
                o.hide_select, o.ddm.solid_locked = False, False
            if o.hide_get(view_layer=vl):
                o.hide_set(False, view_layer=vl)
            continue
        if o.select_get(view_layer=vl):
            o.select_set(False, view_layer=vl)
        if not o.hide_select:
            o.hide_select, o.ddm.solid_locked = True, True
        if o.ddm.role == "SHAPE" and not o.hide_get(view_layer=vl):
            o.hide_set(True, view_layer=vl)


def unlock(scene):
    for o in scene.objects:
        if o.ddm.solid_locked:
            o.hide_select, o.ddm.solid_locked = False, False


def enter(scene, part):
    global _base
    unlock(scene)
    s = scene.ddm
    s.solid_edit = s.solid_part = part
    if not s.posing:
        solid.warm(scene)
    flags(scene)
    _base = None
    follow(scene)                                            # how it looks now: only changes from here go over


def leave(scene):
    s = scene.ddm
    if s.solid_edit is None and not any(o.ddm.solid_locked for o in scene.objects):
        return
    follow(scene)
    s.solid_edit = None
    unlock(scene)
    view.apply(scene)
    view.redraw()


# ---------------------------------------------------------------- how a ramp meets the deck
def block_hulls(scene, part):
    """[(corners, triangles)] of a part's blocks in the world, as they are shown. None when they aren't known."""
    own = [o for o in part.children_recursive if o.ddm.role == "SHAPE" and o.type == "MESH" and len(o.data.vertices) and owner(o.parent) is part] if part.ddm.collision == "MANUAL" else []
    out = []
    for o in own or [part]:
        k = (scene.name, o.name, len(o.data.vertices) if own else -1)
        if k not in solid._kept:
            if own:
                solid._kept[k] = [build.hull(raw(o.data).astype("f4"), 64)]
            elif scene.ddm.posing:
                return None
            else:
                solid._kept[k] = build.shapes_for(Vehicle(scene), part, part.matrix_world.inverted())
        out += [(moved(o.matrix_world, np.asarray(P, "f8")), T) for P, T in solid._kept[k]]
    return out


class Block:
    """A block seen from above: where its top lies."""
    def __init__(self, P, T):
        self.P = P
        n, _ = normals(P, T)
        self.n, self.d = n, (n * P[T[:, 0]]).sum(1)
        self.top = np.unique(T[n[:, 2] > .5])

    def height(self, x, y):
        nz = self.n[:, 2]
        r = self.d - self.n[:, 0] * x - self.n[:, 1] * y
        flat = np.abs(nz) <= 1e-6
        if (r[flat] < -1e-6).any():
            return None
        up, down = nz > 1e-6, nz < -1e-6
        if not up.any():
            return None
        z = (r[up] / nz[up]).min()
        return None if down.any() and (r[down] / nz[down]).max() > z + 1e-6 else z


def deck_of(part):
    p = part.parent
    while p is not None and p.ddm.role not in ("FRAME", "BED", "MOVING"):
        p = p.parent
    return p


def lowered(part, h, u):
    """(is the ramp down now, how long it is along u when down). Down: its lowest point is (nearly) as low as it gets, as modelled or at its far end."""
    d = h.ddm
    far = d.lo if abs(d.lo) > abs(d.hi) else d.hi
    R = moving.rest_world(part)
    p = moving.rest_world(h).translation
    ax = (moving.rest_world(h).to_3x3() @ AX[d.axis]).normalized()
    T = Matrix.Translation(p) @ Matrix.Rotation(math.radians(far), 4, ax) @ Matrix.Translation(-p)
    ends = [[R @ Vector(c) for c in part.bound_box]]
    ends.append([T @ c for c in ends[0]])
    z0, z1 = (min(c.z for c in e) for e in ends)
    e = ends[0] if z0 < z1 else ends[1]
    long = np.ptp([c.x * u[0] + c.y * u[1] for c in e])
    now = min((part.matrix_world @ Vector(c)).z for c in part.bound_box)
    return abs(z0 - z1) > .05 and now <= min(z0, z1) + .3 * abs(z0 - z1), long


_fit = None                                                  # (scene, what fit found): the panel and the picture share it


def stale():
    """Something moved or changed: how the ramps meet the deck is worked out again when next asked."""
    global _fit
    _fit = None


def fit(scene):
    """[(words, fine?, [two points of the joint])] for every ramp, as it is shown now."""
    global _fit
    if _fit is None or _fit[0] != scene.name:
        _fit = scene.name, fitting(scene)
    return _fit[1]


def fitting(scene):
    out, up = [], []
    H, decks = None, {}                                      # two ramps share a deck: it is read once
    for part in sorted((o for o in scene.objects if o.ddm.role == "MOVING" and o.ddm.ramp and o.type == "MESH"), key=lambda o: o.name):
        H = H or groups.hinges(scene)
        h, deck = H.get(part), deck_of(part)
        if h is None or deck is None:
            continue
        c = np.array(part.matrix_world @ groups.centre(part), "f8")
        u = c - np.array(deck.matrix_world @ groups.centre(deck), "f8")
        u = np.array((u[0], u[1], 0.0))
        if h.ddm.axis == "y":
            u[1] = 0                                         # it goes off the front or the back
        if np.linalg.norm(u) < .05:
            continue
        u /= np.linalg.norm(u)
        down, long = lowered(part, h, u)
        if long < .8:                                        # a folding leg, not something to drive on
            continue
        if not down:
            up.append(part.name)
            continue
        w = np.cross((0, 0, 1), u)
        if deck not in decks:
            decks[deck] = block_hulls(scene, deck)
        R, D = block_hulls(scene, part), decks[deck]
        if R is None or D is None:
            out.append(("\"%s\": press \"Put everything back\" once, then lower it again." % part.name, None, []))
            continue
        R = [Block(P, T) for P, T in R]
        A = np.concatenate([b.P for b in R])
        low, high = A.min(0) - 1.0, A.max(0) + 1.0           # only what of the deck is near the ramp matters
        D = [Block(P, T) for P, T in D if (P.max(0) >= low).all() and (P.min(0) <= high).all()]
        lo, hi = (A @ w).min(), (A @ w).max()
        tops = np.concatenate([b.P[b.top] for b in R if len(b.top)])
        level = tops[tops @ u <= (tops @ u).min() + .1][:, 2].max()            # the height of the ramp's near end
        steps, gaps, line = [], [], []
        for k in (.2, .5, .8):
            at = lo + (hi - lo) * k
            deck_at, ramp_at = [], []
            for b in D:
                if (b.P @ w).min() < at < (b.P @ w).max():
                    q = b.P[b.top]
                    q = q[np.abs(q[:, 2] - level) < .45]
                    if len(q):
                        deck_at.append((q @ u).max())
            for b in R:
                if len(b.top) and (b.P @ w).min() < at < (b.P @ w).max():
                    ramp_at.append((b.P[b.top] @ u).min())
            if not deck_at or not ramp_at:
                continue
            end, start = float(max(deck_at)), float(min(ramp_at))

            def high(S, x):
                q = u * x + w * at
                return max((t for t in (b.height(q[0], q[1]) for b in S) if t is not None and abs(t - level) < .6), default=None)

            def top(S, x, towards):
                def z(x):
                    return high(S, x)
                a, b = z(x + towards * .02), z(x + towards * .08)
                return None if a is None else a if b is None else a - (b - a) / 3
            zd, zr = top(D, end, -1), top(R, start, 1)
            if zd is None or zr is None:
                continue
            if start < end - .02:                            # they overlap: a wheel only meets an edge that stands out of the other one
                under, over = high(D, start), high(R, end)
                lip_r = zr - under if under is not None else 0
                lip_d = zd - over if over is not None else 0
                steps.append(max(lip_r, 0) if lip_r >= lip_d else -max(lip_d, 0))
            else:
                steps.append(zr - zd)
            gaps.append(start - end)
            line.append(tuple(map(float, u * end + w * at + (0, 0, zd + .01))))
        if not steps:
            out.append(("\"%s\" and the deck: their blocks don't meet." % part.name, False, []))
            continue
        step, gap = float(np.median(steps)), float(np.median(gaps))
        said, good = [], abs(step) <= .02 and gap <= .02
        if abs(step) > .02:
            said.append("%.0f cm step %s" % (abs(step) * 100, "up" if step > 0 else "down"))
        if gap > .02:
            said.append("%.0f cm gap" % (gap * 100))
        elif gap < -.02:
            said.append("%.0f cm overlap%s" % (-gap * 100, " is fine" if good else ""))
        out.append(("\"%s\" and deck: %s" % (part.name, ", ".join(said) or "they fit"), good, [line[0], line[-1]]))
    if up:
        out.append(("Lower %s to see how %s the deck." % (" and ".join("\"%s\"" % n for n in up), "it meets" if len(up) == 1 else "they meet"), None, []))
    return out


# ---------------------------------------------------------------- the buttons
class Blocks:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        s = context.scene.ddm
        return context.mode == "OBJECT" and s.active and s.mod == "VEHICLE" and not s.playtest

    def targets(self, context, part):
        """The selected blocks of the part; with only one block, that one."""
        S = shapes(Vehicle(context.scene), part)
        t = [o for o in S if o.select_get()]
        return t or (S if len(S) == 1 else [])

    def done(self, context, obs):
        sc = context.scene
        after(sc)
        follow(sc)
        for o in context.view_layer.objects:
            if o.select_get():
                o.select_set(False)
        for o in obs:
            if o.name in context.view_layer.objects:
                o.hide_set(False)
                o.select_set(True)
                context.view_layer.objects.active = o

    def begin(self, context):
        sc = context.scene
        context.view_layer.update()
        p = chosen(context)
        if p is not None:
            sc.ddm.solid_part = p
        follow(sc)
        return p

    def full(self, v, part, more):
        if len(shapes(v, part)) + more > rules.MAX_SHAPES:
            self.report({"WARNING"}, "A part takes %d blocks at most" % rules.MAX_SHAPES)
            return True
        return False


class Tool(Blocks):
    """A button that reshapes the selected blocks."""
    def execute(self, context):
        p = self.begin(context)
        obs = self.targets(context, p) if p is not None else []
        if not obs:
            self.report({"WARNING"}, "Select a collision block first (click it in the list)")
            return {"CANCELLED"}
        out = self.reshape(context.scene, p, obs)
        if out is None:
            return {"CANCELLED"}
        self.done(context, out)
        return {"FINISHED"}


class DDM_OT_solid_part(Blocks, bpy.types.Operator):
    """Works on the collision of this part"""
    bl_idname = "ddm.solid_part"
    bl_label = "Pick the part"
    name: StringProperty()

    def execute(self, context):
        sc = context.scene
        p = sc.objects.get(self.name)
        if p is None:
            return {"CANCELLED"}
        for o in context.view_layer.objects:
            if o.select_get():
                o.select_set(False)
        sc.ddm.solid_part = p
        context.view_layer.objects.active = None
        if sc.ddm.solid_edit is not None:
            follow(sc)
            enter(sc, p)
        view.redraw()
        return {"FINISHED"}


class DDM_OT_solid_edit(Blocks, bpy.types.Operator):
    """Edit this part's collision blocks: only they can be selected, the model and the other blocks stay put. Works in any pose you set with the sliders"""
    bl_idname = "ddm.solid_edit"
    bl_label = "Edit collision"
    done_: BoolProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        sc = context.scene
        if self.done_:
            leave(sc)
            return {"FINISHED"}
        context.view_layer.update()
        p = chosen(context)
        if p is None:
            return {"CANCELLED"}
        enter(sc, p)
        for o in context.view_layer.objects:
            if o.select_get():
                o.select_set(False)
        S = shapes(Vehicle(sc), p)
        if S:
            S[0].select_set(True)
            context.view_layer.objects.active = S[0]
        view.redraw()
        return {"FINISHED"}


class DDM_OT_solid_pick(Blocks, bpy.types.Operator):
    """Selects this block. Shift adds it to the selection"""
    bl_idname = "ddm.solid_pick"
    bl_label = "Select the block"
    name: StringProperty()
    extend: BoolProperty(options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, context, event):
        self.extend = event.shift
        return self.execute(context)

    def execute(self, context):
        sc = context.scene
        o = sc.objects.get(self.name)
        if o is None:
            return {"CANCELLED"}
        if sc.ddm.solid_edit is None:
            sc.ddm.solid_part = owner(o.parent)
        if not self.extend:
            for q in context.view_layer.objects:
                if q.select_get():
                    q.select_set(False)
        o.hide_set(False)
        o.select_set(True)
        context.view_layer.objects.active = o
        follow(sc)
        view.redraw()
        return {"FINISHED"}


class DDM_OT_solid_auto(Blocks, bpy.types.Operator):
    """Turns the automatic blocks of this part into blocks you can change. Own blocks are replaced, after asking"""
    bl_idname = "ddm.solid_auto"
    bl_label = "Change these blocks"

    def invoke(self, context, event):
        p = chosen(context)
        n = len(shapes(Vehicle(context.scene), p)) if p is not None else 0
        if n:
            return context.window_manager.invoke_confirm(self, event, title="New automatic blocks?", message="%d of your own block%s on \"%s\" %s replaced." % (n, "" if n == 1 else "s", p.name, "is" if n == 1 else "are"), confirm_text="Replace")
        return self.execute(context)

    def execute(self, context):
        sc = context.scene
        p = self.begin(context)
        if p is None:
            return {"CANCELLED"}
        def make():
            v = Vehicle(sc)
            sets = build.auto_blocks(v, p)
            for x in build.own_shapes(v, p):
                remove(x)
            return [rig.add_shape(sc, p, S) for S in sets]
        out = moving.resting(sc, make)
        p.ddm.collision = "MANUAL"
        self.done(context, out)
        self.report({"INFO"}, "%d block%s. Move, scale or delete them like any object" % (len(out), "" if len(out) == 1 else "s"))
        return {"FINISHED"}


class DDM_OT_solid(Blocks, bpy.types.Operator):
    """Wraps each selected object in its own invisible collision block"""
    bl_idname = "ddm.solid"
    bl_label = "Block round the selected"

    def execute(self, context):
        sc = context.scene
        obs = [o for o in context.selected_objects if o.type in ("MESH", "CURVE", "SURFACE", "FONT", "META") and o.ddm.role not in ("SHAPE", "WHEEL", "RAMMESH")]
        def make():
            v, out = Vehicle(sc), []
            for o in obs:
                p = owner(o)
                while p is not None and not v.physics(p):
                    p = owner(p.parent) if p.parent else None
                if p is None:
                    continue
                P = rig.points_of([o])
                if len(P):
                    out.append(rig.add_shape(sc, p, P))
            return out
        context.view_layer.update()
        out = moving.resting(sc, make)
        if not out:
            self.report({"WARNING"}, "Select an object that belongs to the vehicle")
            return {"CANCELLED"}
        sc.ddm.solid_part = owner(out[0].parent)
        self.done(context, out)
        return {"FINISHED"}


class DDM_OT_solid_new(Blocks, bpy.types.Operator):
    """Adds a plain block on top of the part, to move and size as you like"""
    bl_idname = "ddm.solid_new"
    bl_label = "New block"

    def execute(self, context):
        sc = context.scene
        p = self.begin(context)
        if p is None or self.full(Vehicle(sc), p, 1):
            return {"CANCELLED"}
        P = model_points(sc, p)
        lo, hi = (P.min(0), P.max(0)) if len(P) else (np.zeros(3), np.ones(3))
        m = (lo + hi) / 2
        half = np.minimum((hi - lo) / 4, (.3, .3, .1))
        half = np.maximum(half, (.05, .05, .03))
        c = np.array((m[0], m[1], hi[2] - half[2]))
        if p.ddm.collision != "MANUAL":
            self.report({"INFO"}, "\"%s\" uses only your own blocks now" % p.name)
        self.done(context, [new_block(sc, p, box(c - half, c + half))])
        return {"FINISHED"}


class DDM_OT_solid_faces(bpy.types.Operator):
    """Makes a block round the faces you selected in Edit Mode"""
    bl_idname = "ddm.solid_faces"
    bl_label = "Block round these faces"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.scene.ddm.active and context.scene.ddm.mod == "VEHICLE"

    def execute(self, context):
        import bmesh
        sc = context.scene
        context.view_layer.update()
        v = Vehicle(sc)
        found = {}
        for o in context.objects_in_mode:
            p = owner(o) if o.ddm.role != "SHAPE" else None
            while p is not None and not v.physics(p):
                p = owner(p.parent) if p.parent else None
            if p is None:
                continue
            bm = bmesh.from_edit_mesh(o.data)
            M = p.matrix_world.inverted() @ o.matrix_world                      # as seen from the part, in any pose
            vs = {x for f in bm.faces if f.select for x in f.verts} or {x for x in bm.verts if x.select}
            found.setdefault(p, []).extend(tuple(M @ x.co) for x in vs)
        found = {p: q for p, q in found.items() if len(q) > 2}
        if not found:
            self.report({"WARNING"}, "Select some faces of the model first")
            return {"CANCELLED"}
        for p, q in found.items():
            if len(shapes(v, p)) < rules.MAX_SHAPES:
                new_block(sc, p, np.array(q))
                sc.ddm.solid_part = p
        after(sc)
        self.report({"INFO"}, "Made a block on %s. Press Tab to leave Edit Mode" % ", ".join("\"%s\"" % p.name for p in found))
        return {"FINISHED"}


class DDM_OT_solid_fit(Tool, bpy.types.Operator):
    """Wraps the selected block round the model again: round the part of the model it covers, or round all of it"""
    bl_idname = "ddm.solid_fit"
    bl_label = "Fit"

    def reshape(self, sc, p, obs):
        M = model_points(sc, p)
        if not len(M):
            return None
        alone = len(shapes(Vehicle(sc), p)) == 1
        for o in obs:
            P = local(o, p)
            inside = M[((M >= P.min(0) - .1) & (M <= P.max(0) + .1)).all(1)]
            write(sc, o, p, M if alone or len(inside) < 4 else inside)
        return obs


class DDM_OT_solid_wedge(Tool, bpy.types.Operator):
    """Slopes one end of the block, for ramp tips and tops. Change the end and the amount in the box that opens at the bottom left"""
    bl_idname = "ddm.solid_wedge"
    bl_label = "Wedge"
    end: EnumProperty(name="End", items=[("TIP", "The tip (away from the hinge)", ""), ("HINGE", "At the hinge", ""), ("FRONT", "Front", ""), ("BACK", "Back", ""), ("LEFT", "Left", ""), ("RIGHT", "Right", "")], default="TIP")
    side: EnumProperty(name="Side", items=[("TOP", "Top", ""), ("BOTTOM", "Bottom", "")], default="TOP")
    amount: FloatProperty(name="Amount (cm)", default=8, min=0, max=300, precision=1, step=100)

    def reshape(self, sc, p, obs):
        H = groups.hinges(sc)
        h = H.get(p)
        inv = moving.rest_world(p).inverted()
        R = inv.to_3x3()
        for o in obs:
            P, T = hull_of(local(o, p))
            end = self.end
            if end in ("TIP", "HINGE") and h is None:
                end = "FRONT" if end == "TIP" else "BACK"
            if end in ("TIP", "HINGE"):
                deck = deck_of(p) if p.ddm.ramp else None
                if deck is not None:                         # a sliding ramp turns round a point far below: its tip is the end away from the deck
                    of = inv @ moving.rest_world(deck) @ groups.centre(deck)
                else:
                    of = inv @ moving.rest_world(h).translation
                e = (P.max(0) + P.min(0)) / 2 - np.array(of)
                e[2] = 0
                e = e if end == "TIP" else -e
            else:
                e = np.array(R @ Vector({"FRONT": (1, 0, 0), "BACK": (-1, 0, 0), "LEFT": (0, 1, 0), "RIGHT": (0, -1, 0)}[end]))
            got = wedge(P, T, np.array(R @ Vector((0, 0, 1 if self.side == "TOP" else -1))), e, self.amount / 100)
            if got is None:
                self.report({"WARNING"}, "That end can't be sloped on this block")
                return None
            write(sc, o, p, got[0])
            if got[1] * 100 < self.amount - .05:
                self.report({"INFO"}, "Sloped by %.1f cm, the block isn't thicker" % (got[1] * 100))
        return obs


class DDM_OT_solid_grow(Tool, bpy.types.Operator):
    """Makes the block bigger or smaller on every side by the same amount"""
    bl_idname = "ddm.solid_grow"
    bl_label = "Grow"
    amount: FloatProperty(name="By (cm, minus shrinks)", default=2, min=-100, max=100, precision=1, step=100)

    def reshape(self, sc, p, obs):
        for o in obs:
            write(sc, o, p, grow(local(o, p), self.amount / 100))
        return obs


class DDM_OT_solid_split(Tool, bpy.types.Operator):
    """Cuts the block in two across its longest way"""
    bl_idname = "ddm.solid_split"
    bl_label = "Split"

    def reshape(self, sc, p, obs):
        if self.full(Vehicle(sc), p, len(obs)):
            return None
        out = []
        for o in obs:
            a, b = split(*hull_of(local(o, p)))
            q = new_block(sc, p, b)
            write(sc, o, p, a)
            out += [o, q]
        return out


class DDM_OT_solid_join(Tool, bpy.types.Operator):
    """Makes one block round all selected ones (it stays convex, so hollows are filled)"""
    bl_idname = "ddm.solid_join"
    bl_label = "Join"

    def reshape(self, sc, p, obs):
        if len(obs) < 2:
            self.report({"WARNING"}, "Select two or more blocks (Shift-click them in the list)")
            return None
        write(sc, obs[0], p, np.concatenate([local(o, p) for o in obs]))
        for o in obs[1:]:
            remove(o)
        return obs[:1]


class DDM_OT_solid_turn(Tool, bpy.types.Operator):
    """Turns the block until it lies the way the part's model does, seen from the side: for sloped ramps"""
    bl_idname = "ddm.solid_turn"
    bl_label = "Turn"

    def reshape(self, sc, p, obs):
        M = model_points(sc, p)
        if not len(M):
            return None
        W = moving.rest_world(p)
        for o in obs:
            Q, d = turn_to(moved(W, local(o, p)), moved(W, M))
            write(sc, o, p, moved(W.inverted(), Q))
        self.report({"INFO"}, "Turned %.0f°" % d)
        return obs


class DDM_OT_solid_copy(Tool, bpy.types.Operator):
    """Copies the selected blocks, on the same part"""
    bl_idname = "ddm.solid_copy"
    bl_label = "Copy"

    def reshape(self, sc, p, obs):
        if self.full(Vehicle(sc), p, len(obs)):
            return None
        return [new_block(sc, p, local(o, p)) for o in obs]


class DDM_OT_solid_remove(Tool, bpy.types.Operator):
    """Deletes the selected blocks (X does the same)"""
    bl_idname = "ddm.solid_remove"
    bl_label = "Delete"

    def reshape(self, sc, p, obs):
        for o in obs:
            remove(o)
        if not build.own_shapes(Vehicle(sc), p):
            p.ddm.collision = "AUTO"
        return []


class DDM_OT_solid_over(Blocks, bpy.types.Operator):
    """Replaces the blocks on the other side with the mirror image of this part's, and keeps them so"""
    bl_idname = "ddm.solid_over"
    bl_label = "Copy this side over"

    def execute(self, context):
        sc = context.scene
        p = self.begin(context)
        g, other = twin(sc, p) if p is not None else (None, None)
        if g is None:
            self.report({"WARNING"}, "This part has no partner in a group")
            return {"CANCELLED"}
        mirror(sc, p, other)
        g.mirror = True
        after(sc)
        return {"FINISHED"}


class DDM_OT_solid_show(Blocks, bpy.types.Operator):
    """Shows or hides all collision shapes"""
    bl_idname = "ddm.solid_show"
    bl_label = "Show or hide the collision"

    def execute(self, context):
        return bpy.ops.ddm.see(what="SOLID")


classes = [c for c in list(globals().values()) if isinstance(c, type) and issubclass(c, bpy.types.Operator) and c is not bpy.types.Operator and c.__name__.startswith("DDM_OT_")]


# ---------------------------------------------------------------- keeping up
def tick():
    """While the Collision step is open: what is moved with the mouse goes over to the other side, new blocks join the edit mode."""
    sc = getattr(bpy.context, "scene", None)
    try:
        if sc is not None and sc.ddm.active and sc.ddm.step == "SOLID" and not sc.ddm.playtest and not live.working():
            follow(sc)
            if sc.ddm.solid_edit is not None and bpy.context.mode == "OBJECT":
                flags(sc)
    except Exception as e:                                   # a half finished scene must never break the timer
        print("Dirt Digger Mod Maker, collision:", type(e).__name__, e)
    return .2


_again = []


@bpy.app.handlers.persistent
def before_save(*_):
    """The edit mode's locks never go into a file."""
    del _again[:]
    for sc in bpy.data.scenes:
        p = sc.ddm.solid_edit
        if p is not None:
            _again.append((sc.name, p.name))
        leave(sc)


@bpy.app.handlers.persistent
def after_save(*_):
    for s, p in _again:
        sc = bpy.data.scenes.get(s)
        o = sc.objects.get(p) if sc else None
        if o is not None:
            enter(sc, o)
    del _again[:]


@bpy.app.handlers.persistent
def loaded(*_):
    global _base
    _base = None
    stale()
    for sc in bpy.data.scenes:
        if sc.ddm.solid_edit is not None or any(o.ddm.solid_locked for o in sc.objects):
            sc.ddm.solid_edit = None
            unlock(sc)


HANDLERS = (("save_pre", before_save), ("save_post", after_save), ("load_post", loaded))


def register():
    for c in classes:
        bpy.utils.register_class(c)
    for n, q in HANDLERS:
        getattr(bpy.app.handlers, n).append(q)
    if not bpy.app.background:
        bpy.app.timers.register(tick, first_interval=1.0, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
    for n, q in HANDLERS:
        if q in getattr(bpy.app.handlers, n):
            getattr(bpy.app.handlers, n).remove(q)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
