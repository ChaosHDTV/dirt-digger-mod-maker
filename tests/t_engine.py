"""The step "Engine and brakes": numbers of presets and opened mods, every field reaches the sheet, gear buttons, checks, step list and the panel.
Run:  b.sh tests/t_engine.py [part ...]     parts: presets mods fields gears checks steps panel old   (default: all)"""
import json
import math
import os
import sys
import tempfile
import traceback
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot
import bpy
from dirt_digger_mod_maker import build, check, engine, importer, panel, rules, ui, view
from dirt_digger_mod_maker.model import Vehicle

bad = 0
ALL = ["presets", "mods", "fields", "gears", "checks", "steps", "panel", "old"]
PARTS = [a for a in sys.argv[sys.argv.index("--") + 1:] if not a.startswith("-")] if "--" in sys.argv else []
PARTS = PARTS or ALL
TMP = tempfile.mkdtemp(prefix="ddmengine_")


def ok(what, good, more=""):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", what, "" if good else str(more).replace("Saved:", "Saved -"))


def machine(sc):
    """The machine block the export would write."""
    return build.compile_scene(sc, meshes=False).sheet["machine"]


def old_numbers(s, v):
    """What the export wrote before the fields existed, worked out from the preset the way the old code did."""
    d = rules.DRIVES[s.drive]
    rad = max(w.ddm.radius for w in v.wheels())
    k = s.torque / d["nm"]
    final = d["rpm"] * .75 * math.pi / 30 * rad / (s.top_speed / 3.6) / d["gears"][-1]
    n = max(1, len(v.axles()))
    b = round(v.mass() * 9.3 * rad / n, -2)
    r = lambda x, a=3: round(float(x), a)
    return dict(engine={"power_w": r(s.power_kw * 1000, 0), "peak_torque_nm": r(s.torque, 0), "peak_rpm": list(d["peak"]), "max_rpm": d["rpm"], "idle_rpm": d["idle"], "friction_nm": r(d["friction"] * k, 0), "inertia": r(d["inertia"] * max(.5, k), 2)},
                gears=list(d["gears"]), reverse=d["reverse"], final_drive=r(min(60, max(1, final)), 2), low_range=d["low"], converter=dict(zip(("stall_rpm", "stall_ratio", "coupling_sr", "lockup_kmh"), d["conv"])),
                drag_area=d["drag"], brake_nm={"front": r(b, 0), "rear": r(b, 0)}, park_brake_nm=r(b, 0))


KEYS = ("engine", "gears", "reverse", "final_drive", "low_range", "converter", "drag_area", "brake_nm", "park_brake_nm")


def truck():
    bpy.ops.ddm.template(kind="TIPPER")
    return bpy.context.scene, bpy.context.scene.ddm


def part_presets():
    sc, s = truck()
    v = Vehicle(sc)
    ok("a new truck has its fields filled", len(s.gears) == 8 and s.drive == "HEAVY" and not s.eng_touched and s.final_auto, (len(s.gears), s.drive))
    for k in rules.DRIVES:
        s.drive = k
        for what in ("filled", "empty", "torque"):
            if what == "empty":
                s.gears.clear()
            if what == "torque":
                engine.fill(s, rules.DRIVES[k])
                s.torque = rules.DRIVES[k]["nm"] * .7
            m = machine(sc)
            want = old_numbers(s, v)
            got = {a: m.get(a) for a in KEYS}
            ok("%s (%s): engine and brake blocks are the same as before the change" % (k, what), json.dumps(got, sort_keys=True) == json.dumps(want, sort_keys=True), (got, want))
        s.torque = rules.DRIVES[k]["nm"]
    s.drive = "HEAVY"
    ok("choosing a preset fills the numbers of it", [round(g.ratio, 2) for g in s.gears] == rules.DRIVES["HEAVY"]["gears"] and s.max_rpm == 2100 and s.peak_lo == 900 and s.conv_stall == 1400 and abs(s.drag_area - 6.2) < 1e-4)
    s.torque = 1600
    want = engine.scaled(rules.DRIVES["HEAVY"], 1600)
    ok("untouched friction and inertia follow the torque in their fields", abs(s.eng_friction - want[0]) < .01 and abs(s.eng_inertia - want[1]) < .01 and not s.eng_touched, (s.eng_friction, want))
    s.eng_friction = 77
    ok("a typed friction counts as touched", s.eng_touched)
    s.torque = 2500
    ok("then the torque leaves it alone, and the sheet says it", s.eng_friction == 77 and machine(sc)["engine"]["friction_nm"] == 77, machine(sc)["engine"])
    s.drive = "LIGHT"
    ok("a new preset takes it all back", not s.eng_touched and len(s.gears) == 7 and abs(s.eng_friction - engine.scaled(rules.DRIVES["LIGHT"], s.torque)[0]) < .01)


