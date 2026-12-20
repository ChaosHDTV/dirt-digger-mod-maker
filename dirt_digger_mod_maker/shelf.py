# SPDX-License-Identifier: GPL-3.0-or-later
"""Your own parts shelf: keep a part of one vehicle and put it on another."""
import json
import os
import re
import shutil

import bpy
import numpy as np
from bpy.props import StringProperty
from mathutils import Matrix, Vector

from . import axles, build, follow, live, make, moving, ops, rig
from .model import GEOMETRY, Vehicle, middle, owner, safe, up
from .props import HANDLES
from .shapes import attach, world_of

FRAME_WORDS = "That is the frame. Click a piece of its own, or cut one out first"
ONE = ("SEAT", "CAM", "EXIT", "HITCH", "JACK", "COM", "WINCH", "LOAD", "STEERWHEEL")      # a vehicle has only one of each
POINTERS = ("target", "partner", "own_tube", "own_rod", "axle_of")
KINDS = ("objects", "meshes", "curves", "materials", "images", "node_groups", "lights", "cameras")
_seen = {}                                                   # {folder: (its time, the list)}


# ---------------------------------------------------------------- where
def folder(context=None):
    f = os.environ.get("DDM_SHELF")
    return f if f else os.path.join(ops.documents(), "Dirt Digger Mod Maker", "Parts")


def forget():
    _seen.clear()


def items(context=None):
    """The shelf, newest first, from the small json files. Looked up again only when the folder changed."""
    f = folder(context)
    try:
        t = os.stat(f).st_mtime_ns
    except OSError:
        return []
    if f in _seen and _seen[f][0] == t:
        return _seen[f][1]
    out = []
    for n in os.listdir(f):
        if not n.endswith(".json"):
            continue
        p = os.path.join(f, n)
        try:
            with open(p, encoding="utf-8") as h:
                q = json.load(h)
            if os.path.isfile(p[:-5] + ".blend") and isinstance(q, dict) and q.get("title"):
                out.append(dict(q, file=n[:-5] + ".blend", when=os.path.getmtime(p)))
        except (OSError, ValueError):
            pass
    out.sort(key=lambda q: -q["when"])
    _seen[f] = (t, out)
    return out


# ---------------------------------------------------------------- what belongs to a part
def _kind(o):
    d = o.ddm
    if d.role == "BED" or d.fixed == "BED":
        return "Bed"
    if d.fixed == "DECK":
        return "Deck"
    return {"CAB": "Cab", "GATE": "Tailgate", "MOVING": "Moving part", "STEERWHEEL": "Steering wheel"}.get(d.role, "Part")


def _grow(v, roots):
    """Every object that goes with these roots."""
    S, seen = [], set()

    def add(o):
        todo = [o]
        while todo:
            q = todo.pop()
            if q not in seen and q.ddm.role != "RAMMESH" and q.ddm.made not in make.FIT:
                seen.add(q)
                S.append(q)
                todo.extend(q.children)
    for r in roots:
        add(r)
    for h in v.role("HINGE"):
        if h.ddm.target in seen:
            add(h)
    hung = {v.parent_part(r) for r in roots}
    for a in v.role("RAM_A"):                                # a cylinder that holds the part to the part it hangs on
        b = a.ddm.partner
        if b is None:
            continue
        pa, pb = owner(a), owner(b)
        ia, ib = a in seen or pa in seen, b in seen or pb in seen
        if (ia and ib) or (ia and pb in hung) or (ib and pa in hung):
            add(a)
            add(b)
    while True:
        n = len(S)
        for o in list(S):
            if o.ddm.role in ("RAM_A", "RAM_B") and o.ddm.partner is not None:
                add(o.ddm.partner)
            for q in (o.ddm.own_tube, o.ddm.own_rod) if o.ddm.role == "RAM_A" else ():
                if q is not None:
                    add(q)
        if len(S) == n:
            break
    for r in roots:                                          # a cab brings its seat, camera, lamps and steering wheel
        if r.ddm.role != "CAB":
            continue
        P = rig.points_of([q for q in S if q.type in GEOMETRY])
        if not len(P):
            continue
        lo, hi = P.min(0) - .15, P.max(0) + .15
        for h in v.role("SEAT", "CAM", "LAMP", "STEERWHEEL"):
            t = np.array(middle(h))
            if h not in seen and h.parent is r.parent and (t >= lo).all() and (t <= hi).all():
                add(h)
        if any(q.ddm.role == "SEAT" for q in S):
            for h in v.role("EXIT"):
                if h not in seen and h.parent is r.parent:
                    add(h)
    return S


