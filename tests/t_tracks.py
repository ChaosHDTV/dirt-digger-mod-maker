"""Moving tracks, beds on tracked machines and upper bodies that turn (game 0.5.11).
blender -b --factory-startup --python-exit-code 1 -P tests/t_tracks.py      DDM_PACKS: folders with packs whose tracks run in the game (optional)"""
import glob
import json
import math
import os
import struct
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy, numpy as np                                  # noqa: E402,E401
from mathutils import Vector                                   # noqa: E402
from dirt_digger_mod_maker import belt, build, check, kit9, moving, ops, rig, rules, templates    # noqa: E402
from dirt_digger_mod_maker.model import Vehicle, up            # noqa: E402

bad, n_ok = [], 0


def ok(what, good, more=""):
    global n_ok
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)[:900]))
    if good:
        n_ok += 1
    else:
        bad.append(what)


def scene(name="T"):
    sc = bpy.data.scenes.new(name)
    bpy.context.window.scene = sc
    return sc


def words(sc, level=None):
    return [p.text for p in check.run(sc) if level is None or p.level == level]


def near(a, b, e=1e-3):
    return abs(a - b) <= e


def parts_of(path):
    """(sheet, {node: (translation, its mesh's points)}) of a pack."""
    with zipfile.ZipFile(path) as z:
        s = json.loads(z.read(next(n for n in z.namelist() if n.startswith("machines/"))))
        g = z.read(s["mesh"])
    n = struct.unpack("<I", g[12:16])[0]
    j, raw = json.loads(g[20:20 + n]), g[28 + n:]
    out = {}
    for q in j["nodes"]:
        P = []
        for p in j["meshes"][q["mesh"]]["primitives"] if "mesh" in q else ():
            a = j["accessors"][p["attributes"]["POSITION"]]
            b = j["bufferViews"][a["bufferView"]]
            P.append(np.frombuffer(raw, "f4", a["count"] * 3, b.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, 3))
        out[q["name"]] = (q.get("translation", [0, 0, 0]), np.concatenate(P) if P else None)
    return s, out


print("-- the way round")
xe, r = 1.4, .4
L = 4 * xe + 2 * math.pi * r
A = [belt.spot(xe, r, L * i / 5000) for i in range(5000)]
step = [math.hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(A, A[1:] + A[:1])]
ok("evenly laid, no jumps", max(step) < L / 5000 * 1.01 and min(step) > L / 5000 * .98, (min(step), max(step), L / 5000))
ok("on the ground below, two radii up on top", near(min(a[1] for a in A), 0) and near(max(a[1] for a in A), 2 * r) and near(max(a[0] for a in A), xe + r))
ok("the inner side always looks inward", all((x - max(-xe, min(xe, x))) * math.sin(a) + (z - r) * math.cos(a) < 0 for x, z, a in A))
ok("on the ground it runs backwards while the machine goes forward", belt.spot(xe, r, .2)[0] < belt.spot(xe, r, .1)[0])

