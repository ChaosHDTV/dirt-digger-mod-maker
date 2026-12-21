"""The playtest the way game 0.5.6 (modding kit 7) drives: drive mode, diff lock, tipping control, tailgate, own lever keys, lamps, rolling frames, the support leg.
Run:  b.sh tests/t_play7.py [part ...]     parts: drive tip keys roll  (all of them if none is named)"""
import math
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot
import bpy
from mathutils import Matrix, Vector
from dirt_digger_mod_maker import build, playtest, sim
bad = 0
PACKS = os.path.join(os.path.dirname(boot.ROOT), "modding-kit-v7", "examples", "packs")


def ok(what, good, more=""):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", what, "" if good else more)


def opened(z):
    r = bpy.ops.ddm.open_mod(filepath=os.path.join(PACKS, z + ".zip"))
    assert r == {"FINISHED"}, z
    return bpy.context.scene


def template(kind):
    bpy.ops.ddm.template(kind=kind)
    return bpy.context.scene


def flat():
    return sim.World(flat=True)


def run(S, sec, keys=lambda: {}, dt=1 / 60):
    for _ in range(int(sec / dt)):
        S.step(dt, **keys())


def stage(sc, crew=(), hooked=False):
    st = playtest.Stage(sc, crew, hooked)
    playtest.current = None
    return st


def text(st):
    return " | ".join(t for t, _ in playtest.hud_text(st)), " | ".join(playtest.key_text(st))


def spread(ws):
    q = [w.spin for w in ws]
    return max(q) - min(q)


