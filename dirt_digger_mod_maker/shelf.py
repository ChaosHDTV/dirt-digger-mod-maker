# SPDX-License-Identifier: GPL-3.0-or-later
"""Your own parts shelf: keep a part of one vehicle and put it on another. Axles, wheels, frames, beds, cabs, lamps, or anything you made."""
import json
import math
import os
import re
import shutil
import time

import bpy
import numpy as np
from bpy.props import CollectionProperty, EnumProperty, StringProperty
from bpy.utils import previews
from mathutils import Matrix, Vector

from . import axles, build, follow, live, make, moving, oldfile, ops, rig
from .model import GEOMETRY, Vehicle, middle, owner, safe, tyre, up, wheel_centre
from .props import BODY, HANDLES
from .shapes import attach, world_of

FRAME_WORDS = "That is the frame. Click a piece of its own, or cut one out first"
ONE = ("SEAT", "CAM", "EXIT", "HITCH", "JACK", "COM", "WINCH", "LOAD", "STEERWHEEL")      # a vehicle has only one of each
SWAP_LAMPS = {"head": "headlights", "tail": "tail lights", "reverse": "reversing lights"}
EQUIP = ("SEAT", "CAM", "EXIT", "TOW", "HITCH", "JACK", "COM", "WINCH", "TIE", "LAMP")   # the places that can be kept with their models
POINTERS = ("target", "partner", "own_tube", "own_rod", "axle_of")
KINDS = ("objects", "meshes", "curves", "materials", "images", "node_groups", "lights", "cameras")
PLAIN = GEOMETRY | {"EMPTY"}
GROUPS = {"Axle": "Axles", "Wheel": "Wheels", "Frame": "Frames", "Bed": "Beds", "Deck": "Beds", "Tailgate": "Beds", "Cab": "Cabs", "Equipment": "Equipment", "Custom": "Custom"}
ORDER = ("Frames", "Axles", "Wheels", "Beds", "Cabs", "Equipment", "Custom", "Parts")
WORDS = {"Axle": "The whole axle", "Wheel": "Only this wheel", "Custom": "Custom: just these pieces", "Equipment": "Equipment: these places with their models", "Frame": "The frame"}
_seen = {}                                                   # {folder: (its time, the list)}
_choices = []                                                # the kinds the dialog offers, kept alive for Blender
_pv = None                                                   # the small pictures


class Say(Exception):
    """Something to tell the user in plain words."""


# ---------------------------------------------------------------- where
def folder(context=None):
    f = os.environ.get("DDM_SHELF")
    return f if f else os.path.join(ops.documents(), "Dirt Digger Mod Maker", "Parts")


def forget():
    _seen.clear()


def group_of(q):
    g = q.get("group")
    return g.strip() if isinstance(g, str) and g.strip() else GROUPS.get(q.get("kind"), "Parts")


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
                png = p[:-5] + ".png"
                when = q.get("kept") if isinstance(q.get("kept"), (int, float)) else os.path.getmtime(p)
                out.append(dict(q, file=n[:-5] + ".blend", when=when, group=group_of(q), picture=png if os.path.isfile(png) else ""))
        except (OSError, ValueError):
            pass
    out.sort(key=lambda q: -q["when"])
    _seen[f] = (t, out)
    return out


def groups(L):
    """[(group, its items)], the usual groups first, then yours by name."""
    by = {}
    for q in L:
        by.setdefault(q["group"], []).append(q)
    return [(g, by[g]) for g in sorted(by, key=lambda g: (ORDER.index(g) if g in ORDER else len(ORDER), g.lower()))]


def search(L, text):
    """The items whose name, group or kind has all the words you typed."""
    w = text.lower().split()
    return [q for q in L if all(x in " ".join((q["title"], q["group"], q.get("kind", ""))).lower() for x in w)]


def group_names(context=None):
    return [g for g, _ in groups(items(context))]


def _update(file, **changes):
    """Changes what the small file says (name, group). None takes a value away."""
    p = os.path.join(folder(), os.path.splitext(os.path.basename(file))[0] + ".json")
    with open(p, encoding="utf-8") as h:
        q = json.load(h)
    for k, x in changes.items():
        if x is None:
            q.pop(k, None)
        else:
            q[k] = x
    with open(p, "w", encoding="utf-8") as h:
        json.dump(q, h, indent=1)
    forget()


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


