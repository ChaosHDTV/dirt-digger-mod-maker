# SPDX-License-Identifier: GPL-3.0-or-later
"""Groups of moving parts or cylinders that belong together, such as a pair of ramps. Only the add-on knows them: members share their values, the game sheet stays as it is."""
import re

import bpy
from bpy.props import IntProperty, StringProperty
from mathutils import Matrix, Vector

from . import moving
from .model import AX, BODY, Vehicle, owner

FLIP = Matrix.Diagonal((1, -1, 1, 1))                        # to the other side of the vehicle
HINGE = ("lo", "hi", "start", "all_round", "motor", "motor_lever", "motor_speed", "motor_nm", "motor_flow")
PART = ("ramp", "ramp_speed", "ramp_nm")
CYL = ("lever", "lever_own", "flip", "bore", "rod", "seconds", "auto_size", "tube_r", "rod_r", "draw_ram", "stages", "mount", "mount_size", "pin_size")
END = ("mount", "mount_size", "pin_size")                    # also the same on the rod ends
NICE = {"lo": "limits", "hi": "limits", "start": "start angle", "motor": "motor", "motor_lever": "lever", "motor_speed": "motor speed", "motor_nm": "motor strength", "motor_flow": "oil flow", "all_round": "end stops",
        "ramp": "ramp switch", "ramp_speed": "ramp speed", "ramp_nm": "ramp strength", "lever": "lever", "lever_own": "lever", "flip": "key direction", "bore": "bore", "rod": "rod", "seconds": "speed",
        "auto_size": "sizing", "mount": "mount look", "mount_size": "mount look", "pin_size": "mount look"}
COLOURS = 8
_busy = False


# ---------------------------------------------------------------- who is who
def movable(scene):
    """Everything that can be in a group: parts with a hinge, and cylinders (their tube end)."""
    hinged = {h.ddm.target for h in scene.objects if h.ddm.role == "HINGE" and h.ddm.target is not None}
    return [o for o in scene.objects if o.ddm.role == "RAM_A" and o.ddm.partner is not None or o in hinged and o.ddm.role in ("MOVING", "GATE", "BED")]


def kind(o):
    return "cyl" if o.ddm.role == "RAM_A" else "part"


def members(scene, gid):
    return sorted([o for o in movable(scene) if o.ddm.gid == gid], key=lambda o: o.name) if gid else []


def item(scene, gid):
    return next((g for g in scene.ddm.groups if g.gid == gid), None)


def listed(scene, what):
    """[(group, members)] of one kind that still has two members or more."""
    by = {}
    for o in movable(scene):
        if o.ddm.gid and kind(o) == what:
            by.setdefault(o.ddm.gid, []).append(o)
    return [(g, sorted(by[g.gid], key=lambda o: o.name)) for g in scene.ddm.groups if len(by.get(g.gid, ())) > 1]


def of(scene, o):
    """(group, members) of an object, or (None, [])."""
    if o is None or not o.ddm.gid:
        return None, []
    g, m = item(scene, o.ddm.gid), members(scene, o.ddm.gid)
    return (g, m) if g is not None and len(m) > 1 and o in m else (None, [])


def hinges(scene):
    out = {}
    for h in sorted((o for o in scene.objects if o.ddm.role == "HINGE" and o.ddm.target is not None), key=lambda o: o.name):
        out.setdefault(h.ddm.target, h)
    return out


def places(o, H):
    """The points that say where a thing is, with the vehicle at rest."""
    if o.ddm.role == "RAM_A":
        return [moving.rest_world(o).translation, moving.rest_world(o.ddm.partner).translation]
    h = H.get(o)                                             # its hinge and its middle: two ramps may share one pin in the middle
    return [moving.rest_world(h if h is not None else o).translation, moving.rest_world(o) @ centre(o)]


def mirrored(a, b, H, tol=.04):
    """Do two things stand on opposite sides, each at the mirror of the other? Two cylinders between the same two parts may
    mirror each other about that pair's own middle, such as the two under an excavator's boom."""
    P, Q = places(a, H), places(b, H)
    c = 0.0
    if a.ddm.role == "RAM_A" and owner(a.parent) is owner(b.parent) and owner(a.ddm.partner.parent) is owner(b.ddm.partner.parent):
        c = (P[0].y + Q[0].y) / 2
        if abs(c) > .8:
            return False
    M = Matrix.Translation((0, 2 * c, 0)) @ FLIP
    return all((p - M @ q).length < tol for p, q in zip(P, Q)) and any(abs(p.y - q.y) > .1 for p, q in zip(P, Q))


