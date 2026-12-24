# SPDX-License-Identifier: GPL-3.0-or-later
"""Moves parts on their hinges on screen, cylinders included, and puts everything back exactly as it was."""
import math

import bpy
from mathutils import Matrix, Vector

from . import belt
from .model import AX, Vehicle, column, v_owner, wheel_centre


class Posing:
    def __init__(self, scene):
        self.scene = scene
        self.v = v = Vehicle(scene)
        self.keep = {o: o.matrix_basis.copy() for o in v.objects}
        self.hinges = {}
        for o in v.parts():
            h = v.hinge(o)
            if h is not None and o is not v.frame:
                self.hinges[o] = h
        self.rest = {o: o.matrix_world.copy() for o in v.objects}
        self.parts = [o for o in v.parts() if o is not v.frame and o in self.hinges]
        self.rams = []
        for a in v.role("RAM_A"):
            b = a.ddm.partner
            if b is None:
                continue
            tube = a.ddm.own_tube or next((o for o in v.role("RAMMESH") if o.ddm.partner is a and o.ddm.made == "Tube"), None)
            rod = a.ddm.own_rod or next((o for o in v.role("RAMMESH") if o.ddm.partner is a and o.ddm.made == "Rod"), None)
            self.rams.append((a, b, v_owner(v, a), v_owner(v, b), None if a.ddm.mount == "FIXED" else tube, None if b.ddm.mount == "FIXED" else rod))
        self.wheels = [(w, v.parent_part(w) or v.frame, wheel_centre(w)) for w in v.wheels()]
        self.hubs = [(o, v.parent_part(o) or v.frame) + column(o) for o in v.role("STEERWHEEL")]
        self.rollers = [(o, belt.axle(o), v.s.trk_re if o.ddm.track_job != "ROLLER" and v.s.trk_re else belt.wheel_radius(v, o)) for o in v.role("TRACKWHEEL")]
        self.moved = []

    def matrices(self, angles):
        """{part: movement since rest} for hinge angles in degrees."""
        D = {self.v.frame: Matrix.Identity(4)}
        for o in self.parts:
            h = self.hinges[o]
            up = self.v.parent_part(o) or self.v.frame
            U = D.get(up)
            if U is None:
                U = D[up] = Matrix.Identity(4)
            p = self.rest[h].translation
            ax = (self.rest[h].to_3x3() @ AX[h.ddm.axis]).normalized()
            D[o] = U @ Matrix.Translation(p) @ Matrix.Rotation(math.radians(angles.get(o, 0)), 4, ax) @ Matrix.Translation(-p)
        return D

    def ram_turns(self, D):
        """[(object, world matrix)] so tubes and rods keep pointing at each other."""
        out = []
        for a, b, pa, pb, tube, rod in self.rams:
            A0, B0 = self.rest[a].translation, self.rest[b].translation
            A, B = D.get(pa, Matrix.Identity(4)) @ A0, D.get(pb, Matrix.Identity(4)) @ B0
            if (B0 - A0).length < 1e-5 or (B - A).length < 1e-5:
                continue
            Q = (B0 - A0).rotation_difference(B - A).to_matrix().to_4x4()
            for o, p0, p in ((tube, A0, A), (rod, B0, B)):
                if o is not None:
                    out.append((o, Matrix.Translation(p) @ Q @ Matrix.Translation(-p0) @ self.rest[o]))
        return out

    def blocked(self):
        """The collision blocks, worked out when they are first needed."""
        if self.clash is None:
            from . import clash
            self.clash = clash.of_vehicle(self.v, self.rest)
        return self.clash

    def settle(self, goal):
        """Turns every part towards its goal, one degree at a time, until something is in the way. Returns the angles it got to."""
        from . import clash
        if not self.scene.ddm.pose_block or not any(goal.values()) and not any(self.at.values()):
            self.at, self.held = dict(goal), {}
            return self.at
        c, now = self.blocked(), {p: self.at.get(p, 0.0) for p in goal}
        seen, held = c.hits(self.matrices(now)), {}
        order = sorted((p for p in self.parts if p in goal), key=lambda p: p.ddm.role == "GATE")
        for _ in range(400):
            went = False
            for p in order:
                d = goal[p] - now[p]
                if abs(d) < 1e-6:
                    held.pop(p, None)
                    continue
                t = dict(now)
                t[p] += max(-1.0, min(1.0, d))
                h = c.hits(self.matrices(t), p)
                w = clash.worse(h, seen)
                if w:
                    held[p] = clash.other(w[0], c, p), Vector(w[1].tolist())
                    continue
                held.pop(p, None)
                s = c.under(p)
                seen = {k: x for k, x in seen.items() if (k[0] in s) == (k[1] in s)} | h
                now, went = t, True
            if not went:
                break
        self.at, self.held = now, held
        return now

    clash, at, held = None, {}, {}
    loads, lift = None, {}

    def show(self, angles, steer=0.0, ride=0.0, rock=0.0, roll=0.0, mode="ALL"):
        """angles in degrees for each part; steer -1 right to 1 left; ride -1 hanging to 1 pushed right up; rock tips the axles that can; roll turns the wheels once round; mode as in the game."""
        D = self.matrices(angles)
        turns = wheel_turns(self.v, self.wheels, steer, mode)
        S, self.lift = self.v.springs(self.loads), {}
        for w, part, c in self.wheels:
            up = self.lift[w] = ride * S[w][1 if ride > 0 else 0]
            T = Matrix.Identity(4)
            if rock and w.ddm.rock:                          # about the middle of the axle
                ax = [q for _, _, q in self.wheels if abs(q.x - c.x) <= .25]
                m = sum(ax, Vector()) / len(ax)
                T = Matrix.Translation(m) @ Matrix.Rotation(math.radians(w.ddm.rock * rock), 4, "X") @ Matrix.Translation(-m)
                self.lift[w] += (T @ c).z - c.z
            par, U = w.parent, D.get(part, Matrix.Identity(4))
            P = U @ self.rest[par] if par is not None else Matrix.Identity(4)
            W = U @ Matrix.Translation((0, 0, up)) @ T @ Matrix.Translation(c) @ Matrix.Rotation(turns.get(w, 0), 4, "Z") @ Matrix.Rotation(roll * 2 * math.pi, 4, "Y") @ Matrix.Translation(-c) @ self.rest[w]
            w.matrix_basis = (P @ w.matrix_parent_inverse).inverted() @ W
        run = roll * 2 * math.pi * self.v.s.trk_re           # a moving track: one turn of its sprocket
        for o, c, r in self.rollers:
            par = o.parent
            P = self.rest[par] if par is not None else Matrix.Identity(4)
            o.matrix_basis = (P @ o.matrix_parent_inverse).inverted() @ Matrix.Translation(c) @ Matrix.Rotation(run / r, 4, "Y") @ Matrix.Translation(-c) @ self.rest[o]
        if self.v.s.kind == "tracked" and self.v.role("TRACKLINK"):
            belt.lay(self.scene, run)
        for o, part, c, n in self.hubs:                      # left is against the clock, as the driver sees it
            par, U = o.parent, D.get(part, Matrix.Identity(4))
            P = U @ self.rest[par] if par is not None else Matrix.Identity(4)
            W = U @ Matrix.Translation(c) @ Matrix.Rotation(steer * self.v.s.wheel_turns * 2 * math.pi, 4, n) @ Matrix.Translation(-c) @ self.rest[o]
            o.matrix_basis = (P @ o.matrix_parent_inverse).inverted() @ W
        self.moved = [w for w, _, _ in self.wheels] + [q[0] for q in self.hubs] + [q[0] for q in self.rollers] + self.parts
        for o in self.parts:                                 # parents come first
            par = o.parent
            P = Matrix.Identity(4)
            if par is not None:
                own = self.v.parent_part(o) or self.v.frame
                P = D.get(own, Matrix.Identity(4)) @ self.rest[par]
            o.matrix_basis = (P @ o.matrix_parent_inverse).inverted() @ D[o] @ self.rest[o]
        for o, W in self.ram_turns(D):
            par = o.parent
            P = D.get(v_part(self.v, par), Matrix.Identity(4)) @ self.rest[par] if par is not None else Matrix.Identity(4)
            o.matrix_basis = (P @ o.matrix_parent_inverse).inverted() @ W
            self.moved.append(o)
        return D

    def back(self):
        for o, m in self.keep.items():
            try:
                o.matrix_basis = m
            except ReferenceError:
                pass