def part_mods():
    for z in ("euro_8x4.zip", "test_a6_hauler.zip", "test_f480_forest.zip", "test_x8_service.zip", "euro_dump_trailer.zip"):
        p = os.path.join(boot.MODS, z)
        if not os.path.exists(p):
            print("  (not here: %s)" % z)
            continue
        src = json.loads(zipfile.ZipFile(p).read(next(n for n in zipfile.ZipFile(p).namelist() if n.startswith("machines/") and n.endswith(".json"))))["machine"]
        bpy.ops.ddm.open_mod(filepath=p)
        sc = bpy.context.scene
        s = sc.ddm
        m = machine(sc)
        for k in KEYS:
            if k in src:
                ok("%s: %s is the source's own" % (z, k), json.dumps(m.get(k), sort_keys=True) == json.dumps(src[k], sort_keys=True) or m.get(k) == src[k], (m.get(k), src[k]))
        if s.kind == "wheeled":
            ok("%s: the fields show the mod's numbers" % z, [round(g.ratio, 3) for g in s.gears] == src["gears"] and s.drive == "OWN" and not s.final_auto and abs(s.final_drive - src["final_drive"]) < 1e-3 and s.max_rpm == src["engine"]["max_rpm"]
               and s.eng_touched and not s.auto_brake and abs(s.brake_front - src["brake_nm"]["front"]) < 1 and abs(s.park_brake - src["park_brake_nm"]) < 1 and not s.park_auto, (len(s.gears), s.final_drive))
        else:
            ok("%s: brakes and parking brake from the mod" % z, not s.auto_brake and not s.park_auto and abs(s.park_brake - src["park_brake_nm"]) < 1)
        if s.kind == "wheeled":                                      # an edit lands in the sheet, the rest of the mod stays
            s.gears[1].ratio = 5.0
            s.idle_rpm = 700
            s.park_brake = 12345
            m2 = machine(sc)
            ok("%s: edited gear, idle and parking brake are written, the other keys stay" % z, m2["gears"][1] == 5.0 and m2["engine"]["idle_rpm"] == 700 and m2["park_brake_nm"] == 12345 and set(m2["engine"]) >= set(src["engine"]) and m2["reverse"] == src["reverse"], m2["engine"])


def part_fields():
    sc, s = truck()
    s.auto_drive = False
    s.gears[2].ratio = 3.33
    s.gear_reverse, s.gear_low = 6.5, 1.7
    s.idle_rpm, s.peak_lo, s.peak_hi, s.max_rpm = 600, 1000, 1500, 2200
    s.eng_friction, s.eng_inertia = 150, 2.5
    s.conv_stall, s.conv_ratio, s.conv_coupling, s.conv_lockup = 1500, 2.2, .8, 12
    s.drag_area = 7.5
    m = machine(sc)
    e = m["engine"]
    ok("gear 3, reverse and low range", m["gears"][2] == 3.33 and m["reverse"] == 6.5 and m["low_range"] == 1.7, (m["gears"], m["reverse"]))
    ok("idle, peak and top rpm", e["idle_rpm"] == 600 and e["peak_rpm"] == [1000, 1500] and e["max_rpm"] == 2200, e)
    ok("friction and inertia", e["friction_nm"] == 150 and e["inertia"] == 2.5, e)
    ok("converter and drag", m["converter"] == {"stall_rpm": 1500, "stall_ratio": 2.2, "coupling_sr": .8, "lockup_kmh": 12} and m["drag_area"] == 7.5, m["converter"])
    auto = m["final_drive"]
    n = engine.numbers(s)
    ok("final drive from the top speed uses the fields", abs(auto - engine.final_auto_value(2200, 1.0 if False else n["gears"][-1], s.top_speed, max(w.ddm.radius for w in Vehicle(sc).wheels()))) < .006, auto)
    s.final_auto, s.final_drive = False, 5.55
    ok("final drive typed: written as it stands", machine(sc)["final_drive"] == 5.55)
    s.power_kw, s.torque, s.top_speed = 300, 2000, 70
    m = machine(sc)
    ok("power, torque and top speed", m["engine"]["power_w"] == 300000 and m["engine"]["peak_torque_nm"] == 2000 and m["road_speed_limit_kmh"] == 70, m["engine"])
    v = Vehicle(sc)
    ok("brakes from the weight: the fields show them and the sheet has them", s.auto_brake and s.park_auto, "")
    b = v.brakes(True)
    engine.show_brakes(sc)
    ok("the greyed fields hold the worked out numbers", abs(s.brake_front - b[0]) < 1 and abs(s.park_brake - max(b)) < 1 and machine(sc)["brake_nm"]["front"] == b[0])
    s.auto_brake, s.brake_front, s.brake_rear = False, 20000, 30000
    m = machine(sc)
    ok("typed brakes land in the sheet, the parking brake follows the stronger", m["brake_nm"] == {"front": 20000, "rear": 30000} and m["park_brake_nm"] == 30000, (m["brake_nm"], m["park_brake_nm"]))
    s.park_auto, s.park_brake = False, 9000
    ok("own parking brake", machine(sc)["park_brake_nm"] == 9000)
    s.auto_ride = False
    s.auto_brake, s.park_auto = True, True
    m = machine(sc)
    ok("springs typed, brakes still from the weight (the switches are apart)", m["brake_nm"]["front"] == b[0] and m["suspension"]["static_front"] == round(s.static_front, 3), m["brake_nm"])