def sides(a, b, H):
    return places(a, H)[-1].y * places(b, H)[-1].y < 0


def sense(a, b, H):
    """1 when the same angle moves b the way a moves (mirrored, when they are on opposite sides), -1 when it goes the other way."""
    ha, hb = H.get(a), H.get(b)
    if ha is None or hb is None:
        return 1
    n = moving.rest_world(ha).to_3x3() @ AX[ha.ddm.axis]
    m = moving.rest_world(hb).to_3x3() @ AX[hb.ddm.axis]
    if sides(a, b, H):
        n = -(FLIP.to_3x3() @ n)
    return -1 if n.normalized().dot(m.normalized()) < -.5 else 1


def size(o):
    return sorted(o.dimensions) if o.type == "MESH" else [0, 0, 0]


def alike(a, b, H):
    """A left and right pair that already has the same numbers: safe to group by itself."""
    if kind(a) != kind(b) or not mirrored(a, b, H):
        return False
    if kind(a) == "cyl":
        x, y = a.ddm, b.ddm
        same = x.lever == y.lever and x.lever_own == y.lever_own and x.flip == y.flip and x.auto_size == y.auto_size and abs(x.seconds - y.seconds) < .01
        return same and (x.auto_size or abs(x.bore - y.bore) < .002 and abs(x.rod - y.rod) < .002 and abs(x.stroke - y.stroke) < .03)
    if a.ddm.role != b.ddm.role or a.ddm.role == "BED" or any(abs(p - q) > .08 for p, q in zip(size(a), size(b))):
        return False
    ha, hb = H.get(a), H.get(b)
    if ha is None or hb is None or ha.ddm.axis != hb.ddm.axis:
        return False
    s = sense(a, b, H)
    lo, hi = (ha.ddm.lo, ha.ddm.hi) if s > 0 else (-ha.ddm.hi, -ha.ddm.lo)
    return abs(hb.ddm.lo - lo) < .5 and abs(hb.ddm.hi - hi) < .5 and a.ddm.ramp == b.ddm.ramp and abs(a.ddm.ramp_speed - b.ddm.ramp_speed) < .5


SIDE = re.compile(r"(?<![A-Za-z])(?i:left|right)|(?<=[a-z])(?:Left|Right)")     # a word of its own: not the end of "Upright"


def stem(name):
    """A name without what says which side it is."""
    n = re.sub(r"\.\d{3}$", "", name)
    n = SIDE.sub("", n)
    n = re.sub(r"(?<=[a-z0-9])[LR]$|[_ .-][LlRr](?=$|[_ .-])", "", n)
    return n.strip("_ .-")


def other_name(name, to_left):
    """The name for the copy on the other side."""
    a, b = ("R", "L") if to_left else ("L", "R")
    name = re.sub(r"\.\d{3}$", "", name)                    # Blender's own number says nothing
    for old, new in (("Right", "Left"), ("right", "left"), ("RIGHT", "LEFT")) if to_left else (("Left", "Right"), ("left", "right"), ("LEFT", "RIGHT")):
        if any(m.group() == old for m in SIDE.finditer(name)):
            return SIDE.sub(lambda m: new if m.group() == old else m.group(), name)
    n, k = re.subn(r"([_ .-])%s(?=$|[_ .-])" % a, r"\g<1>%s" % b, name)
    if not k:
        n, k = re.subn(r"(?<=[a-z0-9])%s$" % a, b, name)
    return n if k else "%s_%s" % (name, b)


# ---------------------------------------------------------------- making and ending groups
def prune(scene):
    """Forgets groups that lost their members."""
    for i in reversed(range(len(scene.ddm.groups))):
        g = scene.ddm.groups[i]
        m = members(scene, g.gid)
        if len(m) < 2:
            for o in m:
                o.ddm.gid = 0
            scene.ddm.groups.remove(i)


