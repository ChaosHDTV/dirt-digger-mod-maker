# SPDX-License-Identifier: GPL-3.0-or-later
"""Opens a .blend of a mod: the model as a maker draws it (bodies, UCX_ shapes and the named places) becomes a vehicle, like a finished zip does.

With a spec sheet beside the file, the sheet gives the numbers. Without one, the vehicle is read from the names and the model alone."""
import json
import math
import os
import re
import tempfile

import bpy
from mathutils import Matrix, Vector

from . import importer
from .importer import ModError

PLACES = ("PIN_", "CYL_", "WHL_", "SEAT", "CAM_", "EXIT_", "LAMP_", "EDGE_", "COUPLER_", "AERO_", "THRUST_", "TRACK_", "HITCH_", "JACK_", "BED_", "TOW_", "WINCH_", "TIE_")
FRONTS = ("AUTO", "-y", "+x", "+y", "-x")
MOST_BYTES = 1500 * 1024 * 1024
LOADED = set()
KEEP_TYPES = {"libraries", "window_managers", "screens", "workspaces"}             # never touched by a load of scenes

# exact quarter turns about Z that bring a front to the file's front (-Y of Blender's glTF export)
TO_FILE = {"-y": ((1, 0), (0, 1)), "+x": ((0, 1), (-1, 0)), "-x": ((0, -1), (1, 0)), "+y": ((-1, 0), (0, -1))}
DIRECTION = {"+x": (1, 0), "-x": (-1, 0), "+y": (0, 1), "-y": (0, -1)}


def quarter(a, b):
    """A 4x4 matrix turning about Z, from two rows of the 2x2 turn. Exact, no rounding."""
    return Matrix(((a[0], a[1], 0, 0), (b[0], b[1], 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)))


def turn_to_file(front):
    return quarter(*TO_FILE[front])


def turn_to_x(front):
    """The turn that brings the front to +X (the add-on's own front)."""
    a, b = DIRECTION[front]
    return Matrix(((a, b, 0, 0), (-b, a, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)))


# ---------------------------------------------------------------- what is on the disk
def jread(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError, RecursionError):
        return None


def find_sheet(path):
    """The spec sheet beside the .blend: <same name>.json holding a vehicle (bodies and a kind). (sheet or None)"""
    q = jread(os.path.splitext(path)[0] + ".json")
    return q if isinstance(q, dict) and isinstance(q.get("bodies"), dict) and q.get("bodies") and "kind" in q else None


def find_manifest(path, sheet):
    stem = os.path.splitext(os.path.basename(path))[0]
    here = os.path.dirname(path)
    for n in ("manifest_%s.json" % stem, "manifest.json"):
        m = jread(os.path.join(here, n))
        if isinstance(m, dict):
            return m, True
    sid = clean_id(str((sheet or {}).get("id") or stem))
    return {"format": 2, "id": sid, "name": str((sheet or {}).get("name") or stem.replace("_", " ").title())[:60], "version": 1, "author": "", "types": ["machine"], "needs": [], "description": ""}, False


def clean_id(s):
    s = re.sub(r"[^a-z0-9_-]", "_", s.lower()).strip("_") or "vehicle"
    return (s + "_mod")[:40] if len(s) < 4 else s[:40]


# ---------------------------------------------------------------- loading, and cleaning up after
def ids_now():
    out = {}
    for k in dir(bpy.data):
        if k.startswith("_") or k in KEEP_TYPES:
            continue
        try:
            c = getattr(bpy.data, k)
        except Exception:
            continue
        if isinstance(c, bpy.types.bpy_prop_collection) and len(c) >= 0 and k not in ("user_map",):
            try:
                out[k] = {i.as_pointer() for i in c if isinstance(i, bpy.types.ID)}
            except Exception:
                pass
    return out


def clean(before, back):
    """Removes every datablock that came since `before`. `back` is the scene to show again."""
    w = bpy.context.window
    if w is not None and back is not None and back.name in bpy.data.scenes:
        w.scene = back
    gone = []
    for k, was in before.items():
        for i in getattr(bpy.data, k):
            if isinstance(i, bpy.types.ID) and i.as_pointer() not in was:
                gone.append(i)
    if gone:
        bpy.data.batch_remove(gone)
    for k in ("meshes", "materials", "images", "cameras", "lights", "curves", "node_groups", "textures", "actions", "collections", "worlds", "objects", "scenes"):
        for i in list(getattr(bpy.data, k)):
            if i.as_pointer() not in before.get(k, ()) and i.users == 0:
                getattr(bpy.data, k).remove(i)


