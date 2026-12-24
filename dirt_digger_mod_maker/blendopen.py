# SPDX-License-Identifier: GPL-3.0-or-later
"""Opens a .blend of a mod: the model as a maker draws it (bodies, UCX_ shapes and the named places) becomes a vehicle, like a finished zip does.

With a spec sheet beside the file, the sheet gives the numbers. Without one, the vehicle is read from the names and the model alone."""
import json
import math
import os
import re
import tempfile

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import importer, rules
from .importer import ModError

PLACES = ("PIN_", "CYL_", "WHL_", "SEAT", "CAM_", "EXIT_", "LAMP_", "EDGE_", "COUPLER_", "AERO_", "THRUST_", "TRACK_", "HITCH_", "JACK_", "BED_", "TOW_", "WINCH_", "TIE_", "FIFTH_", "STN_", "SPRAY_")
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


def why_not_blend(path, err=None):
    """The reason a file can't be read as a .blend, in plain words."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
        size = os.path.getsize(path)
    except OSError:
        return "This file can't be opened (is it open in another program?)"
    if head[:2] == b"PK":
        return "This is a zip (a finished mod), not a .blend. Use \"Open a mod\" for it"
    if head[:7] == b"BLENDER":
        v = head[9:12].decode("ascii", "ignore")
        if v.isdigit() and int(v) > bpy.app.version[0] * 100 + bpy.app.version[1] * 10 + 9:
            return "This .blend was saved by a newer Blender (%s) than this one (%s). Open it in that Blender and save it again from here" % (v, bpy.app.version_string)
        return "This .blend can't be read (%s)" % str(err or "damaged?").strip().splitlines()[0][:80]
    if head[:4] == b"(\xb5/\xfd" or head[:2] == b"\x1f\x8b":
        return "This .blend can't be read: it is cut off or compressed in a way this Blender does not know (%s)" % str(err or "").strip().splitlines()[0][:60]
    return "This file can't be read as a .blend (%d bytes, it starts with %r)" % (size, head[:8])


def load_scene(path, held):
    """The .blend's scene with the vehicle in it, appended into this file (nothing linked, the file itself left alone)."""
    if not os.path.isfile(path):
        raise ModError("This .blend file isn't there")
    if os.path.getsize(path) < 100:
        raise ModError(why_not_blend(path))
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
        raise ModError(why_not_blend(path, e))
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
    axles = [[at[w["node"]] for w in (sheet or {}).get("wheels", []) if w.get("axle") == e and w.get("node") in at] for e in ("front", "rear")]
    if all(axles):                                           # the sheet says it outright
        tries.append((mean(axles[0]) - mean(axles[1]), "the front and rear axles of the sheet"))
    ends = [[at[n] for n in at if n.startswith("TRACK_") and e in n.lower()] for e in ("front", "rear")]
    if all(ends):
        tries.append((mean(ends[0]) - mean(ends[1]), "the track places"))
    edge, coupler = [at[n] for n in at if n.startswith("EDGE_")], [at[n] for n in at if n.startswith("COUPLER_")]
    if edge and coupler and not wh:
        tries.append((mean(edge) - mean(coupler), "the coupler and the cutting edge"))
    if steered and len(steered) < len(wh):
        tries.append((mean([at[n] for n in steered]) - mid, "the steered wheels"))
    if (sheet or {}).get("kind") == "trailer" or not any(n.startswith("SEAT") for n in at):
        for n in at:
            if n.startswith("HITCH_") or n == "HITCH":
                tries.append((at[n] - mid, "the trailer coupling"))
    if coupler and wh:                                       # a loader sits behind its middle, but its tool is in front
        tries.append((mean(coupler) - mid, "the coupler for tools"))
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
        self.pieces, self.piece_of = {}, {}                    # loose pieces of a body (a frame cut into parts for modelling): they stay one part of that body
        self.decals, self.decal_cols = {}, {}                  # loose objects of the sheet-less kind: shown, baked, never exported
        self.quads = {}                                      # part name -> the user's own meshes (world space, after the turn), to give back after the build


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
        if sheet is not None and sheet.get("kind") not in rules.KINDS:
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
        loose = loose_of(objs, sheet["bodies"]) if sheet is not None else []
        base_colours(keep + loose)
        turn_objects(sc, keep, turn)
        if loose:
            turn_objects(sc, loose, turn)
            decals = [o for o in loose if is_decal(o)]
            pieces = [o for o in loose if not is_decal(o)]
            root = next(n for n, b in sheet["bodies"].items() if isinstance(b, dict) and not b.get("parent"))
            p.decal_cols = {s_.material.name: tuple(s_.material.diffuse_color) for o in loose for s_ in o.material_slots if s_.material}
            if decals:
                p.decals = grab_quads(sc, decals, {o.name for o in decals})
                p.say.append("%d decal object%s (%s) stay in the view for baking the pictures only; they are not part of the game model." % (len(decals), "" if len(decals) == 1 else "s", ", ".join(sorted(o.name for o in decals)[:3])))
            if pieces:
                p.pieces = grab_quads(sc, pieces, {o.name for o in pieces})
                p.piece_of = {o.name: body_of(o, sheet["bodies"], root) for o in pieces}
                p.say.append("%d piece%s of your model (%s) %s kept as part of the body %s." % (len(pieces), "" if len(pieces) == 1 else "s", ", ".join(sorted(o.name for o in pieces)[:3]), "is" if len(pieces) == 1 else "are", ", ".join(sorted(set(p.piece_of.values()))[:3])))
        sid = clean_id(str(sheet.get("id") or p.name))
        p.sheet = dict(sheet, mesh="meshes/%s.glb" % sid)
        if not p.man.get("id"):
            p.man = dict(p.man, id=sid)
        p.glb = export_glb(sc, keep)
        p.quads = grab_quads(sc, keep, p.sheet.get("bodies") or {})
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