def title(objs):
    s = stem(objs[0].name)
    if objs[0].ddm.role == "RAM_A":
        s = re.sub(r"^CYL_|_A$", "", objs[0].name)
        s = stem(s) + " cylinders"
        return s[:40]
    return (s + "s" if s and s.lower().endswith(("ramp", "gate", "door", "leg", "wing", "flap", "arm")) else s or "Group")[:40]


def new(scene, objs):
    s = scene.ddm
    prune(scene)
    s.group_seq += 1
    used = [g.colour for g in s.groups]
    g = s.groups.add()
    g.gid, g.name = s.group_seq, title(objs)
    g.colour = next((str(i) for i in range(1, COLOURS + 1) if str(i) not in used), "1")
    for o in objs:
        o.ddm.gid, o.ddm.own_values = g.gid, False
    return g


def auto(scene):
    """Groups obvious left and right pairs that are not in a group yet. Nothing about the vehicle changes."""
    H, out = hinges(scene), []
    free = sorted((o for o in movable(scene) if not o.ddm.gid), key=lambda o: o.name)
    for i, a in enumerate(free):
        if a.ddm.gid:
            continue
        c = [b for b in free[i + 1:] if not b.ddm.gid and alike(a, b, H)]
        if c:
            b = max(c, key=lambda b: stem(b.name) == stem(a.name))
            out.append(new(scene, [a, b]))
    from . import blockedit
    for g in out:
        blockedit.decide_mirror(scene, g)
    return out


def values(o, H):
    """{name: value} of what members of a group share."""
    out = {}
    if kind(o) == "cyl":
        out.update((n, getattr(o.ddm, n)) for n in CYL)
        out.update(("end_" + n, getattr(o.ddm.partner.ddm, n)) for n in END)
    else:
        h = H.get(o)
        if h is not None:
            out.update((n, getattr(h.ddm, n)) for n in HINGE)
        out.update((n, getattr(o.ddm, n)) for n in PART)
    return out


def differences(scene, objs, first):
    """What would change on the others if they took the values of the first."""
    H, out = hinges(scene), []
    A = values(first, H)
    for o in objs:
        if o is first:
            continue
        s = sense(first, o, H) if kind(o) == "part" else 1
        want = dict(A)
        if s < 0 and "lo" in A:
            want.update(lo=-A["hi"], hi=-A["lo"], start=-A["start"])
        B = values(o, H)
        for n, x in want.items():
            y = B.get(n, x)
            if abs(x - y) > 1e-4 if isinstance(x, float) else x != y:
                q = NICE.get(n.replace("end_", ""), n.replace("end_", ""))
                if q not in out:
                    out.append(q)
    return out


def make(scene, objs, first):
    """Groups them; the others take the first one's values."""
    out = []
    H = hinges(scene)
    for what in ("part", "cyl"):
        m = [o for o in objs if kind(o) == what]
        if len(m) < 2:
            continue
        lead = first if first in m else sorted(m, key=lambda o: o.name)[0]
        g = new(scene, m)
        out.append(g)
        for n in values(lead, H):
            share(scene, H[lead] if n in HINGE and what == "part" else lead, n.replace("end_", ""), end=n.startswith("end_"))
    # cylinders that belong to grouped parts, one to one, go together too
    if out and any(kind(o) == "part" for o in objs):
        parts = [o for o in objs if kind(o) == "part"]
        on = [[c for c in movable(scene) if kind(c) == "cyl" and not c.ddm.gid and p in (owner(c.parent), owner(c.ddm.partner.parent))] for p in parts]
        for i, c in enumerate(on[0] if all(len(x) == len(on[0]) for x in on) else []):
            m = [sorted(x, key=lambda o: o.name)[i] for x in on]
            if all(mirrored(m[0], q, H, .3) for q in m[1:]):
                out.append(new(scene, m))
    from . import blockedit
    for g in out:
        blockedit.decide_mirror(scene, g)
    return out


def ungroup(scene, objs):
    for o in [q for p in objs for q in members(scene, p.ddm.gid)]:
        o.ddm.gid = 0
    prune(scene)