def load_scene(path, held):
    """The .blend's scene with the vehicle in it, appended into this file (nothing linked, the file itself left alone)."""
    if not os.path.isfile(path):
        raise ModError("This .blend file isn't there")
    if os.path.getsize(path) < 100:
        raise ModError("This file can't be read as a .blend")
    if os.path.getsize(path) > MOST_BYTES:
        raise ModError("This .blend is far too big for a mod")
    try:
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            names = set(src.objects)
            dst.scenes = []
        for i, o in enumerate([o for o in bpy.data.objects if o.name in names]):       # the file's own objects step aside, so the incoming ones keep their names
            held.append((o, o.name))
            o.name = "~held~%d" % i
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            dst.scenes = list(src.scenes)
    except (OSError, RuntimeError, ValueError, UnicodeDecodeError, KeyError) as e:
        raise ModError("This file can't be read as a .blend")
    sc = [s for s in dst.scenes if s is not None]
    if not sc:
        raise ModError("This .blend holds no scene")
    LOADED.clear()
    LOADED.update(s.as_pointer() for s in sc)
    return sc


# ---------------------------------------------------------------- what is in it
def is_place(o):
    return o.type == "EMPTY" and o.name.startswith(PLACES)


def ucx_of(o):
    return o.type == "MESH" and o.name.startswith("UCX_")


def pick_scene(scenes, sheet):
    """The scene that holds the vehicle: most of the sheet's bodies, else most places and meshes."""
    names = set((sheet or {}).get("bodies") or ())

    def score(s):
        return sum(10 if o.name in names else 1 for o in s.objects if o.type == "MESH" or is_place(o))
    return max(scenes, key=score)


def fresh_scene(loaded):
    """The loaded scene's objects in a plain new scene of ours (a scene that came out of an append can't be evaluated safely)."""
    tmp = bpy.data.scenes.new("~ddm_open")
    objs = list(loaded.objects)
    for o in objs:
        o.hide_viewport = o.hide_select = False
        tmp.collection.objects.link(o)
    for s in list(bpy.data.scenes):
        if s is not tmp and s.as_pointer() in LOADED:
            bpy.data.scenes.remove(s)
    vl = tmp.view_layers[0]
    vl.update()
    for o in objs:
        try:
            o.hide_set(False, view_layer=vl)
        except RuntimeError:
            pass
    vl.update()
    return tmp


def turn_objects(sc, objs, M):
    """Turns the objects about the origin by M, as pack_export does: the shapes take the turn, each place is turned with it."""
    if M == Matrix.Identity(4):
        return
    Mi = M.inverted()
    saved = {o: o.matrix_world.copy() for o in objs}
    for d in {o.data for o in objs if o.type == "MESH"}:
        d.transform(M)
        d.update()

    def depth(o):
        n = 0
        while o.parent is not None:
            o, n = o.parent, n + 1
        return n
    vl = sc.view_layers[0]
    levels = sorted({depth(o) for o in objs})
    for k in levels:
        for o in objs:
            if depth(o) == k:
                o.matrix_world = M @ saved[o] @ Mi
        vl.update()


def base_colours(objs):
    """A material that has only a viewport colour gets it as its surface colour, so the file isn't all grey."""
    for o in objs:
        for slot in getattr(o, "material_slots", []):
            m = slot.material
            if not m:
                continue
            if not m.use_nodes:
                m.use_nodes = True
            b = m.node_tree.nodes.get("Principled BSDF")
            if not b:
                continue
            c = b.inputs["Base Color"]
            if c.is_linked:
                continue
            if all(abs(c.default_value[i] - .8) < 1e-3 for i in range(3)) and any(abs(m.diffuse_color[i] - .8) > 1e-3 for i in range(3)):
                c.default_value = tuple(m.diffuse_color)


def export_glb(sc, objs):
    """Blender's own glTF exporter, the given objects only, in metres. The front must already be along -Y. Returns the bytes."""
    vl = sc.view_layers[0]
    held = []                                                # the selection of the other scenes steps aside: the exporter looks at it too
    for s in bpy.data.scenes:
        for v in s.view_layers:
            if v is not vl:
                for o in v.objects:
                    if o.select_get(view_layer=v):
                        held.append((o, v))
                        o.select_set(False, view_layer=v)
    for o in vl.objects:
        o.select_set(False, view_layer=vl)
    for o in objs:
        o.select_set(True, view_layer=vl)
    vl.objects.active = objs[0]
    f, w = tempfile.mkstemp(suffix=".glb")
    os.close(f)
    win = bpy.context.window
    try:
        kw = dict(filepath=w, export_format="GLB", use_selection=True, export_yup=True, export_apply=True, export_extras=False, export_cameras=False,
                  export_lights=False, export_animations=False, export_skins=False, export_morph=False)
        if win is not None:
            win.scene = sc
            r = bpy.ops.export_scene.gltf(**kw)
        else:
            with bpy.context.temp_override(scene=sc, view_layer=vl):
                r = bpy.ops.export_scene.gltf(**kw)
        if "FINISHED" not in r:
            raise ModError("The model could not be written for the game's format")
        with open(w, "rb") as fh:
            return fh.read()
    except AttributeError:
        raise ModError("Blender's glTF exporter is switched off. Turn on the add-on \"glTF 2.0 format\" in Edit > Preferences > Add-ons")
    except RuntimeError as e:
        raise ModError("The model could not be written for the game's format (%s)" % str(e).strip()[:80])
    finally:
        for o, v in held:
            try:
                o.select_set(True, view_layer=v)
            except RuntimeError:
                pass
        try:
            os.remove(w)
        except OSError:
            pass