def loose_of(objs, bodies):
    """Visible meshes the spec sheet does not list (stripes, vents, marks in an object of their own). They are shown in the view and used for baking only: never part of the game model."""
    return [o for o in objs if o.type == "MESH" and o.name not in bodies and not ucx_of(o) and not o.hide_viewport and not o.hide_render and not o.hide_get() and len(o.data.polygons)]


def is_decal(o):
    """Stripes, vents, marks: an object named like a decal or sticker, or one that only carries decal materials."""
    n = [s_.material.name.lower() for s_ in o.material_slots if s_.material]
    return any(w in o.name.lower() for w in ("decal", "sticker")) or (bool(n) and all(("decal" in x or "sticker" in x) for x in n))


def body_of(o, bodies, root):
    """The body a loose piece belongs to: the listed body it hangs under, else the main body."""
    q = o.parent
    while q is not None:
        if q.name in bodies:
            return q.name
        q = q.parent
    return root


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
    if isinstance(q.get("tracks"), dict):
        for k in ("front", "rear"):
            if k in q["tracks"]:
                q["tracks"][k] = [n for n in q["tracks"][k] or [] if ok(n)]
    c = q.get("coupler")
    if isinstance(c, dict) and ("plate" in c and not ok(c["plate"]) or "pins" in c and not all([ok(n) for n in c["pins"] or []])):
        q.pop("coupler")
    if isinstance(q.get("tool"), dict) and "edge" in q["tool"]:
        q["tool"]["edge"] = [n for n in q["tool"]["edge"] or [] if ok(n)]
    if isinstance(q.get("fifth_wheel"), dict) and not ok(q["fifth_wheel"].get("node")):
        q.pop("fifth_wheel")
    if isinstance(q.get("stations"), list):
        q["stations"] = [t for t in q["stations"] if ok(t.get("node"))]
    for a in (q.get("actions") or {}).values() if isinstance(q.get("actions"), dict) else ():
        if "spray" in a and not ok(a["spray"]):
            a.pop("spray")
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
    return p.say + say + (after(scene, p) if p.guessed else []) + keep_quads(scene, p) + add_decals(scene, p)