# ---------------------------------------------------------------- 1, 2, 6: drive mode, diff lock, lamps
def t_drive():
    sc = opened("example_pickup")
    st = stage(sc)
    c, P = st.car, playtest.Pilot(st)
    ok("a machine with 4wd wheels starts in 2H", c.mode == "2WD" and c.drive_modes() == ["2WD", "4WD", "Low"], (c.mode, c.drive_modes()))
    ok("in 2H only the always driven wheels drive", {w.driven for w in c.driven()} == {2}, [w.driven for w in c.driven()])
    seen = []
    for _ in range(3):
        P.tap("G")
        seen.append((c.mode, c.MODE[c.mode], st.say))
    ok("G goes round 4H, 4L, 2H", [m for m, _, _ in seen] == ["4WD", "Low", "2WD"], seen)
    ok("and says them", ["4H" in seen[0][2], "4L" in seen[1][2], "2H" in seen[2][2]] == [True] * 3, seen)
    P.tap("G")
    ok("4H drives all four", len(c.driven()) == 4)
    h, k = text(st)
    ok("the HUD shows the mode", "4H" in h, h)
    ok("the key help names the modes", "G: drive mode (2H, 4H, 4L)" in k and "X: diff lock" in k, k)
    ok("the panel button says the mode", playtest.mode_text(c) == "Drive: 4H" and "4WD" not in playtest.mode_text(c), playtest.mode_text(c))
    c.v = Vector((10, 0, 0))                                 # 36 km/h
    P.tap("G")
    ok("4L is refused above 5 km/h", c.mode != "Low" and "5 km/h" in st.say, (c.mode, st.say))
    c.v = Vector((.5, 0, 0))                                 # 1.8 km/h
    c.mode = "4WD"
    P.tap("G")
    ok("4L is allowed below 5 km/h", c.mode == "Low", c.mode)
    ok("4L shows on the HUD", "4L" in text(st)[0])
    # no low range, no 4wd wheels
    pk = build.compile_scene(sc)
    pk.sheet["machine"].pop("low_range", None)
    q = sim.Car(pk, flat())
    ok("without a low range there is no 4L", q.drive_modes() == ["2WD", "4WD"], q.drive_modes())
    q.mode = "4WD"
    ok("and G goes back to 2H", q.cycle_mode().startswith("2H") and q.mode == "2WD")
    for w in q.wheels:
        w.driven = 2
    pk.sheet["machine"]["low_range"] = 2.5
    q2 = sim.Car(pk, flat())
    for w in q2.wheels:
        w.driven = 2
    ok("all driven wheels: 2H and 4L only", q2.drive_modes() == ["2WD", "Low"], q2.drive_modes())
    one = sim.Car(build.compile_scene(sc), flat())
    one.has_low = False
    for w in one.wheels:
        w.driven = 2
    ok("a machine with one mode says so", one.drive_modes() == ["2WD"] and "one" in one.cycle_mode())
    st.close()

    # ---- diff lock: every driven wheel at one speed
    W = flat()
    c = sim.Car(build.compile_scene(sc), W)
    c.mode = "4WD"
    D = c.driven()
    ok("four driven wheels", len(D) == 4)
    for lock in (False, True):
        for i, w in enumerate(D):
            w.spin = 20.0 + 6 * i
        c.lock = lock
        c.forces(sim.STEP)
        ax = {}
        for w in D:
            ax.setdefault(round(w.p.x, 1), []).append(w)
        within = max(spread(v) for v in ax.values())
        across = spread(D)
        if lock:
            ok("locked: every driven wheel turns at one speed, across axles too", across < 1e-9, across)
        else:
            ok("unlocked: the wheels keep their own speeds (a loose differential only slips them a little)", within > .3 and across > .3, (within, across))
    sc2 = opened("example_adt")
    pk = build.compile_scene(sc2)
    a = sim.Car(pk, flat())
    D = a.driven()
    ok("the hauler has driven axles on both frames", len(D) == 6 and len({w.part for w in D}) > 1, [(w.part) for w in D])
    for lock in (False, True):
        for i, w in enumerate(D):
            w.spin = 10.0 + 4 * i
        a.lock = lock
        a.forces(sim.STEP)
        front = [w for w in D if w.part == a.root]
        rear = [w for w in D if w.part != a.root]
        if lock:
            ok("hauler locked: the front frame's axles turn with the rear frame's", spread(D) < 1e-9 and front and rear, spread(D))
        else:
            ok("hauler unlocked: the frames are free of each other", spread(D) > .3, spread(D))
    st = stage(opened("example_pickup"))
    P = playtest.Pilot(st)
    P.tap("X")
    ok("X locks, the HUD says it", st.car.lock and "Diff lock" in text(st)[0], text(st)[0])
    P.tap("X")
    ok("and unlocks", not st.car.lock)
    st.close()

    # ---- lamps
    st = stage(opened("example_pickup"))
    c, P = st.car, playtest.Pilot(st)
    ok("a machine with head and tail lamps shows a Lights line", "Lights: off" in text(st)[0], text(st)[0])
    ok("the key help has F7", "F7: lights (on / off)" in text(st)[1], text(st)[1])
    order = []
    for _ in range(3):
        P.tap("F7")
        order.append(c.lights)
    ok("no work lamps: off and on", order == [1, 0, 1], order)
    ok("the HUD says what is lit", "Lights: head and tail" in text(st)[0], text(st)[0])
    c.sheet["lamps"] = list(c.sheet["lamps"]) + [{"node": "LAMP_W", "kind": "work"}]
    c.lights = 0
    order, words = [], []
    for _ in range(5):
        P.tap("F7")
        order.append(c.lights)
        words.append(st.say)
    ok("with work lamps: head, head and work, work only, off", order == [1, 2, 3, 0, 1], order)
    ok("each press is said", "work only" in words[2] and "head, tail and work" in words[1] and words[3].endswith("off"), words)
    ok("the key help names the steps", "off, head, head and work, work only" in text(st)[1], text(st)[1])
    st.close()


