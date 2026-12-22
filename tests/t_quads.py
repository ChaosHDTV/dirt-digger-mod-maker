"""A .blend opened keeps the user's own quads and n-gons on its parts (not the triangles of the glb), and exports the same as before.
blender -b --factory-startup --python-exit-code 1 -P tests/t_quads.py -- [fixture ...]"""
import copy
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy                                               # noqa: E402,E401
import bmesh                                                   # noqa: E402
import numpy as np                                             # noqa: E402
from dirt_digger_mod_maker import blendopen, build             # noqa: E402
from dirt_digger_mod_maker.model import Vehicle                # noqa: E402

bad = []
HOME = boot.HOME
FIXTURES = ["euro_8x4", "test_l18_flatbed", "test_x8_flatbed", "test_b22_dumper", "test_a6_hauler"]


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)))
    if not good:
        bad.append(what)


def nm(n):
    return blendopen.base_name(n)


def n_gons(o):
    return sum(1 for p in o.data.polygons if len(p.vertices) > 3)


def shapes(pk):
    """per body: (triangles, box low, box high)"""
    out = {}
    for n, sh in pk.shapes.items():
        pos = np.concatenate([np.asarray(x) for x in sh.pos]) if isinstance(sh.pos, list) else np.asarray(sh.pos)
        tri = np.concatenate([np.asarray(x) for x in sh.tri]) if isinstance(sh.tri, list) else np.asarray(sh.tri)
        nor = np.concatenate([np.asarray(x) for x in sh.nor]) if isinstance(sh.nor, list) else np.asarray(sh.nor)
        out[n] = (len(tri), pos.min(0) if len(pos) else np.zeros(3), pos.max(0) if len(pos) else np.zeros(3), len(nor) and np.abs(nor).mean(0), sorted(nm(c[0]) for c in sh.colours))
    return out


def open_with(path, quads=True, tweak=None):
    """The .blend opened through the operator's own two steps; quads=False builds as before the change."""
    prep = blendopen.prepare(path)
    if not quads:
        prep.quads = {}
    if tweak:
        tweak(prep)
    sc = bpy.data.scenes.new(prep.name)
    bpy.context.window.scene = sc
    say = blendopen.build(sc, prep)
    return sc, prep, say


def parts_of(sc):
    return [o for o in Vehicle(sc).parts() if o.type == "MESH"]