def part_gears():
    sc, s = truck()
    n = len(s.gears)
    last = s.gears[-1].ratio
    ok("add a gear", bpy.ops.ddm.gear_add() == {"FINISHED"} and len(s.gears) == n + 1 and 0 < s.gears[-1].ratio < last, len(s.gears))
    ok("it goes into the sheet", len(machine(sc)["gears"]) == n + 1)
    while len(s.gears) < engine.MAX_GEARS:
        bpy.ops.ddm.gear_add()
    ok("14 gears at most", bpy.ops.ddm.gear_add() == {"CANCELLED"} and len(s.gears) == 14)
    ok("the gears stay going down", all(s.gears[i].ratio > s.gears[i + 1].ratio for i in range(13)), [g.ratio for g in s.gears])
    while len(s.gears) > 2:
        ok_ = bpy.ops.ddm.gear_remove() == {"FINISHED"}
    ok("down to 2 gears and no less", ok_ and bpy.ops.ddm.gear_remove() == {"CANCELLED"} and len(s.gears) == 2)
    s.gears[0].ratio = 1.5
    ok("reset puts the preset's gears back", bpy.ops.ddm.engine_reset(what="GEARS") == {"FINISHED"} and [round(g.ratio, 2) for g in s.gears] == rules.DRIVES["HEAVY"]["gears"] and abs(s.gear_reverse - 7.4) < 1e-4)
    s.max_rpm = 1900
    bpy.ops.ddm.engine_reset(what="ALL")
    ok("reset all: rpm too", s.max_rpm == 2100 and not s.eng_touched)
    s.gears.clear()
    ok("an empty gearbox: the export still has the preset's", machine(sc)["gears"] == rules.DRIVES["HEAVY"]["gears"])


def kinds(sc):
    return {p.level for p in check.look(sc)}, [p.text for p in check.look(sc)]


def part_checks():
    sc, s = truck()
    L = lambda: [p for p in check.look(sc) if p.level != "TIP"]
    ok("a preset truck: nothing to say about the engine", not [p for p in L() if "gear" in p.text.lower() or "engine speeds" in p.text or "brake" in p.text.lower()], [p.text for p in L()])
    s.gears[3].ratio = s.gears[2].ratio + .5
    t = [p for p in L() if p.level == "STOP" and "gears must get smaller" in p.text]
    ok("gears that don't go down are a STOP, plain words", len(t) == 1 and "gear 4" in t[0].text, [p.text for p in L()])
    engine.fill_gears(s, rules.DRIVES["HEAVY"])
    s.gears[1].ratio = s.gears[0].ratio
    ok("two equal gears are a STOP too", any(p.level == "STOP" and "gear 2" in p.text for p in L()))
    engine.fill_gears(s, rules.DRIVES["HEAVY"])
    s.gears[4].ratio = .05
    s.gears[5].ratio = .05
    ok("a gear that is as big as the next one is a STOP", any(p.level == "STOP" for p in L()))
    engine.fill_gears(s, rules.DRIVES["HEAVY"])
    s.peak_lo = 2000
    ok("rpm out of order is a WARN", any(p.level == "WARN" and "not in order" in p.text for p in L()), [p.text for p in L()])
    s.peak_lo, s.idle_rpm = 900, 1200
    ok("idle above the peak is a WARN", any(p.level == "WARN" and "not in order" in p.text for p in L()))
    s.idle_rpm, s.max_rpm = 550, 1300
    ok("max below the peak is a WARN", any(p.level == "WARN" and "not in order" in p.text for p in L()))
    s.max_rpm = 2100
    ok("back in order: quiet", not any("not in order" in p.text for p in L()))
    s.auto_brake, s.brake_front = False, 0
    ok("no brake at all (0) is allowed", not any("brake" in p.text.lower() for p in L()))
    s.auto_brake = True
    sc2 = bpy.data.scenes.new("Tr")
    bpy.ops.ddm.template(kind="TRAILER")
    t2 = bpy.context.scene
    ok("a trailer: no engine rules", not any("gear" in p.text.lower() for p in check.look(t2)))


