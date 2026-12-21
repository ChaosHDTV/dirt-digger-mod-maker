"""Opening a .blend of a mod directly: round trips against the finished zips, a model with no spec sheet, clean-up and plain errors.
blender -b --factory-startup --python-exit-code 1 -P tests/t_blend.py -- [part ...]
Parts: plain (first: its names must be free)  round (project files against their zips)  nosheet  clean  errors   or one round trip by name: r:euro_8x4"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import json, traceback                                         # noqa: E402,E401
import boot, bpy                                               # noqa: E402,E401
from dirt_digger_mod_maker import blendopen, build, check, importer, moving   # noqa: E402
from dirt_digger_mod_maker.model import Vehicle, wheel_centre  # noqa: E402

bad = []
HOME = os.path.dirname(boot.ROOT)                              # the project folder (the .blend files lie here)
ROUND = ["euro_8x4", "holtvar_l18_flatbed", "torvak_a6_hauler", "goliath_equipment_trailer", "torvak_x8_flatbed", "holtvar_h840_semi", "holtvar_b22_dumper"]
HANDLES = ("SEAT", "CAM", "EXIT", "LAMP", "WINCH", "TIE", "HITCH", "JACK", "TOW", "COM", "LOAD", "OTHER")


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)))
    if not good:
        bad.append(what)


def diff(a, b, w=""):
    if isinstance(a, dict) and isinstance(b, dict):
        return [d for k in sorted(set(a) | set(b), key=str) for d in diff(a.get(k, "--"), b.get(k, "--"), w + "/" + str(k))]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in diff(x, y, w + "/%d" % i)]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) <= max(2e-3, 2e-3 * abs(a)):
        return []
    return [] if a == b else ["%s: %s -> %s" % (w, str(a)[:60], str(b)[:60])]


def sheet(f):
    q = importer.read_zip(f)[1][0]
    return dict(q, wheels=sorted(q["wheels"], key=lambda w: w["node"]), lamps=sorted(q.get("lamps", []), key=lambda w: w["node"]))


def pos(o):
    return [round(x, 4) for x in o.matrix_world.translation]


def nm(n):
    return re.sub(r"\.\d{3}$", "", n) if n else n


def snap(sc):
    """What a scene's vehicle is, as numbers: parts, wheels, hinges, cylinders and handles. (names without Blender's .001)"""
    bpy.context.view_layer.update()
    v = Vehicle(sc)
    out = {"parts": {}, "wheels": {}, "hinges": {}, "rams": {}, "handles": {}}
    for o in v.parts():
        out["parts"][nm(o.name)] = {"role": o.ddm.role, "at": pos(o), "up": nm(o.parent.name) if o.parent else None}
    for w in v.wheels():
        c = wheel_centre(w)
        out["wheels"][nm(w.name)] = {"r": w.ddm.radius, "w": w.ddm.width, "steer": w.ddm.steer, "drive": w.ddm.drive, "c": [round(x, 4) for x in c]}
    for h in v.role("HINGE"):
        out["hinges"][nm(h.name)] = {"on": nm(h.ddm.target.name) if h.ddm.target else None, "axis": h.ddm.axis, "lo": h.ddm.lo, "hi": h.ddm.hi, "start": h.ddm.start, "at": pos(h), "par": nm(h.parent.name) if h.parent else None}
    for a in v.role("RAM_A"):
        b = a.ddm.partner
        out["rams"][nm(a.name)] = {"b": nm(b.name) if b else None, "a_at": pos(a), "b_at": pos(b) if b else None, "bore": a.ddm.bore, "rod": a.ddm.rod, "stroke": a.ddm.stroke, "closed": a.ddm.closed,
                                   "on": [nm(a.parent.name) if a.parent else None, nm(b.parent.name) if b and b.parent else None]}
    for r in HANDLES:
        for o in v.role(r):
            out["handles"][nm(o.name)] = {"role": r, "at": pos(o), "par": nm(o.parent.name) if o.parent else None, "lamp": o.ddm.lamp if r == "LAMP" else "", "hitch": o.ddm.hitch if r == "HITCH" else ""}
    return out


def inside(a, b):
    """The parts of a that b has too: (a restricted to b's names, the names only a has)."""
    return {k: v for k, v in a.items() if k in b}, sorted(set(a) - set(b))


ROLE_OK = {("BED", "MOVING"), ("GATE", "NONE"), ("GATE", "MOVING"), ("BED", "NONE")}        # the zip got a bed section at pack time (load_beds.py): the .blend and its sheet beside it have none


def glb_nodes(data):
    r = importer.glb.Reader(data)
    W = importer.matrices(r)
    return {n.get("name"): (W[i], len(r.mesh(n["mesh"])) if n.get("mesh") is not None else None) for i, n in enumerate(r.nodes)}


def shipped(sc, name):
    """The scene as a zip: (path, "") or (None, why not). A vehicle the add-on's own check blocks can't be written, whichever way it was opened."""
    f = os.path.join(boot.OUT, name + ".zip")
    bpy.context.window.scene = sc
    try:
        r = bpy.ops.ddm.export(filepath=f, check_existing=False)
    except RuntimeError as e:
        return None, str(e)
    return (f, "") if r == {"FINISHED"} else (None, str(r))


def counts():
    return {k: len(getattr(bpy.data, k)) for k in ("meshes", "materials", "objects", "scenes", "images", "collections", "cameras", "lights", "node_groups", "actions", "worlds", "curves")}


def oracle(name, q):
    """The same .blend and sheet (q, as far as the .blend has its places) through the project's own pack_export.py in a Blender of its own: the zip a maker would get. (path or None)"""
    tool = os.path.join(HOME, "tools", "pack_export.py")
    man = os.path.join(HOME, "manifest_%s.json" % name)
    if not os.path.isfile(tool) or not os.path.isfile(man):
        return None
    d = tempfile.mkdtemp(prefix="ddm_oracle_")
    for f in (name + ".blend", "manifest_%s.json" % name):
        shutil.copy(os.path.join(HOME, f), d)
    json.dump(q, open(os.path.join(d, name + ".json"), "w"))
    out = os.path.join(d, "oracle.zip")
    r = subprocess.run([bpy.app.binary_path, "-b", "--factory-startup", os.path.join(d, name + ".blend"), "-P", tool, "--", "--sheet", os.path.join(d, name + ".json"),
                        "--manifest", os.path.join(d, "manifest_%s.json" % name), "--out", out, "--front", "+x"], capture_output=True, text=True, cwd=d)
    return out if os.path.isfile(out) else None


def compare(tag, A, B, strict=True):
    """Two scenes of one vehicle side by side. Returns the problems found."""
    sa, sb = snap(A), snap(B)
    out = []
    pa, extra = inside(sa["parts"], sb["parts"])
    if set(sb["parts"]) != set(sa["parts"]) and strict:
        out.append("body names: %s" % sorted(set(sb["parts"]) ^ set(sa["parts"])))
    d = diff(pa, {k: v for k, v in sb["parts"].items() if k in pa})
    out += ["parts " + x for x in d[:6]]
    for key in ("wheels", "hinges", "rams", "handles"):
        sub, extra = inside(sa[key], sb[key])
        if strict and set(sa[key]) != set(sb[key]):
            out.append("%s only on one side: %s" % (key, sorted(set(sa[key]) ^ set(sb[key]))))
        out += ["%s %s" % (key, x) for x in diff(sub, {k: v for k, v in sb[key].items() if k in sub})[:6]]
    return out


def round_trip(name):
    z, b = os.path.join(boot.MODS, name + ".zip"), os.path.join(HOME, name + ".blend")
    if not os.path.isfile(b) or not os.path.isfile(os.path.join(HOME, name + ".json")):
        print("  (not here: %s)" % name)
        return
    try:
        r = bpy.ops.ddm.open_blend(filepath=b)
    except RuntimeError as e:
        r = str(e)
    B = bpy.context.scene
    ok(name + ": the .blend opens", r == {"FINISHED"}, r)
    if r != {"FINISHED"}:
        return
    P = blendopen.prepare(b)
    ok(name + ": its front is found (+X)", P.front == "+x", P.front)
    # 1 the same .blend through the project's own exporter: everything must be the same
    o = oracle(name, P.sheet)
    if o is None:
        print("  (no pack_export.py here: the exact comparison is skipped)")
    else:
        zo = importer.read_zip(o)
        ga, gb = glb_nodes(next(iter(zo[2].values()))), glb_nodes(P.glb)
        far = [n for n in set(ga) | set(gb) if n not in ga or n not in gb or max(abs(ga[n][0][i][j] - gb[n][0][i][j]) for i in range(3) for j in range(4)) > .002 or ga[n][1] != gb[n][1]]
        ok(name + ": the model has the same %d nodes, in the same places (2 mm), with the same shapes" % len(ga), not far, far[:5])
        same = next(iter(zo[2].values())) == P.glb
        print("        (glb bytes: %s, %d against %d)" % ("identical" if same else "not identical, 90-degree turns done in two steps round off in the last digit", len(P.glb), len(next(iter(zo[2].values())))))
        bpy.ops.ddm.open_mod(filepath=o)
        O = bpy.context.scene
        d = compare(name, O, B)
        ok(name + ": scene the same as opening the exporter's zip (parts, wheels, pins, cylinders, handles)", not d, d[:8])
        (fo, wo), (fb, wb) = shipped(O, "rt_o_" + name), shipped(B, "rt_b_" + name)
        ok(name + ": both export, or both are held back for the same reason by the add-on's check" + (" (%s)" % wb if wb else ""), (bool(fo) and bool(fb)) or wo == wb, (wo, wb))
        if fo and fb:
            d = diff(sheet(fo), sheet(fb))
            ok(name + ": the sheet written again equals what the exporter's zip gives written again", not d, d[:8])
            d = diff(sheet(o), sheet(fb))
            print("        (against the exporter zip's own sheet, the add-on's tidy-up of details: %s)" % ("; ".join(d[:4]) or "no difference"))
        shutil.rmtree(os.path.dirname(o), ignore_errors=True)
    # 2 against the finished zip of the project (made later, with pack-time steps the .blend does not have)
    if os.path.isfile(z):
        bpy.ops.ddm.open_mod(filepath=z)
        A = bpy.context.scene
        za, zb = glb_nodes(next(iter(importer.read_zip(z)[2].values()))), glb_nodes(P.glb)
        both = sorted(set(za) & set(zb))
        far = [n for n in both if max(abs(za[n][0][i][j] - zb[n][0][i][j]) for i in range(3) for j in range(4)) > .002]
        pack = sorted(set(za) - set(zb))
        print("        (%d of %d nodes of the finished zip are in the same place as in the .blend)" % (len(both) - len(far), len(both)))
        if far:
            print("        (moved since the zip was packed: %s)" % ", ".join(far[:8]))
        if pack:
            print("        (only in the finished zip, made at pack time: %s)" % ", ".join(pack[:8]))
        d = compare(name, A, B, strict=False)
        print("        (against the finished zip: %s)" % ("; ".join(d[:5]) or "no difference"))
        if not set(snap(B)["parts"]) <= set(snap(A)["parts"]):
            print("        (bodies of the .blend that the finished zip no longer has: %s)" % ", ".join(sorted(set(snap(B)["parts"]) - set(snap(A)["parts"]))))
    else:
        print("  (not here: %s.zip)" % name)


def t_plain():
    """A tiny tipper made here from cubes and empties (a truck made of nothing but names), saved to a .blend, then opened. Front along -Y, the kit's way.
    Runs on its own: the names must be free in this file when the model is made."""
    d = tempfile.mkdtemp(prefix="ddm_blend_")
    p = os.path.join(d, "plain.blend")
    sc = bpy.data.scenes.new("Plain")
    bpy.context.window.scene = sc

    def cube(n, lo, hi):
        m = bpy.data.meshes.new(n)
        x, y, z = [(lo[i], hi[i]) for i in range(3)]
        m.from_pydata([(a, b, c) for a in x for b in y for c in z], [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
        o = bpy.data.objects.new(n, m)
        sc.collection.objects.link(o)
        return o

    def pt(n, at, parent=None):
        e = bpy.data.objects.new(n, None)
        sc.collection.objects.link(e)
        e.location = at
        if parent is not None:
            e.parent = parent
            e.matrix_parent_inverse = parent.matrix_world.inverted()
        return e
    fr = cube("Frame", (-1, -3.5, .5), (1, 1.5, 1.0))
    cab = cube("Cab", (-1, -1.5, 1.0), (1, 1.5, 2.4))
    cab.parent = fr
    bed = cube("Bed", (-1.2, 1.6, 1.0), (1.2, 4.5, 1.9))
    for i, (x, y) in enumerate(((.95, -2.4), (-.95, -2.4), (.95, 2.6), (-.95, 2.6))):
        cube("Tyre%d" % i, (x - .15, y - .5, 0), (x + .15, y + .5, 1.0))
        pt("WHL_%d" % i, (x, y, .5))
    pt("PIN_Bed", (0, 4.4, 1.0), fr)
    pt("CYL_Hoist_A", (0, 2.4, .8), fr)
    pt("CYL_Hoist_B", (0, 3.2, 1.2), bed)
    pt("SEAT", (.5, -2.2, 1.5), fr)
    pt("CAM_Cab", (.5, -2.1, 2.2), fr)
    pt("EXIT_L", (1.6, -2.2, .1), fr)
    cube("UCX_Frame_01", (-1, -3.5, .5), (1, 1.5, 1.0))
    bpy.data.libraries.write(p, {sc}, fake_user=True)
    bpy.context.window.scene = next(x for x in bpy.data.scenes if x is not sc)
    for o in list(sc.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.scenes.remove(sc)
    r = bpy.ops.ddm.open_blend(filepath=p)
    S = bpy.context.scene
    ok("plain: a truck made of cubes and names opens", r == {"FINISHED"}, r)
    if r == {"FINISHED"}:
        v = Vehicle(S)
        P = blendopen.prepare(p)
        ok("plain: the front (-Y) is found from the seat", P.front == "-y", (P.front, P.info))
        ok("plain: frame, four wheels, a tipping bed with its cylinder", v.frame is not None and nm(v.frame.name) == "Frame" and len(v.wheels()) == 4 and v.one("BED") is not None and len(v.role("RAM_A")) == 1, [o.name for o in v.parts()])
        ok("plain: the front axle steers", sum(1 for w in v.wheels() if w.ddm.steer) == 2, [(w.name, w.ddm.steer) for w in v.wheels()])
        ok("plain: it uses the UCX_ shape it was given", v.frame.ddm.collision == "MANUAL", v.frame.ddm.collision)
        ok("plain: nothing red", not [p_.text for p_ in check.run(S) if p_.level == "STOP"], [p_.text for p_ in check.run(S) if p_.level == "STOP"])
    shutil.rmtree(d, ignore_errors=True)


def t_round():
    for n in ROUND:
        round_trip(n)


def one_by_one():
    return {"r:" + n: (lambda n=n: round_trip(n)) for n in ROUND + [x[:-5] for x in sorted(os.listdir(HOME)) if x.endswith(".blend") and x[:-5] not in ROUND]}


def stray(src, name, keep_json=False):
    """A copy of a .blend alone in a temp folder (its json only if asked)."""
    d = tempfile.mkdtemp(prefix="ddm_blend_")
    shutil.copy(os.path.join(HOME, src + ".blend"), os.path.join(d, name + ".blend"))
    if keep_json:
        shutil.copy(os.path.join(HOME, src + ".json"), os.path.join(d, name + ".json"))
    return d


SENTENCE = "No spec sheet found next to the .blend: mass, springs, engine and hydraulics were worked out from the model. Put %s.json next to it for the exact numbers."


def t_nosheet():
    for src, name in (("euro_8x4", "my_tipper"), ("holtvar_l18_flatbed", "my_flatbed"), ("torvak_a6_hauler", "my_hauler")):
        if not os.path.isfile(os.path.join(HOME, src + ".blend")):
            print("  (not here: %s)" % src)
            continue
        d = stray(src, name)
        b = os.path.join(d, name + ".blend")
        ref = bpy.ops.ddm.open_blend(filepath=os.path.join(HOME, src + ".blend"))        # the same model with its sheet
        S = bpy.context.scene
        try:
            r = bpy.ops.ddm.open_blend(filepath=b)
        except RuntimeError as e:
            r = str(e)
        sc = bpy.context.scene
        ok(name + ": opens with no sheet", r == {"FINISHED"} and sc is not S, r)
        if r != {"FINISHED"}:
            continue
        P = blendopen.prepare(b)
        ok(name + ": says plainly that the numbers were worked out", SENTENCE % name in P.info, P.info)
        v = Vehicle(sc)
        pr = check.run(sc)
        stops = [p.text for p in pr if p.level == "STOP"]
        ok(name + ": a vehicle with a frame and wheels", v.frame is not None and len(v.wheels()) >= 4, (v.frame, len(v.wheels())))
        ok(name + ": nothing red in the check", not stops, stops)
        a, c = snap(S), snap(sc)
        for key in ("parts", "wheels", "hinges", "rams"):
            ok(name + ": the same %s as with the sheet (%d)" % (key, len(a[key])), set(a[key]) == set(c[key]), sorted(set(a[key]) ^ set(c[key])))
        extra = {"Weight_centre", "BED_Load"}
        ok(name + ": the same places as with the sheet (%d)" % len(a["handles"]), set(a["handles"]) - extra == set(c["handles"]) - extra, sorted(set(a["handles"]) ^ set(c["handles"])))
        d2 = diff({k: v["at"] for k, v in a["parts"].items()}, {k: v["at"] for k, v in c["parts"].items()})
        ok(name + ": the parts stand where they do with the sheet", not d2, d2[:4])
        d2 = diff({k: (v["c"], v["steer"]) for k, v in a["wheels"].items()}, {k: (v["c"], v["steer"]) for k, v in c["wheels"].items()})
        ok(name + ": the wheels sit where they do and the front steers", not d2, d2[:4])
        d2 = diff({k: (v["axis"], v["lo"], v["hi"]) for k, v in a["hinges"].items() if "Ramp" not in k}, {k: (v["axis"], v["lo"], v["hi"]) for k, v in c["hinges"].items() if "Ramp" not in k})
        print("        (pins against the sheet: %s)" % ("; ".join(d2[:4]) or "the same"))
        ok(name + ": the pins turn about the same axes", all(a["hinges"][k]["axis"] == c["hinges"][k]["axis"] for k in a["hinges"] if k in c["hinges"] and "Ramp" not in k), d2[:4])
        shutil.rmtree(d, ignore_errors=True)


def t_clean():
    b = os.path.join(HOME, "euro_8x4.blend")
    if not os.path.isfile(b):
        print("  (not here: euro_8x4.blend)")
        return
    for keep in (True, False):
        what = "sheet" if keep else "no sheet"
        d = stray("euro_8x4", "again", keep)
        p = os.path.join(d, "again.blend")
        mt, size = os.path.getmtime(p), os.path.getsize(p)
        was, ids = counts(), {k: {i.name for i in getattr(bpy.data, k)} for k in ("meshes", "materials", "images", "objects", "scenes", "collections", "cameras", "lights", "worlds", "node_groups")}
        sel = [o.name for o in bpy.context.scene.objects if o.select_get()]
        blendopen.prepare(p)
        ok("reading it leaves no datablock behind (%s)" % what, counts() == was, {k: (was[k], counts()[k]) for k in was if was[k] != counts()[k]})
        ok("and the file's own selection and scene are as they were (%s)" % what, sel == [o.name for o in bpy.context.scene.objects if o.select_get()] and bpy.context.scene.name in ids["scenes"], sel)
        cur = bpy.context.scene
        bpy.ops.ddm.open_blend(filepath=p)
        sc = bpy.context.scene
        ok("the current scene was not replaced (%s)" % what, sc is not cur and cur.name in bpy.data.scenes)
        ok("only one scene came in", len(bpy.data.scenes) == was["scenes"] + 1, (was["scenes"], len(bpy.data.scenes)))
        ok("the source .blend is untouched (%s)" % what, os.path.getmtime(p) == mt and os.path.getsize(p) == size)
        ok("no .blend1 or other file next to it", sorted(os.listdir(d)) == sorted(["again.blend"] + (["again.json"] if keep else [])), os.listdir(d))
        for o in list(sc.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        bpy.context.window.scene = cur
        bpy.data.scenes.remove(sc)
        for k in ("meshes", "materials", "images"):
            for i in list(getattr(bpy.data, k)):
                if i.users == 0 and i.name not in ids[k]:
                    getattr(bpy.data, k).remove(i)
        end = counts()
        ok("opening and closing the vehicle again leaves nothing (%s)" % what, end == was, {k: (was[k], end[k]) for k in was if was[k] != end[k]})
        shutil.rmtree(d, ignore_errors=True)


def t_errors():
    d = tempfile.mkdtemp(prefix="ddm_blend_")
    n0, c0 = len(bpy.data.scenes), counts()
    cases = []
    p = os.path.join(d, "junk.blend")
    open(p, "wb").write(b"hello, this is not a blend file at all" * 8)
    cases.append(("a text file named .blend", p, "can't be read"))
    p2 = os.path.join(d, "empty.blend")
    open(p2, "wb").write(b"")
    cases.append(("an empty file", p2, "can't be read"))
    cases.append(("a missing file", os.path.join(d, "none.blend"), "isn't there"))
    b = os.path.join(HOME, "euro_8x4.blend")
    if os.path.isfile(b):
        data = open(b, "rb").read()
        p3 = os.path.join(d, "cut.blend")
        open(p3, "wb").write(data[:len(data) // 3])
        cases.append(("a cut .blend", p3, "can't be read"))
    # a .blend with a sheet whose main body is not in it, and a .blend with nothing in it
    bpy.ops.wm.read_factory_settings(use_empty=True) if False else None
    for what, path, word in cases:
        try:
            r = bpy.ops.ddm.open_blend(filepath=path)
        except RuntimeError as e:
            r = str(e)
        ok("refuses %s politely" % what, r != {"FINISHED"} and word in str(r) and "Traceback" not in str(r), r)
    if os.path.isfile(b):
        shutil.copy(b, os.path.join(d, "wrong.blend"))
        json.dump({"id": "wrongone", "kind": "wheeled", "bodies": {"Nothing": {"parent": None, "mass_kg": 100}}}, open(os.path.join(d, "wrong.json"), "w"))
        try:
            r = bpy.ops.ddm.open_blend(filepath=os.path.join(d, "wrong.blend"))
        except RuntimeError as e:
            r = str(e)
        ok("a sheet whose main body isn't in the .blend is refused", r != {"FINISHED"} and "main body" in str(r), r)
        json.dump({"id": "wrongone", "kind": "tracked", "bodies": {"Chassis": {"parent": None, "mass_kg": 100}}}, open(os.path.join(d, "wrong.json"), "w"))
        try:
            r = bpy.ops.ddm.open_blend(filepath=os.path.join(d, "wrong.blend"))
        except RuntimeError as e:
            r = str(e)
        ok("a tracked machine is refused like in a zip", r != {"FINISHED"} and "tracked" in str(r) and "trucks, tractors and trailers" in str(r), r)
    for what, meshes, empties, word in (("a .blend with nothing in it", [], [], "no model"), ("a model with no wheel places", ["ErrBox"], ["PIN_ErrBox"], "no wheels"), ("a machine with tracks", ["ErrBox"], ["TRACK_F", "WHL_1"], "tracked")):
        sc = bpy.data.scenes.new("ErrScene")
        for n in meshes:
            me = bpy.data.meshes.new(n)
            me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], [], [(0, 1, 2), (0, 1, 3), (1, 2, 3), (0, 2, 3)])
            sc.collection.objects.link(bpy.data.objects.new(n, me))
        for n in empties:
            sc.collection.objects.link(bpy.data.objects.new(n, None))
        q = os.path.join(d, "err_%d.blend" % len(what))
        bpy.data.libraries.write(q, {sc}, fake_user=True)
        for o in list(sc.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.scenes.remove(sc)
        for m in list(bpy.data.meshes):
            if m.users == 0 and m.name.startswith("ErrBox"):
                bpy.data.meshes.remove(m)
        try:
            r = bpy.ops.ddm.open_blend(filepath=q)
        except RuntimeError as e:
            r = str(e)
        ok("refuses %s politely" % what, r != {"FINISHED"} and word in str(r) and "Traceback" not in str(r), r)
    ok("and leaves no scenes or datablocks behind", len(bpy.data.scenes) == n0 and counts() == c0, (n0, len(bpy.data.scenes), {k: (c0[k], counts()[k]) for k in c0 if c0[k] != counts()[k]}))
    shutil.rmtree(d, ignore_errors=True)


parts = {k[2:]: f for k, f in list(globals().items()) if k.startswith("t_")}
parts.update(one_by_one())
for k in (sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []) or list(k for k in parts if not k.startswith("r:")):
    print("==", k)
    try:
        parts[k]()
    except Exception:
        traceback.print_exc()
        bad.append(k + " crashed")
print("\nRESULT in Blender", bpy.app.version_string + ":", "ALL GOOD" if not bad else "%d FAILED: %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