# ---------------------------------------------------------------- 3, 4: tipping control, tailgate
def t_tip():
    tr = template("TRAILER")
    st = stage(tr, (), True)
    t = st.sim.train()[1]
    ok("the trailer's bed tips and holds by default", t.bed.tipped and t.bed.control == "hold" and t.bed.gate, (t.bed.tipped, t.bed.control, t.bed.gate))
    S = st.sim
    run(S, 1.5, lambda: dict(trailer_tip=1))
    a = t.bed_angle()
    ok("held: the bed rises", a > 3, a)
    run(S, 1.5)
    ok("held: it stays where you let go", abs(t.bed_angle() - a) < .05, (a, t.bed_angle()))
    ok("held: Page Up / Page Down presses start nothing", S.tip_press(1) == 0 and t.run == 0)
    run(S, 1.0, lambda: dict(trailer_tip=-1))
    ok("held: the other key lets it down", t.bed_angle() < a - 1, (a, t.bed_angle()))
    h, k = text(st)
    ok("help for hold", "Page Up / Page Down: hold to tip" in k and "stops where you let go" in k, k)
    run(S, 12, lambda: dict(trailer_tip=-1))
    t.bed.control = "press"
    ok("press: one press starts it", S.tip_press(1) == 1 and t.run == 1)
    run(S, 1.0)
    a = t.bed_angle()
    ok("press: it runs on with no key held", a > 2, a)
    S.tip_press(1)
    ok("press: the same key again stops it", t.run == 0)
    run(S, 1.5)
    ok("press: and it stands", abs(t.bed_angle() - a) < 1.5 and t.bed_angle() > 2, (a, t.bed_angle()))
    S.tip_press(1)
    run(S, 14)
    ok("press: it runs to the end by itself and stops", t.bed_angle() > t.bed.max - 3 and t.run == 0, (t.bed_angle(), t.run))
    S.tip_press(-1)
    run(S, 14)
    ok("press: Page Down runs it all the way down", t.bed_angle() < 1 and t.run == 0, (t.bed_angle(), t.run))
    ok("help for press", "press to run the trailer's bed up / down, press again to stop" in text(st)[1], text(st)[1])
    P = playtest.Pilot(st)
    P.tap("PAGE_UP")
    ok("the panel's Page Up starts it too", t.run == 1)
    st.close()

    # ---- tailgate on a truck
    def truck(swing=None, locked=None):
        template("TIPPER")
        pk = build.compile_scene(bpy.context.scene)
        g = pk.sheet["bed"]["tailgate"]
        if swing:
            g["swing"] = swing
        if locked is not None:
            g["locked"] = locked
        W = flat()
        c = sim.Car(pk, W)
        return c, sim.Sim(W, c)

    def tip_to(S, c, deg, cap=14):
        for _ in range(int(cap * 60)):
            if c.bed_angle() >= deg:
                return
            S.step(1 / 60, levers={"tip": 1})

    gate = lambda c: math.degrees(c.joint[c.bed.gate].th)
    c, S = truck()
    ok("a tipper has a moving tailgate, free by default and unlocked", c.bed.gate and c.bed.swing == "free" and not c.bed.locked and c.bed.control == "hold", (c.bed.gate, c.bed.swing, c.bed.locked))
    tip_to(S, c, 3)
    run(S, 1)
    ok("free: the gate hangs open from the first degrees", gate(c) > 1.5, (c.bed_angle(), gate(c)))
    c, S = truck("tail")
    tip_to(S, c, 3)
    run(S, 1)
    ok("tail: held shut below tail_open_deg", gate(c) < .5 and not c.gate_open(), (c.bed_angle(), gate(c)))
    tip_to(S, c, 20)
    run(S, 1.5)
    ok("tail: past it, it hangs free and stands open", gate(c) > 8 and c.gate_open(), (c.bed_angle(), gate(c)))

    def dump(swing, locked, vol=3.0):
        c, S = truck(swing, locked)
        c.bed.fill(vol, .5)
        c.refresh()
        run(S, 1)
        v0 = c.bed.volume
        tip_to(S, c, c.bed.max - .5)
        run(S, 10, lambda: dict(levers={"tip": 1}))
        run(S, 5)
        return c, v0

    c, v0 = dump("free", None)
    ok("unlocked: the load leaves while the gate stands open", c.gate_open() and c.bed.volume < v0 * .3, (c.gate_open(), v0, c.bed.volume))
    c, v0 = dump("free", True)
    ok("locked from the sheet: it starts locked", c.bed.locked)
    ok("locked: the gate stays shut and the load stays in", gate(c) < 1 and not c.gate_open() and c.bed.volume > v0 * .9, (gate(c), v0, c.bed.volume))
    c.bed.locked = False
    run(S := sim.Sim(c.world, c), 6)
    ok("unlocking lets the gate hang open", gate(c) > 8 and c.gate_open(), gate(c))
    ok("the load only leaves while it stands open (6 degrees or more)", (lambda: (setattr(c.joint[c.bed.gate], "th", math.radians(5)), c.gate_open())[1])() is False)

    # Z with a truck and a trailer: truck, both, trailer, neither
    tk = template("TIPPER")
    tl = template("TRAILER")
    st = stage(tk, [tl], True)
    P = playtest.Pilot(st)
    T = st.sim.train()
    ok("a truck with a trailer, both with gates", len(T) == 2 and T[0].bed.gate and T[1].bed.gate)
    got = []
    for _ in range(5):
        P.tap("Z")
        got.append((T[0].bed.locked, T[1].bed.locked))
    ok("Z goes round truck, both, trailer, neither", got == [(True, False), (True, True), (False, True), (False, False), (True, False)], got)
    T[0].bed.locked, T[1].bed.locked = True, True
    T[0].bed.tipped = True
    h, k = text(st)
    ok("the key help knows the four steps", "Z: tailgate lock (truck, both, trailer, neither)" in k, k)
    ok("the HUD says a locked tailgate", "tailgate locked" in h, h)
    st.close()