def part_steps():
    sc, s = truck()
    st = view.steps(sc)
    ok("Engine is a step for a truck, after Wheels", [k for k, _ in st] == ["START", "PARTS", "MOVE", "WHEELS", "ENGINE", "PLACES", "KEYS", "COLOURS", "SOLID", "PLAY", "OUT"], st)
    def titled(k):
        was, s.step = s.step, k
        out = ui.title(sc)
        s.step = was
        return out
    ok("titles are numbered 1 to 10 in order, the last has none", all(titled(k).split()[0] == str(i + 1) for i, (k, _) in enumerate(st[:-1])) and titled("OUT") == "Check and export", [titled(k) for k, _ in st])
    names = {c.step: c.bl_label for c in ui.classes if getattr(c, "step", "") in ui.TITLES and hasattr(c, "bl_label") and issubclass(c, ui.Step)}
    same = ("WHEELS", "ENGINE", "PLACES", "KEYS", "COLOURS", "SOLID", "PLAY")
    ok("the panels' own labels say what the titles say (renumbered)", all(" ".join(names[k].split()) == " ".join(titled(k).split()) for k in same), {k: names[k] for k in same if " ".join(names[k].split()) != " ".join(titled(k).split())})
    ok("the panel is registered for the step", "ENGINE" in names and ui.DDM_PT_engine.step == "ENGINE" and "ENGINE" in view.NEEDED)
    ok("the step is a choice of the scene", "ENGINE" in {i.identifier for i in s.bl_rna.properties["step"].enum_items})
    bpy.context.window.scene = sc
    s.step = "ENGINE"
    ok("it can be picked, and the panel shows then", s.step == "ENGINE" and ui.DDM_PT_engine.when(bpy.context))
    ok("the icon exists", ui.ICONS["ENGINE"] in bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items)
    for mod, want in (("PAINT", ["START", "PAINTS", "STICKERS", "OUT"]), ("BLOCKS", ["START", "PIECES", "HULLS", "OUT"])):
        s.mod = mod
        ok("%s mode keeps its steps" % mod, [k for k, _ in view.steps(sc)] == want)
    s.mod = "VEHICLE"
    bpy.ops.ddm.template(kind="TRAILER")
    t = bpy.context.scene
    ok("a trailer has the step too (brakes only)", "ENGINE" in [k for k, _ in view.steps(t)])


def folds(sc):
    out = []

    def walk(n):
        for k in n.kids:
            if isinstance(k, panel.Paper):
                if k.kind == "head":
                    out.append(" ".join(q.text for q in k.kids))
                walk(k)
    walk(panel.fill(bpy.context, "STEP"))
    return out


def leaves(p):
    for k in p.kids:
        if isinstance(k, panel.Paper):
            yield from leaves(k)
        else:
            yield k