# ---------------------------------------------------------------- sharing
def share(scene, src, name, end=False):
    """Copies one value from a member to the others of its group. end: it is a cylinder's rod end."""
    global _busy
    if _busy:
        return
    ram = src.ddm.role in ("RAM_A", "RAM_B") or end
    if src.ddm.role == "HINGE":
        head = src.ddm.target
    elif src.ddm.role == "RAM_B":
        head = next((o for o in scene.objects if o.ddm.role == "RAM_A" and o.ddm.partner is src), None)
        end = True
    else:
        head = src
    if head is None or not head.ddm.gid or head.ddm.own_values:
        return
    others = [o for o in members(scene, head.ddm.gid) if o is not head and not o.ddm.own_values]
    if not others or head not in members(scene, head.ddm.gid):
        return
    H = hinges(scene)
    _busy = True
    try:
        for o in others:
            if ram and kind(o) == "cyl":
                a, b = (head.ddm.partner, o.ddm.partner) if end else (head, o)
                put(b, name, getattr(a.ddm, name))
            elif src.ddm.role == "HINGE" and name in HINGE:
                h, g = H.get(head), H.get(o)
                if h is None or g is None:
                    continue
                if name in ("lo", "hi", "start") and sense(head, o, H) < 0:
                    to = {"lo": "hi", "hi": "lo", "start": "start"}[name]
                    put(g, to, -getattr(h.ddm, name))
                else:
                    put(g, name, getattr(h.ddm, name))
            elif name in PART and kind(o) == "part":
                put(o, name, getattr(head.ddm, name))
    finally:
        _busy = False


def put(o, name, x):
    y = getattr(o.ddm, name)
    if (abs(x - y) > 1e-6 if isinstance(x, float) else x != y):
        setattr(o.ddm, name, x)


def share_pose(scene, src):
    """One slider moves the whole group, mirrored where the hinge is."""
    global _busy
    if _busy or not src.ddm.gid or src.ddm.own_values:
        return
    _, m = of(scene, src)
    if not m:
        return
    H = hinges(scene)
    h = H.get(src)
    if h is None:
        return
    far, near = moving.ends(h)
    angle = far * src.ddm.pose / 100 + (near * src.ddm.pose_back / 100 if far * near <= 0 else 0)
    _busy = True
    try:
        for o in m:
            g = H.get(o)
            if o is src or o.ddm.own_values or g is None:
                continue
            a = angle * sense(src, o, H)
            f, n = moving.ends(g)
            fwd = back = 0.0
            if a and f and a * f > 0:
                fwd = min(100, a / f * 100)
            elif a and n and a * n > 0:
                back = min(100, a / n * 100)
            o.ddm.pose, o.ddm.pose_back, o.ddm.pose_auto = fwd, back, False
    finally:
        _busy = False


def sharing(name, then=None, end=False):
    """An update function for a property that members of a group share."""
    def run(self, context):
        if then is not None:
            then(self, context)
        o = self.id_data
        sc = context.scene
        if sc is not None and not _busy and len(sc.ddm.groups) and o.name in sc.objects:
            share(sc, o, name, end)
    return run


# ---------------------------------------------------------------- the other side
def partner(scene, part):
    """The part on the other side that belongs to this one: from its group, else found by place and size."""
    H = hinges(scene)
    _, m = of(scene, part)
    c = [o for o in m if o is not part and mirrored(part, o, H, .3)]
    if not c:
        c = [o for o in movable(scene) if o is not part and kind(o) == "part" and mirrored(part, o, H)]
        c = [o for o in c if all(abs(p - q) < .15 for p, q in zip(size(part), size(o)))]
    if not c:
        p = moving.rest_world(part) @ centre(part)
        c = [o for o in scene.objects if o is not part and o.type == "MESH" and o.ddm.role in BODY and o.ddm.role == part.ddm.role and abs(p.y) > .1
             and (moving.rest_world(o) @ centre(o) - FLIP @ p).length < .08 and all(abs(a - b) < .1 for a, b in zip(size(part), size(o)))]
    return max(c, key=lambda o: stem(o.name) == stem(part.name)) if c else None


def centre(o):
    return sum((Vector(c) for c in o.bound_box), Vector()) / 8 if o.type == "MESH" else Vector()