def gather(scene, o, split=False):
    """(kind, roots, everything that goes with it). Refused: (None, a sentence, None). split: parts of the frame's own model that belong to an axle are cut out first."""
    d = o.ddm
    v = Vehicle(scene)
    if v.frame is None:
        return None, "Add a frame first", None
    if o is v.frame:
        return None, FRAME_WORDS, None
    if d.role in ("RAMMESH", "RAMOWN") or d.made in make.FIT:
        return None, "A cylinder comes along with the part it moves. Select that part", None
    b = d.target if d.role == "HINGE" else owner(o)
    if b is None:
        return None, "Select a part of the vehicle first", None
    if b is v.frame:
        if d.role not in ("NONE", "CAB"):
            return None, FRAME_WORDS, None
        for i in range(len(v.axles())):                      # something that moves along with an axle is the axle
            ws = axles.wheels_at(v, i)
            if any(q in up(o) for q in axles.members(v, ws)):
                b = ws[0]
                break
        else:
            b = [q for q in up(o) if q.parent is v.frame or q.parent is None][0]
    if b.ddm.role == "WHEEL":
        G = axles.group(scene, axles.wheels_at(v, axles.index_of(v, b)), split)
        roots, kind = [q for q in G if not any(p in G for p in up(q.parent))], "Axle"
        if split:
            v = Vehicle(scene)
    else:
        roots, kind = [b], _kind(b)
    return kind, roots, set(_grow(v, roots))


# ---------------------------------------------------------------- keeping
def _unique(where, title):
    n = 1
    while True:
        t = title if n == 1 else "%s %d" % (title, n)
        if not any(os.path.exists(os.path.join(where, safe(t) + e)) for e in (".blend", ".json")):
            return t
        n += 1


def _size(keep):
    """(width of the model along x, y, z, triangles) of the pieces that have a shape."""
    P, tris, done = [], 0, set()
    for o in keep:
        if o.type != "MESH" or o.ddm.role == "SHAPE" or not len(o.data.vertices):
            continue
        M = np.array(world_of(o), "f4")
        B = np.array([tuple(c) for c in o.bound_box], "f4")
        P.append(B @ M[:3, :3].T + M[:3, 3])
        if o.data not in done:
            done.add(o.data)
            o.data.calc_loop_triangles()
            tris += len(o.data.loop_triangles)
    if not P:
        return [0, 0, 0], 0
    P = np.concatenate(P)
    return [round(float(x), 3) for x in P.max(0) - P.min(0)], tris


def save(scene, o, title):
    """Writes the part as a file on the shelf. Returns (the file or None, a sentence)."""
    moving.rest(scene)
    kind, roots, keep = gather(scene, o, True)
    if kind is None:
        return None, roots
    v = Vehicle(scene)
    where = folder()
    os.makedirs(where, exist_ok=True)
    title = _unique(where, (title or "").strip()[:60] or kind)
    path = os.path.join(where, safe(title) + ".blend")
    size, tris = _size(keep)
    xs = v.axles()
    has = (["bed"] if any(q.ddm.role == "BED" or q.ddm.fixed in ("BED", "DECK") for q in roots) else []) + (["cab"] if any(q.ddm.role == "CAB" for q in roots) else [])
    new = {}
    live.quiet(True)
    try:
        for x in sorted(keep, key=lambda q: q.name):         # copies share the models; the originals stay as they are
            new[x] = x.copy()
        for x, c in new.items():
            W = world_of(x)
            if x.parent in new:
                c.parent = new[x.parent]
            else:                                            # its parent stays behind: it hangs free, and remembers what it hung on
                p = owner(x.parent) if x.parent is not None else None
                c["ddm_outside"] = "BED" if x.parent is not None and x.parent.ddm.fixed == "BED" else p.ddm.role if p is not None else "FRAME"
                c.parent = None
                c.matrix_parent_inverse = Matrix.Identity(4)
                c.matrix_basis = W
            for k in POINTERS:
                setattr(c.ddm, k, new.get(getattr(x.ddm, k)))
            c.ddm.heavy = None
            c["ddm_name"] = x.name
        bpy.data.libraries.write(path, set(new.values()), compress=True)
    finally:
        for c in new.values():
            bpy.data.objects.remove(c, do_unlink=True)
        live.quiet(False)
    q = {"title": title, "kind": kind, "size": size, "triangles": tris, "from": scene.ddm.name, "ref": [round(xs[0], 3), round(xs[-1], 3)] if xs else [0, 0], "has": has}
    with open(path[:-6] + ".json", "w", encoding="utf-8") as h:
        json.dump(q, h, indent=1)
    forget()
    return path, "Kept as " + title