def _plain(o):
    """A piece without a job of its own."""
    d = o.ddm
    return d.role == "NONE" and not d.fixed and not d.made and o.type in PLAIN


def _details(o):
    """The plain pieces that hang on an object, and on each other."""
    out, todo = [], list(o.children)
    while todo:
        q = todo.pop()
        if _plain(q) and q.type in GEOMETRY:
            out.append(q)
            todo.extend(q.children)
    return out


def _frame_look(v):
    """The frame and its own plain pieces: not the axles, not the places and their models, not parts with a job."""
    f = v.frame
    mem = set()
    for i in range(len(v.axles())):
        mem |= set(axles.members(v, axles.wheels_at(v, i)))
    own = {h.ddm.partner for h in v.role(*EQUIP) if h.ddm.partner is not None}
    out, todo = [f], list(f.children)
    while todo:
        o = todo.pop()
        if _plain(o) and o.type in GEOMETRY and o not in mem and o not in own and o.ddm.axle_in != "YES":
            out.append(o)
            todo.extend(o.children)
    return out


def _places(v, sel):
    """[(place, its model or None)] when everything selected is a place or the model of one. Otherwise nothing."""
    by = {h.ddm.partner: h for h in v.role(*EQUIP) if h.ddm.partner is not None}
    out, seen = [], set()
    for s in sel:
        h = s if s.ddm.role in EQUIP else by.get(s)
        if h is None:
            return []
        if h not in seen:
            seen.add(h)
            out.append((h, h.ddm.partner))
    return out


def _custom(scene, sel):
    """Any pieces at all, also ones that are not part of the vehicle."""
    S = [o for o in sel if o.type in PLAIN]
    if not S:
        return None, "Select the pieces you want to keep first", None
    keep, seen = [], set()
    for o in S:
        for q in (o, *o.children_recursive):
            if q not in seen and q.type in PLAIN:
                seen.add(q)
                keep.append(q)
    if not all(_plain(q) for q in keep):
        return None, "A part with a job of its own can't be kept as custom. Select plain pieces", None
    return "Custom", [q for q in keep if q.parent not in seen], seen


def _equip(scene, sel):
    v = Vehicle(scene)
    P = _places(v, sel)
    if not P:
        return None, "Select a lamp, tow point, winch or another place of your vehicle", None
    roots = []
    for h, m in P:
        r = m if m is not None else h
        if r not in roots:
            roots.append(r)
    return "Equipment", roots, set(_grow(v, roots))


def _wheel(o):
    w = next((p for p in up(o) if p.ddm.role == "WHEEL"), None)
    if w is None:
        return None, "Select a wheel first", None
    return "Wheel", [w], {w, *_details(w)}


def gather(scene, o, split=False, kind=None, sel=None):
    """(kind, roots, everything that goes with it). Refused: (None, a sentence, None). split: parts of the frame's own model that belong to an axle are cut out first. kind: which of the offered kinds to keep it as."""
    if kind == "Custom":
        return _custom(scene, sel or [o])
    d = o.ddm
    v = Vehicle(scene)
    if v.frame is None:
        return None, "Add a frame first", None
    if kind == "Equipment":
        return _equip(scene, sel or [o])
    if kind == "Frame" or kind is None and o is v.frame:
        return "Frame", [v.frame], set(_frame_look(v))
    if kind == "Wheel":
        return _wheel(o)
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


def options(scene, sel, active):
    """([the kinds this selection can be kept as, the usual one first], a sentence when there is none)."""
    sel = list(sel or [])
    act = active if active is not None else (sel[0] if sel else None)
    if act is None:
        return [], "Select a part first"
    sel = sel if act in sel and len(sel) > 1 else [act]
    v = Vehicle(scene)
    first, why = [], ""
    if v.frame is None:
        why = "Add a frame first, or select pieces to keep as custom"
    elif _places(v, sel):
        first = ["Equipment"]
    else:
        k, r, _ = gather(scene, act)
        if k:
            first = [k] + (["Wheel"] if k == "Axle" else [])
        else:
            why = r
    kinds = list(first)
    plain = _custom(scene, sel)
    if plain[0] is not None:
        if len(sel) > 1 and first and first != ["Equipment"]:
            kinds.insert(0, "Custom")                        # many pieces: all of them
        else:
            kinds.append("Custom")
    return (kinds, "") if kinds else ([], why or plain[1])