print("-- the ready machines")
for kind, shared in (("DUMPER", 5), ("EXCAVATOR", 4), ("CTL", 5)):
    sc = scene(kind)
    templates.make(sc, kind)
    ops.refresh(sc)
    v, s = Vehicle(sc), sc.ddm
    ok(kind + ": nothing red or yellow", not words(sc, "STOP") + words(sc, "WARN"), words(sc, "STOP") + words(sc, "WARN"))
    ok(kind + ": at most 24 parts", len(v.parts()) <= rules.MAX_BODIES, len(v.parts()))
    ok(kind + ": a light link", 0 < belt.triangles(v, v.one("TRACKLINK")) <= rules.LINK_TRIS)
    out = os.path.join(boot.OUT, "tracks_%s.zip" % kind)
    build.export(sc, out, png=False)
    q, N = parts_of(out)
    t, B = q["tracks"], q["bodies"]
    ok(kind + ": the sheet names link and wheels", t.get("link_mesh") in N and 12 <= t["link_count"] <= 120 and len(t["sprocket"]) == len(t["idler"]) == 2 and len(t["rollers"]) == shared, t)
    ok(kind + ": all of them are drawn parts of the frame", all(B.get(n, {}).get("drawn") is True and B[n]["parent"] == next(k for k, b in B.items() if b["parent"] is None) for n in [t["link_mesh"]] + t["sprocket"] + t["idler"] + t["rollers"]))
    at, P = N[t["link_mesh"]]
    ok(kind + ": the link lies on the ground in the middle", max(map(abs, at)) < 1e-6 and near(P[:, 1].min(), 0) and near(P[:, 0].min(), -P[:, 0].max()) and near(P[:, 0].max() * 2, s.trk_width, .03), (at, P.min(0), P.max(0)))
    at, P = N[t["sprocket"][0]]
    c = (P.min(0) + P.max(0)) / 2
    ok(kind + ": the sprocket turns round its own middle", near(c[1], 0, .02) and near(c[2], 0, .02) and near(at[1], s.trk_re) and near(abs(at[2]), s.trk_xe), (at, c))
    ok(kind + ": the engine's power is there for the drive and for the shop", q["machine"]["engine"].get("power") == q["machine"]["engine"].get("power_w") == s.trk_power, q["machine"]["engine"])
    good, w = boot.official(out)
    ok(kind + ": the kit's checker passes it", good, w)
    o = belt.shown(sc)
    ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    n = sum(1 for i in bpy.context.evaluated_depsgraph_get().object_instances if i.is_instance and i.parent and i.parent.original is o)
    ok(kind + ": every link is seen in Blender", len(o.data.vertices) == 2 * t["link_count"] and n >= 2 * t["link_count"], n)
    ok(kind + ": the shown track isn't exported", not any("preview" in k.lower() for k in list(N) + list(B)))
    # running it
    w = v.role("TRACKWHEEL")[0]
    M0, p0 = [o.matrix_world.copy() for o in v.role("TRACKWHEEL")], np.array([x.co[:] for x in o.data.vertices])
    s.pose_roll = 10
    moving.pose(sc)
    bpy.context.view_layer.update()
    c0, c1 = belt.axle(w), None
    ok(kind + ": the slider runs links and wheels", np.abs(np.array([x.co[:] for x in o.data.vertices]) - p0).max() > .05 and all((a.to_3x3().inverted() @ b.matrix_world.to_3x3()).to_quaternion().angle > .05 for a, b in zip(M0, v.role("TRACKWHEEL"))))
    top = w.matrix_world.to_3x3() @ (M0[0].to_3x3().inverted() @ Vector((0, 0, 1)))
    ok(kind + ": the wheels turn forward", top.x > 0, top)
    moving.rest(sc)
    bpy.context.view_layer.update()
    ok(kind + ": and all goes back", max(abs(x - y) for a, b in zip(M0, v.role("TRACKWHEEL")) for p, q_ in zip(a, b.matrix_world) for x, y in zip(p, q_)) < 1e-5 and np.abs(np.array([x.co[:] for x in o.data.vertices]) - p0).max() < 1e-5)

print("-- the dumper")
sc = bpy.data.scenes["DUMPER"]
bpy.context.window.scene = sc
v = Vehicle(sc)
q, N = parts_of(os.path.join(boot.OUT, "tracks_DUMPER.zip"))
ok("the bed is in the sheet, with tip and tailgate", q["bed"]["body"] == "Bed" and q["bed"]["tip"]["lever"] == "tip" and q["bed"]["tailgate"]["body"] == "Tailgate", q.get("bed"))
top = belt.turntable(v)
P = q["pins"]["PIN_Swing"]
ok("the upper body turns all round on a motor", top is not None and "limits_deg" not in P and P["motor"]["lever"] == "swing" and P["motor"]["deg_per_s"] > 0, P)
ok("bed, seat and view turn along", all(top in up(o) for o in v.role("BED", "SEAT", "CAM")) and q["bodies"]["Bed"]["parent"] == q["pins"]["PIN_Swing"]["child"])
from dirt_digger_mod_maker import keys                         # noqa: E402
K = keys.for_scene(sc)[1]
ok("both have keys", K["tip"]["plus"] == "I" and K["swing"]["plus"] == "A", K)
for o in (v.role("BED")[0], top):
    o.ddm.pose = 100