# ---------------------------------------------------------------- putting on
def _have(scene):
    out = set()
    for o in scene.objects:
        if o.ddm.role == "BED" or o.ddm.fixed == "BED":
            out.add("bed")
        elif o.ddm.fixed == "DECK":
            out.add("deck")
        elif o.ddm.role == "CAB":
            out.add("cab")
    return out


def replaces(scene, info, have=None):
    """What putting this on would take away, as a sentence for the menu. Empty when nothing."""
    has, h = info.get("has", []), have if have is not None else _have(scene)
    if "bed" in has and "bed" in h:
        return "Replaces your bed"
    if "bed" in has and "deck" in h:
        return "Replaces your deck"
    if "cab" in has and "cab" in h:
        return "Replaces your cab"
    return ""


def remove(scene, part):
    """Takes a part away cleanly: its children, hinges, the cylinders that hold it and its dump area."""
    f = Vehicle(scene).frame
    if part is f:
        return
    gone = {part, *part.children_recursive}
    rams = {a for a in scene.objects if a.ddm.role in ("RAM_A", "RAM_B") and (a in gone or a.ddm.partner in gone)}
    rams = {a if a.ddm.role == "RAM_A" else a.ddm.partner for a in rams if a.ddm.partner is not None}
    names = {o.name for o in gone}
    names |= {o.name for o in scene.objects if o.ddm.role == "HINGE" and o.ddm.target in gone}
    for a in rams:
        names |= {q.name for q in (a.ddm.own_tube, a.ddm.own_rod) if q is not None}
    if part.ddm.fixed == "BED":                              # it was part of the frame's weight
        if f is not None:
            f.ddm.mass = max(50, f.ddm.mass - part.ddm.mass)
        names |= {b.name for b in scene.objects if b.ddm.role == "LOAD"}
    meshes = {o.data.name for o in gone if o.type == "MESH"}
    for a in [a for a in rams if a.name in bpy.data.objects]:
        rig.remove_ram(scene, a)
    for n in names:
        q = bpy.data.objects.get(n)
        if q is not None and q.name in scene.objects:
            bpy.data.objects.remove(q, do_unlink=True)
    for n in meshes:
        m = bpy.data.meshes.get(n)
        if m is not None and m.users == 0:
            bpy.data.meshes.remove(m)


def _clean(before):
    for k in KINDS:
        for d in list(getattr(bpy.data, k)):
            if d.as_pointer() not in before[k]:
                getattr(bpy.data, k).remove(d)


def _same(a, b):
    p, q = build.colour(a), build.colour(b)
    return not p[4] and not q[4] and all(abs(x - y) < 2e-3 for x, y in zip(p[1], q[1])) and abs(p[2] - q[2]) < 2e-3 and abs(p[3] - q[3]) < 2e-3


def _share(obs):
    """A colour the file has already is used again, not a copy with .001."""
    pick = {}
    for o in obs:
        for s in o.material_slots:
            m = s.material
            if m is None or m.name == re.sub(r"\.\d{3}$", "", m.name):
                continue
            if m not in pick:
                old = bpy.data.materials.get(re.sub(r"\.\d{3}$", "", m.name))
                pick[m] = old if old is not None and old is not m and _same(old, m) else None
            if pick[m] is not None:
                s.material = pick[m]
    for m, old in pick.items():
        if old is not None and m.users == 0:
            bpy.data.materials.remove(m)