# ---------------------------------------------------------------- keeping
def _unique(where, title):
    n = 1
    while True:
        t = title if n == 1 else "%s %d" % (title, n)
        if not any(os.path.exists(os.path.join(where, safe(t) + e)) for e in (".blend", ".json", ".png")):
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


def _outside(x, kind):
    """What a piece whose parent stays behind hung on."""
    q = x.parent
    if q is None:
        return "LOOSE" if kind == "Custom" else "FRAME"
    if q.ddm.fixed == "BED":
        return "BED"
    if q.ddm.role == "CAB":
        return "CAB"
    p = owner(q)
    return p.ddm.role if p is not None else "LOOSE" if kind == "Custom" else "FRAME"


def _picture(png, keep, scene):
    """The small picture for the menu. Made in a scene of its own. Without it the part still works."""
    models = [o for o in keep if o.type == "MESH" and len(o.data.vertices) and not o.hide_render and o.ddm.role != "SHAPE"]
    if not models:
        return False
    try:
        scene.view_layers[0].update()
        data = build.picture(None, (256, 256), models, plain=True)
        with open(png, "wb") as h:
            h.write(data)
        return True
    except Exception:
        if os.path.isfile(png):
            os.remove(png)
        return False


def save(scene, o, title, kind=None, group="", sel=None):
    """Writes the part as a file on the shelf. Returns (the file or None, a sentence)."""
    moving.rest(scene)
    kind, roots, keep = gather(scene, o, True, kind, sel)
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
                c["ddm_outside"] = _outside(x, kind)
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
    g = re.sub(r"\s+", " ", group or "").strip()[:30] or GROUPS.get(kind, "Parts")
    q = {"title": title, "kind": kind, "roles": 2, "group": g, "size": size, "triangles": tris, "from": scene.ddm.name or scene.name, "ref": [round(xs[0], 3), round(xs[-1], 3)] if xs else [0, 0], "has": has, "kept": time.time()}
    if kind == "Equipment":
        q["roles"] = sorted({c.ddm.role for c in keep if c.ddm.role in EQUIP})
        q["lamps"] = sorted({c.ddm.lamp for c in keep if c.ddm.role == "LAMP"})
    if kind == "Frame" and v.wheels():
        q["ref_z"] = round(sum(wheel_centre(w).z for w in v.wheels()) / len(v.wheels()), 3)
    if kind == "Wheel":
        q["wheel"] = [round(roots[0].ddm.radius, 3), round(roots[0].ddm.width, 3)]
    _picture(path[:-6] + ".png", keep, scene)
    with open(path[:-6] + ".json", "w", encoding="utf-8") as h:
        json.dump(q, h, indent=1)
    forget()
    return path, "Kept as " + title


# ---------------------------------------------------------------- putting on
def _have(scene):
    out = set()
    for o in scene.objects:
        r = o.ddm.role
        if r == "BED" or o.ddm.fixed == "BED":
            out.add("bed")
        elif o.ddm.fixed == "DECK":
            out.add("deck")
        elif r == "CAB":
            out.add("cab")
        if r == "FRAME":
            out.add("frame")
        elif r == "WHEEL":
            out.add("wheel")
        if r in ONE:
            out.add("role:" + r)
        if r == "LAMP":
            out.add("lamp:" + o.ddm.lamp)
    return out


def replaces(scene, info, have=None, sel=None):
    """What putting this on would take away or change, as a sentence for the menu. Empty when nothing."""
    has, h = info.get("has", []), have if have is not None else _have(scene)
    if "bed" in has and "bed" in h:
        return "Replaces your bed"
    if "bed" in has and "deck" in h:
        return "Replaces your deck"
    if "cab" in has and "cab" in h:
        return "Replaces your cab"
    kind = info.get("kind")
    if kind == "Frame" and "frame" in h:
        return "Replaces your frame's look"
    if kind == "Wheel" and "wheel" in h:
        return "New look for this axle's wheels" if sel is not None and any(p.ddm.role == "WHEEL" for p in up(sel)) else "New look for all wheels"
    if kind == "Equipment":
        from . import points
        for r in info.get("roles", []):
            if r in ONE and "role:" + r in h:
                return "Replaces your " + points.NAMES.get(r, r).lower()
        for k in info.get("lamps", []):
            if k in SWAP_LAMPS and "lamp:" + k in h:
                return "Replaces your " + SWAP_LAMPS[k]
    if kind == "Custom":
        return "Goes on the selected part"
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