def loose_objects(scene, p, caps_by_name, view_only):
    """Brings the loose objects of a .blend back into the scene. view_only: decals (not part of the model, kept for baking). Else pieces: children of their body, so the model still has one part."""
    out = []
    from . import build
    have = list(bpy.data.materials)
    for n, caps in sorted(caps_by_name.items()):
        for c in caps:
            for mn in c["mats"] or [""]:
                if mn and not any(m.name == mn for m in have):
                    have.append(build.make_material(mn, tuple(p.decal_cols.get(mn, (.8, .8, .8, 1)))[:3]))
        me, why = quad_mesh(n, caps, Matrix.Identity(4), have)
        if me is None:
            out.append("The loose object %s could not be shown (%s)." % (n[:24], why))
            continue
        o = bpy.data.objects.new(n, me)
        scene.collection.objects.link(o)
        if view_only:
            o["ddm_decal"] = 1
            o.hide_render = True
            continue
        body = next((q for q in scene.objects if q.type == "MESH" and base_name(q.name) == p.piece_of.get(n) and not ucx_of(q)), None)
        if body is not None:
            o.parent = body
            o.matrix_parent_inverse = body.matrix_world.inverted()
    return out


def add_decals(scene, p):
    return loose_objects(scene, p, p.decals or {}, True) + loose_objects(scene, p, p.pieces or {}, False)


# ---------------------------------------------------------------- the user's own quads, given back after the build
def base_name(n):
    return re.sub(r"\.\d{3}$", "", n or "")


def grab_quads(sc, objs, bodies):
    """The shapes of the parts as the user modelled them (quads and n-gons), in world space after the turn. {part name: [dict]}. Never raises."""
    out = {}
    vl = sc.view_layers[0]
    Q = np.array(turn_to_file("+x").inverted(), "f8")         # the glb is read back with its front along +X: the same turn the importer's parts have
    try:
        vl.update()
        with bpy.context.temp_override(scene=sc, view_layer=vl):
            dg = bpy.context.evaluated_depsgraph_get()
        for o in objs:
            if o.type != "MESH" or ucx_of(o) or o.name not in bodies:
                continue
            try:
                e = o.evaluated_get(dg)
                m = e.to_mesh()
            except RuntimeError:
                continue
            try:
                if m is None or not len(m.polygons) or not len(m.vertices):
                    continue
                nv, nl, npoly, ne = len(m.vertices), len(m.loops), len(m.polygons), len(m.edges)
                co = np.empty(nv * 3, "f8")
                m.vertices.foreach_get("co", co)
                vi = np.empty(nl, "i4")
                m.loops.foreach_get("vertex_index", vi)
                ls = np.empty(npoly, "i4")
                m.polygons.foreach_get("loop_start", ls)
                mi = np.empty(npoly, "i4")
                m.polygons.foreach_get("material_index", mi)
                sm = np.empty(npoly, "?")
                m.polygons.foreach_get("use_smooth", sm)
                ev = np.empty(ne * 2, "i4")
                m.edges.foreach_get("vertices", ev)
                sharp = np.zeros(ne, "?")
                a = m.attributes.get("sharp_edge")
                if a is not None:
                    a.data.foreach_get("value", sharp)
                uv = None
                if len(m.uv_layers):
                    uv = np.empty(nl * 2, "f4")
                    m.uv_layers[0].uv.foreach_get("vector", uv)
                    uv = uv.reshape(-1, 2)
                no = np.empty(nl * 3, "f4")
                m.corner_normals.foreach_get("vector", no)
                M = Q @ np.array(o.matrix_world, "f8")
                out.setdefault(o.name, []).append({
                    "co": co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3], "vi": vi, "ls": ls, "mi": mi, "smooth": sm, "sharp": ev.reshape(-1, 2)[sharp],
                    "uv": uv, "nor": no.reshape(-1, 3).astype("f8") @ np.linalg.inv(M[:3, :3]), "custom": bool(m.has_custom_normals),
                    "mats": [s.material.name if s.material else "" for s in o.material_slots], "det": float(np.linalg.det(M[:3, :3]))})
            finally:
                e.to_mesh_clear()
    except (RuntimeError, ValueError, TypeError, AttributeError, KeyError):
        return {}
    return out