# ---------------------------------------------------------------- which way is the front
def mean(vs):
    return sum(vs, Vector()) / len(vs) if vs else Vector()


def snap(d):
    """A flat direction to the nearest of +x, -x, +y, -y."""
    if abs(d.x) >= abs(d.y):
        return "+x" if d.x > 0 else "-x"
    return "+y" if d.y > 0 else "-y"


def find_front(objs, sheet):
    """(front, how it was found) from where the steered wheels, the hitch, the seat or the lamps are. front None: could not tell."""
    at = {o.name: o.matrix_world.translation.copy() for o in objs if o.type == "EMPTY"}
    wh = [n for n in at if n.startswith("WHL_")]
    mid = mean([at[n] for n in wh]) if wh else mean([o.matrix_world.translation for o in objs if o.type == "MESH" and not ucx_of(o)])
    steered = [w["node"] for w in (sheet or {}).get("wheels", []) if w.get("steer") and w.get("node") in at]
    tries = []
    if steered and len(steered) < len(wh):
        tries.append((mean([at[n] for n in steered]) - mid, "the steered wheels"))
    if (sheet or {}).get("kind") == "trailer" or not any(n.startswith("SEAT") for n in at):
        for n in at:
            if n.startswith("HITCH_") or n == "HITCH":
                tries.append((at[n] - mid, "the trailer coupling"))
    for n in at:
        if n.startswith("SEAT"):
            tries.append((at[n] - mid, "the seat"))
    heads = [at[n] for n in at if n.startswith("LAMP_") and "head" in n.lower()]
    tails = [at[n] for n in at if n.startswith("LAMP_") and "tail" in n.lower()]
    if heads and tails:
        tries.append((mean(heads) - mean(tails), "the head and tail lamps"))
    for n in at:
        if n.startswith("TOW_"):
            tries.append((mid - at[n], "the tow point"))
    for d, why in tries:                                     # the first clear hint wins
        d = Vector((d.x, d.y, 0))
        if d.length >= .25:
            return snap(d), why
    return None, ""


# ---------------------------------------------------------------- the whole thing
class Prepared:
    """What a .blend gives: a manifest, a spec sheet, the model as glb bytes, and the words about how it was read."""
    def __init__(self):
        self.man, self.sheet, self.glb, self.say, self.guessed, self.front, self.name = {}, {}, b"", [], False, "", ""
        self.info = []
        self.tex = {}


def prepare(path, front="AUTO"):
    """Reads a .blend into a Prepared. The file this runs in is left as it was. Raises ModError."""
    try:
        return _prepare(path, front)
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, StopIteration, ZeroDivisionError, RecursionError) as e:
        raise ModError("This .blend has something unexpected in it (%s: %s)" % (type(e).__name__, str(e)[:60]))


def _prepare(path, front):
    if front not in FRONTS:
        front = "AUTO"
    before, held = ids_now(), []
    back = bpy.context.window.scene if bpy.context.window else bpy.context.scene
    try:
        scenes = load_scene(path, held)
        sheet = find_sheet(path)
        sc = fresh_scene(pick_scene(scenes, sheet))
        if bpy.context.window is not None:
            bpy.context.window.scene = sc
        p = Prepared()
        p.name = os.path.splitext(os.path.basename(path))[0]
        p.man, found = find_manifest(path, sheet)
        p.guessed = sheet is None
        if sheet is not None and sheet.get("kind") not in ("wheeled", "trailer"):
            raise ModError(REFUSE % str(sheet.get("kind"))[:30])
        p.info.append("Opened %s.blend with its spec sheet %s.json." % (p.name, p.name) if sheet else "No spec sheet found next to the .blend: mass, springs, engine and hydraulics were worked out from the model. Put %s.json next to it for the exact numbers." % p.name)
        objs = list(sc.objects)
        if sheet is not None:
            stage, say = pick_sheet_objects(objs, sheet)
            sheet, more = trim_sheet(sheet, stage)
            say += more
        else:
            stage, say = [o for o in objs if o.type == "MESH" or is_place(o)], []
            if not any(o.type == "MESH" and not ucx_of(o) for o in stage):
                raise ModError("This .blend has no model in it (no mesh objects)")
        if front == "AUTO":
            front, why = find_front(stage, sheet)
            if front is None:
                front = "-y"
                p.say.append("It could not be told which way the front faces, so it is taken to face -Y (Blender's front view). Choose the way in the file window if it is wrong.")
            else:
                p.info.append("The front faces %s (found from %s)." % ({"+x": "+X", "-x": "-X", "+y": "+Y", "-y": "-Y"}[front], why))
        p.front = front
        if sheet is None:                                    # worked out in the add-on's own axes: the front along +X
            turn_objects(sc, stage, turn_to_x(front))
            keep, sheet, more = read_names(sc, stage, p.name, p.man)
            say += more
            turn = turn_to_file("+x")
        else:
            keep, turn = stage, turn_to_file(front)
        p.say += say
        base_colours(keep)
        turn_objects(sc, keep, turn)
        sid = clean_id(str(sheet.get("id") or p.name))
        p.sheet = dict(sheet, mesh="meshes/%s.glb" % sid)
        if not p.man.get("id"):
            p.man = dict(p.man, id=sid)
        p.glb = export_glb(sc, keep)
        from . import rules
        for t in rules.tex_files(p.sheet.get("textures")):
            f = os.path.normpath(os.path.join(os.path.dirname(path), t))
            if os.path.isfile(f) and os.path.getsize(f) < 64 * 1024 * 1024:
                with open(f, "rb") as fh:
                    p.tex[t] = fh.read()
        return p
    finally:
        clean(before, back)
        for o, n in held:
            if o.name in bpy.data.objects:
                o.name = n