def rest_world(o):
    """Where an object stands with nothing moved to look at it, worked out from what it remembers. The same in any pose."""
    d = o.ddm
    m = matrix(d.rest) if d.posed else o.matrix_basis
    return rest_world(o.parent) @ o.matrix_parent_inverse @ m if o.parent is not None else m.copy()


def resting(scene, f):
    """Runs something with the vehicle at rest, then shows it moved as before. Nothing is forgotten."""
    old = [(o, o.matrix_basis.copy()) for o in scene.objects if o.ddm.posed]
    if not old:
        return f()
    layer = bpy.context.view_layer if bpy.context.scene == scene else scene.view_layers[0]
    for o, _ in old:
        o.matrix_basis = matrix(o.ddm.rest)
    layer.update()
    try:
        return f()
    finally:
        for o, m in old:
            try:
                o.matrix_basis = m
            except ReferenceError:
                pass
        layer.update()


def blocks_changed():
    """The collision changed: what blocks what is worked out again."""
    if _now is not None:
        _now.clash = None


def v_part(v, o):
    while o is not None:
        if v.physics(o):
            return o
        o = o.parent
    return v.frame


def wheel_turns(v, wheels, steer, mode="ALL"):
    """{wheel: angle} as the game steers them: the inner wheel turns further."""
    if mode != "ALL" and v.steer_modes():
        if abs(steer) < 1e-4:
            return {}
        if mode == "CRAB":
            return {w: math.radians(v.s.max_steer) * steer for w, _, _ in wheels if w.ddm.steer}
        rear = [c for w, _, c in wheels if not v.is_front(w)]
        back = sum(c.x for c in rear) / len(rear)
        S = [(w, c) for w, _, c in wheels if w.ddm.steer and v.is_front(w)]
        R = max((c.x - back for _, c in S), key=abs) / math.tan(math.radians(v.s.max_steer) * steer)
        return {w: max(-1, min(1, math.atan((c.x - back) / (R - c.y)))) if abs(R - c.y) > .3 else 0 for w, c in S}
    S = [(w, c) for w, _, c in wheels if w.ddm.steer]
    F = [c for w, _, c in wheels if not w.ddm.steer]
    if not S or abs(steer) < 1e-4:
        return {}
    back = sum(c.x for c in F) / len(F) if F else sum(c.x for _, c in S) / len(S)
    lead = max((c.x - back for _, c in S), key=abs)
    R = lead / math.tan(math.radians(v.s.max_steer) * steer)
    return {w: max(-1, min(1, math.atan((c.x - back) / (R - c.y)))) if abs(R - c.y) > .3 else 0 for w, c in S}