def pick_material(want, have):
    """The imported material that carries the source's material name (exact, else without Blender's .001). None: no match."""
    if want == "":
        want = "Colour"
    for m in have:
        if m.name == want:
            return m
    for m in have:
        if base_name(m.name) == base_name(want):
            return m
    return None


def quad_mesh(name, caps, Pw, have):
    """One mesh in the part's own space from the captured source meshes. (mesh, why not)"""
    Pi = np.array(Pw.inverted(), "f8")
    R, t = Pi[:3, :3], Pi[:3, 3]
    mats, co, vi, ls, mi, sm, uv, nor, sharp, custom = [], [], [], [], [], [], [], [], [], any(c["custom"] for c in caps)
    nv = nl = 0
    anyuv = any(c["uv"] is not None for c in caps)
    for c in caps:
        if c["det"] < 0:
            return None, "a mirrored (negative scale) shape"
        names, slot, idx = c["mats"] or [""], {}, []
        for k in np.minimum(c["mi"], len(names) - 1):
            k = int(k)
            if k not in slot:
                n = names[k]
                m = pick_material(n, have) if have else None
                if m is None and n == "" and have:
                    m = have[0]
                if m is None and have:
                    return None, "its material \"%s\" is not among the imported ones" % n[:24]
                slot[k] = m
            m = slot[k]
            if m not in mats:
                mats.append(m)
            idx.append(mats.index(m))
        co.append(c["co"] @ R.T + t)
        vi.append(c["vi"] + nv)
        ls.append(c["ls"] + nl)
        mi.append(np.array(idx, "i4"))
        sm.append(c["smooth"])
        sharp.append(c["sharp"] + nv)
        uv.append(c["uv"] if c["uv"] is not None else np.zeros((len(c["vi"]), 2), "f4"))
        nor.append(c["nor"] @ np.linalg.inv(R))
        nv += len(c["co"])
        nl += len(c["vi"])
    co, vi, ls, mi, sm = np.concatenate(co), np.concatenate(vi), np.concatenate(ls), np.concatenate(mi), np.concatenate(sm)
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(co))
    me.vertices.foreach_set("co", co.astype("f4").reshape(-1))
    me.loops.add(len(vi))
    me.loops.foreach_set("vertex_index", vi.astype("i4"))
    me.polygons.add(len(ls))
    me.polygons.foreach_set("loop_start", ls.astype("i4"))
    me.polygons.foreach_set("material_index", mi)
    me.polygons.foreach_set("use_smooth", sm)
    me.update(calc_edges=True)
    for m in mats:
        me.materials.append(m)
    if anyuv:
        me.uv_layers.new(name="UVMap").uv.foreach_set("vector", np.concatenate(uv).astype("f4").reshape(-1))
    sharp = np.concatenate(sharp)
    if len(sharp):
        ne = len(me.edges)
        ev = np.empty(ne * 2, "i4")
        me.edges.foreach_get("vertices", ev)
        ev = ev.reshape(-1, 2)
        big = len(co) + 1
        have_k = np.minimum(ev[:, 0], ev[:, 1]).astype("i8") * big + np.maximum(ev[:, 0], ev[:, 1])
        want_k = np.minimum(sharp[:, 0], sharp[:, 1]).astype("i8") * big + np.maximum(sharp[:, 0], sharp[:, 1])
        flag = np.isin(have_k, want_k)
        if flag.any():
            me.attributes.new("sharp_edge", "BOOLEAN", "EDGE").data.foreach_set("value", flag)
    if custom:
        n = np.concatenate(nor)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        try:
            me.normals_split_custom_set(n.tolist())
        except (RuntimeError, ValueError, TypeError):
            pass
    me.update()
    return me, ""