moving.pose(sc)
ok("it tips and turns at once", all(near(abs(a), g, .6) for o, a in moving.angles(v).items() for r_, g in (("BED", 48), ("MOVING", 180)) if o.ddm.role == r_) and not moving.held(v), (moving.angles(v), moving.held(v)))
moving.rest(sc)

print("-- a machine of one's own")
sc = scene("OWN")


def box(name, x0, x1, y0, y1, z0, z1):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
    o = bpy.data.objects.new(name, me)
    sc.collection.objects.link(o)
    return o


def pick(*obs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[-1]


hull = box("Hull", -1.2, 1.2, -.6, .6, .3, .8)
belts = [box("Track L", -1.6, 1.6, .7, 1.1, 0, .7), box("Track R", -1.6, 1.6, -1.1, -.7, 0, .7)]
upper, cab, bed = box("Upper", -1.4, 1.5, -.9, .9, .9, 1.1), box("Cab", .7, 1.5, .1, .9, 1.1, 2.4), box("Skip", -1.6, .5, -.9, .9, 1.2, 1.9)
bpy.context.view_layer.update()
sc.ddm.active, sc.ddm.kind = True, "tracked"
pick(hull)
bpy.ops.ddm.mark(role="FRAME")
pick(*belts)
bpy.ops.ddm.mark(role="NONE")
bpy.ops.ddm.tracks_measure()
s = sc.ddm
ok("measured from the standing belts", near(s.trk_re, .35, .01) and near(s.trk_xe, 1.25, .01) and near(s.trk_yc, .9, .01) and near(s.trk_width, .4, .01), (s.trk_re, s.trk_xe, s.trk_yc, s.trk_width))
ok("the check says the belts stand still", any("stand still" in t for t in words(sc)), words(sc))
pick(upper)
ok("one button makes the upper body turn", bpy.ops.ddm.turntable() == {"FINISHED"} and belt.turntable(Vehicle(sc)) is upper)
pick(cab)
bpy.ops.ddm.mark(role="CAB")
pick(bed)
ok("a bed can be marked on a tracked machine", bpy.ops.ddm.mark(role="BED") == {"FINISHED"} and bed.ddm.role == "BED")
ok("cab and bed stand on the upper body by themselves", upper in up(cab) and bed.parent is upper, (cab.parent, bed.parent))
ok("a moving track with one button", bpy.ops.ddm.belt_make("EXEC_DEFAULT") == {"FINISHED"} and Vehicle(sc).one("TRACKLINK") is not None)
ok("the old belts are only hidden, not deleted", all(o.name in sc.objects and o.hide_render for o in belts) and not belt.standing(Vehicle(sc)))
check.fix(sc, "seat")
rig.guess_ram(sc, bed)
ops.refresh(sc)
v = Vehicle(sc)
if any("doesn't turn" in t for t in words(sc)):
    check.fix(sc, "viewturns")
ok("the driver's view turns along", upper in up(Vehicle(sc).one("CAM")))
ok("nothing red", not words(sc, "STOP"), words(sc, "STOP"))
out = os.path.join(boot.OUT, "tracks_own.zip")
build.export(sc, out, png=False)
q, N = parts_of(out)
ok("bed, link and turning body are exported", q["bed"]["body"] == "Skip" and q["tracks"]["link_mesh"] in q["bodies"] and q["bodies"]["Skip"]["parent"] == "Upper" and "Track_L" not in N, (q.get("bed"), q["tracks"], list(N)))
ok("the kit's checker passes it", boot.official(out)[0], boot.official(out)[1])

print("-- one's own link")
plate = box("My shoe", 3.0, 3.18, -.25, .15, .5, .56)
wheel = box("Small wheel", -.1, .1, .8, 1.0, .1, .3)
bpy.context.view_layer.update()
pick(plate)
ok("a piece becomes the link", bpy.ops.ddm.mark(role="TRACKLINK") == {"FINISHED"} and [o.name for o in Vehicle(sc).role("TRACKLINK")] == ["My shoe"])
pick(wheel)
bpy.ops.ddm.mark(role="TRACKWHEEL")
ok("a piece becomes a roller", wheel.ddm.role == "TRACKWHEEL" and wheel.ddm.track_job == "ROLLER" and (belt.axle(wheel) - Vector((0, .9, .2))).length < 1e-4, belt.axle(wheel))
build.export(sc, out, png=False)
q, N = parts_of(out)
P = N["My_shoe"][1]
ok("wherever it was modelled, it is exported lying in the middle", near(P[:, 1].min(), 0) and near(P[:, 1].max(), .06) and near(P[:, 0].max(), .2) and near(P[:, 2].max(), .09), (P.min(0), P.max(0)))
ok("the roller is in the sheet", "Small_wheel" in q["tracks"]["rollers"] and np.abs(np.array(N["Small_wheel"][0]) - (.9, .2, 0)).max() < 1e-3, N["Small_wheel"][0])
s.trk_links = 200
ok("too many links are refused", any("links on each side" in t for t in words(sc, "STOP")), words(sc))
check.fix(sc, "linkcount")
ok("and repaired", 12 <= belt.count(s) <= 120 and not any("links" in t for t in words(sc, "STOP") + words(sc, "WARN")), (belt.count(s), words(sc)))
bpy.ops.object.select_all(action="DESELECT")
import bmesh                                                   # noqa: E402
bm = bmesh.new()
bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=.1)
heavy = bpy.data.meshes.new("heavy")
bm.to_mesh(heavy)
bm.free()
light, plate.data = plate.data, heavy
ok("a link over 600 triangles is refused", any("600" in t for t in words(sc, "STOP")), words(sc))
plate.data = light
s.trk_pull_kn = 900
ok("more pull than the game gives is said", any("1.2 times" in t for t in words(sc)))
check.fix(sc, "trackpull")
ok("and set right", s.trk_pull_kn <= belt.most_pull(Vehicle(sc)))
for o in Vehicle(sc).role("TRACKLINK", "TRACKWHEEL"):
    o.ddm.role = "NONE"
    belt.aside(sc, [o])