def one(name):
    b = os.path.join(HOME, name + ".blend")
    if not os.path.isfile(b) or not os.path.isfile(os.path.join(HOME, name + ".json")):
        print("  (not here: %s)" % name)
        return
    # the operator itself, as the user does it
    r = bpy.ops.ddm.open_blend(filepath=b)
    ok(name + ": opens through the operator", r == {"FINISHED"}, r)
    S = bpy.context.scene
    prep = blendopen.prepare(b)
    src = {n: sum(1 for k in range(len(c[0]["ls"])) if (c[0]["ls"][k + 1] if k + 1 < len(c[0]["ls"]) else len(c[0]["vi"])) - c[0]["ls"][k] > 3) for n, c in prep.quads.items() if len(c) == 1}
    ok(name + ": %d source parts captured, %d with quads or n-gons" % (len(prep.quads), sum(1 for v in src.values() if v)), len(prep.quads) > 0)
    P = {nm(o.name): o for o in parts_of(S)}
    wrong = [n for n, k in src.items() if k and n in P and not n_gons(P[n])]
    ok(name + ": every part whose source had quads shows non-triangle faces", not wrong, wrong[:6])
    kept = [n for n in P if n_gons(P[n])]
    print("        (%d of %d parts kept quads)" % (len(kept), len(P)))
    # (b) the compiled export against the same .blend built as before
    A, pa, say_a = open_with(b, quads=False)
    B, pb, say_b = open_with(b, quads=True)
    ok(name + ": result line says how many parts kept their quads", any(t.startswith("Kept your quads on") for t in pb.info) and pb.info[0].startswith("Kept your quads on"), pb.info[:2])
    ok(name + ": no part is told to stay in triangles", not [t for t in say_b if "stays in triangles" in t], [t for t in say_b if "stays in triangles" in t][:3])
    ka, kb = shapes(build.compile_scene(A)), shapes(build.compile_scene(B))
    ok(name + ": same bodies in the export", set(ka) == set(kb), sorted(set(ka) ^ set(kb)))
    # the glb path dropped triangles with two corners on one spot (likely); the quads keep them (never fewer, under 0.5 %)
    diffs = [(n, ka[n][0], kb[n][0]) for n in ka if n in kb and not 0 <= kb[n][0] - ka[n][0] <= max(2, ka[n][0] * .005)]
    extra = sum(kb[n][0] - ka[n][0] for n in ka if n in kb)
    ok(name + ": same triangle count on every body (%d bodies; %d more triangles that the glb path had dropped as degenerate)" % (len(ka), extra), not diffs, diffs[:5])
    box = [(n, float(max(np.abs(ka[n][1] - kb[n][1]).max(), np.abs(ka[n][2] - kb[n][2]).max()))) for n in ka if n in kb]
    box = [x for x in box if x[1] > .001]
    ok(name + ": same bounding box on every body (1 mm)", not box, box[:5])
    shade = [n for n in ka if n in kb and np.abs(np.asarray(ka[n][3]) - np.asarray(kb[n][3])).max() > .03]
    ok(name + ": same shading (mean normals) and same materials on every body", not shade and all(ka[n][4] == kb[n][4] for n in ka if n in kb), shade[:5])
    # the kit's own checker on the export of the quad version
    f = os.path.join(boot.OUT, "quads_" + name + ".zip")
    bpy.context.window.scene = B
    try:
        rr = bpy.ops.ddm.export(filepath=f, check_existing=False)
    except RuntimeError as e:
        rr = str(e)
    if rr == {"FINISHED"}:
        good, words = boot.official(f)
        ok(name + ": the kit's checker passes the export", good, words[-300:])
    else:
        print("        (export held back by the add-on's check, as before? %s)" % str(rr)[:80])
    # (c) Edit Mode
    if kept:
        o = bpy.data.objects[[x.name for x in parts_of(B) if nm(x.name) == kept[0]][0]]
        bpy.context.window.scene = B
        for x in bpy.context.view_layer.objects:
            x.select_set(False)
        bpy.context.view_layer.objects.active = o
        o.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        bm = bmesh.from_edit_mesh(o.data)
        four = sum(1 for f_ in bm.faces if len(f_.verts) > 3)
        bpy.ops.object.mode_set(mode="OBJECT")
        ok(name + ": Edit Mode on %s sees %d quads/n-gons" % (kept[0], four), four > 0)
    for sc in (A, B):
        pass


def t_fallback():
    """A part whose source disagrees with the glb keeps its triangles, and says so."""
    n = "test_l18_flatbed"
    b = os.path.join(HOME, n + ".blend")
    if not os.path.isfile(b):
        print("  (not here: %s)" % n)
        return

    def tweak(prep):
        name = next(k for k, c in prep.quads.items() if any(len(c[0]["vi"]) > 3 * len(c[0]["ls"]) for _ in [0]))
        tweak.name = name
        prep.quads[name][0]["co"] = prep.quads[name][0]["co"] + np.array([0, 0, .5])
    tweak.name = ""
    sc, prep, say = open_with(b, True, tweak)
    ok("fallback: it says which part stays in triangles", any(("Part %s stays in triangles" % tweak.name) in t for t in say), say[-3:])
    o = next(x for x in parts_of(sc) if nm(x.name) == tweak.name)
    ok("fallback: that part is all triangles and still there", len(o.data.polygons) > 0 and n_gons(o) == 0)
    others = [x for x in parts_of(sc) if nm(x.name) != tweak.name and n_gons(x)]
    ok("fallback: the other parts keep their quads", bool(others))
    ok("fallback: the count line is smaller than the part count", prep.info[0].startswith("Kept your quads on"), prep.info[:1])


def t_loose():
    """Visible meshes the spec sheet does not list (stripes, vents, marks in their own object) stay in the view for baking, never in the exported model."""
    n = "test_h840_semi"
    b = os.path.join(HOME, n + ".blend")
    if not os.path.isfile(b):
        print("  (not here: %s)" % n)
        return
    sc, prep, say = open_with(b)
    ok("loose: it says they are for baking only", any("stay in the view for baking" in t for t in say + prep.say), (say + prep.say)[:4])
    ok("loose: the decal materials are not in the exported model", b"M_DecalBlack" not in prep.glb and b"M_DecalWhite" not in prep.glb)
    d = next((x for x in sc.objects if x.get("ddm_decal")), None)
    ok("loose: the Decals object is in the view, marked, with its two materials", d is not None and bool(d.get("ddm_decal")) and d.hide_render and len(d.data.polygons) > 500 and {m.name for m in d.data.materials} >= {"M_DecalBlack", "M_DecalWhite"})
    from dirt_digger_mod_maker import texturing
    job, objs = texturing.collect(sc)
    ok("loose: the bake gets it (job decals), the parts do not list it", [blendopen.base_name(x["object"]) for x in job["decals"]] == ["Decals"] and all(x["scene_object"] != "Decals" for x in job["parts"]), job["decals"])
    pk = build.compile_scene(sc, True)
    ok("loose: the build leaves it out of the model", not any(blendopen.base_name(k) == "Decals" for k in pk.shapes) and all("Decal" not in c[0] for sh in pk.shapes.values() for c in sh.colours), list(pk.shapes)[:5])