def _centre(obs, wheels):
    """Where the thing stands along the vehicle."""
    if wheels:
        return float(np.mean([(world_of(w) @ Vector(w.ddm.center)).x for w in wheels]))
    P = rig.points_of([o for o in obs if o.type in GEOMETRY])
    if len(P):
        return float(P[:, 0].min() + P[:, 0].max()) / 2
    return float(np.mean([world_of(o).translation.x for o in obs]))


def put(scene, path):
    """Puts a kept part on the vehicle. Returns (its new roots, a sentence); roots is None when it didn't work and nothing is left."""
    if Vehicle(scene).frame is None:
        return None, "Add a frame first"
    try:
        with open(path[:-6] + ".json", encoding="utf-8") as h:
            info = json.load(h)
    except (OSError, ValueError):
        info = {}
    before = {k: {d.as_pointer() for d in getattr(bpy.data, k)} for k in KINDS}
    try:
        with bpy.data.libraries.load(path, link=False) as (a, b):
            b.objects = list(a.objects)
        obs = [o for o in b.objects if o is not None]
        if not obs or not any(o.get("ddm_name") for o in obs):
            raise ValueError("not ours")
    except Exception:
        _clean(before)
        return None, "That file can't be used. It is not a part from your shelf, or it is damaged"
    live.quiet(True)
    try:
        _share(obs)
        v = Vehicle(scene)
        roots = [o for o in obs if o.parent is None]
        have = {o.ddm.role for o in obs}
        gone = []                                            # what the new part takes the place of
        if "BED" in have or any(o.ddm.fixed in ("BED", "DECK") for o in obs):
            gone += v.role("BED") + [o for o in v.role("NONE") if o.ddm.fixed in ("BED", "DECK")]
        if "CAB" in have:
            gone += v.role("CAB")
        if "CAB" in have and "LAMP" in have:                 # the old cab's lamps go with it
            for c in v.role("CAB"):
                P = rig.points_of([c])
                for h in v.role("LAMP") if len(P) else ():
                    if h.parent is c.parent and (np.array(middle(h)) >= P.min(0) - .15).all() and (np.array(middle(h)) <= P.max(0) + .15).all():
                        gone.append(h)
        for r in ONE:
            if r in have:
                gone += v.role(r)
        for n in [o.name for o in gone]:
            p = bpy.data.objects.get(n)
            if p is not None:
                remove(scene, p)
        v = Vehicle(scene)
        for o in obs:
            scene.collection.objects.link(o)
        for o in obs:
            o.name = o.get("ddm_name") or o.name
        xs, wheels = v.axles(), [o for o in obs if o.ddm.role == "WHEEL"]
        dx = 0.0
        ref = info.get("ref")
        if xs and isinstance(ref, list) and len(ref) == 2:
            c = _centre(obs, wheels)
            new = xs[-1] + (c - ref[1]) if abs(c - ref[1]) < abs(c - ref[0]) else xs[0] + (c - ref[0])
            if wheels:
                gap = 2.05 * max(w.ddm.radius for w in wheels)
                if any(abs(new - x) < gap for x in xs):
                    new = xs[-1] - gap - .001
            dx = new - c
        bed = v.bed()
        for r in roots:
            on = bed if r.get("ddm_outside") == "BED" and bed is not None else v.frame
            r.matrix_basis = Matrix.Translation((dx, 0, 0)) @ r.matrix_basis
            attach(r, on, r.matrix_basis.copy())
        for o in obs:
            for k in ("ddm_name", "ddm_outside"):
                if k in o.keys():
                    del o[k]
            if o.ddm.fixed == "BED":
                v.frame.ddm.mass += o.ddm.mass
        bpy.context.view_layer.update() if bpy.context.scene == scene else scene.view_layers[0].update()
        v = Vehicle(scene)
        for o in obs:                                        # its cylinders hang on another frame now: that is no move of their points
            if o.ddm.role == "RAM_A" and v.ram(o).ok:
                follow.remember(v.ram(o))
    except Exception:
        _clean(before)
        return None, "That part could not be put on your vehicle"
    finally:
        live.quiet(False)
    return roots, "Put on: " + (info.get("title") or "part")


