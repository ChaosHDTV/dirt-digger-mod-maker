"""Functions, work stations, coupler, tracks and tool buttons, and every page drawn:  blender -b --factory-startup --python-exit-code 1 -P tests/t_functions.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy                                              # noqa: E402,E401
from dirt_digger_mod_maker import build, check, importer, pages, panel, view   # noqa: E402
from dirt_digger_mod_maker.model import Vehicle               # noqa: E402

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)[:900]))
    if not good:
        bad.append(what)


def made(kind, **k):
    bpy.ops.ddm.template(kind=kind, **k)
    return bpy.context.scene


def sheet(sc):
    bpy.context.view_layer.update()
    return build.compile_scene(sc, meshes=False).sheet


def red(sc):
    return [p.text for p in check.run(sc) if p.level == "STOP"]


def cancelled(f, **k):
    try:
        return f(**k) != {"FINISHED"}
    except RuntimeError:
        return True


def select(*obs):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in obs:
        o.hide_set(False)
        o.select_set(True)
        bpy.context.view_layer.objects.active = o


# ---------------------------------------------------------------- functions and stations
sc = made("EXCAVATOR")
s = sc.ddm
for t in ("lights", "sequence", "fuel", "water", "service"):
    ok("add " + t, bpy.ops.ddm.action_add(type=t) == {"FINISHED"})
ok("one fuel tank, one water tank", cancelled(bpy.ops.ddm.action_add, type="fuel") and cancelled(bpy.ops.ddm.action_add, type="water"))
q = sheet(sc)
a = q.get("actions", {})
ok("all five in the sheet, nothing red", len(a) == 5 and not red(sc), (a, red(sc)))
ok("lights got the work lamp", a["lights"]["group"] == "flood" and [l for l in q["lamps"] if l.get("group") == "flood"], a["lights"])
ok("tanks have sensible numbers", a["refuel"]["capacity_l"] == 1000 and a["water"]["capacity_l"] == 2000 and a["water"]["spray"].startswith("SPRAY_"), a)
ok("the sequence has a step", len(a["sequence"]["steps"]) == 1 and a["sequence"]["steps"][0]["to"] == "+", a["sequence"])
lamp = next(o for o in Vehicle(sc).role("LAMP") if o.ddm.lamp == "head")
select(lamp)
ok("put a selected lamp in the group", bpy.ops.ddm.group_lamps(index=0) == {"FINISHED"} and lamp.ddm.group == "flood")
ok("another step", bpy.ops.ddm.step_add(index=1) == {"FINISHED"} and len(s.actions[1].steps) == 2)
s.actions[1].steps[0].lever, s.actions[1].steps[1].lever = "boom", "stick"
s.actions[1].steps[1].to, s.actions[1].steps[1].seconds = "-", 3
bpy.ops.ddm.step_move(index=1, step=1, way=-1)
got = sheet(sc)["actions"]["sequence"]["steps"]
ok("moved up, with its direction and seconds", [x["lever"] for x in got] == ["stick", "boom"] and got[0]["to"] == "-" and got[0]["seconds"] == 3, got)
bpy.ops.ddm.step_remove(index=1, step=0)
ok("a step removed", [x.lever for x in s.actions[1].steps] == ["boom"])

ok("add a work station", bpy.ops.ddm.station_add() == {"FINISHED"})
stn = Vehicle(sc).role("STATION")[0]
p = stn.matrix_world.translation
ok("beside the machine at chest height", p.y > 1.0 and 1.0 <= p.z <= 1.6, tuple(p))
bpy.ops.ddm.station_row(name=stn.name, row="boom")
bpy.ops.ddm.station_row(name=stn.name, row="lights")
q = sheet(sc)
ok("the station in the sheet", q["stations"] == [{"node": "STN_Panel", "radius_m": 1.5, "label": "Work panel", "rows": ["boom", "lights"]}], q.get("stations"))
bpy.ops.ddm.station_row(name=stn.name, row="boom")
ok("unticked", sheet(sc)["stations"][0]["rows"] == ["lights"])
bpy.ops.ddm.action_remove(index=0)
ok("its lamps go back to F7", not any(l.get("group") for l in sheet(sc)["lamps"]))
ok("removing a function takes it off the station", not sheet(sc)["stations"][0].get("rows"))
ok("nothing red", not red(sc), red(sc))
f = os.path.join(boot.OUT, "t_functions.zip")
ok("export", bpy.ops.ddm.export(filepath=f, check_existing=False) == {"FINISHED"})
good, words = boot.official(f)
ok("the kit's checker passes", good and "WARN" not in words.upper(), words[-700:])
got = importer.read_zip(f)[1][0]
ok("and they are in the file", sorted(got["actions"]) == ["refuel", "sequence", "service", "water"] and got["stations"], got.get("actions"))
bpy.ops.ddm.station_remove(name=stn.name)
ok("station removed", "stations" not in sheet(sc))

# ---------------------------------------------------------------- coupler, edges, tracks
sc = made("CTL")
q = sheet(sc)
ok("starts with a plate", q["coupler"] == {"plate": "COUPLER_Plate"}, q.get("coupler"))
bpy.ops.ddm.coupler(kind="PINS")
q = sheet(sc)
ok("switched to pins: the plate is gone", list(q["coupler"]) == ["pins"] and len(Vehicle(sc).role("COUPLER")) == 2, q.get("coupler"))
bpy.ops.ddm.coupler(kind="NONE")
ok("no coupler", "coupler" not in sheet(sc) and not Vehicle(sc).role("COUPLER"))
bpy.ops.ddm.edges()
ok("bucket edges", len(Vehicle(sc).role("EDGE")) == 2 and not red(sc), red(sc))
for o in Vehicle(sc).role("TRACK"):
    bpy.data.objects.remove(o)
ok("a tracked machine without places is red", red(sc))
ok("measure the tracks from the model", bpy.ops.ddm.tracks_measure() == {"FINISHED"})
s = sc.ddm
ok("four places, the width and sideways of the track parts", len(Vehicle(sc).role("TRACK")) == 4 and abs(s.trk_width - .38) < .03 and abs(s.trk_yc - .72) < .03, (s.trk_width, s.trk_yc, s.trk_xe))
ok("nothing red again", not red(sc), red(sc))

# ---------------------------------------------------------------- the tool
sc = made("BUCKET", tool_for="EXCAVATOR")
s = sc.ddm
s.tool_width, s.tool_struck = 1.0, 9.0
ok("measure the bucket", bpy.ops.ddm.tool_measure() == {"FINISHED"})
q = sheet(sc)["tool"]
ok("width, volume, outline and tip", abs(q["width"] - .86) < .03 and .05 < q["struck_capacity_m3"] < .3 and len(q["cavity_xz"]) >= 4 and q["tooth_tip_xz"][0] > .7, q)
ok("it says how it measured", "Measured" in str(sc.get("ddm_measured")), sc.get("ddm_measured"))
ok("an attachment has no tracks to measure", cancelled(bpy.ops.ddm.tracks_measure))

# ---------------------------------------------------------------- the fifth wheel and the kingpin
sc = made("SEMI")
five = Vehicle(sc).one("FIFTH")
five.ddm.fifth_pitch, five.ddm.fifth_roll = 12, 5
q = sheet(sc)
ok("fifth wheel tilt and roll", q["fifth_wheel"] == {"node": "FIFTH_Plate", "pitch_deg": 12, "roll_deg": 5}, q.get("fifth_wheel"))
ok("semi controls, twin tyres", q["controls"] == "semi" and sum(bool(w.get("duals")) for w in q["wheels"]) == 4, [w.get("duals") for w in q["wheels"]])
sc = made("FLATSEMI")
j = Vehicle(sc).one("JACK")
j.location.z += .3
bpy.context.view_layer.update()
jack = [p for p in check.run(sc) if p.fix == "jackm"]
ok("legs too short for the plate: a warning with a button", jack, [p.text for p in check.run(sc)])
if jack:
    bpy.ops.ddm.fix(what="jackm")
    ok("the button makes them longer", abs(sheet(sc)["hitch"]["jack_m"] - (j.matrix_world.translation.z + .17)) < .01, sheet(sc)["hitch"])

# ---------------------------------------------------------------- every page draws, at three widths, everything folded out
FOLDS = ["ddm_key_levers", "ddm_key_own", "ddm_functions", "ddm_stations", "ddm_tracks", "ddm_track_travel", "ddm_tool", "ddm_tool_fits", "ddm_weight", "ddm_hinge", "ddm_rams", "ddm_move_more",
         "ddm_p_load", "ddm_p_seat", "ddm_p_lamp", "ddm_engine", "ddm_track_engine", "ddm_springs", "ddm_axles"] + ["ddm_act_%d" % i for i in range(5)] + ["ddm_st_0"]
for k in FOLDS:
    panel.opened[k] = True
for kind in ("EXCAVATOR", "DUMPER", "CTL", "BUCKET", "SEMI", "FLATSEMI", "TIPSEMI"):
    sc = made(kind)
    s = sc.ddm
    if kind != "BUCKET":
        for t in ("lights", "sequence", "fuel", "water", "service"):
            bpy.ops.ddm.action_add(type=t)
        bpy.ops.ddm.station_add()
        levers = pages.keys.machine_levers(Vehicle(sc))
        if levers:
            s.lever_open = sorted(levers)[0]
    moving = next((o for o in Vehicle(sc).parts() if o.ddm.role == "MOVING"), None)
    if moving:
        select(moving)
    check.run(sc)
    steps = [k for k, _ in view.steps(sc)]
    ok("%s: keys step only where it belongs" % kind, ("KEYS" in steps) == (kind != "BUCKET"), steps)
    for step in steps:
        s.step = step
        try:
            for w in (200, 280, 560):
                b = panel.Book()
                b.k, b.f = 1.0, 13.0
                h = b.lay(panel.fill(bpy.context, "STEP"), 0, 0, w, 1.0, True, False)
                out = [(q.x, q.w, q.text) for q in b.items if q.kind not in ("GAP", "LINE") and (q.x < -.5 or q.x + q.w > w + .5)]
                ok("%s %s at %d" % (kind, step, w), h > 0 and not out, out[:3])
        except Exception as e:                                # noqa: BLE001
            ok("%s %s draws" % (kind, step), False, repr(e))

# ---------------------------------------------------------------- what a kind can't have is refused
sc = made("EXCAVATOR")
select(Vehicle(sc).frame)
ok("no wheels on a tracked machine", cancelled(bpy.ops.ddm.mark, role="WHEEL") and cancelled(bpy.ops.ddm.add, kind="WHEELS") and cancelled(bpy.ops.ddm.rig_wheel))
from dirt_digger_mod_maker import stretch                   # noqa: E402
ok("no stretching of tracked machines and tools", stretch.why(sc) and stretch.why(made("BUCKET")) and not stretch.why(made("SEMI")))

print("%d failed" % len(bad), bad)
sys.exit(1 if bad else 0)