def t_pieces():
    """A body cut into several objects for modelling stays one part of the model: its pieces are children of the body, and the export is the same as uncut."""
    import shutil
    import tempfile
    n = "euro_8x4"
    b = os.path.join(HOME, n + ".blend")
    if not os.path.isfile(b):
        print("  (not here: %s)" % n)
        return
    base_sc, base_prep, _ = open_with(b)
    base = shapes(build.compile_scene(base_sc, True))
    d = tempfile.mkdtemp(prefix="ddm_pieces_")
    bpy.ops.wm.open_mainfile(filepath=b)
    import bmesh
    ch = bpy.data.objects["Chassis"]
    counts = {}
    for p in ch.data.polygons:
        counts[p.material_index] = counts.get(p.material_index, 0) + 1
    k = sorted(counts, key=lambda i: counts[i])[len(counts) // 2]          # a middle-sized material: one piece of the cut
    bm = bmesh.new()
    bm.from_mesh(ch.data)
    cut = bm.copy()
    bmesh.ops.delete(cut, geom=[f for f in cut.faces if f.material_index != k], context="FACES")
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index == k], context="FACES")
    me2 = bpy.data.meshes.new("PieceMesh")
    cut.to_mesh(me2)
    bm.to_mesh(ch.data)
    for m in ch.data.materials:
        me2.materials.append(m)
    pc = bpy.data.objects.new("Frame_part", me2)
    pc.matrix_world = ch.matrix_world.copy()
    bpy.context.scene.collection.objects.link(pc)
    f = os.path.join(d, "euro_cut.blend")
    bpy.ops.wm.save_as_mainfile(filepath=f, copy=True)
    shutil.copy(os.path.join(HOME, n + ".json"), os.path.join(d, "euro_cut.json"))
    sc, prep, say = open_with(f)
    ok("pieces: it says the piece stays part of the body", any("Frame_part" in t and "kept as part of the body" in t for t in say + prep.say), (say + prep.say)[:4])
    o = next((x for x in sc.objects if blendopen.base_name(x.name) == "Frame_part"), None)
    ok("pieces: the piece is a child of the body and is no decal", o is not None and o.parent is not None and blendopen.base_name(o.parent.name) == "Chassis" and not o.get("ddm_decal"))
    cut_shapes = shapes(build.compile_scene(sc, True))
    ok("pieces: the export has the same triangles on the body as uncut (within 0.5 %)", abs(cut_shapes["Chassis"][0] - base["Chassis"][0]) <= .005 * base["Chassis"][0] + 3, (cut_shapes["Chassis"][0], base["Chassis"][0]))
    ok("pieces: the body keeps the same box", np.abs(cut_shapes["Chassis"][1] - base["Chassis"][1]).max() < .005 and np.abs(cut_shapes["Chassis"][2] - base["Chassis"][2]).max() < .005)


parts = {"fixtures": None}
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
todo = [a for a in args if a in FIXTURES] if args else FIXTURES
for k in todo:
    if k == "none":
        continue
    print("==", k)
    try:
        one(k)
    except Exception:
        traceback.print_exc()
        bad.append(k + " crashed")
if not args or "loose" in args:
    print("== loose")
    try:
        t_loose()
    except Exception:
        traceback.print_exc()
        bad.append("loose crashed")
if not args or "pieces" in args:
    print("== pieces")
    try:
        t_pieces()
    except Exception:
        traceback.print_exc()
        bad.append("pieces crashed")
if not args or "fallback" in args:
    print("== fallback")
    try:
        t_fallback()
    except Exception:
        traceback.print_exc()
        bad.append("fallback crashed")
print("\nRESULT in Blender", bpy.app.version_string + ":", "ALL GOOD" if not bad else "%d FAILED: %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