def middle_of(o):
    return (moving.rest_world(o) @ centre(o)).y


def can_mirror(scene, part):
    """Can the other side be made: a part off the middle that has no partner yet?"""
    return part is not None and part.ddm.role in ("MOVING", "GATE") and abs(middle_of(part)) > .1 and partner(scene, part) is None


def flipped_copy(scene, o):
    """A copy of one object with its shape mirrored, not yet hung anywhere. Returns (copy, world matrix for it)."""
    c = o.copy()
    W = moving.rest_world(o)
    if o.type == "MESH":
        c.data = o.data.copy()
        c.data.transform(FLIP)
        c.data.flip_normals()
        W = FLIP @ W @ FLIP
    elif o.data is not None:
        c.data = o.data.copy()
        W = FLIP @ W
    else:
        W = FLIP @ W @ FLIP
    scene.collection.objects.link(c)
    return c, W


def other_side(scene, part):
    """Makes the mirror image of a moving part with everything on it, and groups the two. Returns the new part, or None."""
    from . import rig
    bpy.context.view_layer.update()
    moving.rest(scene)
    bpy.context.view_layer.update()
    if not can_mirror(scene, part):
        return None
    v = Vehicle(scene)
    to_left = middle_of(part) < 0
    family = [part] + list(part.children_recursive)
    rams = [a for a in v.role("RAM_A") if a.ddm.partner is not None and (a in family or a.ddm.partner in family)]
    for a in rams:
        family += [q for q in (a, a.ddm.partner) if q not in family]
    family += [h for h in v.role("HINGE") if h.ddm.target in family and h not in family]
    meshes = [m for a in rams for m in (a.ddm.own_tube, a.ddm.own_rod) if m is not None]
    family = [o for o in family + meshes if o.ddm.role != "RAMMESH"]
    family = list(dict.fromkeys(family))
    new_of, world = {}, {}
    for o in family:
        c, W = flipped_copy(scene, o)
        c.name = other_name(o.name, to_left)
        new_of[o], world[o] = c, W
    depth = lambda o: 0 if o.parent is None else 1 + depth(o.parent)
    for o in sorted(family, key=depth):                      # parents first
        attach_to = new_of.get(o.parent, o.parent)
        from .shapes import attach
        attach(new_of[o], attach_to, world[o])
    for o, c in new_of.items():
        d = c.ddm
        if o.ddm.role == "HINGE":
            d.target = new_of.get(o.ddm.target, o.ddm.target)
        if o.ddm.partner is not None:
            d.partner = new_of.get(o.ddm.partner, o.ddm.partner)
        for k in ("own_tube", "own_rod"):
            if getattr(o.ddm, k) is not None:
                setattr(d, k, new_of.get(getattr(o.ddm, k), getattr(o.ddm, k)))
        d.gid, d.posed = 0, False
    H = hinges(scene)
    q = new_of[part]
    h, g = H.get(part), H.get(q)
    if h is not None and g is not None:
        global _busy
        _busy = True
        try:
            s = sense(part, q, H)
            g.ddm.lo, g.ddm.hi, g.ddm.start = (h.ddm.lo, h.ddm.hi, h.ddm.start) if s > 0 else (-h.ddm.hi, -h.ddm.lo, -h.ddm.start)
        finally:
            _busy = False
    for o in [part] + [a for a in rams]:
        _, m = of(scene, o)
        if m:
            continue
        pair = [o, new_of[o]]
        new(scene, pair)
    from . import blockedit
    gr, _ = of(scene, part)
    if gr is not None:
        blockedit.decide_mirror(scene, gr)
    bpy.context.view_layer.update()
    return q


# ---------------------------------------------------------------- the buttons
class Grouper:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and context.scene.ddm.active and not context.scene.ddm.playtest


def thing(scene, o):
    """What an object stands for in a group: its part, or its cylinder."""
    if o is None:
        return None
    if o.ddm.role == "RAM_A":
        return o
    if o.ddm.role == "RAM_B":
        return next((a for a in scene.objects if a.ddm.role == "RAM_A" and a.ddm.partner is o), None)
    if o.ddm.role == "HINGE":
        return o.ddm.target
    p = owner(o)
    return p if p in movable(scene) else None