# ---------------------------------------------------------------- the sliders in the panel
# Where a part belongs is kept on the object itself, so it finds back after undo, after saving and after a crash.
_now = None                                                  # the Posing behind the sliders, made when the first one moves
_busy = False


def ends(h):
    """(far, near): the end that is further from how it was modelled, and the other one."""
    a, b = h.ddm.lo, h.ddm.hi
    return (a, b) if abs(a) >= abs(b) else (b, a)


def rams(v):
    """The cylinders with their true numbers, also while the vehicle is shown tipped. Nothing if they aren't known just now."""
    if not v.s.posing:
        return v.rams()
    try:
        return [r for r in _now.numbers if r.a.name] if _now is not None and _now.scene == v.scene else []
    except ReferenceError:
        return []


def springs(v):
    """({wheel: (down, up, full load)}, {wheel: how far it is shown away from its place})"""
    if not v.s.posing:
        return v.springs(), {}
    try:
        return (v.springs(_now.loads), dict(_now.lift)) if _now is not None and _now.scene == v.scene else ({}, {})
    except ReferenceError:
        return {}, {}


def held(v):
    """{part: (the part that blocks it, where)} while the vehicle is shown moved."""
    try:
        return _now.held if v.s.posing and _now is not None and _now.scene == v.scene else {}
    except ReferenceError:
        return {}