ops.refresh(sc)
s.trk_shoe = False
q = build.compile_scene(sc).sheet
ok("no link: nothing about links in the sheet, and the game's shoes can be switched off", not {"link_mesh", "link_count", "sprocket"} & set(q["tracks"]) and q["tracks"]["default_shoe"] is False and belt.shown(sc) is None, q["tracks"])

print("-- saved and opened again")
sc = bpy.data.scenes["DUMPER"]
bpy.context.window.scene = sc
path = os.path.join(boot.OUT, "tracks.blend")
a = build.compile_scene(sc).sheet
bpy.ops.wm.save_as_mainfile(filepath=path)
bpy.ops.wm.open_mainfile(filepath=path)
b = build.compile_scene(bpy.data.scenes["DUMPER"]).sheet
ok("a saved file says the same", a == b)

print("-- packs whose tracks run in the game")
P = [z for p in filter(None, os.environ.get("DDM_PACKS", "").split(";")) for z in (sorted(glob.glob(os.path.join(p, "*.zip"))) if os.path.isdir(p) else [p])]
for path in P:
    a, A = parts_of(path)
    if a["kind"] != "tracked" or "link_mesh" not in a["tracks"]:
        continue
    sc = scene("P")
    from dirt_digger_mod_maker import importer
    importer.open_mod(sc, path)
    ops.refresh(sc)
    out = os.path.join(boot.OUT, "tracks_pack.zip")
    build.export(sc, out, png=False)
    b, B = parts_of(out)
    name = os.path.basename(path)[:-4]
    ok(name + ": the tracks of the sheet are the same", a["tracks"] == b["tracks"], (a["tracks"], b["tracks"]))
    ok(name + ": bed the same", a.get("bed") == b.get("bed"), (a.get("bed"), b.get("bed")))
    far = 0
    for n in [a["tracks"]["link_mesh"]] + a["tracks"]["sprocket"] + a["tracks"]["idler"] + a["tracks"]["rollers"]:
        far = max(far, np.abs(np.array(A[n][0]) - B[n][0]).max(), np.abs(A[n][1].min(0) - B[n][1].min(0)).max(), np.abs(A[n][1].max(0) - B[n][1].max(0)).max())
    ok(name + ": link and wheels lie where they lay", far < 1e-3, far)
print("\nRESULT in Blender", bpy.app.version_string + ":", "ALL GOOD (%d)" % n_ok if not bad else "%d FAILED of %d" % (len(bad), n_ok + len(bad)))
sys.exit(1 if bad else 0)