def _update_scene(scene):
    bpy.context.view_layer.update() if bpy.context.scene == scene else scene.view_layers[0].update()


def _tidy(obs):
    for o in obs:
        for k in ("ddm_name", "ddm_outside"):
            if k in o.keys():
                del o[k]


def _strip(on, olds):
    """Takes pieces away. What hung on them hangs on another object from now on, where it was."""
    S = set(olds)
    for o in olds:
        for c in list(o.children):
            if c not in S:
                attach(c, on, world_of(c))
    meshes = {o.data for o in olds if o.type == "MESH"}
    for o in olds:
        bpy.data.objects.remove(o, do_unlink=True)
    for m in meshes:
        if m.users == 0:
            bpy.data.meshes.remove(m)


def _wheels_of(v, sel):
    """The wheels of the selected axle, or all wheels when none is selected."""
    out = []
    for s in sel or []:
        w = next((p for p in up(s) if p.ddm.role == "WHEEL"), None)
        if w is not None:
            out += [q for q in v.axle_of(w) if q not in out]
    return out or v.wheels()


def _dress(scene, v, obs, sel):
    """Wheels get the look of the kept wheel: its size follows each wheel's own radius and width. What makes them work stays."""
    src = next((o for o in obs if o.ddm.role == "WHEEL"), None)
    if src is None or src.type != "MESH":
        raise Say("That file has no wheel in it")
    ws = [w for w in _wheels_of(v, sel) if w.type == "MESH"]
    if not ws:
        raise Say("Your vehicle has no wheels yet")
    Ws = world_of(src)
    P = rig.points_of([src, *_details(src)])
    if len(P):                                               # measured the way the wheels of the vehicle are
        cs, rs, bs = tyre(P)
    else:
        cs, rs, bs = Ws @ Vector(src.ddm.center), src.ddm.radius, src.ddm.width
    rs, bs = max(rs, .01), max(bs, .01)
    kids = sorted([o for o in obs if o is not src], key=lambda o: sum(1 for _ in up(o)))
    for w in ws:
        ct, rt, bt = world_of(w) @ Vector(w.ddm.center), w.ddm.radius, w.ddm.width
        flip = abs(ct.y) > .05 and abs(cs.y) > .05 and ct.y * cs.y < 0          # the other side: turned round, so the rim looks outward
        M = Matrix.Translation(ct) @ Matrix.Rotation(math.pi if flip else 0, 4, "Z") @ Matrix.Diagonal((rt / rs, bt / bs, rt / rs, 1)) @ Matrix.Translation(-cs)
        _strip(w, _details(w))
        old = w.data
        w.data = src.data
        if old.users == 0:
            bpy.data.meshes.remove(old)
        Wn = M @ Ws
        attach(w, w.parent, Wn)
        w.ddm.center = Wn.inverted() @ ct
        made = {src: w}
        for k in kids:
            n = k.copy()
            scene.collection.objects.link(n)
            attach(n, made[k.parent], M @ world_of(k))
            made[k] = n
            for key in ("ddm_name", "ddm_outside"):
                if key in n.keys():
                    del n[key]
    for o in obs:
        bpy.data.objects.remove(o, do_unlink=True)
    return ws


def _copy_modifiers(a, b):
    for m in list(b.modifiers):
        b.modifiers.remove(m)
    for m in a.modifiers:
        n = b.modifiers.new(m.name, m.type)
        for p in m.bl_rna.properties:
            if p.identifier not in ("name", "type", "rna_type") and not p.is_readonly:
                try:
                    setattr(n, p.identifier, getattr(m, p.identifier))
                except (AttributeError, TypeError, ValueError):
                    pass