# ---------------------------------------------------------------- 5: the levers' own keys
def t_keys():
    fake = lambda lev, sheet=None, bed=None: types.SimpleNamespace(rams=[types.SimpleNamespace(lever=n) for n in lev], joint={}, ramps=[], sheet=sheet or {}, bed=bed)
    m = playtest.lever_map(fake(["boom", "bucket", "tip", "aux1", "slew", "arm", "outriggers"]))
    pairs = {n: (d["plus"], d["minus"]) for n, d in m.items()}
    ok("the table: boom I/K, bucket J/L, tip R/F, aux O/U, swing comma/period, stick Y/H, aux2 Home/End",
       pairs == {"boom": ("I", "K"), "bucket": ("L", "J"), "tip": ("R", "F"), "aux1": ("O", "U"), "slew": ("COMMA", "PERIOD"), "arm": ("Y", "H"), "outriggers": ("HOME", "END")}, pairs)
    m = playtest.lever_map(fake(["boom", "lift", "luff", "dump"]))
    ok("two levers of one place: the first by name keeps the keys, the rest go on spare keys", (m["boom"]["plus"], m["lift"]["plus"], m["luff"]["plus"], m["lift"]["minus"], m["luff"]["minus"]) == ("I", "INSERT", "NUMPAD_8", "DEL", "NUMPAD_2"), m)
    m = playtest.lever_map(fake(["boom", "mast", "aux1"], {"levers": {"mast": {"keys": ["O", "U"], "mode": "press", "label": "Light mast"}, "boom": {"mode": "press"}}}))
    ok("own keys win, the lever that had them goes on spare keys", (m["mast"]["plus"], m["mast"]["minus"], m["aux1"]["plus"]) == ("O", "U", "INSERT"), m)
    ok("mode and label", m["mast"]["mode"] == "press" and m["mast"]["label"] == "Light mast" and m["boom"]["mode"] == "press" and m["boom"]["plus"] == "I" and m["aux1"]["mode"] == "hold", m)
    m = playtest.lever_map(fake(["thing", "wing"], {"levers": {"wing": {"keys": ["Insert", "NumPadEight"]}}}))
    ok("a lever of its own name has no key, unless the sheet gives it", m["thing"]["plus"] is None and (m["wing"]["plus"], m["wing"]["minus"]) == ("INSERT", "NUMPAD_8"), m)
    ok("the playtest's own keys step aside", playtest.own_keys({"H", "U", "COMMA"}) == {"H": "RET", "U": "BACK_SLASH", "WIND+": "PERIOD", "WIND-": "RIGHT_BRACKET"}, playtest.own_keys({"H", "U", "COMMA"}))

    # a real crane truck: boom/luff, arm, outriggers (press), slew
    sc = opened("example_crane_truck")
    st = stage(sc)
    c, P = st.car, playtest.Pilot(st)
    m = P.map
    ok("the crane truck's levers by the table", m["luff"]["plus"] == "I" and (m["arm"]["plus"], m["arm"]["minus"]) == ("Y", "H") and m["outriggers"]["plus"] == "HOME" and m["outriggers"]["mode"] == "press"
       and m["slew"]["plus"] == "COMMA" and "steer" not in m, m)
    ok("the keys are held keys, H and Y included", {"I", "K", "Y", "H", "HOME", "END", "COMMA", "PERIOD"} <= P.hold(), P.hold())
    ok("the hook key moves off H", P.own["H"] == "RET" and P.alias.get("RET") == "H", (P.own, P.alias))
    k = text(st)[1]
    ok("the key help lists them with their labels", "I / K: luff" in k and "Y / H: arm" in k and "Home / End: Outriggers (a press runs it, the next stops it)" in k and ", / .: slew" in k, k)
    j = playtest.joints_of(c, "luff")[0]
    th = j.th
    P.keys.add("I")
    for _ in range(90):
        P.drive(1 / 60)
    P.keys.clear()
    ok("a held key moves the lever", abs(j.th - th) > .03, (th, j.th))
    th = j.th
    for _ in range(60):
        P.drive(1 / 60)
    ok("and it stops where you let go", abs(j.th - th) < 1e-4, (th, j.th))
    L = playtest.joints_of(c, "outriggers")
    t0 = [x.th for x in L]
    key = "HOME"
    P.pressed(key)
    for _ in range(60):
        P.drive(1 / 60)
    t1 = [x.th for x in L]
    if all(abs(a - b) < .02 for a, b in zip(t0, t1)):         # the legs stand at the end plus runs to: press the other way
        P.pressed(key)
        key = "END"
        P.pressed(key)
        for _ in range(60):
            P.drive(1 / 60)
        t1 = [x.th for x in L]
    ok("press mode: a press runs it with no key held", any(abs(a - b) > .02 for a, b in zip(t0, t1)) and P.runs.get("outriggers") in (1, -1), (t0, t1, P.runs))
    P.pressed(key)
    for _ in range(5):
        P.drive(1 / 60)
    t2 = [x.th for x in L]
    for _ in range(60):
        P.drive(1 / 60)
    t3 = [x.th for x in L]
    ok("press mode: the next press stops it", not P.runs and all(abs(a - b) < 1e-4 for a, b in zip(t2, t3)), (t2, t3, P.runs))
    P.pressed(key)
    for _ in range(60 * 25):
        P.drive(1 / 60)
        if not P.runs:
            break
    ok("press mode: it stops by itself at the end of its stroke", not P.runs, P.runs)
    st.close()

    # a tipper truck: the tip lever on its own keys, in press mode
    template("TIPPER")
    ok("a tipper's tip lever is R / F by default", playtest.lever_map(sim.Car(build.compile_scene(bpy.context.scene), flat()))["tip"]["plus"] == "R")
    bpy.ops.ddm.template(kind="TIPPER")
    sc = bpy.context.scene
    orig = build.compile_scene

    def patched(s):
        p = orig(s)
        p.sheet["levers"] = {"tip": {"keys": ["O", "U"], "mode": "press", "label": "Tip it"}}
        return p
    build.compile_scene = patched
    try:
        st = stage(sc)
    finally:
        build.compile_scene = orig
    c, P = st.car, playtest.Pilot(st)
    ok("own keys on the tip lever", (P.map["tip"]["plus"], P.map["tip"]["minus"], P.map["tip"]["mode"]) == ("O", "U", "press") and "O / U: Tip it" in text(st)[1], (P.map, text(st)[1]))
    ok("U is taken: the ramps key moves", P.own["U"] == "RET" and P.alias.get("RET") == "U", P.own)
    P.pressed("O")
    for _ in range(120):
        P.drive(1 / 60)
    a = c.bed_angle()
    ok("it tips with no key held", a > 5 and P.runs.get("tip") == 1, a)
    P.pressed("U")
    P.drive(1 / 60)
    for _ in range(10):
        P.drive(1 / 60)
    a = c.bed_angle()
    for _ in range(90):
        P.drive(1 / 60)
    ok("the minus key stops it", abs(c.bed_angle() - a) < .1 and a < c.bed.max - 2 or not P.runs, (a, c.bed_angle(), P.runs))
    P.keys.clear()
    st.close()