def angles(v):
    """{part: degrees} as it is shown now."""
    try:
        if v.s.posing and _now is not None and _now.scene == v.scene and _now.at:
            return dict(_now.at)
    except ReferenceError:
        pass
    return goals(v)


def goals(v):
    """{part: degrees} as the sliders ask for. A tailgate hangs open when its bed is up."""
    out, bend = {}, v.bends() if v.s.pose_steer else None
    for o in v.role("BED", "MOVING", "GATE"):
        h = v.hinge(o)
        if h is None:
            continue
        if h == bend and not o.ddm.pose and not o.ddm.pose_back:                  # an articulated machine bends instead
            k = v.s.pose_steer / 100
            out[o] = h.ddm.hi * k if k > 0 else -h.ddm.lo * k
            continue
        far, near = ends(h)
        q = 0 if o.ddm.pose_auto else far * o.ddm.pose / 100 + (near * o.ddm.pose_back / 100 if far * near <= 0 else 0)
        if o.ddm.role == "GATE" and not q:
            bed = abs(out.get(v.parent_part(o), 0))
            box = v.one("LOAD")
            if bed > (box.ddm.tail_open if box and o.ddm.gate == "GAME" else 1):
                q = math.copysign(min(abs(far), bed), far)
        out[o] = q
    return out


def flat(m):
    return [x for r in m for x in r]


def matrix(a):
    return Matrix([a[i * 4:i * 4 + 4] for i in range(4)])


def touched(o):
    """Somebody moved it by hand while it was shown in another place."""
    return max(abs(a - b) for a, b in zip(flat(o.matrix_basis), o.ddm.shown)) > 1e-4


def rest_place(v, o):
    """Where an object stands in the world when nothing is moved to look at it. None if that isn't known."""
    if not v.s.posing:
        return o.matrix_world
    try:
        return _now.rest.get(o) if _now is not None and _now.scene == v.scene else None
    except ReferenceError:
        return None


def put_back(scene):
    """Everything to where it belongs. What was moved by hand meanwhile keeps that change."""
    n = 0
    for o in scene.objects:
        d = o.ddm
        if d.posed:
            keep = matrix(d.rest)
            o.matrix_basis = keep @ matrix(d.shown).inverted_safe() @ o.matrix_basis if touched(o) else keep
            d.posed = False
            n += 1
    if n:
        (bpy.context.view_layer if bpy.context.scene == scene else scene.view_layers[0]).update()
    return n


def rest(scene):
    """Ends the showing. Called before every button, check, save and export."""
    global _now, _busy
    if not scene.ddm.posing:
        return
    _now, _busy = None, True
    try:
        put_back(scene)
        s = scene.ddm
        if s.pose_roll and s.kind == "tracked":
            belt.lay(scene)
        s.posing, s.pose_steer, s.pose_ride, s.pose_rock, s.pose_roll = False, 0, 0, 0, 0
        for o in scene.objects:
            if o.ddm.pose or o.ddm.pose_back:
                o.ddm.pose = o.ddm.pose_back = 0
            if o.ddm.pose_auto:
                o.ddm.pose_auto = False
    finally:
        _busy = False