def _frame_on(scene, v, obs, info):
    """No frame: this one becomes it. A frame: only its look changes, everything on it stays and keeps its settings."""
    N = next((o for o in obs if o.ddm.role == "FRAME"), None)
    if N is None:
        raise Say("That file has no frame in it")
    F = v.frame
    if F is None:
        for o in obs:
            scene.collection.objects.link(o)
        for o in obs:
            o.name = o.get("ddm_name") or o.name
        _tidy(obs)
        scene.ddm.active = True
        for o in scene.objects:                              # parts that were marked earlier hang on the frame from now on
            if o not in obs and o.parent is None and o.ddm.role in ("BED", "MOVING", "WHEEL", "CAB", "STEERWHEEL"):
                attach(o, N, world_of(o))
        return [N]
    if F.type != "MESH" or N.type != "MESH":
        raise Say("A frame can only be swapped when both are made of a mesh")
    xs, ref, wz = v.axles(), info.get("ref") or [0, 0], [wheel_centre(w).z for w in v.wheels()]
    dx = dz = 0.0
    if xs and ref != [0, 0]:                                 # the new frame stands as it did on its own vehicle, the middle between the axles
        dx = (xs[0] + xs[-1]) / 2 - (ref[0] + ref[1]) / 2
    else:
        A, B = rig.points_of([F]), rig.points_of([N])
        if len(A) and len(B):
            dx = float((A.min(0) + A.max(0))[0] - (B.min(0) + B.max(0))[0]) / 2
    if wz and isinstance(info.get("ref_z"), (int, float)):
        dz = sum(wz) / len(wz) - info["ref_z"]
    shift = Matrix.Translation((dx, 0, dz))
    _strip(F, _frame_look(v)[1:])
    for o in obs:
        scene.collection.objects.link(o)
    for o in obs:
        if o is not N:
            o.name = o.get("ddm_name") or o.name
    me = N.data.copy()
    me.transform(world_of(F).inverted() @ shift @ world_of(N))
    old, F.data = F.data, me
    if old.users == 0:
        bpy.data.meshes.remove(old)
    _copy_modifiers(N, F)
    for c in list(N.children):
        attach(c, F, shift @ world_of(c))
    gone, rest = N.data, [o for o in obs if o is not N]
    bpy.data.objects.remove(N, do_unlink=True)
    if gone.users == 0:
        bpy.data.meshes.remove(gone)
    _tidy(rest)
    return [F]


def _part_for(scene, sel):
    """The part a custom piece is put on: the one that is selected."""
    for s in sel or []:
        if s.name in scene.objects:
            p = next((q for q in up(s) if q.ddm.role in BODY | {"CAB"} and q.ddm.role not in ("RAMMESH", "RAMOWN")), None)
            if p is not None:
                return p
    return None


def _put_on(scene, v, obs, info, kind, sel):
    """Everything that is kept as it was on the vehicle: beds, cabs, axles, equipment, custom pieces."""
    roots = [o for o in obs if o.parent is None]
    have = {o.ddm.role for o in obs}
    gone = []                                                # what the new part takes the place of
    if "BED" in have or any(o.ddm.fixed in ("BED", "DECK") for o in obs):
        gone += v.role("BED") + [o for o in v.role("NONE") if o.ddm.fixed in ("BED", "DECK")]
    if "CAB" in have:
        gone += v.role("CAB")
    if "CAB" in have and "LAMP" in have:                     # the old cab's lamps go with it
        for c in v.role("CAB"):
            P = rig.points_of([c])
            for h in v.role("LAMP") if len(P) else ():
                if h.parent is c.parent and (np.array(middle(h)) >= P.min(0) - .15).all() and (np.array(middle(h)) <= P.max(0) + .15).all():
                    gone.append(h)
    for r in ONE:
        if r in have:
            for h in v.role(r):
                m = h.ddm.partner
                gone.append(m if kind == "Equipment" and m is not None and m.ddm.made == "POINT" else h)
    if kind == "Equipment":                                  # new headlights take the place of the old ones; work lights are added
        lk = {o.ddm.lamp for o in obs if o.ddm.role == "LAMP"} & set(SWAP_LAMPS)
        for h in v.role("LAMP"):
            if h.ddm.lamp in lk:
                m = h.ddm.partner
                gone.append(m if m is not None and m.ddm.made == "POINT" else h)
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
    bed, cab = v.bed(), v.one("CAB")
    target = _part_for(scene, sel) if kind == "Custom" else None
    loose = [r for r in roots if r.get("ddm_outside") == "LOOSE"]
    shift = Vector()
    if loose:                                                # a piece from nowhere stands on top of the part it goes on
        on = target or v.frame
        fam = [q for q in obs if q.type in GEOMETRY and any(r in up(q) for r in loose)]
        P, Q = rig.points_of(fam), rig.points_of(v.details(on))
        if len(P) and len(Q):
            shift = Vector((float((Q.min(0) + Q.max(0))[0] - (P.min(0) + P.max(0))[0]) / 2, float((Q.min(0) + Q.max(0))[1] - (P.min(0) + P.max(0))[1]) / 2, float(Q[:, 2].max() - P[:, 2].min())))
    for r in roots:
        out = r.get("ddm_outside")
        if out == "LOOSE":
            r.matrix_basis = Matrix.Translation(shift) @ r.matrix_basis
            on = target or v.frame
        else:
            r.matrix_basis = Matrix.Translation((dx, 0, 0)) @ r.matrix_basis
            on = target or (bed if out == "BED" and bed is not None else cab if out == "CAB" and cab is not None else v.frame)
        attach(r, on, r.matrix_basis.copy())
    _tidy(obs)
    for o in obs:
        if o.ddm.fixed == "BED":
            v.frame.ddm.mass += o.ddm.mass
        if kind == "Custom" and o.ddm.axle_in == "YES":
            o.ddm.axle_in = "AUTO"
    _update_scene(scene)
    v = Vehicle(scene)
    for o in obs:                                            # its cylinders hang on another frame now: that is no move of their points
        if o.ddm.role == "RAM_A" and v.ram(o).ok:
            follow.remember(v.ram(o))
    return roots