# ---------------------------------------------------------------- buttons
class DDM_OT_shelf_save(ops.Vehicled, bpy.types.Operator):
    """Keeps the selected part on your shelf, with everything that belongs to it"""
    bl_idname = "ddm.shelf_save"
    bl_label = "Keep the selected part"
    title: StringProperty(name="Name", maxlen=60)

    def invoke(self, context, event):
        kind, roots, _ = gather(context.scene, context.object) if context.object else (None, "Select a part first", None)
        if kind is None:
            self.report({"ERROR"}, roots)
            return {"CANCELLED"}
        self.title = "%s of %s" % (kind, context.scene.ddm.name)
        return context.window_manager.invoke_props_dialog(self, confirm_text="Keep it")

    def draw(self, context):
        self.layout.prop(self, "title")

    def execute(self, context):
        if context.object is None:
            self.report({"ERROR"}, "Select a part first")
            return {"CANCELLED"}
        p, text = save(context.scene, context.object, self.title)
        self.report({"INFO"} if p else {"ERROR"}, text)
        return {"FINISHED"} if p else {"CANCELLED"}


class DDM_OT_shelf_put(ops.Vehicled, bpy.types.Operator):
    """Puts this part on your vehicle"""
    bl_idname = "ddm.shelf_put"
    bl_label = "Put it on"
    file: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        roots, text = put(sc, os.path.join(folder(context), os.path.basename(self.file)))
        if roots is None:
            self.report({"ERROR"}, text)
            return {"CANCELLED"}
        names = [o.name for o in roots]
        ops.refresh(sc)                                      # may model a cylinder anew
        ops.only(context, [sc.objects[n] for n in names if n in sc.objects])
        self.report({"INFO"}, text)
        return {"FINISHED"}


class DDM_OT_shelf_drop(ops.Base, bpy.types.Operator):
    """Takes this part off the shelf. The files go into the folder Removed, nothing is deleted"""
    bl_idname = "ddm.shelf_drop"
    bl_label = "Take it off the shelf"
    file: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        where, stem = folder(context), os.path.splitext(os.path.basename(self.file))[0]
        out = os.path.join(where, "Removed")
        os.makedirs(out, exist_ok=True)
        n = 1
        while any(os.path.exists(os.path.join(out, stem + ("" if n == 1 else " %d" % n) + e)) for e in (".blend", ".json")):
            n += 1
        for e in (".blend", ".json"):
            if os.path.isfile(os.path.join(where, stem + e)):
                shutil.move(os.path.join(where, stem + e), os.path.join(out, stem + ("" if n == 1 else " %d" % n) + e))
        forget()
        return {"FINISHED"}


class DDM_OT_shelf_open(ops.Base, bpy.types.Operator):
    """Opens the folder with your parts"""
    bl_idname = "ddm.shelf_open"
    bl_label = "Open the folder"

    def execute(self, context):
        f = folder(context)
        if os.path.isdir(f):
            bpy.ops.wm.path_open(filepath=f)
        return {"FINISHED"}


classes = (DDM_OT_shelf_save, DDM_OT_shelf_put, DDM_OT_shelf_drop, DDM_OT_shelf_open)


def panel(l, context):
    """Its place in the menu."""
    sc, o = context.scene, context.object
    L = items(context)
    have = _have(sc)
    if not L:
        l.label(text="Nothing here yet. Select a part and keep it")
    for q in L[:12]:
        c = l.column(align=True)
        r = c.row(align=True)
        r.operator("ddm.shelf_put", text=q["title"]).file = q["file"]
        r.operator("ddm.shelf_drop", text="", icon="X").file = q["file"]
        s = q.get("size") or [0, 0, 0]
        t = replaces(sc, q, have)
        c.label(text="%s, %.1f x %.1f x %.1f m%s" % (q.get("kind", "Part"), *s, ". " + t if t else ""))
    if len(L) > 12:
        l.label(text="and %d more in the folder" % (len(L) - 12))
    if o is not None and gather(sc, o)[0] is not None:
        l.operator("ddm.shelf_save")
    if L:
        l.operator("ddm.shelf_open")


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