class DDM_OT_group(Grouper, bpy.types.Operator):
    """Puts the selected parts (or cylinders) in one group: change one and all change. They take the values of the one you clicked last. The game moves everything on the same lever together (ramps: one lever, up to 4)"""
    bl_idname = "ddm.group"
    bl_label = "Group"
    name: StringProperty(options={"HIDDEN", "SKIP_SAVE"})       # with the part's partner

    def gather(self, context):
        sc = context.scene
        if self.name:
            p = sc.objects.get(self.name)
            q = partner(sc, p) if p else None
            return ([p, q] if q else []), p
        out = []
        for o in context.selected_objects:
            t = thing(sc, o)
            if t is not None and t not in out:
                out.append(t)
        return out, thing(sc, context.active_object)

    def invoke(self, context, event):
        objs, first = self.gather(context)
        if len(objs) > 1:
            d = differences(context.scene, objs, first if first in objs else objs[0])
            if d:
                return context.window_manager.invoke_confirm(self, event, title="Group them?", message="The others take these from \"%s\": %s." % ((first or objs[0]).name, ", ".join(d[:4])), confirm_text="Group")
        return self.execute(context)

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        bpy.context.view_layer.update()
        objs, first = self.gather(context)
        if len(objs) < 2 or len({kind(o) for o in objs}) == len(objs):
            self.report({"WARNING"}, "Select two or more moving parts (hold Shift), or two cylinders")
            return {"CANCELLED"}
        first = first if first in objs else objs[0]
        d = differences(sc, objs, first)
        ungroup(sc, objs)
        out = make(sc, objs, first)
        from . import live
        live.mark()
        self.report({"INFO"}, "Grouped: %s%s" % (", ".join(g.name for g in out), ". Taken from \"%s\": %s" % (first.name, ", ".join(d[:4])) if d else ""))
        return {"FINISHED"}


class DDM_OT_ungroup(Grouper, bpy.types.Operator):
    """Ends the group of the selected part or cylinder. Nothing else changes"""
    bl_idname = "ddm.ungroup"
    bl_label = "Ungroup"
    gid: IntProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        objs = members(sc, self.gid) if self.gid else [t for t in (thing(sc, o) for o in context.selected_objects) if t is not None and t.ddm.gid]
        if not objs:
            self.report({"WARNING"}, "Select something that is in a group")
            return {"CANCELLED"}
        ungroup(sc, objs)
        return {"FINISHED"}


class DDM_OT_group_pick(bpy.types.Operator):
    """Selects everything in this group"""
    bl_idname = "ddm.group_pick"
    bl_label = "Select the group"
    bl_options = {"REGISTER", "UNDO"}
    gid: IntProperty(options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and context.scene.ddm.active and not context.scene.ddm.playtest

    def execute(self, context):
        m = members(context.scene, self.gid)
        if not m:
            return {"CANCELLED"}
        for o in context.view_layer.objects:
            if o.select_get():
                o.select_set(False)
        picked = [q for o in m for q in ((o,) if kind(o) == "part" else (o, o.ddm.partner)) if q.name in context.view_layer.objects]
        for o in picked:
            if not o.ddm.solid_locked:
                o.hide_set(False)
                o.select_set(True)
        context.view_layer.objects.active = m[0] if m[0] in picked else None
        return {"FINISHED"}


class DDM_OT_other_side(Grouper, bpy.types.Operator):
    """Makes the other side of this ramp or gate: the model, hinge, cylinders and collision blocks, mirrored, and groups the two"""
    bl_idname = "ddm.other_side"
    bl_label = "Make the other side"
    name: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        p = sc.objects.get(self.name) if self.name else thing(sc, context.active_object)
        q = other_side(sc, p) if p is not None else None
        if q is None:
            self.report({"WARNING"}, "Pick a ramp or gate that is off the middle and has no other side yet")
            return {"CANCELLED"}
        from .ops import only, refresh
        refresh(sc)
        only(context, [q])
        self.report({"INFO"}, "Made \"%s\" and grouped the two" % q.name)
        return {"FINISHED"}


classes = (DDM_OT_group, DDM_OT_ungroup, DDM_OT_group_pick, DDM_OT_other_side)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
