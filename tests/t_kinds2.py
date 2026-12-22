"""What t_kinds can't see: every new setting lands in the sheet, a moved track place moves the numbers, the new checks fire and keep quiet, every step draws for all four kinds,
a saved and reopened file exports the same, and a .blend opens directly.
blender -b --factory-startup --python-exit-code 1 -P tests/t_kinds2.py      (the kit 9 examples beside the project; the .blend files of the last part only if they are there)"""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy                                               # noqa: E402,E401
from mathutils import Vector                                   # noqa: E402

from dirt_digger_mod_maker import blendopen, build, check, importer, kit9, ops, panel, rules      # noqa: E402
from dirt_digger_mod_maker.model import Vehicle                # noqa: E402

PACKS = os.path.join(boot.KIT, "examples", "packs")
PROJECT = boot.HOME
bad, n_ok = [], 0


def ok(what, good, more=""):
    global n_ok
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)[:900]))
    if good:
        n_ok += 1
    else:
        bad.append(what)


def fresh():
    bpy.ops.wm.read_homefile(use_empty=True)
    sc = bpy.context.scene
    for o in list(sc.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    return sc


def opened(name):
    sc = fresh()
    importer.open_any(sc, os.path.join(PACKS, "example_%s.zip" % name))
    ops.refresh(sc)
    return sc


def sheet(sc):
    bpy.context.view_layer.update()
    return build.compile_scene(sc, meshes=False).sheet


def texts(sc, level="STOP"):
    return [p.text for p in check.run(sc) if p.level == level]


def says(sc, part, level="STOP"):
    return any(part in t for t in texts(sc, level))


def node(sc, name):
    return next(o for o in sc.objects if Vehicle(sc).tag(o) == name)


def leaves(p):
    for k in p.kids:
        if isinstance(k, panel.Leaf):
            yield k
        else:
            yield from leaves(k)


# ---------------------------------------------------------------- settings land in the sheet
def t_tracked():
    sc = opened("excavator")
    s = sc.ddm
    q0 = json.loads(s.source)
    q = sheet(sc)
    ok("excavator: unchanged numbers", q["tracks"] == q0["tracks"] and q["machine"] == q0["machine"], (q["tracks"], q["machine"]))
    s.trk_width, s.trk_pull_kn, s.trk_travel_kw, s.trk_kmh_high, s.trk_belly_c, s.trk_power, s.trk_rpm, s.trk_rollers = .7, 99, 41, 6.0, .5, 70000, 1900, "-0.5, 0, 0.5"
    q = sheet(sc)
    t, mt, e = q["tracks"], q["machine"]["tracks"], q["machine"]["engine"]
    ok("width in both blocks", t["width"] == .7 and mt["width"] == .7)
    ok("pull in both, in their units", t["tractive_n"] == 99000 and e["tractive_kn"] == 99, (t["tractive_n"], e))
    ok("travel power in both", t["power_w"] == 41000 and e["travel_kw"] == 41)
    ok("speeds in both", e["travel_kmh"] == t["speeds_kmh"] and e["travel_kmh"][1] == 6, (e, t))
    ok("belly only under machine", mt["belly"][2] == .5 and "belly" not in t)
    ok("engine", e["power"] == 70000 and e["governed_rpm"] == 1900)
    ok("rollers in both", t["roller_x"] == mt["roller_x"] == [-.5, 0, .5])
    front = [o for o in sc.objects if o.ddm.role == "TRACK" and o.ddm.track_end == "front"]
    was = sheet(sc)["tracks"]["xe"]
    for o in front:
        o.location.x += .2
    bpy.context.view_layer.update()
    q = sheet(sc)
    ok("moving the front places makes the track longer", abs(q["tracks"]["xe"] - was - .1) < .002 and q["machine"]["tracks"]["xe"] == q["tracks"]["xe"], (was, q["tracks"]["xe"]))
    for o in [o for o in sc.objects if o.ddm.role == "TRACK"]:
        o.location.y *= 1.1
    bpy.context.view_layer.update()
    ok("moving them apart widens the middle", sheet(sc)["tracks"]["yc"] > q["tracks"]["yc"])
    h = node(sc, "PIN_Swing")
    ok("the turret turns all round by a motor", h.ddm.all_round and h.ddm.motor and "limits_deg" not in sheet(sc)["pins"]["PIN_Swing"])
    h.ddm.motor_lever, h.ddm.motor_speed, h.ddm.motor_nm, h.ddm.motor_flow = "swing", 33, 12345, .002
    m = sheet(sc)["pins"]["PIN_Swing"]["motor"]
    ok("motor numbers", m["deg_per_s"] == 33 and m["torque_nm"] == 12345 and m["flow_m3s"] == .002, m)
    h.ddm.all_round, h.ddm.lo, h.ddm.hi = False, -90, 90
    h.ddm.motor = False
    p = sheet(sc)["pins"]["PIN_Swing"]
    ok("limits and no motor", p["limits_deg"] == [-90, 90] and "motor" not in p, p)
    ram = Vehicle(sc).role("RAM_A")[0]
    ram.ddm.lever_own = "stick"
    ok("a lever name of its own", "stick" in [c["lever"] for c in sheet(sc)["cylinders"].values()])
    s.controls = "miniexcavator"
    ok("controls", sheet(sc)["controls"] == "miniexcavator")
    s.levers.clear()
    d = s.levers.add()
    d.name, d.plus, d.minus, d.pad, d.invert, d.mode, d.label = "blade", "O", "U", "left_x", True, "press", "Blade"
    ok("lever keys, stick, invert, mode, label", sheet(sc)["levers"]["blade"] == {"keys": ["O", "U"], "pad": "left_x", "invert": True, "mode": "press", "label": "Blade"}, sheet(sc)["levers"])
    d.pad = "none"
    ok("pad none", sheet(sc)["levers"]["blade"]["pad"] == "none")


def t_wheels_and_places():
    sc = opened("pickup")
    s = sc.ddm
    w = Vehicle(sc).wheels()[0]
    w.ddm.duals, w.ddm.axle_name, w.ddm.rock = True, "middle", 7
    name = next(x for x in sheet(sc)["wheels"] if x["mesh"] == Vehicle(sc).tag(w))
    ok("twin tyres, own axle name, tilting", name["duals"] is True and name["axle"] == "middle" and name["oscillate_deg"] == 7, name)
    lamp = Vehicle(sc).role("LAMP")[0]
    lamp.ddm.group = "flood"
    ok("a lamp group", any(l.get("group") == "flood" for l in sheet(sc)["lamps"]))
    from dirt_digger_mod_maker import rig
    frame = Vehicle(sc).frame
    f = rig.handle(sc, "FIFTH", "FIFTH_Plate", (-1, 0, 1.2), frame)
    f.ddm.fifth_pitch, f.ddm.fifth_roll = 12, 4
    ok("a fifth wheel", sheet(sc)["fifth_wheel"] == {"node": "FIFTH_Plate", "pitch_deg": 12, "roll_deg": 4}, sheet(sc).get("fifth_wheel"))
    st = rig.handle(sc, "STATION", "STN_Panel", (0, 1.2, 1), frame)
    st.ddm.radius_m, st.ddm.station_label, st.ddm.station_rows = 1.2, "Panel", "flood_on"
    a = s.actions.add()
    a.name, a.type, a.group, a.label = "flood_on", "lights", "flood", "Flood lights"
    a = s.actions.add()
    a.name, a.type, a.capacity_l = "tank", "water", 2000
    a.spray = rig.handle(sc, "SPRAY", "SPRAY_Bar", (-2, 0, 1), frame)
    q = sheet(sc)
    ok("actions", q["actions"]["flood_on"] == {"type": "lights", "group": "flood", "label": "Flood lights"} and q["actions"]["tank"] == {"type": "water", "capacity_l": 2000, "spray": "SPRAY_Bar"}, q.get("actions"))
    ok("a station", q["stations"] == [{"node": "STN_Panel", "radius_m": 1.2, "label": "Panel", "rows": ["flood_on"]}], q.get("stations"))
    ok("the game would take it", not [t for t in texts(sc) if "Action" in t or "station" in t or "lamp" in t.lower()], texts(sc))
    a = s.actions.add()
    a.name, a.type = "open_all", "sequence"
    e = a.steps.add()
    e.lever, e.to, e.seconds = "tip", "-", 4
    ok("sequence steps", sheet(sc)["actions"]["open_all"]["steps"] == [{"lever": "tip", "to": "-", "seconds": 4}])
    ok("a step's lever must exist", says(sc, "has no lever \"tip\""))
    e.lever = "nothing"
    a.type = "fuel"
    ok("the other kind's fields go", "steps" not in sheet(sc)["actions"]["open_all"])


def t_semi():
    sc = opened("tipper_semi")
    h = Vehicle(sc).one("HITCH")
    ok("a kingpin stays a kingpin", h.ddm.hitch == "kingpin" and sheet(sc)["hitch"]["type"] == "kingpin")
    ok("a kingpin height is no complaint", not says(sc, "The coupling is", "WARN"))


def t_attachment():
    sc = opened("ctl_bucket")
    s = sc.ddm
    ok("attachment: nothing red", not texts(sc), texts(sc))
    s.fits, s.fits_version, s.tool_width, s.tool_heap, s.tool_teeth, s.tool_kind = "my_digger", 3, 2.0, .5, 4, "forks"
    s.tool_cavity[0].x = .5
    s.tool_has_tip, s.tool_tip_x = True, .9
    p = build.compile_scene(sc, meshes=False)
    q, man = p.sheet, p.manifest
    ok("fits, tool numbers", q["fits"] == "my_digger" and q["tool"]["width"] == 2 and q["tool"]["heap"] == .5 and q["tool"]["teeth"] == 4 and q["tool"]["kind"] == "forks", q["tool"])
    ok("profile and tips", q["tool"]["cavity_xz"][0][0] == .5 and q["tool"]["tooth_tip_xz"][0] == .9, q["tool"])
    ok("the manifest", man["types"] == ["attachment"] and {"id": "my_digger", "version": 3} in man["needs"], man)
    ok("no machine things", "fuel_tank_l" not in q and "seat" not in q and "sound" not in q and "wheels" not in q, sorted(q))


# ---------------------------------------------------------------- the checks fire, and keep quiet
def t_checks():
    for name in ("excavator", "ctl_digger", "ctl_bucket", "semi_tractor", "tipper_semi", "light_tower", "water_trailer", "fuel_trailer"):
        sc = opened(name)
        ok("%s: nothing red" % name, not texts(sc), texts(sc))
    sc = opened("excavator")
    ok("tracked: no wheel complaints", not any(w in t for t in texts(sc) + texts(sc, "WARN") for w in ("wheel", "Wheel", "spring", "axle")), texts(sc, "WARN"))
    bpy.data.objects.remove([o for o in sc.objects if o.ddm.role == "TRACK"][0], do_unlink=True)
    ok("a missing track place", says(sc, "four track places"))
    sc.ddm.trk_width = 2.0
    ok("shoes too wide", says(sc, "track shoes"))
    sc = opened("ctl_bucket")
    sc.ddm.fits, sc.ddm.tool_kind = "", "NONE"
    ok("attachment without machine and tool", says(sc, "which machine") and says(sc, "what tool"))
    for o in [o for o in sc.objects if o.ddm.role == "COUPLER"]:
        bpy.data.objects.remove(o, do_unlink=True)
    ok("attachment without coupler", says(sc, "needs its coupler"))
    ok("attachment: no wheel, seat or hitch complaints", not any(w in t for t in texts(sc) for w in ("wheel", "seat", "drawbar", "engine")), texts(sc))
    sc = opened("pickup")
    s = sc.ddm
    lamp = Vehicle(sc).role("LAMP")[0]
    lamp.ddm.group = "work"
    ok("a group without an action warns", says(sc, "no lights action", "WARN"))
    lamp.ddm.group = "Bad Name"
    ok("a bad group name", says(sc, "light group"))
    lamp.ddm.group = ""
    a = s.actions.add()
    a.name, a.type, a.pump_lpm = "Fuel!", "fuel", 1000
    ok("name and range", says(sc, "its name must") and says(sc, "the game takes 5 to 400"))
    a.name, a.pump_lpm = "fuel", 0
    b = s.actions.add()
    b.name, b.type = "fuel2", "fuel"
    ok("one fuel action", says(sc, "one fuel tank"))


def t_new_machine():
    sc = opened("excavator")
    sc.ddm.source = ""                                       # a machine of one's own has no sheet behind it
    s = sc.ddm
    s.kind = "trailer"
    s.kind = "tracked"
    q = sheet(sc)
    ok("a new tracked machine has all its blocks", q["tracks"]["width"] > 0 and q["tracks"]["front"] and q["machine"]["engine"]["power"] > 0 and q["machine"]["tracks"]["belly"] and q["shelf"] == "excavator", q.get("tracks"))
    ok("and no wheel numbers", not {"wheelbase", "suspension", "brake_nm"} & set(q["machine"]), sorted(q["machine"]))


# ---------------------------------------------------------------- the panel
def t_panels():
    shut = dict(panel.opened)
    try:
        for name, steps in (("pickup", None), ("tipper_semi", None), ("excavator", None), ("ctl_bucket", None)):
            sc = opened(name)
            s = sc.ddm
            for k in ("ddm_hinge", "ddm_rams", "ddm_move_more", "ddm_p_load", "ddm_p_seat", "ddm_p_lamp", "ddm_engine", "ddm_tracks", "ddm_track_engine", "ddm_weight", "ddm_springs", "ddm_axles"):
                panel.opened[k] = True
            moving = next((o for o in Vehicle(sc).parts() if o.ddm.role == "MOVING"), None)
            if moving:
                for o in bpy.context.view_layer.objects:
                    o.select_set(o is moving)
                bpy.context.view_layer.objects.active = moving
            check.run(sc)
            names = set()
            for step in ("START", "PARTS", "MOVE", "WHEELS", "ENGINE", "PLACES", "COLOURS", "PLAY", "OUT"):
                s.step = step
                b = panel.Book()
                b.k, b.f = 1.0, 13.0
                try:
                    for w in (200, 560):
                        b.items, b.cards = [], []
                        h = b.lay(panel.fill(bpy.context, "STEP"), 0, 0, w, 1.0, True, False)
                        out = [(q.x, q.w, q.text) for q in b.items if q.kind not in ("GAP", "LINE") and (q.x < -.5 or q.x + q.w > w + .5)]
                        ok("%s %s at %d" % (name, step, w), h > 0 and not out, out[:3])
                    L = list(leaves(panel.fill(bpy.context, "STEP")))
                    names |= {step + ":" + str(getattr(q, "name", "")) for q in L} | {step + ":" + str(getattr(q, "idname", "")) for q in L}
                except Exception as e:                        # noqa: BLE001
                    ok("%s %s draws" % (name, step), False, repr(e))
            if name == "excavator":
                ok("excavator: track settings, no wheel settings", "WHEELS:trk_width" in names and "ENGINE:trk_power" in names and "WHEELS:travel" not in names and "ENGINE:max_steer" not in names, sorted(n for n in names if n.startswith(("ENGINE", "WHEELS"))))
                ok("excavator: no playtest button", "PLAY:ddm.playtest" not in names)
                ok("excavator: the hinge has its switches", "MOVE:all_round" in names and "MOVE:motor" in names)
            if name == "ctl_bucket":
                ok("attachment: nothing of an engine", not {"ENGINE:power_kw", "ENGINE:trk_width", "ENGINE:max_steer", "WHEELS:travel", "PLAY:ddm.playtest"} & names)
    finally:
        panel.opened.clear()
        panel.opened.update(shut)


# ---------------------------------------------------------------- saved and opened again, old files, .blend directly
def t_saved():
    for name in ("excavator", "ctl_bucket", "ctl_digger", "light_tower"):
        sc = opened(name)
        a = sheet(sc)
        path = os.path.join(boot.OUT, "kinds_%s.blend" % name)
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        b = sheet(bpy.context.scene)
        ok("%s saved and opened again exports the same" % name, a == b, [k for k in set(a) | set(b) if a.get(k) != b.get(k)])
        bpy.context.scene.ddm.kit = 0                        # as a file from before these settings were
        kit9.migrate(bpy.context.scene)
        b = sheet(bpy.context.scene)
        ok("%s: the settings are taken from the sheet again" % name, a == b, [k for k in set(a) | set(b) if a.get(k) != b.get(k)])


def t_blend():
    for folder, pattern in (("tracked-excavator", "*_excavator.blend"), ("wheeled-excavator", "*_digging_bucket.blend")):
        found = sorted(glob.glob(os.path.join(PROJECT, folder, pattern)))
        if not found:
            print("  --    no %s in %s" % (pattern, folder))
            continue
        path = found[0]
        sc = fresh()
        try:
            blendopen.open_blend(sc, path)
        except importer.ModError as e:
            ok("%s opens" % os.path.basename(path), False, e)
            continue
        ops.refresh(sc)
        with open(path[:-6] + ".json", encoding="utf-8-sig") as f:
            q0 = json.load(f)
        ok("%s opens as %s" % (os.path.basename(path), q0["kind"]), sc.ddm.kind == q0["kind"])
        q = sheet(sc)
        ok("... nothing red", not texts(sc), texts(sc))
        for k in ("tracks", "coupler", "tool", "actions", "fits"):
            if k in q0:
                ok("... %s" % k, k in q and (q[k] == q0[k] or k in ("tracks", "tool") and set(q[k]) >= set(q0[k])), (q0[k], q.get(k)))
        p = build.export(sc, os.path.join(boot.OUT, "kinds_" + os.path.basename(path)[:-6] + ".zip"), png=False)
        good, words_ = boot.official(os.path.join(boot.OUT, "kinds_" + os.path.basename(path)[:-6] + ".zip"))
        ok("... the kit's checker passes it", good, words_)
    # without a spec sheet the names say what it is
    for kind, empties in (("tracked", ["TRACK_FrontL", "TRACK_FrontR", "TRACK_RearL", "TRACK_RearR", "SEAT"]), ("attachment", ["COUPLER_Plate", "EDGE_L", "EDGE_R"])):
        sc = fresh()
        me = bpy.data.meshes.new("Body")
        me.from_pydata([(x, y, z) for x in (-1, 1) for y in (-.5, .5) for z in (.4, 1.2)], [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
        sc.collection.objects.link(bpy.data.objects.new("Body", me))
        for n in empties:
            e = bpy.data.objects.new(n, None)
            sc.collection.objects.link(e)
            e.location = Vector(((.8 if "Front" in n or "EDGE" in n else -.8), (.4 if n.endswith("L") else -.4), .4))
        path = os.path.join(boot.OUT, "plain_%s.blend" % kind)
        bpy.ops.wm.save_as_mainfile(filepath=path)
        sc = fresh()
        try:
            blendopen.open_blend(sc, path, "+x")
            ops.refresh(sc)
            q = sheet(sc)
            ok("a .blend without a sheet: %s" % kind, sc.ddm.kind == kind and q["kind"] == kind, sc.ddm.kind)
            ok("... its places are in the sheet", bool(q.get("tracks", {}).get("front")) if kind == "tracked" else bool(q.get("coupler", {}).get("plate")) and len(q["tool"]["edge"]) == 2, q.get("tracks") or q.get("coupler"))
        except (importer.ModError, ValueError) as e:
            ok("a .blend without a sheet: %s" % kind, False, e)


for f in (t_tracked, t_wheels_and_places, t_semi, t_attachment, t_checks, t_new_machine, t_panels, t_saved, t_blend):
    print("== " + f.__name__)
    f()
print("RESULT in Blender %s: %s" % (bpy.app.version_string, "ALL GOOD (%d)" % n_ok if not bad else "%d FAILED of %d" % (len(bad), n_ok + len(bad))))
if bad:
    sys.exit(1)