def part_panel():
    class Open(dict):
        def get(self, k, d=None):
            return True
    shut, panel.opened = panel.opened, Open()
    try:
        for what in ("truck", "trailer", "mod", "empty"):
            if what == "mod":
                p = os.path.join(boot.MODS, "euro_8x4.zip")
                bpy.ops.ddm.open_mod(filepath=p)
                sc = bpy.context.scene
            else:
                bpy.ops.ddm.template(kind="TRAILER" if what == "trailer" else "TIPPER")
                sc = bpy.context.scene
            s = sc.ddm
            if what == "empty":
                s.gears.clear()
                s.engine_ver = 0
            bpy.context.window.scene = sc
            s.step = "ENGINE"
            for auto in (True, False):
                s.auto_drive = auto
                F = folds(sc)
                L = list(leaves(panel.fill(bpy.context, "STEP")))
                names = {q.name for q in L if getattr(q, "name", None)}
                if what == "trailer":
                    ok("trailer: only the brakes", any(f.startswith("Brakes") for f in F) and not any(f.startswith(("Engine", "Speed", "Steering")) for f in F) and {"auto_brake", "brake_front", "park_brake"} <= names and "power_kw" not in names, F)
                else:
                    ok("%s (auto %s): all folds of the page" % (what, auto), all(any(f.startswith(a) for f in F) for a in ("Engine", "Brakes", "Steering")) and (what == "empty" or all(any(f.startswith(a) for f in F) for a in ("Speed and gearbox", "Engine speed", "Converter"))), F)
                    ok("%s (auto %s): the fields are there" % (what, auto), {"power_kw", "torque", "fuel_tank", "drive", "auto_drive", "max_steer", "steer_ratio", "auto_brake", "brake_front", "brake_rear", "park_brake"} <= names and (what == "empty" or {"top_speed", "ratio", "gear_reverse", "gear_low", "final_auto", "idle_rpm", "peak_lo", "peak_hi", "max_rpm", "eng_friction", "eng_inertia", "conv_stall", "conv_lockup", "drag_area"} <= names), sorted(names))
            if what == "empty":
                ok("empty: the button that fills them", any(q.idname == "ddm.engine_reset" for q in L))
            if what == "truck":
                ok("gear buttons and one field per gear", {q.idname for q in L if q.kind == "OP"} >= {"ddm.gear_add", "ddm.gear_remove", "ddm.engine_reset"} and sum(1 for q in L if getattr(q, "name", "") == "ratio") == len(s.gears))
                s.auto_drive = False
                L = list(leaves(panel.fill(bpy.context, "STEP")))
            s.step = "WHEELS"
            names = {getattr(q, "name", "") for q in leaves(panel.fill(bpy.context, "STEP"))}
            ok("%s: step 4 keeps springs, weight" % what, "travel" in names and not names & {"power_kw", "torque", "max_steer", "brake_front", "auto_drive"}, sorted(map(str, names)))
            s.step = "ENGINE"
            b = panel.Book()
            b.k, b.f = 1.0, 13.0
            for w in (200, 280, 560):
                b.items, b.cards = [], []
                h = b.lay(panel.fill(bpy.context, "STEP"), 0, 0, w, 1.0, True, False)
                R = [(q.x, q.w, q.text) for q in b.items if q.kind not in ("GAP", "LINE")]
                out = [r for r in R if r[0] < -.5 or r[0] + r[1] > w + .5 or r[1] < 8]
                ok("%s at %d: all inside" % (what, w), not out and h > 50, out[:3])
    finally:
        panel.opened = shut


def part_old():
    sc, s = truck()
    d = rules.DRIVES["HEAVY"]
    want = {a: machine(sc).get(a) for a in KEYS}
    s.gears.clear()
    s.engine_ver = 0
    s.auto_ride = False
    s.auto_brake = True
    s.brake_front, s.brake_rear = 11000, 12000
    s.source = json.dumps({"machine": {"park_brake_nm": 9000}})
    ok("an old file (no fields) exports like a preset", {a: machine(sc).get(a) for a in KEYS if a not in ("brake_nm", "park_brake_nm")} == {a: want[a] for a in KEYS if a not in ("brake_nm", "park_brake_nm")})
    path = os.path.join(TMP, "old.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    sc = bpy.context.scene
    s = sc.ddm
    ok("opening it fills the fields from the preset, once", len(s.gears) == 8 and s.engine_ver == 1 and not s.eng_touched, len(s.gears))
    ok("brakes that were typed in stay typed in, with the parking brake of the sheet", not s.auto_brake and s.brake_front == 11000 and not s.park_auto and s.park_brake == 9000, (s.auto_brake, s.brake_front))
    m = machine(sc)
    ok("and the sheet says so", m["brake_nm"] == {"front": 11000, "rear": 12000} and m["park_brake_nm"] == 9000, m["brake_nm"])
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    s = bpy.context.scene.ddm
    s.auto_brake = True
    s.auto_ride = False
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    ok("a file of this version with springs typed and brakes from the weight stays like that", bpy.context.scene.ddm.auto_brake)


try:
    for p in PARTS:
        print("-- part", p)
        {"presets": part_presets, "mods": part_mods, "fields": part_fields, "gears": part_gears, "checks": part_checks, "steps": part_steps, "panel": part_panel, "old": part_old}[p]()
except Exception:
    traceback.print_exc()
    bad += 1
print("RESULT", "FAIL" if bad else "PASS", bad)
if __name__ == "__main__":
    sys.exit(1 if bad else 0)