def put(scene, path, sel=None):
    """Puts a kept part on the vehicle. Returns (its new roots, a sentence); roots is None when it didn't work and nothing is left. sel: what is selected now, it says which axle or part."""
    try:
        with open(path[:-6] + ".json", encoding="utf-8") as h:
            info = json.load(h)
    except (OSError, ValueError):
        info = {}
    kind = info.get("kind", "Part")
    if Vehicle(scene).frame is None and kind != "Frame":
        return None, "Add a frame first"
    before = {k: {d.as_pointer() for d in getattr(bpy.data, k)} for k in KINDS}
    try:
        with bpy.data.libraries.load(path, link=False) as (a, b):
            b.objects = list(a.objects)
        obs = [o for o in b.objects if o is not None]
        if not obs or not any(o.get("ddm_name") for o in obs):
            raise ValueError("not ours")
        if not info.get("roles") and (oldfile.shifted(obs) or 0 < (info.get("kept") or 0) < oldfile.SURE):
            oldfile.back(obs)
    except Exception:
        _clean(before)
        return None, "That file can't be used. It is not a part from your shelf, or it is damaged"
    live.quiet(True)
    try:
        _share(obs)
        for o in obs:
            o.ddm.gid = 0
        v = Vehicle(scene)
        if kind == "Wheel":
            roots = _dress(scene, v, obs, sel)
        elif kind == "Frame":
            roots = _frame_on(scene, v, obs, info)
        else:
            roots = _put_on(scene, v, obs, info, kind, sel)
        _update_scene(scene)
    except Say as e:
        _clean(before)
        return None, str(e)
    except Exception:
        _clean(before)
        return None, "That part could not be put on your vehicle"
    finally:
        live.quiet(False)
    return roots, "Put on: " + (info.get("title") or "part")


# ---------------------------------------------------------------- pictures
def icon_of(path):
    """The picture of an item as Blender's icon number, 0 when there is none."""
    global _pv
    try:
        if _pv is None:
            _pv = previews.new()
        key = "%s|%d" % (path, int(os.path.getmtime(path)))
        if key not in _pv:
            _pv.load(key, path, "IMAGE")
        return _pv[key].icon_id
    except Exception:
        return 0


# ---------------------------------------------------------------- buttons
class DDM_PG_group(bpy.types.PropertyGroup):
    name: StringProperty()


def fill_groups(wm):
    wm.ddm_shelf_groups.clear()
    for g in group_names():
        wm.ddm_shelf_groups.add().name = g


def kinds_of(self, context):
    global _choices
    try:
        k, _ = options(context.scene, context.selected_objects, context.object)
    except (AttributeError, RuntimeError):
        k = []
    _choices = [(x, WORDS.get(x, x), "") for x in k] or [("NONE", "Nothing to keep", "")]
    return _choices