def measure(me):
    """(box low, box high, triangles, area) of a mesh in its own space."""
    co = np.empty(len(me.vertices) * 3, "f4")
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    me.calc_loop_triangles()
    ar = np.empty(len(me.polygons), "f4")
    me.polygons.foreach_get("area", ar)
    if not len(co):
        return np.zeros(3), np.zeros(3), 0, 0.0
    return co.min(0), co.max(0), len(me.loop_triangles), float(ar.sum())


def agrees(a, b):
    """The quad mesh a against the glb mesh b: same box within 1 mm, and the same triangles or the same area within 1 %. ('' or why not)"""
    lo0, hi0, t0, a0 = measure(a)
    lo1, hi1, t1, a1 = measure(b)
    if max(np.abs(lo0 - lo1).max(), np.abs(hi0 - hi1).max()) > .001:
        return "its size differs from what the game's model has"
    if t0 != t1 and abs(a0 - a1) > .01 * max(a1, 1e-9):
        return "its triangles differ (%d against %d)" % (t0, t1)
    return ""


def keep_quads(scene, p):
    """Gives each part the user's own quads and n-gons back in place of the triangles of the glb. Returns words about parts that stay in triangles."""
    caps = getattr(p, "quads", None) or {}
    if not caps:
        return []
    by = {}
    for o in scene.objects:
        if o.type == "MESH" and o.ddm.role != "SHAPE" and o.data is not None:
            by.setdefault(base_name(o.name), []).append(o)
    say, groups, total = [], {}, 0
    for n in sorted(p.sheet.get("bodies") or ()):
        objs = [o for o in by.get(n, ()) if o.name == n] or by.get(n, [])[:1]
        if not objs:
            continue
        total += 1
        groups.setdefault(objs[0].data.as_pointer(), []).append((n, objs[0]))
    kept = 0
    for g in groups.values():
        glb = g[0][1].data
        names = [n for n, _ in g]
        if any(n not in caps for n in names):
            if all(n not in caps for n in names):
                continue                                         # no source of its own (a part made from a place or an empty): nothing to give back
        new, why = None, ""
        for n, o in g:
            if n not in caps:
                why = "one of the parts that share its shape has no source mesh"
                break
            try:
                mine, why = quad_mesh(n, caps[n], o.matrix_world, list(glb.materials))
                if mine is not None:
                    why = agrees(mine, glb)
            except (RuntimeError, ValueError, TypeError, AttributeError, KeyError, IndexError) as e:
                mine, why = None, "it could not be rebuilt (%s)" % str(e)[:40]
            if mine is None:
                break
            if why:
                bpy.data.meshes.remove(mine)
                break
            if new is None:
                new = mine
            else:
                bpy.data.meshes.remove(mine)
        if why or new is None:
            if new is not None:
                bpy.data.meshes.remove(new)
            say.append("Part %s stays in triangles: %s." % (names[0] if len(names) == 1 else ", ".join(names), why or "it has no mesh of its own"))
            continue
        new.name = glb.name
        for n, o in g:
            o.data = new
        if glb.users == 0:
            bpy.data.meshes.remove(glb)
        kept += len(g)
    if total:
        p.info.insert(0, "Kept your quads on %d of %d parts." % (kept, total))
    return say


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


REFUSE = "This mod is a \"%s\". The add-on can open wheeled and tracked machines, trailers and attachments"           # the words a zip gets too