def pick_sheet_objects(objs, sheet):
    """The objects that go into the model for a sheet: its bodies, their UCX_ shapes and every place. (objects, words)"""
    bodies = sheet["bodies"]
    by = {o.name: o for o in objs}
    say = []
    root = next((n for n, b in bodies.items() if isinstance(b, dict) and not b.get("parent")), None)
    if root is None:
        raise ModError("The spec sheet has no main body (one body must have \"parent\": null)")
    if root not in by:
        raise ModError("The main body \"%s\" of the spec sheet is not an object in the .blend" % root[:30])
    keep = []
    for o in objs:
        if o.name in bodies:
            if o.type != "MESH":
                raise ModError("The part \"%s\" is not a mesh in the .blend" % o.name[:30])
            keep.append(o)
        elif ucx_of(o) and o.name[4:].rsplit("_", 1)[0] in bodies:
            keep.append(o)
        elif is_place(o):
            keep.append(o)
    if len(keep) > 4000:
        raise ModError("This .blend holds far too many parts for a mod")
    return keep, say


def trim_sheet(sheet, objs):
    """The sheet without what names a place the .blend doesn't have. (sheet, words)"""
    have = {o.name for o in objs if o.type == "EMPTY"}
    q, say, gone = json.loads(json.dumps(sheet)), [], []

    def ok(n):
        if n is None or n in have:
            return True
        gone.append(n)
        return False
    q["wheels"] = [w for w in q.get("wheels") or [] if ok(w.get("node"))]
    if isinstance(q.get("seat"), dict):
        q["seat"] = {k: v for k, v in q["seat"].items() if k not in ("node", "camera", "exit") or ok(v)}
        if "node" not in q["seat"]:
            q.pop("seat")
    q["lamps"] = [l for l in q.get("lamps") or [] if ok(l.get("node"))]
    q["pins"] = {k: v for k, v in (q.get("pins") or {}).items() if ok(k)}
    q["cylinders"] = {k: v for k, v in (q.get("cylinders") or {}).items() if ok(v.get("from")) & ok(v.get("to"))}
    for k in ("hitch", "tow", "winch"):
        if isinstance(q.get(k), dict) and not ok(q[k].get("node")):
            q.pop(k)
    if isinstance(q.get("hitch"), dict) and q["hitch"].get("jack") and not ok(q["hitch"]["jack"]):
        for k in ("jack", "jack_travel_m", "jack_stow_m", "jack_leg", "jack_m"):
            q["hitch"].pop(k, None)
    if isinstance(q.get("tiedowns"), dict):
        q["tiedowns"]["rings"] = [n for n in q["tiedowns"].get("rings") or [] if ok(n)]
    if isinstance(q.get("bed"), dict) and not ok(q["bed"].get("node")):
        q.pop("bed")
    if isinstance(q.get("ramps"), dict):
        q["ramps"]["pins"] = [n for n in q["ramps"].get("pins") or [] if n in q["pins"]]
    if gone:
        say.append("The spec sheet names places the .blend does not have (%s). They were left out." % ", ".join(sorted(set(gone))[:6]) + (" ..." if len(set(gone)) > 6 else ""))
    return q, say


def open_blend(scene, path, front="AUTO"):
    """Builds the vehicle of a .blend into an empty scene. Returns things worth telling: [text]."""
    return build(scene, prepare(path, front))


def build(scene, p):
    man, q = p.man, p.sheet
    try:
        say = importer._open(scene, man, q, importer.glb.Reader(p.glb), None, [], 1, p.tex or None)
    except importer.glb.GlbError as e:
        raise ModError("This .blend can't be opened: %s" % e)
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as e:
        raise ModError("This .blend's spec sheet has something unexpected in it (%s: %s)" % (type(e).__name__, e))
    return p.say + say + (after(scene, p) if p.guessed else [])


# ---------------------------------------------------------------- no spec sheet: the vehicle from the names and the model
def box_of(o):
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))), Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))