class DDM_OT_shelf_save(ops.Base, bpy.types.Operator):
    """Keeps the selected part on your shelf, with everything that belongs to it"""
    bl_idname = "ddm.shelf_save"
    bl_label = "Keep the selected part"
    title: StringProperty(name="Name", maxlen=60)
    kind: EnumProperty(name="Keep", items=kinds_of)
    group: StringProperty(name="Group", description="Pick one of your groups or type a new name. Empty: the usual group of this kind", maxlen=30)

    def invoke(self, context, event):
        global _choices
        k, why = options(context.scene, context.selected_objects, context.object)
        if not k:
            self.report({"ERROR"}, why)
            return {"CANCELLED"}
        _choices = [(x, WORDS.get(x, x), "") for x in k]    # this selection's choices, not the last one's
        self.kind = k[0]
        self.group = ""                        # not the group typed last time: empty is the usual group of its kind
        o = context.object or context.selected_objects[0]
        self.title = (o.name if k[0] == "Custom" else "%s of %s" % (k[0], context.scene.ddm.name or context.scene.name))[:60]
        fill_groups(context.window_manager)
        return context.window_manager.invoke_props_dialog(self, confirm_text="Keep it")

    def draw(self, context):
        l = self.layout
        l.prop(self, "title")
        if len(_choices) > 1:
            l.prop(self, "kind")
        l.prop_search(self, "group", context.window_manager, "ddm_shelf_groups", text="Group", icon="FILE_FOLDER", results_are_suggestions=True)

    def execute(self, context):
        o = context.object or (context.selected_objects[0] if context.selected_objects else None)
        if o is None or self.kind == "NONE":
            self.report({"ERROR"}, "Select a part first")
            return {"CANCELLED"}
        k, _ = options(context.scene, context.selected_objects, context.object)
        kind = self.kind if self.kind in k else (k[0] if k else self.kind)
        title, who = self.title, context.scene.ddm.name or context.scene.name
        if k and kind != k[0] and kind != "Custom" and title == ("%s of %s" % (k[0], who))[:60]:
            title = ("%s of %s" % (kind, who))[:60]          # the usual name follows the choice
        p, text = save(context.scene, o, title, kind, self.group, list(context.selected_objects))
        self.report({"INFO"} if p else {"ERROR"}, text)
        return {"FINISHED"} if p else {"CANCELLED"}


class DDM_OT_shelf_put(ops.Base, bpy.types.Operator):
    """Puts this part on your vehicle"""
    bl_idname = "ddm.shelf_put"
    bl_label = "Put it on"
    file: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        sel = list(context.selected_objects)
        if context.object in sel:                            # what is only active, not selected, doesn't count
            sel.remove(context.object)
            sel.insert(0, context.object)
        roots, text = put(sc, os.path.join(folder(context), os.path.basename(self.file)), sel)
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
        while any(os.path.exists(os.path.join(out, stem + ("" if n == 1 else " %d" % n) + e)) for e in (".blend", ".json", ".png")):
            n += 1
        for e in (".blend", ".json", ".png"):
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


class DDM_OT_shelf_group(ops.Base, bpy.types.Operator):
    """Opens or closes this group"""
    bl_idname = "ddm.shelf_group"
    bl_label = "Open the group"
    bl_options = {"INTERNAL"}
    name: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        wm = context.window_manager
        wm.ddm_shelf_open = "-" if wm.ddm_shelf_open == self.name else self.name
        return {"FINISHED"}


class DDM_OT_shelf_rename(ops.Base, bpy.types.Operator):
    """Gives this part another name"""
    bl_idname = "ddm.shelf_rename"
    bl_label = "Rename"
    file: StringProperty(options={"HIDDEN"})
    name: StringProperty(name="New name", maxlen=60)

    def invoke(self, context, event):
        self.name = next((q["title"] for q in items(context) if q["file"] == os.path.basename(self.file)), "")
        return context.window_manager.invoke_props_dialog(self, confirm_text="Rename")

    def execute(self, context):
        t = self.name.strip()[:60]
        if not t:
            self.report({"ERROR"}, "Type a name first")
            return {"CANCELLED"}
        try:
            _update(self.file, title=t)
        except (OSError, ValueError):
            self.report({"ERROR"}, "That part is not on the shelf any more")
            return {"CANCELLED"}
        return {"FINISHED"}