def read_names(sc, stage, name, man):
    """The vehicle out of the names and the model alone, in the add-on's axes (front along +X). Returns (objects for the file, a spec sheet, words).
    Numbers a sheet would have given (weights, springs, engine, bore) are left to the add-on's own helpers."""
    say = []
    meshes = [o for o in stage if o.type == "MESH" and not ucx_of(o) and len(o.data.polygons)]
    empties = sorted([o for o in stage if is_place(o)], key=lambda e: e.name)
    box = {o: box_of(o) for o in meshes}

    def named(*pre):
        return [e for e in empties if e.name.startswith(pre)]
    hubs = named("WHL_")
    if named("TRACK_"):
        kind = "tracked"
    elif named("EDGE_", "COUPLER_") and not named("WHL_", "SEAT", "HITCH_"):
        kind = "attachment"
    elif not hubs:
        raise ModError("This .blend has no wheels (empties named WHL_...), no tracks (TRACK_) and no coupler (COUPLER_), so it is no machine, trailer or attachment the add-on knows")
    else:
        kind = "wheeled" if named("SEAT") else "trailer"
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
    tip = [m for m in child_of if rules.has_bed(kind) and re.search(r"bed|tub|body|dump|tipper|box", m.name, re.I) and "gate" not in m.name.lower()]
    lifted = [c[3] for c in cyl.values() if rules.rolls(kind) and c[3] in child_of and c[3] not in tip]
    bed = max(tip or lifted, key=lambda m: volume(family(m)) if m in loose else 0) if (tip or lifted) else None

    # ---- the sheet
    sheet = {"sheet": 1, "id": clean_id(name), "name": str(man.get("name") or name)[:60], "kind": kind, "shelf": rules.SHELF_OF[kind], "price": 3000 if kind == "attachment" else 90000}
    group = {m: join_boxes([box[m]] + [box[d] for d, q in detail.items() if root_of(d) is m]) for m in bodies}
    sheet["bodies"] = {}
    for m in sorted(bodies, key=lambda m: (m is not frame, m.name)):
        lo, hi = group[m]
        d = hi - lo
        mass = 0
        if m is frame:
            mass = round(min(60000, max(50 if kind == "attachment" else 200, d.x * d.y * (420 if rules.has_engine(kind) else 200))), -1)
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
    if s0 is not None and rules.has_seat(kind):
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
             or e.name.startswith(("CAM_", "EXIT_", "LAMP_", "HITCH_", "JACK_", "TOW_", "WINCH_", "TIE_", "COUPLER_", "EDGE_", "AERO_", "THRUST_", "BED_", "TRACK_", "FIFTH_", "STN_", "SPRAY_"))]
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
    s.auto_ride, s.auto_drive, s.auto_brake, s.park_auto = True, True, True, True
    if not rules.rolls(s.kind):
        return after_other(scene)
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


def after_other(scene):
    """The same for a tracked machine or an attachment."""
    from . import kit9, rig
    from .model import Vehicle
    s = scene.ddm
    bpy.context.view_layer.update()
    v = Vehicle(scene)
    for a in v.role("RAM_A"):
        a.ddm.auto_size = True
    if s.kind == "attachment":
        s.tool_kind = "bucket" if len(v.role("EDGE")) >= 2 else "NONE"
        lo, hi = rig.box_of(v.frame)
        s.tool_width, s.tool_mass = round(hi.y - lo.y, 2), round(v.mass())
        return ["Weight %d kg from the shapes. Say which machine it goes on and what tool it is." % round(v.mass())]
    for k, x in kit9.TRACK_START.items():
        setattr(s, k, x)
    m = kit9.measure_tracks(v)
    if m:
        s.trk_yc, s.trk_xe = m
        s.trk_at = m
        z = sum(o.matrix_world.translation.z for o in v.role("TRACK")) / len(v.role("TRACK"))
        s.trk_re = round(max(.1, z), 3)                      # the outer line of the track: its places sit that high
        s.trk_rollers = ", ".join("%g" % round(m[1] * k, 2) for k in (-.6, -.2, .2, .6))
    return ["Weight %d kg from the shapes. The numbers of the tracks and the engine are a start: set your own." % round(v.mass())]


def rules_label(k):
    return rules.DRIVES.get(k, {}).get("label", k)