def join_boxes(bs):
    return (Vector((min(b[0][i] for b in bs) for i in range(3))), Vector((max(b[1][i] for b in bs) for i in range(3)))) if bs else (Vector(), Vector())


def within(p, b, m=0.0):
    return all(b[0][i] - m <= p[i] <= b[1][i] + m for i in range(3))


def share_inside(a, b, m=.03):
    """How much of box a lies inside box b (0 to 1)."""
    v = 1.0
    for i in range(3):
        la, ha = a[0][i], a[1][i]
        lo, hi = max(la, b[0][i] - m), min(ha, b[1][i] + m)
        v *= max(0.0, hi - lo) / max(ha - la, 1e-4)
    return v


def volume(b):
    d = b[1] - b[0]
    return max(d.x, .01) * max(d.y, .01) * max(d.z, .01)


def axis_letter(e, carries_wheels=False):
    """Which local axis of a pin's empty is the pin: the one that points sideways, else upright, else along. The kit's default is y.
    An empty that was not turned says nothing, but a joint that carries wheels is the steering hinge of an articulated machine: upright."""
    M = e.matrix_world.to_3x3()
    cols = [M.col[i].normalized() for i in range(3)]
    plain = all(abs(abs(cols[i][i]) - 1) < 1e-4 for i in range(3))
    if plain:
        return "z" if carries_wheels else "y"
    for want in (1, 2, 0):                                   # world Y (a boom's pin), Z (an articulation), X
        best = max(range(3), key=lambda i: abs(cols[i][want]))
        if abs(cols[best][want]) >= .9:
            return "xyz"[best]
    return "y"


def lamp_kind(n):
    n = n.lower()
    for k, w in (("beacon", ("beacon", "strobe", "warn")), ("reverse", ("rev", "back")), ("tail", ("tail", "brake", "rear")), ("head", ("head", "front", "dip")), ("work", ("work", "flood", "deck"))):
        if any(x in n for x in w):
            return k
    return "work"


REFUSE = "This mod is a \"%s\". The add-on can open trucks, tractors and trailers"           # the words a zip gets too