# ---------------------------------------------------------------- 7, 8: rolling frames, the support leg
def t_roll():
    sc = opened("example_adt")
    pk = build.compile_scene(sc)
    hinge = next(n for n, p in pk.sheet["pins"].items() if p.get("axis") == "z")
    ok("the hauler's hinge has roll_deg 15", pk.sheet["pins"][hinge].get("roll_deg") == 15)

    class Ridge(sim.World):
        cut = 0.0

        def bare(self, x, y):
            return .25 * sim.clamp((y + .4) / .8, 0, 1) if x < self.cut else 0.0

    def go(deg):
        pk = build.compile_scene(sc)
        pk.sheet["pins"][hinge]["roll_deg"] = deg
        W = Ridge()
        c = sim.Car(pk, W, x=0.0)
        j = c.joint[pk.sheet["pins"][hinge]["child"]]
        W.cut = j.p.x + c.o.x - .3                           # only the rear frame stands on the ridge
        S = sim.Sim(W, c)
        run(S, 5)
        return c, j

    c, j = go(15)
    ok("the joint knows its roll", abs(j.roll_max - math.radians(15)) < 1e-6, j.roll_max)
    ok("the rear frame rolls to the ridge", .03 < j.roll <= math.radians(15) + 1e-6, math.degrees(j.roll))
    air = sum(w.air for w in c.wheels)
    c0, j0 = go(0)
    ok("roll_deg 0: the frames stay level to each other", abs(j0.roll) < 1e-9, j0.roll)
    air0 = sum(w.air for w in c0.wheels)
    print("     roll %.1f deg, wheels in the air %d (without roll: %d), least load %.0f N (without: %.0f N)" % (math.degrees(j.roll), air, sum(w.air for w in c0.wheels), min(w.N for w in c.wheels), min(w.N for w in c0.wheels)))
    ok("with roll, fewer wheels are in the air than without", air < air0, (air, air0))
    low = lambda c: min(w.N for w in c.wheels)
    ok("with roll, the least loaded wheel carries more", low(c) > low(c0), (low(c), low(c0)))
    c.pose()
    ok("the drawing follows the roll (the rear frame's matrix is rolled)", any(abs(m.to_euler().x) > .02 for m in c.D.values()))

    # ---- the support leg moves with the jack
    tl = template("TRAILER")
    orig = build.compile_scene

    def patched(s):
        p = orig(s)
        if p.sheet["kind"] == "trailer" and p.sheet.get("hitch"):
            root = next(k for k, b in p.sheet["bodies"].items() if not b.get("parent"))
            p.sheet["bodies"]["JackLeg"] = {"parent": root, "drawn": True}
            p.matrix["JackLeg"] = Matrix.Translation(p.places[p.sheet["hitch"]["jack"]][1].translation)
            p.sheet["hitch"].update(jack_leg="JackLeg", jack_stow_m=.2, jack_travel_m=.25)
        return p
    build.compile_scene = patched
    try:
        st = stage(tl, (), True)
    finally:
        build.compile_scene = orig
    S = st.sim
    t = S.train()[1]
    ok("the trailer has a moving leg body", t.legbody == "JackLeg" and abs(t.stow - .2) < 1e-9, (t.legbody, t.stow))
    run(S, 4)
    ok("hitched: the leg is wound up by jack_stow", abs(t.leg_z - .2) < 1e-3 and abs(t.D["JackLeg"].translation.z - .2) < 1e-3, (t.leg_z, t.D["JackLeg"].translation))
    st.draw()
    S.hitch()
    ok("H unhooks it", S.train() == [S.car] and t.puller is None)
    run(S, 4)
    ok("unhitched: down at its foot again", abs(t.leg_z) < 1e-3, t.leg_z)
    t.wound = .1
    S.wake(t)
    run(S, 3)
    ok("wound down: lower still", abs(t.leg_z + .1) < 1e-3, t.leg_z)
    ok("nothing broke", all(math.isfinite(q.o.length) for q in S.cars()))
    st.close()


parts = {"drive": t_drive, "tip": t_tip, "keys": t_keys, "roll": t_roll}
want = [a for a in sys.argv[sys.argv.index("--") + 1:] if a in parts] if "--" in sys.argv else []
for k in want or parts:
    try:
        print("==", k)
        parts[k]()
    except Exception:
        import traceback
        traceback.print_exc()
        ok(k + " crashed", False)
print("RESULT", "ALL GOOD" if not bad else "%d BAD" % bad)
sys.exit(bool(bad))