def pose(scene):
    """A slider moved."""
    global _now, _busy
    from . import live
    if _busy or not scene.ddm.active or scene.ddm.playtest:
        return
    s = scene.ddm
    if not s.pose_steer and not s.pose_ride and not s.pose_rock and not s.pose_roll and not any((o.ddm.pose or o.ddm.pose_back) and not o.ddm.pose_auto for o in scene.objects):
        rest(scene)
        live.mark()
        return
    try:
        stale = _now is None or _now.scene != scene or len(_now.v.objects) != len(scene.objects) or any(touched(o) for o in _now.moved)
    except ReferenceError:
        stale = True
    if stale:
        put_back(scene)
        bpy.context.view_layer.update()
        if s.step == "SOLID":
            from . import solid
            solid.warm(scene)                                # automatic blocks can't be worked out once it is moved
        _now = Posing(scene)
        _now.loads = _now.v.loads()
        _now.numbers = _now.v.rams()                         # worked out while everything stands where it belongs
        if _now.v.frame is None:
            _now = None
            return
    s.posing = True
    got = _now.settle(goals(_now.v))
    _busy = True
    try:
        for p in _now.held:                                  # the slider stops where the part stops
            far, near = ends(_now.hinges[p])
            if p.ddm.pose or p.ddm.pose_back:
                p.ddm.pose = max(0, got[p] / far * 100) if far and got[p] * far > 0 else 0
                p.ddm.pose_back = got[p] / near * 100 if near and got[p] * near > 0 and near * far < 0 else 0
        for p, q in got.items():                             # a gate that hangs open by itself: its slider shows that too
            if p.ddm.role == "GATE" and (p.ddm.pose_auto or q and not p.ddm.pose and not p.ddm.pose_back):
                far = ends(_now.hinges[p])[0]
                p.ddm.pose_auto, p.ddm.pose = bool(q), max(0, min(100, q / far * 100)) if far else 0
    finally:
        _busy = False
    _now.show(got, -s.pose_steer / 100, s.pose_ride / 100, s.pose_rock / 100, s.pose_roll / 100, s.pose_mode)
    for o in _now.moved:
        d = o.ddm
        if not d.posed:
            d.posed, d.rest = True, flat(_now.keep[o])
        d.shown = flat(o.matrix_basis)


def dragged(scene):
    """A hinge or a cylinder's point was moved while the vehicle is shown tipped."""
    try:
        if not scene.ddm.posing or _now is None or _now.scene != scene:
            return False
        return any(o.ddm.role in ("RAM_A", "RAM_B", "HINGE") and max(abs(a - b) for a, b in zip(flat(o.matrix_basis), flat(m))) > 1e-4 for o, m in _now.keep.items())
    except ReferenceError:
        return False


def at_rest(scene, layer, f):
    """Looks at something with the vehicle at rest, then shows it as before."""
    if not scene.ddm.posing or _now is None:
        return f()
    old = [(o, o.matrix_basis.copy()) for o in _now.keep]
    for o, m in _now.keep.items():
        o.matrix_basis = m
    layer.update()
    try:
        return f()
    finally:
        for o, m in old:
            o.matrix_basis = m
        layer.update()


def again(scene):
    """Fits everything to the moved points with the vehicle at rest, then shows it tipped as before."""
    global _busy
    from . import build
    s = scene.ddm
    keep, steer, ride = [(o, o.ddm.pose, o.ddm.pose_back, o.ddm.pose_auto) for o in scene.objects if o.ddm.pose or o.ddm.pose_back], s.pose_steer, s.pose_ride
    rest(scene)
    layer = bpy.context.view_layer if bpy.context.scene == scene else scene.view_layers[0]
    layer.update()
    build.draw_rams(scene)
    layer.update()
    _busy = True
    try:
        for o, a, b, c in keep:
            o.ddm.pose, o.ddm.pose_back, o.ddm.pose_auto = a, b, c
        s.pose_steer, s.pose_ride = steer, ride
    finally:
        _busy = False
    pose(scene)


@bpy.app.handlers.persistent
def forget(*_):
    global _now
    _now = None


@bpy.app.handlers.persistent
def before_save(*_):
    for sc in bpy.data.scenes:
        rest(sc)


HANDLERS = (("undo_post", forget), ("redo_post", forget), ("load_post", forget), ("save_pre", before_save))


def register():
    for n, q in HANDLERS:
        getattr(bpy.app.handlers, n).append(q)


def unregister():
    for n, q in HANDLERS:
        if q in getattr(bpy.app.handlers, n):
            getattr(bpy.app.handlers, n).remove(q)