def read_names(sc, stage, name, man):
    """The vehicle out of the names and the model alone, in the add-on's axes (front along +X). Returns (objects for the file, a spec sheet, words).
    Numbers a sheet would have given (weights, springs, engine, bore) are left to the add-on's own helpers."""
    say = []
    meshes = [o for o in stage if o.type == "MESH" and not ucx_of(o) and len(o.data.polygons)]
    empties = sorted([o for o in stage if is_place(o)], key=lambda e: e.name)
    box = {o: box_of(o) for o in meshes}

    def named(*pre):
        return [e for e in empties if e.name.startswith(pre)]
    if named("TRACK_"):
        raise ModError(REFUSE % "tracked")
    if named("EDGE_", "COUPLER_") and not named("WHL_"):
        raise ModError(REFUSE % "attachment")
    hubs = named("WHL_")
    if not hubs:
        raise ModError("This .blend has no wheels (empties named WHL_...), so it is not a truck or a trailer. The add-on can open trucks, tractors and trailers")
    kind = "wheeled" if any(e.name.startswith("SEAT") for e in empties) else "trailer"
    taken, own = set(), {}

    # ---- wheels: the round part around each hub
    def wheel_for(h):
        for c in h.children:
            if c in box and c not in taken:
                return c
        at, found = h.matrix_world.translation, []
        for m in meshes:
            if m in taken or "steer" in m.name.lower():
                continue
            lo, hi = box[m]
            d = hi - lo
            big = max(d.x, d.z)
            if big > 2.6 or big < .15 or abs(d.x - d.z) > .4 * big or not within(at, box[m], .08):
                continue
            found.append((volume(box[m]), m))
        return min(found, key=lambda t: t[0])[1] if found else None
    wheels, hubcap = [], {}
    for h in hubs:
        m = wheel_for(h)
        if m is None:
            say.append("The wheel place %s has no round part around it, so it was left out." % h.name)
            continue
        taken.add(m)
        own[h] = m
    for h, w in own.items():
        r = max(box[w][1].x - box[w][0].x, box[w][1].z - box[w][0].z) / 2
        at = h.matrix_world.translation
        for m in meshes:
            if m in taken or m.parent is not None and m.parent in box and m.parent is not w:
                continue
            c = (box[m][0] + box[m][1]) / 2
            if (Vector((c.x, 0, c.z)) - Vector((at.x, 0, at.z))).length < r * .95 and abs(c.y - at.y) < (box[w][1].y - box[w][0].y) * .75 + .1 and volume(box[m]) < volume(box[w]) * .9:
                hubcap[m] = w
                taken.add(m)
    # ---- things that belong to a place by their name
    steer = [m for m in meshes if m not in taken and "steer" in m.name.lower() and "wheel" in m.name.lower()]
    taken.update(steer[:1])
    cyl_ends = {}
    for e in named("CYL_"):
        k = re.match(r"^CYL_(.+)_([AB])$", e.name)
        if k:
            cyl_ends.setdefault(k.group(1), {})[k.group(2)] = e
    parts = {}
    for n in cyl_ends:
        for m in meshes:
            low = m.name.lower()
            if m in taken or not low.startswith(n.lower()):
                continue
            tail = low[len(n):].strip("_ .-")
            if tail in ("barrel", "tube", "cylinder", "rod", "piston"):
                parts[(n, "rod" if tail in ("rod", "piston") else "barrel")] = m
                taken.add(m)
    # ---- the frame: the biggest part nothing else owns
    loose = [m for m in meshes if m not in taken]
    top = [m for m in loose if not any(a in loose for a in ancestors(m))]
    if not top:
        raise ModError("This .blend has no part to use as the frame")

    def family(m):
        return join_boxes([box[x] for x in [m] + [c for c in loose if m in ancestors(c)]])
    frame = max(top, key=lambda m: volume(family(m)) * (1000 if re.search(r"frame|chassis|truck|trailer|base|main|hull", m.name, re.I) else 1))
    # ---- pins: the part named after each pin
    pins, child_of = {}, {}
    by_low = {m.name.lower(): m for m in loose}
    for e in named("PIN_"):
        key = e.name[4:].lower()
        m = by_low.get(key) or next((x for k, x in by_low.items() if k.startswith(key) and x is not frame), None)
        if m is None or m is frame or m in child_of:
            say.append("The pin %s has no part named %s, so it was left out." % (e.name, e.name[4:]))
            continue
        child_of[m] = e
    bodies = {frame: None}
    for m in child_of:
        bodies[m] = None

    def enclosing(m, among, pt=None):
        """The smallest of the pinned bodies the part lies in (or the point lies in), else None."""
        best = None
        for q in among:
            if q is m or q is frame:
                continue
            ok_ = within(pt, box[q], .1) if pt is not None else share_inside(box[m], box[q]) >= .85
            if ok_ and (best is None or volume(box[q]) < volume(box[best])):
                best = q
        return best

    def body_above(o):
        for a in ancestors(o):
            if a in bodies:
                return a
        return None
    pin_parent = {}
    for m, e in child_of.items():
        q = body_above(e) if e.parent not in (None, m) else None
        if q is None or q is m:
            q = enclosing(m, [x for x in child_of if x is not m], e.matrix_world.translation) or frame
        pin_parent[m] = q
    for m in child_of:                                       # no loops
        seen, q = {m}, pin_parent[m]
        while q is not frame and q not in seen:
            seen.add(q)
            q = pin_parent[q]
        if q is not frame:
            pin_parent[m] = frame
    # ---- every other part: a detail of what it hangs on
    detail = {}
    for m in loose:
        if m is frame or m in child_of:
            continue
        q = body_above(m) or enclosing(m, list(child_of)) or frame
        detail[m] = q if q in bodies else frame
    for m, w in hubcap.items():
        detail[m] = w
    for m in steer[:1]:
        detail[m] = body_above(m) or frame
    root_of = lambda m: m if m in bodies else root_of(detail[m]) if m in detail else frame

    # ---- cylinders
    amount = lambda m: 48 if re.search(r"bed|tub|body|dump|tipper|box", m.name, re.I) else 75 if re.search(r"gate|flap|door|tail", m.name, re.I) else 90 if "ramp" in m.name.lower() else 45
    cyl = {}
    for n, ends in sorted(cyl_ends.items()):
        if len(ends) < 2:
            say.append("The cylinder %s has only one end, so it was left out." % n)
            continue
        A, B = ends["A"], ends["B"]
        on = []
        for e in (A, B):
            q = body_above(e) if e.parent is not None else None
            on.append(q or enclosing(frame, list(child_of), e.matrix_world.translation) or frame)
        cyl[n] = (A, B, on[0], on[1])
    # ---- the bed: the pinned part a cylinder lifts, or the one that is named like one
    tip = [m for m in child_of if re.search(r"bed|tub|body|dump|tipper|box", m.name, re.I) and "gate" not in m.name.lower()]
    lifted = [c[3] for c in cyl.values() if c[3] in child_of and c[3] not in tip]
    bed = max(tip or lifted, key=lambda m: volume(family(m)) if m in loose else 0) if (tip or lifted) else None

    # ---- the sheet
    sheet = {"sheet": 1, "id": clean_id(name), "name": str(man.get("name") or name)[:60], "kind": kind, "shelf": "truck" if kind == "wheeled" else "trailer", "price": 90000}
    group = {m: join_boxes([box[m]] + [box[d] for d, q in detail.items() if root_of(d) is m]) for m in bodies}
    sheet["bodies"] = {}
    for m in sorted(bodies, key=lambda m: (m is not frame, m.name)):
        lo, hi = group[m]
        d = hi - lo
        mass = 0
        if m is frame:
            mass = round(min(60000, max(200, d.x * d.y * (420 if kind == "wheeled" else 200))), -1)
        elif m is bed:
            mass = max(20, round(d.x * d.y * 190))
        elif re.search(r"gate|flap|door|tail", m.name, re.I):
            mass = max(20, round(d.y * d.z * 90))
        else:
            mass = max(20, round(d.x * d.y * 120))
        sheet["bodies"][m.name] = {"mass_kg": mass, "parent": None if m is frame else pin_parent[m].name}
    for m, q in detail.items():
        sheet["bodies"][m.name] = {"parent": q.name, "drawn": True}
    sheet["pins"], sheet["cylinders"], sheet["wheels"] = {}, {}, []
    for h, w in own.items():
        lo, hi = box[w]
        hub = h.matrix_world.translation
        into = [g for g in bodies if g is not frame and within(hub, box[g], .05)]
        q = body_above(h) or body_above(w) or (min(into, key=lambda g: volume(box[g])) if into else frame)
        sheet["bodies"][w.name] = {"parent": q.name, "drawn": True}
        e = {"node": h.name, "mesh": w.name, "radius": round(max(hi.x - lo.x, hi.z - lo.z) / 2, 3), "width": round(hi.y - lo.y, 3), "steer": False}
        if q is not frame:
            e["frame"] = q.name
        sheet["wheels"].append(e)
    pin_of = {}
    for m, h in child_of.items():
        a = axis_letter(h, m.name in {w.get("frame") for w in sheet["wheels"]})
        ax = (h.matrix_world.to_3x3() @ Vector({"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[a])).normalized()
        c = (group[m][0] + group[m][1]) / 2
        p0 = h.matrix_world.translation
        up_ = [(p0 + Matrix.Rotation(math.radians(20 * s), 3, ax) @ (c - p0)).z - c.z for s in (1, -1)]
        sign = 1 if up_[0] >= up_[1] else -1
        amt = amount(m)
        pin = {"parent": pin_parent[m].name, "child": m.name, "axis": a, "limits_deg": [0, amt] if sign > 0 else [-amt, 0], "start_deg": 0}
        if a == "z":
            pin["limits_deg"] = [-40, 40]
        if "ramp" in m.name.lower() and "lever" not in m.name.lower():
            pin["motor"] = {"lever": "ramps"}
        sheet["pins"][h.name] = pin
        pin_of[m] = (h, ax, pin)
    ramps = [n for n, p in sheet["pins"].items() if "motor" in p]
    if ramps:
        sheet["ramps"] = {"pins": ramps, "lever": "ramps"}
    for n, (A, B, qa, qb) in cyl.items():
        pa, pb = A.matrix_world.translation, B.matrix_world.translation
        lens = [(pa - pb).length]
        pin = None
        if qb in pin_of:                                     # the lengths it takes between the pin's two ends
            h, ax, pin = pin_of[qb]
            q0 = h.matrix_world.translation
            lens += [(pa - (q0 + Matrix.Rotation(math.radians(a), 3, ax) @ (pb - q0))).length for a in pin["limits_deg"]]
        closed, stroke = min(lens), max(max(lens) - min(lens), .1)
        c = {"from": A.name, "to": B.name, "from_body": qa.name, "to_body": qb.name, "closed": round(closed, 4), "stroke": round(stroke, 4),
             "bore": .15 if qb is bed else .08, "rod": .1 if qb is bed else .05, "lever": "tip" if qb is bed else "steer" if pin and pin["axis"] == "z" else "boom"}
        for k, key in (("barrel", "barrel"), ("rod", "rod_mesh")):
            if (n, k) in parts:
                c[key] = parts[(n, k)].name
                sheet["bodies"][parts[(n, k)].name] = {"parent": (qa if k == "barrel" else qb).name, "drawn": True}
        sheet["cylinders"][n] = c
    for (n, k), m in parts.items():
        if m.name not in sheet["bodies"]:
            sheet["bodies"][m.name] = {"parent": frame.name, "drawn": True}
    if steer:
        sheet["steering_wheel"] = {"body": steer[0].name, "turns": 1.75}
        sheet["bodies"][steer[0].name] = {"parent": detail[steer[0]].name, "drawn": True}
    # ---- places
    first = lambda *pre: next(iter(named(*pre)), None)
    s0 = first("SEAT")
    if s0 is not None and kind == "wheeled":
        sheet["seat"] = {"node": s0.name}
        for k, pre in (("camera", "CAM_"), ("exit", "EXIT_")):
            e = first(pre)
            if e is not None:
                sheet["seat"][k] = e.name
    sheet["lamps"] = [{"node": e.name, "kind": lamp_kind(e.name)} for e in named("LAMP_") if lamp_kind(e.name) != "beacon"]
    if len(sheet["lamps"]) < len(named("LAMP_")):
        say.append("Beacon lamps were not made into lights: the game draws them like headlights.")
    h0 = first("HITCH_")
    if h0 is not None:
        sheet["hitch"] = {"node": h0.name, "type": "ball" if "ball" in h0.name.lower() else "eye"}
        j = first("JACK_")
        if j is not None:
            sheet["hitch"]["jack"] = j.name
    t0 = first("TOW_")
    if t0 is not None:
        low = t0.name.lower()
        sheet["tow"] = {"node": t0.name, "type": "ball" if "ball" in low else "pintle" if "pintle" in low else "eye"}
    w0 = first("WINCH_")
    if w0 is not None:
        sheet["winch"] = {"node": w0.name}
    if named("TIE_"):
        sheet["tiedowns"] = {"rings": [e.name for e in named("TIE_")]}
    keep = [m for m in meshes if m.name in sheet["bodies"]]
    keep += [e for e in empties if e.name in sheet["pins"] or e.name in {w["node"] for w in sheet["wheels"]} or e.name == (sheet.get("seat") or {}).get("node")
             or e.name in {n for c in sheet["cylinders"].values() for n in (c["from"], c["to"])}
             or e.name.startswith(("CAM_", "EXIT_", "LAMP_", "HITCH_", "JACK_", "TOW_", "WINCH_", "TIE_", "COUPLER_", "EDGE_", "AERO_", "THRUST_", "BED_"))]
    if bed is not None:
        lo, hi = group[bed]
        d = hi - lo
        w = min(3.2, d.y * .94)
        x0, x1, z0, z1 = lo.x + .03, lo.x + min(14, d.x * .96), lo.z + d.z * .15, hi.z - .02
        have = first("BED_")
        node = have or bpy.data.objects.new("BED_Load", None)
        if have is None:
            sc.collection.objects.link(node)
            node.matrix_world = Matrix.Translation(Vector((x0, (lo.y + hi.y) / 2, z0)))
            keep.append(node)
        sheet["bed"] = {"node": node.name, "body": bed.name, "length": round(x1 - x0, 3), "width": round(w, 3), "height": round(z1 - z0, 3), "tail_lip": 0,
                        "tip": {"pin": next(k for k, p in sheet["pins"].items() if p["child"] == bed.name), "lever": "tip", "max_deg": amount(bed), "tail_open_deg": 6}}
    # ---- collision: your UCX_ shapes where they fit a part, else the add-on makes its own
    solid = {n for n, b in sheet["bodies"].items() if not b.get("drawn")}
    used, lost = set(), []
    for o in stage:
        if ucx_of(o):
            n = o.name[4:]
            body = next((b for b in sorted(solid, key=len, reverse=True) if n == b or n.startswith(b + "_")), None)
            if body is None:
                lost.append(o.name)
            else:
                keep.append(o)
                used.add(body)
    mine = sorted(solid - used)
    if used:
        say.append("Collision: the shapes you made (UCX_) are used for %s." % ", ".join(sorted(used)))
    if mine:
        say.append("Collision: %s ha%s no UCX_ shapes, so the add-on makes its own." % (", ".join(mine), "s" if len(mine) == 1 else "ve"))
    if lost:
        say.append("These UCX_ shapes belong to no solid part and were not used: %s." % ", ".join(lost[:4]))
    loose_n = [m.name for m in detail if m.name not in (steer[0].name if steer else "",)]
    if loose_n:
        say.append("%d other mesh%s kept as plain details (not moving parts): %s." % (len(loose_n), "es were" if len(loose_n) != 1 else " was", ", ".join(sorted(loose_n)[:6]) + (" ..." if len(loose_n) > 6 else "")))
    if len(sheet["bodies"]) > 24:
        raise ModError("This .blend has %d separate parts, and a vehicle holds 24 at most. Join the small ones together" % len(sheet["bodies"]))
    return keep, sheet, say


def ancestors(o):
    p = o.parent
    while p is not None:
        yield p
        p = p.parent


def after(scene, p):
    """Numbers a sheet would have given: from the model, with the add-on's own helpers. Returns words."""
    from . import rig
    from .model import Vehicle
    s = scene.ddm
    s.auto_id = False
    s.auto_ride, s.auto_drive = True, True
    rig.guess_wheels(scene)
    v0 = Vehicle(scene)
    if v0.bends() is not None:                               # an articulated machine steers on its hinge, not on its wheels
        for w in v0.wheels():
            w.ddm.steer = False
    rig.guess_engine(scene)
    for a in Vehicle(scene).role("RAM_A"):
        a.ddm.auto_size = True
    bpy.context.view_layer.update()
    v = Vehicle(scene)
    say = []
    ws = v.wheels()
    if ws:
        say.append("%d wheels: %s, the rest %s." % (len(ws), "%d steer (the front axle)" % sum(1 for w in ws if w.ddm.steer) if any(w.ddm.steer for w in ws) else "none steer (it bends on its hinge)" if v.bends() is not None else "none steer", "roll" if s.kind == "trailer" else "drive"))
    say.append("Weight %d kg from the shapes, engine %s, springs and brakes from the weight." % (round(v.mass()), rules_label(s.drive)))
    return say


def rules_label(k):
    from . import rules
    return rules.DRIVES.get(k, {}).get("label", k)