class DDM_OT_shelf_move(ops.Base, bpy.types.Operator):
    """Puts this part in another group"""
    bl_idname = "ddm.shelf_move"
    bl_label = "Move"
    file: StringProperty(options={"HIDDEN"})
    group: StringProperty(name="Group", description="Pick one of your groups or type a new name. Empty: the usual group of its kind", maxlen=30)

    def invoke(self, context, event):
        self.group = next((q["group"] for q in items(context) if q["file"] == os.path.basename(self.file)), "")
        fill_groups(context.window_manager)
        return context.window_manager.invoke_props_dialog(self, confirm_text="Move it")

    def draw(self, context):
        self.layout.prop_search(self, "group", context.window_manager, "ddm_shelf_groups", text="Group", icon="FILE_FOLDER", results_are_suggestions=True)

    def execute(self, context):
        g = re.sub(r"\s+", " ", self.group).strip()[:30]
        try:
            _update(self.file, group=g or None)
        except (OSError, ValueError):
            self.report({"ERROR"}, "That part is not on the shelf any more")
            return {"CANCELLED"}
        q = next((q for q in items(context) if q["file"] == os.path.basename(self.file)), None)
        if q:
            context.window_manager.ddm_shelf_open = q["group"]
            context.window_manager.ddm_shelf_search = ""
        return {"FINISHED"}


classes = (DDM_PG_group, DDM_OT_shelf_save, DDM_OT_shelf_put, DDM_OT_shelf_drop, DDM_OT_shelf_open, DDM_OT_shelf_group, DDM_OT_shelf_rename, DDM_OT_shelf_move)


# ---------------------------------------------------------------- the menu
def picture(r, q):
    """The small picture of an item, left of its buttons."""
    if not q.get("picture"):
        return
    if hasattr(r, "picture"):                                # the panel in the 3D view draws it itself
        r.picture(q["picture"])
        return
    i = icon_of(q["picture"])
    if i:
        r.template_icon(icon_value=i, scale=3.4)


def item(l, q, sc, have, o):
    r = l.row()
    picture(r, q)
    c = r.column(align=True)
    c.operator("ddm.shelf_put", text=q["title"]).file = q["file"]
    s = q.get("size") or [0, 0, 0]
    t = replaces(sc, q, have, o)
    c.label(text="%s, %.1f x %.1f x %.1f m" % (q.get("kind", "Part"), *s))
    if t:                                                    # a line of its own, else it is cut off
        c.label(text=t)
    b = c.row(align=True)
    b.operator("ddm.shelf_rename", text="Rename").file = q["file"]
    b.operator("ddm.shelf_move", text="Move").file = q["file"]
    b.operator("ddm.shelf_drop", text="", icon="X").file = q["file"]


def panel(l, context):
    """Its place in the menu."""
    sc, o, wm = context.scene, context.object, context.window_manager
    frame = Vehicle(sc).frame is not None
    L = [q for q in items(context) if frame or q.get("kind") == "Frame"]
    have = _have(sc)
    if options(sc, context.selected_objects, o)[0]:
        l.operator("ddm.shelf_save")
    if not frame:
        l.label(text="No frame yet. Put one from your shelf, or add one")
    if not L:
        l.label(text="Nothing here yet. Select a part and keep it" if frame else "No frames on your shelf yet")
        return
    if len(L) > 4:
        l.prop(wm, "ddm_shelf_search", text="Search", icon="VIEWZOOM")
    text = wm.ddm_shelf_search.strip()
    if text:
        F = search(L, text)
        l.label(text="%d found" % len(F) if F else "Nothing found")
        for q in F:
            item(l, q, sc, have, o)
    else:
        G = groups(L)
        now = wm.ddm_shelf_open if wm.ddm_shelf_open in [g for g, _ in G] + ["-"] else G[0][0]
        for g, Q in G:
            l.operator("ddm.shelf_group", text="%s (%d)" % (g, len(Q)), icon="DOWNARROW_HLT" if g == now else "RIGHTARROW", depress=g == now).name = g
            if g == now:
                for q in Q:
                    item(l, q, sc, have, o)
    l.operator("ddm.shelf_open")


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.ddm_shelf_groups = CollectionProperty(type=DDM_PG_group)
    bpy.types.WindowManager.ddm_shelf_search = StringProperty(name="Search", description="Only parts whose name, group or kind has these words", options={"TEXTEDIT_UPDATE"})
    bpy.types.WindowManager.ddm_shelf_open = StringProperty(options={"HIDDEN"})


def unregister():
    global _pv
    for k in ("ddm_shelf_groups", "ddm_shelf_search", "ddm_shelf_open"):
        if hasattr(bpy.types.WindowManager, k):
            delattr(bpy.types.WindowManager, k)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    if _pv is not None:
        previews.remove(_pv)
        _pv = None
