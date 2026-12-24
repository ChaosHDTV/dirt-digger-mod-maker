"""All headless tests:  blender -b --factory-startup --python-exit-code 1 -P tests/test_all.py -- [part ...]
Parts: templates own fixes import physics pull stage convoy pose track wheels view load clash make menu site forest forest2 mountain follow reach gear axles livery blocks bed"""
import numpy as np
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import json, math, traceback, zipfile                         # noqa: E402,E401
import boot, bpy                                              # noqa: E402,E401
from mathutils import Matrix, Quaternion, Vector              # noqa: E402
from dirt_digger_mod_maker import build, check, importer, moving, playtest, rig, rules, sim, templates  # noqa: E402
from dirt_digger_mod_maker.model import Vehicle               # noqa: E402

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)))
    if not good:
        bad.append(what)


def new(name):
    sc = bpy.data.scenes.new(name)
    bpy.context.window.scene = sc
    return sc


def pick(*obs):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in obs:
        o.hide_set(False)
        o.select_set(True)
        bpy.context.view_layer.objects.active = o


def stops(sc):
    return [p.text for p in check.run(sc) if p.level == "STOP"]


def ship(sc, name, rules_too=True):
    f = os.path.join(boot.OUT, name + ".zip")
    r = bpy.ops.ddm.export(filepath=f, check_existing=False)
    ok(name + ": export", r == {"FINISHED"} and os.path.isfile(f), r)
    good, words = boot.official(f)
    ok(name + ": official checker passes", good, words[-600:])
    words = "\n".join(w for w in words.splitlines() if '"bed" is for a wheeled machine or a trailer' not in w)      # the kit 9 checker is older than beds on tracks (game 0.5.11)
    ok(name + ": official checker has no warnings", "WARN" not in words.upper(), words[-600:])
    if rules_too:
        good, words = boot.game_rules(f)
        ok(name + ": rules learned in the game", good, words[-400:])
    return f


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


# ---------------------------------------------------------------- parts
def t_templates():
    for k, *_ in templates.ITEMS:
        bpy.ops.ddm.template(kind=k)
        sc = bpy.context.scene
        ok(k + ": nothing to repair", not [p for p in check.run(sc) if p.level != "TIP"], [p.text for p in check.run(sc)])
        f = ship(sc, "t_" + k.lower(), sc.ddm.kind in ("wheeled", "trailer"))     # check_game.py knows machines on wheels only
        png = zipfile.ZipFile(f).read("preview.png")
        ok(k + ": picture is 1024 x 512", png[16:24] == bytes.fromhex("0000040000000200"), png[16:24])
    for n, a in (("long", dict(kind="TIPPER", front_axles=2, rear_axles=3, bed_length=7.5, bed_height=1.6, paint="Berry red")), ("short", dict(kind="TIPPER", rear_axles=1, bed_length=3.0, bed_height=.5)),
                 ("trailer1", dict(kind="TRAILER", rear_axles=1, bed_length=3.0)), ("trailer3", dict(kind="TRAILER", rear_axles=3, bed_length=8.5, bed_height=1.5))):
        bpy.ops.ddm.template(**a)
        ok(n + ": nothing in the way", not stops(bpy.context.scene), stops(bpy.context.scene))
        ship(bpy.context.scene, "t_" + n)


def box(name, x0, x1, y0, y1, z0, z1):
    bpy.ops.mesh.primitive_cube_add(size=1, location=((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), scale=(x1 - x0, y1 - y0, z1 - z0))
    bpy.context.object.name = name
    return bpy.context.object


def clicked():
    """A little dumper from Blender's own cubes and cylinders, then only buttons."""
    sc = new("Own")
    f = box("My chassis", -2.6, 2.4, -.5, .5, .55, .80)
    c = box("My cab", 1.2, 2.4, -1, 1, .80, 2.3)
    e = box("Bonnet", 2.4, 2.9, -.8, .8, .7, 1.4)
    w = []
    for x in (1.7, -1.6):
        for y in (.95, -.95):
            bpy.ops.mesh.primitive_cylinder_add(radius=.45, depth=.3, location=(x, y, .45), rotation=(math.pi / 2, 0, 0), vertices=32)
            w.append(bpy.context.object)
    parts = [box("Tub floor", -2.7, 1.0, -1, 1, .95, 1.0), box("Tub left", -2.7, 1.0, .95, 1, 1.0, 1.6), box("Tub right", -2.7, 1.0, -1, -.95, 1.0, 1.6), box("Tub front", .95, 1.0, -1, 1, 1.0, 1.7)]
    g = box("Flap", -2.76, -2.71, -1, 1, .95, 1.6)
    bpy.ops.ddm.own(kind="wheeled")
    pick(f); ok("button Frame", bpy.ops.ddm.mark(role="FRAME") == {"FINISHED"})
    pick(*w); ok("button Wheel", bpy.ops.ddm.mark(role="WHEEL") == {"FINISHED"})
    pick(c); bpy.ops.ddm.mark(role="CAB")
    pick(e); bpy.ops.ddm.mark(role="NONE")
    pick(*parts); ok("button Bed", bpy.ops.ddm.mark(role="BED") == {"FINISHED"})
    pick(g); ok("button Tailgate", bpy.ops.ddm.mark(role="GATE") == {"FINISHED"})
    for o, col in ((f, "Dark grey"), (c, "Signal orange"), (e, "Signal orange"), (g, "Silver"), (w[0], "Rubber")):
        pick(*(w if o is w[0] else [o])); bpy.ops.ddm.colour(name=col)
    pick(*parts); bpy.ops.ddm.colour(name="Silver")
    return sc, w


def t_own():
    sc, w = clicked()
    v = Vehicle(sc)
    ok("wheels found their axles", len(v.axles()) == 2 and [q.ddm.steer for q in v.wheels()] == [True, True, False, False] and [q.ddm.drive for q in v.wheels()] == ["4WD", "4WD", "YES", "YES"])
    ok("wheel size read from the shape", all(abs(q.ddm.radius - .45) < .01 and abs(q.ddm.width - .3) < .01 for q in w))
    ok("the bed still needs a cylinder and a seat", any("lifts the bed" in t for t in stops(sc)) and any("seat" in t for t in stops(sc)), stops(sc))
    bpy.ops.ddm.fix_all()
    ok("\"Fix everything\" leaves nothing red", not stops(sc), stops(sc))
    ok("a small vehicle gets a small engine", sc.ddm.drive == "PICKUP" and sc.ddm.payload < 9000, (sc.ddm.drive, sc.ddm.payload))
    r = Vehicle(sc).rams()[0]
    ok("the cylinder is strong enough", r.ok and r.force >= r.need * 1.5 and "DEAD" not in r.bad, (r.force, r.need, r.bad))
    ship(sc, "own_vehicle")
    n = len(sc.objects)
    pick(sc.objects["My cab"]); bpy.ops.ddm.solid_auto()
    ok("automatic blocks can be edited", len(sc.objects) > n and Vehicle(sc).frame.ddm.collision == "MANUAL")
    ship(sc, "own_vehicle_blocks")
    pick(sc.objects["My chassis"]); bpy.ops.ddm.place(what="LAMP", lamp="head")
    ok("lamps come in pairs", sum(o.ddm.role == "LAMP" for o in sc.objects) == 2)
    # movement on screen goes back exactly
    was = {o.name: o.matrix_world.copy() for o in sc.objects}
    p = moving.Posing(sc)
    bed = Vehicle(sc).role("BED")[0]
    p.show({bed: -40})
    bpy.context.view_layer.update()
    tube, rod = (next(o for o in sc.objects if o.ddm.made == k) for k in ("Tube", "Rod"))
    d1, d2 = (o.matrix_world.to_3x3() @ Vector((1, 0, 0)) for o in (tube, rod))
    ok("tube and rod stay in line while tipping", d1.normalized().dot(d2.normalized()) > .9999 and d1.normalized().dot((rod.matrix_world.translation - tube.matrix_world.translation).normalized()) > .9999)
    ok("the bed moved", (bed.matrix_world.translation - was[bed.name].translation).length > .1)
    p.back(); bpy.context.view_layer.update()
    ok("and went back exactly", all((o.matrix_world.translation - was[o.name].translation).length < 1e-5 for o in sc.objects))
    bpy.ops.ddm.size(length=8); ok("set the real length", not stops(sc) and abs(Vehicle(sc).wheels()[0].ddm.radius - .45 * 8 / 5.66) < .01, (stops(sc), Vehicle(sc).wheels()[0].ddm.radius))


def t_fixes():
    def case(name, harm, word, kind="TIPPER"):
        bpy.ops.ddm.template(kind=kind)
        sc = bpy.context.scene
        v = Vehicle(sc)
        harm(sc, v)
        bpy.context.view_layer.update()
        ps = [p for p in check.run(sc) if word in p.text]
        ok(name + ": noticed", bool(ps), [p.text for p in sc.ddm.problems])
        if ps and ps[0].fix:
            bpy.ops.ddm.fix(what=ps[0].fix, target=ps[0].target)
            ok(name + ": repaired", not [p for p in check.run(sc) if word in p.text] and not stops(sc), [p.text for p in sc.ddm.problems])
        else:
            ok(name + ": has a repair", False)

    def grey(sc, v):
        for o in list(v.details(v.wheels()[0])) + list(v.details(v.role("BED")[0])):
            o.data.materials.clear()
    case("no colours", grey, "no colour yet")

    def rm(role):
        return lambda sc, v: [bpy.data.objects.remove(o, do_unlink=True) for o in v.role(role)]
    case("no steering", lambda sc, v: [setattr(w.ddm, "steer", False) for w in v.wheels()], "No wheel steers")
    case("no drive", lambda sc, v: [setattr(w.ddm, "drive", "NO") for w in v.wheels()], "No wheel is driven")
    case("no hinge", lambda sc, v: bpy.data.objects.remove(v.hinge(v.role("BED")[0]), do_unlink=True), "has no hinge")
    case("no cylinder", lambda sc, v: rig.remove_ram(sc, v.role("RAM_A")[0]), "Nothing lifts the bed")
    case("no seat", rm("SEAT"), "driver's seat")
    case("no dump area", rm("LOAD"), "no dump area")
    case("box too wide", lambda sc, v: setattr(v.one("LOAD"), "scale", (9, 4, 1)), "m wide")
    case("in the air", lambda sc, v: setattr(v.frame, "location", (0, 0, 3)), "stand on the ground")
    case("bad id", lambda sc, v: (setattr(sc.ddm, "auto_id", False), setattr(sc.ddm, "mod_id", "Ä!")), "file id")
    case("weak cylinder", lambda sc, v: (setattr(v.role("RAM_A")[0].ddm, "auto_size", False), setattr(v.role("RAM_A")[0].ddm, "bore", .03), setattr(v.role("RAM_A")[0].ddm, "rod", .02)), "too weak")
    case("loose object", lambda sc, v: sc.collection.objects.link(bpy.data.objects.new("Stray", v.wheels()[0].data)), "belongs to no part")
    case("tips forward", lambda sc, v: bpy.ops.ddm.hinge_flip() if pick(v.role("BED")[0]) is None else None, "tip forward")
    case("no coupling", rm("HITCH"), "needs a coupling", "TRAILER")
    case("driver in the cab wall", lambda sc, v: setattr(v.one("EXIT"), "location", (3, .2, .3)), "way out lies inside")
    case("weight behind", lambda sc, v: rig.handle(sc, "COM", "W", (-9, 0, 1), v.frame), "outside the wheels")
    bpy.ops.ddm.template(kind="FLATBED")
    sc = bpy.context.scene
    sc.ddm.text = "Carries tonnes. Hitches on a pin"
    ok("word filter trap noticed", any("word filter" in t for t in stops(sc)))
    b = bpy.ops.ddm.export
    try:
        r = b(filepath=os.path.join(boot.OUT, "never.zip"))
    except RuntimeError as e:
        r = str(e)
    ok("no export while something is red", r != {"FINISHED"} and not os.path.exists(os.path.join(boot.OUT, "never.zip")), r)


def t_import():
    for z in ("euro_8x4.zip", "euro_dump_trailer.zip", "test_m4_crane_test.zip", "test_b20_bulk.zip"):
        p = os.path.join(boot.MODS, z)
        if not os.path.exists(p):
            print("  (not here: %s)" % z)
            continue
        ok(z + " opens", bpy.ops.ddm.open_mod(filepath=p) == {"FINISHED"})
        sc = bpy.context.scene
        f = os.path.join(boot.OUT, "again_" + z)
        ok(z + " writes again", bpy.ops.ddm.export(filepath=f, check_existing=False) == {"FINISHED"}, stops(sc))
        d = diff(sheet(p), sheet(f))
        ok(z + ": spec sheet is the same", not d, d[:8])
        good, words = boot.official(f)
        ok(z + ": official checker", good, words[-500:])
        a, b = importer.read_zip(p), importer.read_zip(f)
        ok(z + ": manifest and picture are the same", not diff(a[0], b[0]) and a[3] == b[3], diff(a[0], b[0]))
    for k in ("TIPPER", "TRAILER"):                          # our own export, opened again
        bpy.ops.ddm.template(kind=k)
        f, g = (os.path.join(boot.OUT, "%s_%s.zip" % (k, q)) for q in "ab")
        bpy.ops.ddm.export(filepath=f, check_existing=False)
        bpy.ops.ddm.open_mod(filepath=f)
        bpy.ops.ddm.export(filepath=g, check_existing=False)
        d = diff(sheet(f), sheet(g))
        ok(k + ": out, in and out again is the same", not d, d[:8])
    n = len(bpy.data.scenes)
    junk = os.path.join(boot.OUT, "junk.zip")
    for what, data in (("no zip", b"hello"), ("empty", b"")):
        open(junk, "wb").write(data)
        try:
            r = bpy.ops.ddm.open_mod(filepath=junk)
        except RuntimeError as e:
            r = str(e)
        ok("refuses %s politely" % what, "can't be read" in str(r), r)
    f = os.path.join(boot.OUT, "TIPPER_a.zip")
    Z = zipfile.ZipFile(f)
    for what, change in (("cut model", lambda n, d: d[:len(d) // 2] if n.endswith(".glb") else d), ("wrong kind", lambda n, d: d.replace(b'"wheeled"', b'"hovercraft"')), ("missing place", lambda n, d: d.replace(b'"SEAT"', b'"SOFA"') if n.startswith("machines") else d)):
        with zipfile.ZipFile(junk, "w") as q:
            for i in Z.namelist():
                q.writestr(i, change(i, Z.read(i)))
        try:
            r = bpy.ops.ddm.open_mod(filepath=junk)
        except RuntimeError as e:
            r = str(e)
        ok("refuses %s politely" % what, r != {"FINISHED"} and "Traceback" not in str(r), r)
    ok("and leaves no empty scenes behind", len(bpy.data.scenes) == n, (n, len(bpy.data.scenes)))


def run(S, sec, keys=lambda: {}, dt=1 / 60):
    for _ in range(int(sec / dt)):
        S.step(dt, **keys())


def car(kind, W, **k):
    if kind.endswith(".zip"):
        bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, kind))
    else:
        bpy.ops.ddm.template(kind=kind)
    return sim.Car(build.compile_scene(bpy.context.scene), W, **k)


def t_physics():
    W = sim.World()
    c = car("TIPPER", W, x=-60)
    S = sim.Sim(W, c)
    run(S, 2)
    ok("stands still and level", c.v.length < .01 and abs(c.o.z) < .02 and c.q.angle < .01, (c.v, c.o, c.q))
    run(S, 5, lambda: dict(throttle=1))
    v, x = c.kmh, c.o.x
    ok("drives off", 25 < v < 80 and abs(c.o.y) < 1, (v, c.o))
    run(S, 5, lambda: dict(throttle=-1 if c.speed > .3 else 0))
    ok("brakes to a stop", abs(c.kmh) < .5 and c.o.x - x < v / 3.6 * v / 3.6 / 2 / 4, (c.kmh, c.o.x - x))
    run(S, 3, lambda: dict(throttle=-.6))
    ok("backs up", c.kmh < -3, c.kmh)
    v = c.kmh
    run(S, 2)
    ok("slows down when the key is let go", v + .8 < c.kmh < .1, (v, c.kmh))
    run(S, 3, lambda: dict(throttle=1 if c.speed < -.2 else 0))
    run(S, 9, lambda: dict(throttle=.5 if c.kmh < 12 else 0, steer=1))
    ok("left key turns left", c.w.z > .2, c.w)
    full = c.bed.L * c.bed.W * c.bed.H
    poured = 0
    while poured < full * .8:
        c.bed.fill(.06, .2 + .6 * (int(poured * 17) % 10) / 10); poured += .06; run(S, 1 / 60, lambda: dict(throttle=-1 if c.speed > .3 else 0))
    run(S, 1)
    ground = lambda: sum(float(p.h.sum()) * p.C ** 2 for p in W.piles)
    ok("dirt isn't lost while loading", abs(c.bed.volume + ground() - poured) < .02 * poured, (poured, c.bed.volume, ground()))
    ok("the load weighs on the springs", max(w.x for w in c.wheels if not w.front) > .015 and c.load > 10000, ([w.x for w in c.wheels], c.load))
    run(S, 3, lambda: dict(levers={"tip": 1}))
    ok("the bed rises", c.bed_angle() > 15, c.bed_angle())
    a = c.bed_angle(); run(S, 1)
    ok("and stays when the key is let go", abs(c.bed_angle() - a) < .01)
    run(S, 12, lambda: dict(levers={"tip": 1}))
    ok("stops at 48 degrees, empty, gate hangs open", abs(c.bed_angle() - 48) < .1 and c.bed.volume < .3 and c.gate_open(), (c.bed_angle(), c.bed.volume))
    ok("the dirt lies on the ground", abs(c.bed.volume + ground() - poured) < .03 * poured, (poured, ground()))
    run(S, 12, lambda: dict(levers={"tip": -1}))
    ok("comes down again, gate shut", c.bed_angle() < .1 and c.joint[c.bed.gate].th < .05, (c.bed_angle(), c.joint[c.bed.gate].th))
    weak = car("TIPPER", W, x=-60, y=20)
    weak.rams[0].push *= .1
    S = sim.Sim(W, weak)
    while weak.bed.volume < 8:
        weak.bed.fill(.2, .6)
    weak.refresh(); run(S, 3, lambda: dict(levers={"tip": 1}))
    ok("a weak cylinder can't lift a full bed", weak.bed_angle() < .1 and "too heavy" in weak.say, (weak.bed_angle(), weak.say))
    hill = car("euro_8x4.zip" if os.path.exists(os.path.join(boot.MODS, "euro_8x4.zip")) else "TIPPER", W)
    S = sim.Sim(W, hill)
    hill.o, hill.q = Vector((106, 0, W.bare(106, 0))), Quaternion((0, 1, 0), -math.atan(.15))
    run(S, 5)
    ok("holds on the slope", abs(hill.o.x - 106) < .25, hill.o)
    run(S, 5, lambda: dict(throttle=1))
    ok("climbs it", hill.o.x > 112 and hill.o.z > 2, hill.o)


def t_pull():
    W = sim.World()
    c, t = car("TIPPER", W, x=-60), car("TRAILER", W, x=-80)
    S = sim.Sim(W, c, t)
    t.leg_down = True
    run(S, 2)
    ok("the trailer stands on its leg", t.q.angle < .03 and t.v.length < .02, (t.q.angle, t.v))
    ok("too far away to hitch", "closer" in S.hitch())
    ok("hitches", "hooked on" in S.put_trailer())
    run(S, 8, lambda: dict(throttle=1))
    ok("pulls it along", c.kmh > 15 and S.gap().length < .02 and abs(t.kmh - c.kmh) < 1, (c.kmh, t.kmh, S.gap()))
    for _ in range(40):
        run(S, .1, lambda: dict(steer=.5))
    ok("the trailer follows round the bend", S.gap().length < .02 and c.q.rotation_difference(t.q).angle > .05)
    run(S, 6, lambda: dict(throttle=-1 if c.speed > .3 else 0))
    while t.bed.volume < 6:
        t.bed.fill(.2, .5)
    run(S, 12, lambda: dict(trailer_tip=1))
    ok("the trailer tips and empties", t.bed_angle() > 45 and t.bed.volume < .5, (t.bed_angle(), t.bed.volume))
    run(S, 1); S.hitch(); run(S, 2)
    ok("unhitched it stands by itself", not S.hitched and t.v.length < .05 and t.q.angle < 9, (t.v, t.o))
    c.tow_type = "ball"
    ok("a ring doesn't go on a ball", "doesn't fit" in S.hitch())
    W2 = sim.World()
    c = car("TIPPER", W2, x=30)
    S = sim.Sim(W2, c)
    worst = 0
    for _ in range(110):
        run(S, .1, lambda: dict(throttle=.6 if c.kmh < 16 else 0)); worst = max(worst, abs((c.q @ Vector((0, 1, 0))).z))
    ok("rocks over the bumps and stays up", .01 < worst < .25 and c.o.x > 60, (worst, c.o))


def t_stage():
    """The test scene without its window: built, moved, drawn, cleaned up."""
    from dirt_digger_mod_maker import ops
    bpy.ops.ddm.template(kind="TIPPER")
    home = bpy.context.scene
    mine = {o.name: o.matrix_world.copy() for o in home.objects}
    count = lambda: (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.curves), len(bpy.data.scenes))
    st = playtest.Stage(home, "TRAILER"); st.close()
    n = count()
    st = playtest.Stage(home, "TRAILER")
    for k in range(240):
        st.fill(1 / 60) if k < 120 else None
        st.step(1 / 60, throttle=1 if k > 120 else 0, levers={"tip": 1} if k > 200 else {})
        st.draw()
    M = st.car.matrix() @ st.car.rest[st.car.root]
    ok("the copy moves", st.car.o.x > -24 and (st.car.show[st.car.root].matrix_basis.translation - M.translation).length < 1e-4)
    ok("there is dirt to see", st.car.bed.volume > 2 and max(v.co.z for v in st.car.heap.data.vertices) > .2)
    ok("the display has its words", "km/h" in playtest.hud_text(st)[0][0] and any("R / F" in x for x in playtest.key_text(st)))
    for p in ("TWO", "THREE", "ONE"):
        st.place(p); st.step(1 / 60); st.draw()
    st.tell(st.sim.put_trailer()); st.step(.1); st.draw()
    ok("the test trailer fits its coupling", st.sim.hitched and st.sim.gap().length < .01, st.say)
    st.close()
    ok("nothing is left behind", count() == n, (n, count()))
    ok("my vehicle hasn't moved", all((home.objects[a].matrix_world.translation - m.translation).length < 1e-6 for a, m in mine.items()))
    bpy.ops.ddm.template(kind="TRAILER")
    st = playtest.Stage(bpy.context.scene)
    ok("a trailer gets a truck to pull it", st.sim.hitched and st.car.kind == "wheeled", st.say)
    for k in range(120):
        st.step(1 / 60, throttle=1); st.draw()
    ok("and moves with it", st.trailer.kmh > 2, st.trailer.kmh)
    st.close()


def t_convoy():
    """Several vehicles on one track: own mods, open scenes and ready ones."""
    import time
    count = lambda: (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.curves), len(bpy.data.scenes))
    rt2 = os.path.join(boot.MODS, "euro_dump_trailer.zip")
    bpy.ops.ddm.open_mod(filepath=rt2)
    rt = bpy.context.scene
    rt.ddm.name = "My trailer"
    bpy.ops.ddm.place(what="TOW")
    rt.ddm.mod_id = "my_trailer"
    ok("a trailer gets a tow point for a second one", Vehicle(rt).one("TOW") is not None and not stops(rt), stops(rt))
    ship(rt, "trailer_with_tow", False)
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "euro_8x4.zip"))
    home = bpy.context.scene
    s = home.ddm
    ok("without a list a ready trailer comes along", playtest.crew(home) == ["TRAILER"])
    bpy.ops.ddm.crew_add(source="SCENE", value=rt.name)
    bpy.ops.ddm.crew_zip(directory=boot.MODS, files=[{"name": "euro_dump_trailer.zip"}])
    bpy.ops.ddm.crew_add(source="READY", value="TIPPER")
    ok("the list has them", [m.name for m in s.crew][0] == "My trailer" and [m.trailer for m in s.crew] == [True, True, False], [m.name for m in s.crew])
    try:
        r = bpy.ops.ddm.crew_zip(directory=boot.MODS, files=[{"name": "test_paint.zip"}])
    except RuntimeError as e:
        r = str(e)
    ok("a paint mod is refused in words", "no vehicle" in str(r) and len(s.crew) == 3, r)
    bpy.ops.ddm.crew_edit(index=2, what="UP")
    ok("the order can change", [m.trailer for m in s.crew] == [True, False, True])
    playtest.Stage(home, playtest.crew(home), True).close()
    n = count()
    st = playtest.Stage(home, playtest.crew(home), True)
    S = st.sim
    T = S.train()
    ok("truck and two own trailers in a row", len(T) == 3 and T[0].kind == "wheeled" and len(S.cars()) == 4 and bpy.context.scene is home, (len(T), st.say))
    other = next(c for c in S.powered() if c is not st.car)
    apart = lambda: min((a.o - b.o).length for a in S.cars() for b in S.cars() if a is not b)
    ok("nobody stands in anybody", abs(other.o.y) > 2.4 and apart() > 2.4, [tuple(c.o) for c in S.cars()])
    for k in range(60):
        st.step(1 / 60); st.draw()
    a = other.o.copy()
    t0 = time.perf_counter()
    for k in range(480):
        st.step(1 / 60, throttle=1, steer=.4 if k > 300 else 0); st.draw()
    cost = (time.perf_counter() - t0) / 8
    print("  time for one second of driving with two trailers: %.2f s" % cost)
    ok("fast enough to drive smoothly", cost < .9, cost)
    ok("the whole train drives", all(c.kmh > 8 for c in T) and all(S.gap(t).length < .03 for t in T[1:]), [(c.kmh, S.gap(c) and S.gap(c).length) for c in T[1:]])
    ok("it bends at both couplings", all(x.q.rotation_difference(y.q).angle > .02 for x, y in zip(T, T[1:])), [x.q.rotation_difference(y.q).angle for x, y in zip(T, T[1:])])
    ok("the parked truck stays and sleeps", other.asleep and (other.o - a).length < .05, (other.asleep, other.o - a))
    for k in range(360):
        st.step(1 / 60, throttle=-1 if st.car.speed > .3 else 0)
    ok("the train brakes to a stop", all(c.v.length < .1 for c in T), [c.kmh for c in T])
    for t in T[1:]:
        while t.bed.volume < 3:
            t.bed.fill(.2, .5)
    for k in range(720):
        st.step(1 / 60, trailer_tip=1)
    st.draw()
    ok("both trailers tip", all(t.bed_angle() > 40 and t.bed.volume < 1 for t in T[1:]), [(t.bed_angle(), t.bed.volume) for t in T[1:]])
    ok("the display counts them", any("Trailer 2 load" in x for x, _ in playtest.hud_text(st)) and any("Tab" in x for x in playtest.key_text(st)))
    ok("H takes the last one off", "unhooked" in S.hitch() and len(S.train()) == 2)
    ok("and H hooks it on again", "hooked on" in S.hitch() and len(S.train()) == 3)
    st.drive_next()
    ok("Tab gives me the other truck", st.car is other and not other.asleep and len(S.train()) == 1)
    for k in range(240):
        st.step(1 / 60, throttle=1); st.draw()
    ok("which drives while the train waits", other.kmh > 8 and T[0].v.length < .05, (other.kmh, T[0].v.length))
    st.place("ONE"); st.drive_next(); st.place("TWO"); st.step(.1); st.place("ONE"); st.step(.1); st.draw()
    ok("the yard is tidy again", apart() > 2.4 and T[0] is st.car, [tuple(c.o) for c in S.cars()])
    st.close()
    ok("nothing is left behind", count() == n, (n, count()))
    s.crew.clear()
    for k in ("TRAILER", "FLATTRAILER", "TRAILER"):
        bpy.ops.ddm.crew_add(source="READY", value=k)
    st = playtest.Stage(home, playtest.crew(home), True)
    ok("three ready trailers in a row", len(st.sim.train()) == 4, st.say)
    for k in range(300):
        st.step(1 / 60, throttle=1)
    ok("and they roll", st.sim.train()[-1].kmh > 5 and all(st.sim.gap(t).length < .05 for t in st.sim.train()[1:]))
    st.close()
    s.crew.clear()
    bpy.ops.ddm.crew_zip(directory=boot.MODS, files=[{"name": "euro_dump_trailer.zip"}])
    bpy.ops.ddm.crew_add(source="READY", value="TRAILER")
    st = playtest.Stage(home, playtest.crew(home), True)
    ok("a trailer without a tow point says why nothing fits behind it", len(st.sim.train()) == 2 and "no tow point" in st.say, st.say)
    st.close()
    bpy.context.window.scene = rt
    bpy.ops.ddm.crew_add(source="SCENE", value=home.name)
    st = playtest.Stage(rt, playtest.crew(rt), True)
    ok("from the trailer's side my own truck pulls", len(st.sim.train()) == 2 and len(st.sim.cars()) == 2 and st.car.name == home.ddm.name, (st.car.name, st.say))
    st.close()


# the R8 from when a hook held its tailgate; later ones use the game's own lock
LATCH = os.environ.get("DDM_LATCH") or os.path.join(boot.PROJECT, "old-versions", "before-kit6", "euro_8x4.zip")


def t_pose():
    """Sliders that move parts right on the model, and that always find back."""
    bpy.ops.ddm.open_mod(filepath=LATCH)
    sc = bpy.context.scene
    up = lambda: bpy.context.view_layer.update()
    place = lambda: {o.name: o.matrix_world.copy() for o in sc.objects}
    far = lambda A, B: max((abs(a - b), n) for n in A for x, y in zip(A[n], B[n]) for a, b in zip(x, y))
    before, sheet0 = place(), json.dumps(build.compile_scene(sc).sheet, sort_keys=True)
    v = Vehicle(sc)
    bed, gate = v.role("BED")[0], v.role("GATE")[0]
    ram = next(r for r in v.rams() if r.b.parent is bed or r.a.parent is bed)
    need0 = {r.a.name: round(r.need) for r in v.rams()}
    long0 = (ram.a.matrix_world.translation - ram.b.matrix_world.translation).length
    bed.ddm.pose = 100; up()
    a = moving.angles(Vehicle(sc))
    ok("the bed goes up on the model", sc.ddm.posing and abs(a[bed] + 48) < .1 and before[bed.name].to_quaternion().rotation_difference(bed.matrix_world.to_quaternion()).angle > .8, a)
    ok("the cylinder's numbers stay true while tipped", {r.a.name: round(r.need) for r in moving.rams(Vehicle(sc))} == need0 and max(need0.values()) > 1e6, need0)
    ok("its cylinder slides out", (ram.a.matrix_world.translation - ram.b.matrix_world.translation).length - long0 > 1.5)
    ok("the hook keeps the tailgate shut", abs(a[gate]) < 12, a[gate])
    sc.ddm.pose_block = False; up()
    a = moving.angles(Vehicle(sc))
    ok("without blocking it hangs open by itself", abs(abs(a[gate]) - 48) < 1, a[gate])
    gate.ddm.pose = 0; sc.ddm.pose_block = True; up()
    bed.ddm.pose = 40; sc.ddm.pose_steer = 100; sc.ddm.pose_ride = 100; up()
    w = next(w for w in v.wheels() if w.ddm.steer)
    ok("wheels turn and rise", before[w.name].to_quaternion().rotation_difference(w.matrix_world.to_quaternion()).angle > .3 and abs(w.matrix_world.translation.z - before[w.name].translation.z - sc.ddm.travel) < .08, w.matrix_world.translation.z)
    bed.ddm.pose = sc.ddm.pose_steer = sc.ddm.pose_ride = 0; up()
    ok("sliders at zero: all as before", not sc.ddm.posing and far(before, place())[0] < 1e-4, far(before, place()))
    bed.ddm.pose = 70; up()
    ok("an export from a tipped model is the same", json.dumps(build.compile_scene(sc).sheet, sort_keys=True) == sheet0 and not sc.ddm.posing)
    up(); ok("and it went back", far(before, place())[0] < 1e-4 and bed.ddm.pose == 0)
    bed.ddm.pose = 70; moving.forget(); bed.ddm.pose = 80; moving.forget(); bpy.ops.ddm.rest(); up()
    ok("finds back even when Blender forgot (undo)", far(before, place())[0] < 1e-4, far(before, place()))
    bed.ddm.pose = 60; up()
    f = os.path.join(boot.OUT, "posed.blend")
    bpy.ops.wm.save_as_mainfile(filepath=f, copy=True); up()
    ok("saving puts it back first", not sc.ddm.posing and far(before, place())[0] < 1e-4)
    bed.ddm.pose = 50; up()
    gate.matrix_basis.translation.x += .2
    bed.ddm.pose = 55; bpy.ops.ddm.check(); up()
    d = (gate.matrix_world.translation - before[gate.name].translation).length
    ok("what I move by hand meanwhile stays moved", abs(d - .2) < .02, d)
    bpy.ops.ddm.template(kind="TRACTOR")
    sc = bpy.context.scene
    b = place()
    for o in Vehicle(sc).role("MOVING"):
        o.ddm.pose = 100; o.ddm.pose_back = 50
    sc.ddm.pose_steer = -100; up(); bpy.ops.ddm.rest(); up()
    ok("also on the tractor", far(b, place())[0] < 1e-4, far(b, place()))


def t_track():
    """Every station, with a truck alone and with a trailer."""
    import time
    from dirt_digger_mod_maker import track
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "euro_8x4.zip"))
    home = bpy.context.scene
    for more in ((), ("TRAILER",)):
        t0 = time.time()
        st = playtest.Stage(home, more, True)
        print("  the track stands after %.1f s" % (time.time() - t0))
        for key, (x, y, yaw, name, hint) in track.STATIONS.items():
            st.place(key)
            w = name + (" with trailer" if more else "")
            high = max(c.o.z for c in st.sim.train())
            for k in range(60):
                st.step(1 / 60)
            c = st.car
            ok(w + ": stands still and upright", c.v.length < .12 and (c.q @ Vector((0, 0, 1))).z > .97 and abs(c.o.z - st.world.bare(*c.o.xy)) < .5, (c.v, c.o, high))
            if key == "EIGHT":
                tail = max(q.at(p).x for q in st.sim.train() for _, p in q.points)
                ok(w + ": the tail is at the edge", -.6 < tail - track.EDGE < .4, tail)
                continue
            worst, lean, low, hit = 0, 0, 9, 0
            c.mode, c.lock = "Low" if key == "SIX" else "2WD", key == "SIX"
            for k in range(60 * {"FOUR": 14, "FIVE": 10, "SIX": 14, "SEVEN": 12}.get(key, 7)):
                st.step(1 / 60, throttle=.7 if c.kmh < (7 if key in ("FOUR", "FIVE") else 15) else 0)
                lean = max(lean, abs((c.q @ Vector((0, 1, 0))).z))
                worst = max(worst, max(w.x for w in c.wheels))
                for q in playtest.springs(st):
                    hit += any(h for _, _, h, _ in q)
            ok(w + ": drives through", c.o.x > x + 15 and (c.q @ Vector((0, 0, 1))).z > .9, (c.o, c.kmh, lean))
            if key in ("FOUR", "SEVEN"):
                ok(w + ": leans", .03 < lean < .35, lean)
            print("     %-28s spring %.0f %% of its way, lean %.0f deg, hits %d" % (w, 100 * worst / c.travel, math.degrees(math.asin(lean)), hit))
        st.draw(); st.close()
    st = playtest.Stage(home, (), True)
    c = st.car
    c.o.z -= .4; st.sim.step(1 / 60)
    ok("says when something scrapes over the ground", any("touches the ground" in x for x, _ in playtest.hud_text(st)), playtest.hud_text(st))
    st.place("EIGHT")
    for k in range(150):
        st.fill(1 / 60); st.step(1 / 60)
    for k in range(60 * 14):
        st.step(1 / 60, levers={"tip": 1, "bed": 1})
    ok("dirt goes over the edge and lies below", st.car.bed.volume < .6 and st.world.piles and st.world.piles[0].base.min() < .1 and abs(st.car.o.z - 2) < .4, (st.car.bed.volume, st.car.o))
    t0 = time.perf_counter()
    for k in range(120):
        st.step(1 / 60, throttle=1); st.draw()
    print("  time for one second of driving: %.2f s" % ((time.perf_counter() - t0) / 2))
    st.close()


def t_wheels():
    """Sizes measured from the model, and the button that sets wheels up."""
    sc, _ = clicked()
    v = Vehicle(sc)
    w = v.wheels()[0]
    r0, b0 = w.ddm.radius, w.ddm.width
    bpy.context.view_layer.update()
    ok("marking measures the wheel", abs(r0 - w.dimensions.x / 2) < .01 and abs(b0 - w.dimensions.z) < .01 or abs(b0 - w.dimensions.y) < .01, (r0, b0, tuple(w.dimensions)))
    w.scale = [x * 1.25 for x in w.scale]
    bpy.context.view_layer.update(); rig.measure_wheels(sc)
    ok("a scaled wheel is measured again by itself", abs(w.ddm.radius / r0 - 1.25) < .02 and abs(w.ddm.width / b0 - 1.25) < .02, (w.ddm.radius, w.ddm.width))
    w.ddm.auto_tyre = False; w.ddm.radius, w.ddm.width = .2, .9
    bpy.ops.ddm.check()
    ok("typed numbers stay", abs(w.ddm.radius - .2) < 1e-5)
    ok("but the check says they don't match", any("don't match the model" in p.text for p in sc.ddm.problems), [p.text for p in sc.ddm.problems])
    bpy.ops.ddm.wheels()
    ok("Set them up for me corrects radius and width", abs(w.ddm.radius / r0 - 1.25) < .02 and abs(w.ddm.width / b0 - 1.25) < .02 and w.ddm.auto_tyre, (w.ddm.radius, w.ddm.width))
    bpy.context.view_layer.update()
    a = box("axle", w.matrix_world.translation.x - .1, w.matrix_world.translation.x + .1, -.1, .8, .35, .55)
    b = box("fender", w.matrix_world.translation.x - .9, w.matrix_world.translation.x + .9, .8, 1.1, 1.0, 1.1)
    old = (w.ddm.radius, w.ddm.width, (w.matrix_world @ Vector(w.ddm.center)).copy())
    pick(a, b, w); bpy.ops.object.join(); bpy.ops.ddm.wheels()
    now = (w.ddm.radius, w.ddm.width, w.matrix_world @ Vector(w.ddm.center))
    ok("an axle and a fender joined to the wheel change nothing", abs(now[0] - old[0]) < .01 and abs(now[1] - old[1]) < .01 and (now[2] - old[2]).length < .02, (old, now))
    from dirt_digger_mod_maker import overlay
    L = overlay.lines(sc)[0]
    ok("the clicked axle shows both edges of its tyres", sum(len(x[2]) == 64 for x in L) == 4, [len(x[2]) for x in L])
    from dirt_digger_mod_maker import tint
    tint.forget()
    v = Vehicle(sc)
    K = tint.wheel(v, w)
    T = np.concatenate([tint.apply(o.matrix_world, tint._kept[k].reshape(-1, 3)) for o, k in K])
    A = v.points(w)
    c, r, b = now[2], now[0], now[1]
    ok("the wheel is coloured, the axle and the fender on it are not", len(T) > 100 and np.hypot(T[:, 0] - c.x, T[:, 2] - c.z).max() < r * 1.05 and np.ptp(T[:, 1]) < b * 1.6 and np.ptp(A[:, 0]) > np.ptp(T[:, 0]) + .2 and A[:, 1].min() < T[:, 1].min() - .2, (len(T), len(A), T.min(0), T.max(0), A.min(0), A.max(0), r, b))
    ok("the other wheels are coloured as a whole", all(sum(len(tint._kept[k]) for _, k in tint.wheel(v, q)) == len(v.corners(q)) for q in v.wheels() if q is not w))
    for z in ("euro_8x4.zip", "test_10x10.zip", "euro_dump_trailer.zip"):
        bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, z))
        sc = bpy.context.scene
        ws = Vehicle(sc).wheels()
        old = [(w.ddm.radius, w.ddm.width, w.ddm.steer) for w in ws]
        ok(z + ": an opened mod keeps its numbers", not any(w.ddm.auto_tyre for w in ws) and not any("don't match the model" in p.text for p in sc.ddm.problems), old[0])
        bpy.ops.ddm.wheels()
        now = [(w.ddm.radius, w.ddm.width, w.ddm.steer) for w in Vehicle(sc).wheels()]
        print("    ", z, "in the mod", [tuple(round(x, 3) for x in q[:2]) for q in old[::2]], "measured", [tuple(round(x, 3) for x in q[:2]) for q in now[::2]])
        if z == "euro_8x4.zip":
            ok("the R8 keeps its two steered axles", [q[2] for q in old] == [q[2] for q in now], now)
        ok(z + ": nothing red afterwards", not stops(sc), stops(sc))


def t_view():
    """Every step shows only what it needs."""
    from dirt_digger_mod_maker import overlay, view
    from dirt_digger_mod_maker.model import wheel_centre
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "euro_8x4.zip"))
    sc = bpy.context.scene
    s = sc.ddm
    hid = lambda *R: {o.hide_get() for o in sc.objects if o.ddm.role in R}
    names = lambda: [t for _, t, _, _ in overlay.lines(sc)[1]]
    pick()
    ok("Start shows everything", hid(*view.OF) == {False} and len(names()) > 12, (hid(*view.OF), names()))
    ok("every label leads to something to click", all(len(a) == len(o) and all(x is not None for x in o) for a, _, _, o in overlay.lines(sc)[1]))
    s.step = "MOVE"
    ok("Moving shows hinges and cylinders", hid("HINGE", "RAM_A", "RAM_B") == {False} and any("Hinge" in n for n in names()), names())
    from dirt_digger_mod_maker import tint
    a = Vehicle(sc).role("RAM_A")[0]
    tube, rod = tint.ends(Vehicle(sc), a)
    C = {o: c for o, _, c in tint.things(sc)}
    ok("tube and rod are coloured, each its own way", tube and rod and C.get(tube, ())[:3] == tint.TUBE and C.get(rod, ())[:3] == tint.ROD, list(C))
    ok("the colour can show through other parts", not s.through and bpy.ops.ddm.see(what="THROUGH") == {"FINISHED"} and s.through and bpy.ops.ddm.see(what="INSIGHT") == {"FINISHED"} and not s.through)
    ok("but no wheels, seat, lamps or blocks", hid("SEAT", "LAMP", "LOAD", "SHAPE") == {True} and not any(w in " ".join(names()) for w in ("driven", "Seat", "weight")), names())
    s.step = "WHEELS"
    soft = sum(v_[2] > v_[1] + .001 for v_ in Vehicle(sc).springs().values()) // 2
    ok("Wheels shows one name per axle, the open axle's spring, warnings and the weight", hid("HINGE") == {True} and sum(n.startswith("Axle") for n in names()) == 4 and sum(n.startswith("Spring:") for n in names()) == 1 and sum("hits the stop" in n for n in names()) == soft, names())
    from dirt_digger_mod_maker import tint
    C = tint.things(sc)
    strong = {o for o, _, c in C if c[3] > .2}
    h = next(iter(strong))
    h.hide_set(True)
    ok("a hidden wheel isn't coloured", h not in {o for o, _, _ in tint.things(sc)})
    h.hide_set(False)
    ok("all wheels are coloured, the open axle stronger", strong and {o for o, _, _ in C} == {q for w in Vehicle(sc).wheels() for q, _ in tint.wheel(Vehicle(sc), w)} and strong == {q for w in overlay.focus_of(Vehicle(sc)) for q, _ in tint.wheel(Vehicle(sc), w)}, (len(C), len(strong)))
    s.axle = 2
    ok("another axle, another focus", {round(wheel_centre(w).x, 1) for w in overlay.focus_of(Vehicle(sc))} == {round(Vehicle(sc).axles()[2], 1)})
    s.axle = 0
    S = Vehicle(sc).springs()
    wheel_x = lambda q: q.matrix_world.translation.x
    pick(Vehicle(sc).wheels()[0])
    ok("a clicked wheel tells its suspension", sum(any(q in n for q in ("Highest", "Hangs", "A load of")) for n in names()) == 3, names())
    ok("and every axle has one name", sum(n.startswith("Axle") for n in names()) == 4 and not any(n.startswith("Spring:") for n in names()), names())
    pick()
    st = playtest.Stage(sc, [], False)
    for k in range(240):
        st.step(1 / 60)
    x0 = [w.x for w in st.car.wheels]
    far = lambda w: min(S, key=lambda q: abs(wheel_x(q) - w.p.x) + abs(q.matrix_world.translation.y - w.p.y))
    ok("the shown range is the one the exported mod drives with", all(abs(S[far(w)][1] - st.car.travel) < 1e-3 and abs(S[far(w)][0] - min(st.car.travel, w.static)) < 2e-3 for w in st.car.wheels), [(S[far(w)], w.static) for w in st.car.wheels])
    ok("the playtest stands where it is modelled", max(abs(x) for x in x0) < .02, x0)
    st.close()
    t0 = s.travel
    s.travel = .02
    ok("too little travel for the load is said", any("hits the stop" in n for n in names()) == any(q[2] > .021 for q in Vehicle(sc).springs().values()), names())
    s.travel = t0
    s.pose_ride = -100
    bpy.context.view_layer.update()
    w = Vehicle(sc).wheels()[0]
    ok("hanging wheels hang as far as shown", abs(moving.springs(Vehicle(sc))[1][w] + S[w][0]) < 1e-4 and S[w][0] > .01, (moving.springs(Vehicle(sc)), S[w]))
    s.pose_ride = 0
    n0 = {w: sum(len(tint._kept[k]) for _, k in tint.wheel(Vehicle(sc), w)) for w in Vehicle(sc).wheels()}
    s.pose_steer, s.pose_rock, s.pose_roll = 100, 100, 30
    bpy.context.view_layer.update()
    tint.forget()
    n1 = {w: sum(len(tint._kept[k]) for _, k in tint.wheel(Vehicle(sc), w)) for w in Vehicle(sc).wheels()}
    ok("steered and tilted the same parts are coloured", s.posing and n0 == n1 and min(n0.values()) > 100, (n0, n1))
    s.pose_steer = s.pose_rock = s.pose_roll = 0
    bpy.ops.ddm.see(what="HINGE")
    ok("a switch adds a marking", hid("HINGE") == {False} and any("Hinge" in n for n in names()))
    s.step = "COLOURS"
    ok("Colours shows none", names() == [] and not overlay.lines(sc)[0] and not tint.things(sc))
    s.step = "WHEELS"
    ok("the step remembers the switch", hid("HINGE") == {False})
    bpy.ops.ddm.see(what="NEEDED")
    ok("back to normal", hid("HINGE") == {True})
    s.step = "OUT"
    seat = next(o for o in sc.objects if o.ddm.role == "SEAT")
    bpy.ops.ddm.goto(target=seat.name, zoom=False)
    ok("Show me brings a hidden handle back", not seat.hide_get() and names() == ["Seat"], names())
    bpy.ops.ddm.check()
    ok("and it stays while it is selected", not seat.hide_get())
    s.step = "MOVE"
    ok("the next step hides it again", seat.hide_get())
    bpy.data.objects["Bed"].ddm.pose = 100
    h = next(o for o in sc.objects if o.ddm.role == "LOAD")
    bpy.context.view_layer.update()
    a = h.matrix_world.copy()
    ok("a hidden handle moves along", abs(a.to_euler().y) > .3, a.to_euler())
    ok("no angle with a minus", not any("at -" in n for n in names()), names())
    ok("the switches don't end the showing", bpy.ops.ddm.see(what="WHEEL") == {"FINISHED"} and s.posing)
    moving.rest(sc)
    from dirt_digger_mod_maker import solid
    bpy.ops.ddm.template(kind="TIPPER")
    t = bpy.context.scene
    t.ddm.step = "SOLID"
    v = Vehicle(t)
    B = solid.blocks(v)
    pack = build.compile_scene(t)
    bpy.context.view_layer.update()
    want = sum(len(build.shapes_for(v, p, p.matrix_world.inverted())) for p in v.role("FRAME", "BED", "GATE", "MOVING") if v.physics(p))
    ok("the automatic blocks are shown, as many as are exported", sum(len(q[3]) for q in B) == want > 5 and any("automatic" in n for _, n, _, _ in overlay.lines(t)[1]), (want, [n for _, n, _, _ in overlay.lines(t)[1]]))
    pick(v.frame)
    bpy.ops.ddm.solid_auto()
    v = Vehicle(t)
    own = [q for q in solid.blocks(v) if q[4]]
    ok("own blocks too, one by one", len(own) == len(build.own_shapes(v, v.frame)) > 2 and any("own block" in n for _, n, _, _ in overlay.lines(t)[1]))
    b = own[0][1]
    z = b.matrix_world.translation.z
    b.location.z += .5; bpy.context.view_layer.update()
    ok("a moved block is shown where it is", abs(next(q for q in solid.blocks(Vehicle(t)) if q[1] is b)[2].translation.z - z - .5) < 1e-4)
    ok("a box has twelve edges", len(solid.edges(*[__import__("numpy").asarray(x) for x in build.hull(build.block(0, 1, 0, 1, 0, 1))])) == 24)
    ok("in Start the blocks stay plain", setattr(t.ddm, "step", "START") is None and not any("block" in n for _, n, _, _ in overlay.lines(t)[1]))
    bpy.context.window.scene = sc
    s.show_lines = False
    ok("all off", names() == [])
    s.show_lines = True
    n, first = 0, None
    for k, _ in view.STEPS:                                  # the export is the same from every step
        s.step = k
        f = os.path.join(boot.OUT, "view_%s.zip" % k)
        bpy.ops.ddm.export(filepath=f, check_existing=False)
        z = zipfile.ZipFile(f)
        q = {i: z.read(i) for i in z.namelist() if not i.endswith(".png")}
        first = first or q
        n += q == first
    ok("the mod is the same whatever is shown", n == len(view.STEPS), n)


def t_load():
    """Who comes along, every bed loaded on its own, the differential lock."""
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "euro_8x4.zip"))
    home = bpy.context.scene
    s = home.ddm
    for k in range(2):
        bpy.ops.ddm.crew_add(source="READY", value="TRAILER")
    bpy.ops.ddm.crew_edit(index=1, what="ON")
    ok("without its tick it stays at home", playtest.crew(home) == ["TRAILER"] and len(s.crew) == 2)
    bpy.ops.ddm.crew_edit(index=0, what="ON")
    ok("the truck can go alone", playtest.crew(home) == [])
    bpy.ops.ddm.crew_edit(index=0, what="ON")
    bpy.ops.ddm.crew_edit(index=1, what="ON")
    st = playtest.Stage(home, playtest.crew(home), True)
    B = st.beds()
    ok("truck and two trailers can be loaded", len(B) == 3 and len({st.name_of(c) for c in B}) == 3, [st.name_of(c) for c in B])

    def run(t, **k):
        for _ in range(int(t * 60)):
            if k.get("b"):
                st.fill(1 / 60)
            st.step(1 / 60)
    vol = lambda: [round(c.bed.volume, 1) for c in B]
    run(1)
    st.load(2, "FULL")
    run(7)
    ok("only the last trailer is full", vol()[:2] == [0, 0] and vol()[2] > .9 * st.full(B[2]), (vol(), st.full(B[2])))
    st.load(1, "HALF")
    run(7)
    ok("half is half", vol()[0] == 0 and abs(vol()[1] / st.full(B[1]) - .5) < .08, (vol(), st.full(B[1])))
    st.load(2, "EMPTY")
    run(.5)
    ok("emptied on its own", vol()[2] == 0 and vol()[1] > 1 and B[2].load < 50, vol())
    st.load(0, "THIS")
    was = vol()
    run(1, b=True)
    ok("B loads the chosen one", vol()[0] > 1 and vol()[1:] == was[1:], vol())
    st.next_target()
    run(1, b=True)
    ok("V goes to the next one", vol()[1] > was[1] + 1, vol())
    ok("the texts can be drawn", any(t.startswith("> Trailer") for t, _ in playtest.hud_text(st)) and "X: diff lock" in playtest.key_text(st)[0], playtest.hud_text(st))
    st.close()

    def apart(lock):
        """One driven side in the air: how differently the two wheels of an axle turn, and how far the truck gets."""
        st = playtest.Stage(home, [], False)
        c = st.car
        c.lock = lock
        left = [w for w in c.wheels if w.driven and w.p.y > 0]
        run_ = 0.0
        for w in left:
            w.k = w.c = 0.0                                  # these springs push no more, so the tyres have no grip
            w.load0 *= .02
        x = c.o.x
        for _ in range(180):
            st.step(1 / 60, throttle=.6)
            run_ = max([run_] + [abs(w.spin - next(q for q in c.wheels if q is not w and abs(q.p.x - w.p.x) < .1).spin) for w in left if w.driven == 2])
        d = c.o.x - x
        st.close()
        return run_, d
    a, b = apart(False), apart(True)
    ok("the lock keeps both wheels of an axle together", b[0] < .05 < a[0], (a, b))
    ok("and gets the truck further", b[1] > a[1] * 1.1 and b[1] > .5, (a, b))


def t_clash():
    """Parts stop each other: the sliders, the check and the playtest."""
    import time
    from dirt_digger_mod_maker import clash, overlay
    cube = lambda x, y, z, s=1: [build.hull(build.block(x, x + s, y, y + s, z, z + s))]
    eye = Matrix.Identity(4)
    c = clash.Clash({"a": cube(0, 0, 0), "b": cube(2, 0, 0), "c": cube(.5, 0, 0)}, {"a": None, "b": None, "c": "a"})
    ok("apart is apart, hinged parts may overlap", c.hits({}) == {})
    h = c.hits({"b": Matrix.Translation((-1.2, 0, 0))})
    ok("overlap is measured", abs(h["a", "b"][0] - .2) < 1e-6 and abs(h["b", "c"][0] - .7) < 1e-6, h)
    h = c.hits({"b": Matrix.Translation((1.3, 1.5, 0)) @ Matrix.Rotation(math.radians(45), 4, "Z") @ Matrix.Translation((-2.5, -.5, 0))})
    ok("turned blocks too", ("a", "b") not in h and ("b", "c") in h, h)
    quiet = {}
    for z in ("euro_8x4.zip", "test_10x10.zip", "test_c4_tipper.zip", "test_a6_hauler.zip", "euro_dump_trailer.zip", "test_m4_forester.zip"):
        bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, z))
        v = Vehicle(bpy.context.scene)
        clash._told.clear()
        t = time.perf_counter()
        r = clash.report(v)
        t1 = time.perf_counter()
        clash.report(v)
        print("    ", z, "%.2f s, again %.3f s" % (t1 - t, time.perf_counter() - t1), [q[:2] for q in r])
        quiet[z] = r
    ok("mods that work in the game get no red text", not any(p.level == "STOP" for z in quiet for p in bpy.context.scene.ddm.problems))
    bpy.ops.ddm.open_mod(filepath=LATCH)
    sc = bpy.context.scene
    v = Vehicle(sc)
    bed, gate, hook = v.one("BED"), v.one("GATE"), next(p for p in v.role("MOVING"))
    up = lambda: bpy.context.view_layer.update()
    t = time.perf_counter()
    gate.ddm.pose = 100; up()
    print("     first slider move: %.2f s" % (time.perf_counter() - t))
    a = moving.angles(Vehicle(sc))[gate]
    ok("the hook holds the gate", abs(a) < 12 and moving.held(Vehicle(sc)).get(gate, (None,))[0] is hook, (a, moving.held(Vehicle(sc))))
    ok("the slider stops there too", gate.ddm.pose < 20, gate.ddm.pose)
    sc.ddm.step = "MOVE"
    ok("and it says so", any("stops" in n for _, n, _, _ in overlay.lines(sc)[1]))
    moving.rest(sc)
    hook.ddm.pose = 100; up()
    gate.ddm.pose = 100; up()
    a = moving.angles(Vehicle(sc))[gate]
    ok("with the hook away it opens", abs(a) > 60 and gate not in moving.held(Vehicle(sc)), (a, moving.held(Vehicle(sc))))
    moving.rest(sc)
    bed.ddm.pose = 100; up()
    A = moving.angles(Vehicle(sc))
    ok("the bed goes right up with the gate still held", abs(A[bed]) > 47 and abs(A[gate]) < 12, A)
    hook.ddm.pose = 100; up()
    A = moving.angles(Vehicle(sc))
    ok("then the hook lets it swing open", abs(A[gate]) > 40, A)
    moving.rest(sc)
    sc.ddm.pose_block = False
    gate.ddm.pose = 100; up()
    ok("switched off, nothing stops it", abs(moving.angles(Vehicle(sc))[gate]) > 70)
    moving.rest(sc)
    sc.ddm.pose_block = True
    says = [q for q in clash.report(Vehicle(sc))]
    sc.ddm.pose_block = False
    bed.ddm.pose = 100; up()
    sc.ddm.pose_block = True
    hook.ddm.pose = 100; up()
    A = moving.angles(Vehicle(sc))
    ok("blocking switched on while tipped measures right", abs(A[bed]) > 47 and abs(A[hook]) > 40, (A, moving.held(Vehicle(sc))))
    moving.rest(sc)
    ok("the check knows the latch", any(q[0] == "TIP" and "holds" in q[1] for q in says) and not any(q[0] == "WARN" for q in says), says)
    h = Vehicle(sc).hinge(hook)
    lo = h.ddm.lo
    h.ddm.lo = -2; up()
    says = clash.report(Vehicle(sc))
    ok("a hook that can't turn away is found", any(q[0] == "WARN" and "can't open" in q[1] for q in says), says)
    h.ddm.lo = lo; up()
    # the playtest: gate held while only the bed goes up, free when the hook opens
    st = playtest.Stage(sc, [], False)
    car = st.car
    print("     levers", {k: (j.part, [r.lever for r in j.rams]) for k, j in car.joint.items()})
    g = car.joint[next(k for k in car.joint if "ate" in k)]
    k_ = car.joint[next(k for k in car.joint if "ook" in k)]
    b_ = car.joint[car.bed.part]
    for _ in range(40):
        st.step(1 / 60)
    keep, k_.rams = k_.rams, []                              # the hook stays shut
    k_.lo = k_.hi = k_.th
    t = time.perf_counter()
    for _ in range(900):
        st.step(1 / 60, levers={"tip": 1})
    cost = (time.perf_counter() - t) / 15
    ok("in the playtest the hook holds the gate too", abs(b_.th) > .7 and abs(math.degrees(g.th)) < 12 and "holds" in st.say + car.say, (math.degrees(b_.th), math.degrees(g.th), car.say, st.say))
    ok("still fast", cost < .5, cost)
    st.close()
    st = playtest.Stage(sc, [], False)
    car = st.car
    g = car.joint[next(k for k in car.joint if "ate" in k)]
    for _ in range(1100):
        st.step(1 / 60, levers={"tip": 1})
    ok("with the hook on its lever the gate swings open", abs(math.degrees(g.th)) > 25, (math.degrees(g.th), {k: math.degrees(j.th) for k, j in car.joint.items()}, car.say))
    for _ in range(1300):
        st.step(1 / 60, levers={"tip": -1})
    print("     lowered", {k: round(math.degrees(j.th), 1) for k, j in car.joint.items()}, car.stopped, car.say)
    st.close()
    for kind in ("TIPPER", "TRAILER", "FLATBED", "TRACTOR"):
        x = new("t" + kind)
        bpy.ops.ddm.template(kind=kind)
        w = [q[1] for q in clash.report(Vehicle(bpy.context.scene)) if q[0] == "WARN"]
        ok("ready %s: nothing hits" % kind.lower(), not w, w)


def t_make():
    """From nothing to a vehicle that can be exported, with own wheels, clicked cylinders, brackets and places."""
    from dirt_digger_mod_maker import make, points, rig
    from dirt_digger_mod_maker.model import wheel_centre
    from mathutils import Vector
    up = lambda: bpy.context.view_layer.update()
    stops = lambda s: [p.text for p in s.ddm.problems if p.level == "STOP"]
    bpy.ops.ddm.scratch(name="Scratch")
    sc = bpy.context.scene
    v = Vehicle(sc)
    ok("a frame to begin with", v.frame is not None and abs(v.points(v.frame)[:, 2].max() - 1.02) < .01)
    bpy.ops.mesh.primitive_cylinder_add(radius=.5, depth=.3, location=(2.4, 1.0, .7), vertices=32)        # like Blender makes it: standing on its end
    bpy.ops.ddm.rig_wheel(side=1.0, pair=True, axles=1, ground=True, steer=True, drive="4WD")
    W = Vehicle(sc).wheels()
    ok("my wheel is rigged", len(W) == 2 and all(abs(q.ddm.radius - .5) < .01 and abs(q.ddm.width - .3) < .01 and q.ddm.steer for q in W), [(q.ddm.radius, q.ddm.width) for q in W])
    ok("turned, on the ground, left and right", sorted(tuple(round(x, 2) + 0 for x in wheel_centre(q)) for q in W) == [(2.4, -1.0, .5), (2.4, 1.0, .5)], [wheel_centre(q) for q in W])
    bpy.ops.mesh.primitive_cylinder_add(radius=.5, depth=.3, location=(-1.2, 1.0, .5), rotation=(math.radians(90), 0, 0), vertices=32)
    bpy.ops.ddm.rig_wheel(side=.95, pair=True, axles=2, gap=1.3, steer=False, drive="YES")
    v = Vehicle(sc)
    ok("two more axles from one wheel", len(v.wheels()) == 6 and len(v.axles()) == 3 and len({q.data for q in v.wheels()}) == 2, v.axles())
    bpy.ops.ddm.add(kind="CAB", at=2.2, height=1.2)
    bpy.ops.ddm.add(kind="BED", length=4.2, at=-1.3, height=1.372, wall=1.0)
    v = Vehicle(sc)
    ok("cab, seat and a tipping bed", v.one("SEAT") and v.one("BED") and v.one("GATE") and v.one("LOAD") and v.one("RAM_A"))
    n = len(sc.objects)
    bpy.ops.ddm.add(kind="BED")
    ok("no second bed", len(sc.objects) == n)
    bpy.ops.ddm.check()
    ok("nothing is missing", not stops(sc), stops(sc))
    # a moving part of my own with clicked hinge and cylinder
    bpy.ops.ddm.add(kind="BOX", length=.8, width=.5, wall=.1, at=0, height=2.0)
    arm = bpy.context.object
    arm.matrix_world.translation = (3.9, 0, 1.3); up()
    bpy.ops.ddm.mark(role="MOVING")
    v = Vehicle(sc)
    h = make.put_hinge(sc, arm, (3.5, .2, 1.1)); up()
    ok("the hinge goes to the click", (h.matrix_world.translation - Vector((3.5, 0, 1.1))).length < .001, h.matrix_world.translation)
    h.ddm.model = True
    out, bad = make.put_ram(sc, ((3.5, .05, .80), (1, 0, 0), v.frame), ((4.1, .05, 1.3), (0, 0, -1), arm), False)
    up(); build.draw_rams(sc); up()
    r = Vehicle(sc).ram(out[0]) if out else None
    ok("a cylinder between two clicks", r and r.ok and r.moves is arm and abs(r.A.y) < 1e-6, (bad, r and r.bad))
    out2, bad = make.put_ram(sc, ((4.1, .05, 1.3), (0, 0, -1), arm), ((3.5, .05, .80), (1, 0, 0), v.frame), True)
    up()
    ok("clicked the other way round it still knows, also as a pair", len(out2) == 2 and not bad and all(Vehicle(sc).ram(a).moves is arm for a in out2), bad)
    for a in out2:
        rig.remove_ram(sc, a)
    _, bad = make.put_ram(sc, ((0, 0, 1), (0, 0, 1), v.frame), ((1, 0, 1), (0, 0, 1), v.frame), False)
    ok("both on one part is explained", "Both ends" in bad, bad)
    build.draw_rams(sc); up()
    hoist = next(q for q in Vehicle(sc).role("RAM_A") if "Hoist" in q.name)       # the ready bed's cylinder has brackets of its own
    E = [o for o in sc.objects if o.ddm.made in make.FIT and o.ddm.partner is not hoist]
    ok("ears at both ends and a modelled hinge", sorted(o.ddm.made for o in E) == ["EAR_A", "EAR_B", "HINGE_A", "HINGE_B"] and all(len(o.data.polygons) > 12 for o in E), [(o.ddm.made, len(o.data.polygons)) for o in E])
    a = out[0]
    was = next(o for o in E if o.ddm.made == "EAR_A").matrix_world.translation.copy()
    a.location.z -= .1; up(); build.draw_rams(sc); up()
    now = next(o for o in sc.objects if o.ddm.made == "EAR_A" and o.ddm.partner is not hoist).matrix_world.translation
    ok("the ears follow", abs((was - now).z - .1) < .01, (was, now))
    n = len(Vehicle(sc).parts())
    bpy.ops.ddm.own_parts(name=a.name)
    ok("made mine: selectable, stays, exports the same", a.ddm.own_tube and a.ddm.own_rod and not a.ddm.own_tube.hide_select and not a.ddm.brackets and len(Vehicle(sc).parts()) == n and sum(o.ddm.made in make.FIT and o.ddm.partner is not hoist for o in sc.objects) == 2, n)
    # the dump area
    L = Vehicle(sc).load_box()
    make.put_dump(sc, "TOP", Vector((0, 0, L[0].z + L[3] + .2))); up()
    M = Vehicle(sc).load_box()
    make.put_dump(sc, "REAR", Vector((L[0].x + .3, 0, 0))); up()
    N = Vehicle(sc).load_box()
    ok("clicked edges move only that edge", abs(M[3] - L[3] - .2) < .001 and abs(M[1] - L[1]) < .001 and abs(N[1] - L[1] + .3) < .001 and abs(N[0].x - L[0].x - .3) < .001, (L, M, N))
    bpy.ops.ddm.dump_fit()
    ok("and it fits itself again", Vehicle(sc).volume() > 5, Vehicle(sc).volume())
    # places with ready models
    before = len(build.compile_scene(sc).sheet["bodies"])
    for role, lamp in [("SEAT", ""), ("CAM", ""), ("EXIT", ""), ("TOW", ""), ("COM", "")] + [("LAMP", k) for k, _ in points.LAMPS]:
        bpy.ops.ddm.point(role=role, lamp=lamp, how="MODEL")
        H = points.have(sc, role, lamp)
        ok("ready model: %s%s" % (role, lamp), H and all(h.ddm.partner and h.parent is h.ddm.partner and (h.ddm.partner.matrix_world.translation - h.matrix_world.translation).length < 1e-3 for h in H) and len(H) == (2 if role == "LAMP" else 1), H)
    v = Vehicle(sc)
    tow = v.one("TOW")
    for k in ("ball", "pintle", "eye"):
        tow.ddm.tow = k
        build.draw_rams(sc)
        ok("the model follows the kind: " + k, tow.ddm.partner.data["ddm_key"] == "TOW" + k)
    v = Vehicle(sc)
    ok("places export where they are, helpers don't", len(build.compile_scene(sc).sheet["bodies"]) == before and sum(o.ddm.role == "HELPER" for o in sc.objects) == 3 and not any(o.ddm.role == "HELPER" for q in v.parts() for o in v.details(q)), before)
    t0 = tow.matrix_world.translation.copy()
    tow.ddm.partner.location.z += .07; up()
    ok("model and place move together", abs(tow.matrix_world.translation.z - t0.z - .07) < 1e-4)
    build.draw_rams(sc); up()
    bpy.data.objects.remove(tow.ddm.partner, do_unlink=True); up()
    build.draw_rams(sc); up()
    ok("deleted model: the place stays there", tow.parent is v.frame and abs(tow.matrix_world.translation.z - t0.z - .07) < 1e-3 and tow.ddm.partner is None, (tow.parent, tow.matrix_world.translation, t0))

    # places tied to what exists
    def mine(name, at, size, ball=False):
        if ball:
            bpy.ops.mesh.primitive_uv_sphere_add(radius=.025, location=at)
        else:
            bpy.ops.mesh.primitive_cube_add(size=1, location=at)
        o = bpy.context.object
        if not ball:
            o.scale = size
        o.name = name; up()
        return o
    tow.ddm.tow = "ball"
    o = mine("MyBall", (-4.2, 0, .62), None, True)
    bpy.ops.ddm.point(role="TOW", how="LINK"); up()
    ok("my own tow ball", (tow.matrix_world.translation - Vector((-4.2, 0, .62))).length < .004 and o.parent is v.frame, tow.matrix_world.translation)
    o = mine("MyLamp", (3.6, .9, .8), (.1, .3, .2))
    bpy.ops.ddm.point(role="LAMP", lamp="head", how="LINK"); up()
    H = points.have(sc, "LAMP", "head")
    ok("my own headlight, copied to the other side", sorted(tuple(round(x, 2) for x in h.matrix_world.translation) for h in H) == [(3.66, -.9, .8), (3.66, .9, .8)] and len({h.ddm.partner for h in H}) == 2, [h.matrix_world.translation for h in H])
    o = mine("MyBar", (-3.9, 0, .7), (.1, 2.2, .15))
    bpy.ops.ddm.point(role="LAMP", lamp="tail", how="LINK"); up()
    H = points.have(sc, "LAMP", "tail")
    ok("one light bar for both tail lights", len(H) == 2 and {round(h.matrix_world.translation.y, 2) for h in H} == {.88, -.88} and all(h.ddm.partner is o for h in H) and (H[0].matrix_world.to_3x3() @ Vector((1, 0, 0))).x < -.9, [h.matrix_world for h in H])
    for role, at in (("SEAT", (2.2, .5, 1.8)), ("EXIT", (2.2, 2.3, .4)), ("CAM", (2.3, .5, 2.4))):
        o = mine("My" + role, at, (.4, .4, .4))
        bpy.ops.ddm.point(role=role, how="LINK"); up()
        q = Vehicle(sc).one(role)
        ok("my own " + role, q.ddm.partner is o and abs(q.matrix_world.translation.x - at[0]) < .01 and abs(q.matrix_world.translation.y - at[1]) < .01)
    bpy.ops.ddm.point(role="SEAT", how="FREE")
    ok("let go: mine stays", Vehicle(sc).one("SEAT").ddm.partner is None and "MySEAT" in sc.objects)
    o = mine("MyTub", (0, 0, 2.2), (3, 2, .8))
    bpy.ops.ddm.point(role="LOAD", how="LINK"); up()
    ok("my own tub as dump area", abs(Vehicle(sc).load_box()[0].z - 1.92) < .03, Vehicle(sc).load_box())
    bpy.ops.ddm.point(role="LOAD", how="MODEL")
    ok("a ready tub round it", any(q.name.startswith("Tub") for q in sc.objects))
    bpy.ops.ddm.check()
    ok("still ready for the game", not stops(sc), stops(sc))
    f = os.path.join(boot.OUT, "scratch.zip")
    bpy.ops.ddm.export(filepath=f)
    bpy.ops.ddm.open_mod(filepath=f)
    q = bpy.context.scene
    ok("exported and opened again", len(Vehicle(q).wheels()) == 6 and len(Vehicle(q).role("LAMP")) == 10 and Vehicle(q).one("TOW").ddm.tow == "ball" and not stops(q), (len(Vehicle(q).role("LAMP")), stops(q)))
    # a trailer from nothing
    bpy.ops.ddm.scratch(kind="trailer", name="T", length=5)
    sc = bpy.context.scene
    bpy.ops.ddm.add(kind="WHEELS", axles=2, at=0, drive="NO", beam=True)
    bpy.ops.ddm.add(kind="DECK", length=5, at=0, height=1.3)
    for r in ("HITCH", "JACK", "TOW"):
        bpy.ops.ddm.point(role=r, how="MODEL")
    for k in ("ball", "eye"):
        Vehicle(sc).one("HITCH").ddm.hitch = k
        build.draw_rams(sc)
    bpy.ops.ddm.check()
    ok("a trailer from nothing", not stops(sc) and len(Vehicle(sc).wheels()) == 4, stops(sc))


def t_menu():
    """The panel in the view holds everything the sidebar has, in every state."""
    import re
    from dirt_digger_mod_maker import panel, ui, view
    src = open(ui.__file__, encoding="utf-8").read()

    def leaves(p):
        for k in p.kids:
            if isinstance(k, panel.Leaf):
                yield k
            else:
                yield from leaves(k)
    seen_ops, seen_props = set(), set()

    def take():
        sc = bpy.context.scene
        was = sc.ddm.step
        for tab in ("PART", "BUILD", "VIEW"):
            for q in leaves(panel.fill(bpy.context, tab)):
                seen_ops.add(q.idname); seen_props.add(q.name)
        for st, _ in view.steps(sc):
            sc.ddm.step = st
            L = list(leaves(panel.fill(bpy.context, "STEP")))
            for q in L:
                seen_ops.add(q.idname); seen_props.add(q.name)
            if len(L) < 2:
                ok("step %s has content" % st, False, len(L))
        sc.ddm.step = was
    class Open(dict):
        def get(self, k, d=None):
            return True
    shut, panel.opened = panel.opened, Open()
    for z in ("euro_8x4.zip", "euro_dump_trailer.zip"):
        bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, z))
        sc = bpy.context.scene
        v = Vehicle(sc)
        v.hinge(v.one("BED")).ddm.model = True
        for o in [v.frame, v.one("BED"), v.one("GATE"), v.wheels()[0], v.one("RAM_A"), v.one("HINGE"), v.one("LOAD"), v.one("LAMP"), v.one("TOW") or v.one("HITCH"), v.one("SEAT") or v.one("JACK")]:
            if o:
                pick(o)
                if o.ddm.role == "RAM_A":
                    o.ddm.draw_ram = True
                take()
        sc.ddm.auto_ride = False; sc.ddm.auto_drive = False
        v.one("GATE").ddm.gate = "GAME"
        pick(v.one("GATE"))
        take()
    bpy.ops.ddm.template(kind="TIPPER")
    bpy.ops.ddm.check()
    bar, view.bar_on = view.bar_on, lambda: False            # without the buttons below, the panel has their sliders
    Vehicle(bpy.context.scene).wheels()[0].ddm.rock = 5
    take()
    view.bar_on = bar
    q = Vehicle(bpy.context.scene).one("RAM_A")
    pick(q)
    take()
    q.ddm.mount = "PIN"; bpy.context.scene.ddm.ram_follow = False
    take()
    bpy.context.scene.ddm.ram_follow = True
    bpy.ops.ddm.crew_add(source="READY", value="TRAILER"); bpy.ops.ddm.crew_add(source="READY", value="TRAILER")
    take()
    sc = bpy.context.scene
    f = Vehicle(sc).wheels()
    f[-1].ddm.steer = True                                   # steers at both ends: the modes appear
    sc.ddm.step = "MOVE"
    bpy.ops.ddm.axle(index=len(Vehicle(sc).axles()) - 1, what="STEER")
    take()
    bpy.ops.ddm.template(kind="FLATTRAILER")
    bpy.ops.ddm.add(kind="RAMPS")
    sc = bpy.context.scene
    pick(next(o for o in Vehicle(sc).role("MOVING") if o.ddm.ramp))
    take()
    g = sc.ddm.groups[0]                                     # the two ramps came as one group: its row opened, and unlike blocks
    g.open = True
    sc.ddm.step = "SOLID"
    take()
    bpy.ops.ddm.solid_auto()
    g.mirror = False
    o = bpy.context.object
    o.location.x += .2
    bpy.context.view_layer.update()
    take()
    bpy.ops.object.mode_set(mode="EDIT")                     # the button for a block round picked faces
    take()
    bpy.ops.object.mode_set(mode="OBJECT")
    sc.ddm.step = "MOVE"
    bpy.ops.ddm.ungroup(gid=g.gid)                           # alone again, a ramp offers to group with the other
    take()
    bpy.ops.ddm.point(role="TIE", how="ROWS")
    take()
    bpy.ops.ddm.template(kind="TIPPER")
    bpy.ops.ddm.paint_new(source="SCENE")
    for k in ("HAZARD", "STRIPE"):
        bpy.ops.ddm.sticker(kind=k)
    bpy.context.scene.ddm.liveries[0].every = False
    take()
    bpy.ops.ddm.blocks_new()
    for k in ("RAMP", "FENCE"):
        bpy.ops.ddm.block_add(kind=k)
        take()
    q = next(o for o in bpy.context.scene.objects if o.ddm.piece.kind == "ramp")
    q.ddm.piece.auto_mass = False
    bpy.ops.mesh.primitive_cube_add(size=1)
    bpy.ops.ddm.block_own()
    take()
    bpy.ops.ddm.block_hull(what="OWN")
    take()
    # kit 7: pictures, levers of their own, a steering hinge that rolls
    import struct, zlib
    bpy.ops.ddm.template(kind="TIPPER")
    sc = bpy.context.scene
    raw = b"".join(b"\x00" + b"\x80\x20\x20" * 8 for _ in range(8))
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    one = b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b"")
    for layer, kind, lid in (("base", "color", ""), ("base", "roughness", ""), ("wear", "color", ""), ("dirt", "color", ""), ("livery", "color", "blue")):
        build.tex_add(sc, layer, kind, "p.png", one, -1, lid, "Blue")
    sc.ddm.tex_mapping = "box"
    bpy.ops.ddm.lever_add(name="mast")
    bpy.ops.ddm.lever_add(name="aux1")
    sc.ddm.levers[0].pad = "left_x"
    sc.ddm.levers[1].pad = "PAIR"
    pick(Vehicle(sc).frame)
    take()
    adt = os.path.join(boot.KIT7, "examples", "packs", "example_adt.zip")
    if os.path.exists(adt):
        bpy.ops.ddm.open_mod(filepath=adt)
        sc = bpy.context.scene
        pick(Vehicle(sc).bends().ddm.target)
        take()
    bpy.ops.ddm.template(kind="EXCAVATOR")                   # what only a tracked machine's steps show
    pick(next(o for o in Vehicle(bpy.context.scene).parts() if o.name.startswith("Turret")))
    take()
    bpy.ops.ddm.edges()                                      # a clicked bucket edge has its own button
    pick(Vehicle(bpy.context.scene).one("EDGE"))
    take()
    bpy.context.scene.ddm.kind = "attachment"                # what only an attachment's panel shows
    take()
    want = set(re.findall(r'"(ddm\.[a-z_]+)"', src)) - {"ddm.own", "ddm.playtest_stop", "ddm.play_tap", "ddm.fix_all", "ddm.folder", "ddm.official", "ddm.fix", "ddm.rest", "ddm.crew_add", "ddm.crew_zip", "ddm.check", "ddm.place", "ddm.width"}
    ok("every button of the menu is in the panel", not want - seen_ops, want - seen_ops)
    names = set(re.findall(r'\.prop\([a-z_.()]+, "([a-z_0-9]+)"', src)) - {"folded", "keep_picture", "menu", "side", "bar", "big", "wide", "pose_back", "play_ready", "ui_scale"}
    ok("every setting too", not names - seen_props, names - seen_props)
    # laid out: nothing outside, nothing on top of each other
    b = panel.Book()
    b.k, b.f = 1.0, 13.0
    for tab in ("STEP", "PART", "BUILD", "VIEW"):
        for w in (200, 280, 560):
            b.items, b.cards = [], []
            h = b.lay(panel.fill(bpy.context, tab), 0, 0, w, 1.0, True, False)
            R = [(q.x, q.y, q.w, q.h, q.text) for q in b.items if q.kind not in ("GAP", "LINE")]
            out = [r for r in R if r[0] < -.5 or r[0] + r[2] > w + .5 or r[2] < 8]
            hit = [(p[4], q[4]) for i, p in enumerate(R) for q in R[i + 1:] if p[0] < q[0] + q[2] - .5 and q[0] < p[0] + p[2] - .5 and p[1] < q[1] + q[3] - .5 and q[1] < p[1] + p[3] - .5]
            ok("%s at %d: all inside, none covered" % (tab, w), not out and not hit and h > 50, (out[:3], hit[:3]))
    # one thing is open at a time, and nothing is there twice
    panel.opened = shut
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "euro_8x8_offroad.zip"))
    sc = bpy.context.scene
    sc.ddm.step = "WHEELS"
    L = lambda: list(leaves(panel.fill(bpy.context, "STEP")))
    line = lambda: [q for q in L() if q.idname == "ddm.axle" and q.props.what == "PICK"]
    for i in (2, 0):
        bpy.ops.ddm.axle(index=i, what="PICK")
        ok("axle %d opens, the others are one line" % (i + 1), [q.on for q in line()] == [k == i for k in range(4)] and sum(q.idname == "ddm.axle" and q.props.what == "COPY" for q in L()) == 1, [(q.text, q.on) for q in line()])
    ok("the bottom only tries things out", not {q.name for q in L()} & {"pose_steer", "pose_ride", "pose_rock", "pose_roll"} and all(k[0] == "*" for k, *_ in view.sliders(sc)), view.sliders(sc))
    w = next(q for q in Vehicle(sc).wheels() if q.ddm.steer)
    sc.ddm.pose_steer = 50; bpy.context.view_layer.update()
    side = (w.matrix_world.to_quaternion() @ Vector((0, 1, 0))) - (build.world_of(w) if hasattr(build, "world_of") else w.matrix_world).to_quaternion() @ Vector((0, 1, 0))
    x = w.matrix_world.to_3x3() @ Vector((0, 1, 0))
    if x.y < 0:
        x = -x
    ok("left is left", (x.x < 0) == ("left" in view.pose_text("pose_steer", 50)), (tuple(x), view.pose_text("pose_steer", 50)))
    moving.rest(sc)
    w = next(q for q in Vehicle(sc).wheels() if q.matrix_world.translation.y > .3)
    w.ddm.rock = 8
    z = w.matrix_world.translation.z
    sc.ddm.pose_rock = 100; bpy.context.view_layer.update()
    ok("and up is up", (w.matrix_world.translation.z > z) == view.pose_text("pose_rock", 100).endswith("left up"), w.matrix_world.translation.z - z)
    moving.rest(sc)
    sc.ddm.step = "PLACES"
    for role in ("SEAT", "TOW"):
        bpy.ops.ddm.point(role=role, how="PLACE")
        ok(role + " is the open one", sum(q.idname == "ddm.point" and q.on for q in L()) == 1 and sum(q.idname == "ddm.point" and q.props.how == "LINK" for q in L()) == 1)
    n = {}
    for a, _ in view.STEPS:
        sc.ddm.step = a
        n[a] = len(L())
    print("     entries per step", n)
    ok("no step is overloaded", max(n.values()) <= 42, n)
    # values and presses
    s = bpy.context.scene.ddm
    ok("numbers read well", panel.number(s, "travel").endswith("cm") and "." not in panel.number(s, "payload") and view.pose_text("pose_steer", -40).endswith("left"), (panel.number(s, "travel"), panel.number(s, "payload")))
    a = s.auto_ride
    panel.press(bpy.context, panel.Leaf("TICK", "x", data=s, name="auto_ride", on=a))
    ok("a tick switches", s.auto_ride != a)
    panel.press(bpy.context, panel.Leaf("TAB", "", value="BUILD"))
    ok("a tab opens", s.tab == "BUILD")
    p = panel.Paper()
    p.operator("ddm.step").to = "SOLID"
    panel.press(bpy.context, p.kids[0])
    ok("a button works with its settings", s.step == "SOLID", s.step)


def t_site(more=None, only=None):
    """The work site: every road driven by an autopilot, loading, delivering, running into things."""
    import time
    import numpy as np
    from dirt_digger_mod_maker import land
    from mathutils import Vector
    L = land.land()
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "euro_8x4.zip"))
    home = bpy.context.scene
    up = lambda q: (q.q @ Vector((0, 0, 1))).z

    def follow(st, W, fast, sec, back=False):
        """Steers along a line. Returns how far it got, the most it leaned, and the wheels that spun."""
        c, best, lean, t = st.car, 0, 0, 0
        W = W[::-1] if back else W
        far = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(W[:, :2], axis=0).T))])
        i = int(np.argmin(np.hypot(W[:, 0] - c.o.x, W[:, 1] - c.o.y)))
        while t < sec and best < far[-1] - 12:
            f = c.q @ Vector((1, 0, 0))
            px, py = c.o.x + f.x * 2, c.o.y + f.y * 2
            i += int(np.argmin(np.hypot(W[i:i + 60, 0] - px, W[i:i + 60, 1] - py)))
            best = max(best, far[i])
            a = W[min(len(W) - 1, int(np.searchsorted(far, far[i] + 7 + c.kmh * .12)))]
            err = (math.atan2(a[1] - py, a[0] - px) - math.atan2(f.y, f.x) + math.pi) % (2 * math.pi) - math.pi
            for _ in range(4):
                st.step(1 / 60, throttle=1 if c.kmh < fast else -1 if c.kmh > fast + 8 else 0, steer=max(-1, min(1, err * 2.2)))
            t += 4 / 60
            lean = max(lean, abs((c.q @ Vector((0, 1, 0))).z))
        return best, far[-1], lean, t
    for more in ((),) if more is None else (more,):
        st = playtest.Stage(home, more, True)
        w = " with trailer" if more else ""
        for key, road, fast, sec, back in (("QUARRY", "haul", 18, 0, False), ("FOREST", "forest", 10, 240, False), ("MOUNTAIN", "mountain", 14, 170, False)):
            st.place(key)
            for k in range(150):
                st.step(1 / 60)
            c = st.car
            ok(key + w + ": stands", c.v.length < .4 and up(c) > .95, (c.v, up(c), c.o))
            if not sec or only != key:
                continue
            c.mode, c.lock = ("4WD", True) if key == "FOREST" else ("2WD", False)
            got, whole, lean, t = follow(st, L.way[road], fast, sec)
            ok(key + w + ": driven to the end", got > whole - 14 and up(c) > .9, (round(got), round(whole), c.o, c.kmh))
            print("     %s%s: %.0f of %.0f m in %.0f s, leaned %.0f deg" % (key, w, got, whole, t, math.degrees(math.asin(lean))))
        if only is None:
            st.place("QUARRY")
            c = st.car; c.mode, c.lock = "2WD", False
            for k in range(60 * 40):                         # up to the silo, stop under it
                b = c.bed
                p = (c.matrix() @ c.D[b.part]).inverted() @ Vector((land.CHUTE[0], land.CHUTE[1], c.o.z + 2)) - b.o
                st.step(1 / 60, throttle=.5 if p.x > b.L / 2 and c.kmh < 7 else 0, hand=p.x <= b.L / 2)
            ok("the silo fills the bed", c.bed.volume > st.full(c) * .9, c.bed.volume)
            print("     loaded %.1f m3, %.1f t" % (c.bed.volume, c.load / 1000))
            st.place("ONE")
            c.o = Vector((-57, 70, 0)); c.q = Quaternion((0, 0, 1), math.radians(90))
            got, whole, lean, t = follow(st, L.way["haul"], 25, 60)
            ok("loaded over the bridge and up the haul road", got > whole - 14 and up(c) > .95, (got, whole, c.o))
            st.place("CRUSHER")
            for k in range(60 * 45):
                tail = min(c.at(p).x for _, p in c.points)
                st.step(1 / 60, throttle=-.6 if c.kmh > -7 else 0)
            ok("backs up until the bumper stops it, without a brake", abs(c.o.z - land.DOCK[2]) < .6 and tail > land.DOCK[0] - 2.5, (c.o, tail))
            v = c.bed.volume
            for k in range(60 * 22):
                st.step(1 / 60, hand=True, levers={"tip": 1, "bed": 1})
            ok("the crusher counts it", st.sim.world.delivered > v * .85 and st.trips == 1 and any("Delivered" in x for x, _ in playtest.hud_text(st)), (v, st.sim.world.delivered, st.trips))
            st.draw()
            x, y, r, top = max((q for Q in L.things.values() for q in Q if -60 < q[0] < 120 and -75 < q[1] < -66), key=lambda q: q[2])
            st.place("ONE")
            c.o = Vector((x - 14, y, 0)); c.q = Quaternion()
            for k in range(60 * 5):
                st.step(1 / 60, throttle=1)
            ok("a tree stops a truck", max(c.at(p).x for _, p in c.points) < x + r + .6 and up(c) > .9, (c.o, x))
        t0 = time.perf_counter()
        st.place("FOREST")
        for k in range(120):
            st.step(1 / 60, throttle=1); st.draw()
        print("     one second there takes %.2f s" % ((time.perf_counter() - t0) / 2))
        st.close()
    ok("slippery in the mud, firm on the road", land.surface(*L.way["forest"][int(np.argmin(np.abs(L.way["forest"][:, 5] - 150))), :2])[0] < .5 < .8 <= land.surface(*L.way["mountain"][400, :2])[0])



def t_forest():
    t_site((), "FOREST")


def t_forest2():
    t_site(("TRAILER",), "FOREST")


def t_mountain():
    t_site(("TRAILER",), "MOUNTAIN")


def t_follow():
    """Cylinders that go along with their points: own models, the switch, pairs, mounts, sizes, sliders."""
    import time
    import numpy as np
    from dirt_digger_mod_maker import follow, make, moving
    up = lambda: bpy.context.view_layer.update()

    def pts(o):
        a = np.empty(len(o.data.vertices) * 3, "f4"); o.data.vertices.foreach_get("co", a)
        M = np.array(o.matrix_world)
        return a.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]

    def line(o, A, B):
        """(how far the middle of the body is from the line, from and to along it)"""
        P = pts(o) - np.array(A); u = np.array((B - A).normalized()); s = P @ u
        m = P - s[:, None] * u
        return float(np.linalg.norm((m.max(0) + m.min(0)) / 2)), float(s.min()), float(s.max())

    def move(sc, o, d):
        o.matrix_world.translation += Vector(d); up(); build.draw_rams(sc); up()
    bpy.ops.ddm.open_mod(filepath=LATCH)
    sc = bpy.context.scene
    v = Vehicle(sc); a = next(o for o in v.role("RAM_A") if "Hoist" in o.name); b, tube, rod = a.ddm.partner, a.ddm.own_tube, a.ddm.own_rod
    r0 = v.ram(a); t0, p0, q0 = line(tube, r0.A, r0.B), pts(tube), pts(rod)
    c0, s0 = a.ddm.closed, a.ddm.stroke
    ok("opening a mod changes nothing", a.ddm.known[0] and abs(c0 - 2.327) < .002 and a.ddm.mount == "NONE" and t0[0] < .02, (c0, t0))
    move(sc, a, (.07, 0, -.03))
    r = Vehicle(sc).ram(a); t1 = line(tube, r.A, r.B); R1 = line(rod, r.B, r.A)
    ok("the tube goes to its new point and points at the other end", t1[0] < .02 and abs(t1[1] - t0[1]) < .005, (t0, t1))
    ok("the rod too", R1[0] < .02, R1)
    ok("both get as much shorter as the cylinder", abs((t1[2] - t0[2]) - (a.ddm.closed - c0)) < .004 and a.ddm.closed < c0 - .05, (t0, t1, c0, a.ddm.closed))
    ok("the stroke is right again", abs(a.ddm.closed - follow.short(r)) < .001 and abs(a.ddm.stroke - (max(r.lengths) - min(r.lengths) + .008)) < .001, (a.ddm.closed, a.ddm.stroke))
    ok("a new bracket only where the point moved", a.ddm.mount == "PIN" and b.ddm.mount == "NONE" and [o.ddm.made for o in sc.objects if o.ddm.made in make.FIT] == ["EAR_A"])
    move(sc, a, (-.07, 0, .03))
    ok("and back: exactly as it was", np.abs(pts(tube) - p0).max() < .002 and np.abs(pts(rod) - q0).max() < .002 and abs(a.ddm.closed - c0) < .001 and abs(a.ddm.stroke - s0) < .002, (np.abs(pts(tube) - p0).max(), np.abs(pts(rod) - q0).max()))
    a.ddm.mount = "NONE"
    for back in (1, 0):                                      # a drag in small steps, cancelled and not cancelled
        for k in [1] * 6 + [-1] * 6 * back:
            a.matrix_world.translation.x += .01 * k; up(); build.draw_rams(sc, live=True); up()
        during = a.ddm.mount
        build.draw_rams(sc); up()
        ok("a drag that is %s" % ("cancelled leaves no bracket" if back else "finished brings one"), during == "NONE" and a.ddm.mount == ("NONE" if back else "PIN"), (during, a.ddm.mount))
    move(sc, a, (-.06, 0, 0)); a.ddm.mount = "NONE"; build.draw_rams(sc)
    sc.ddm.ram_follow = False
    move(sc, a, (.06, 0, 0)); build.draw_rams(sc)
    ok("switched off: only the point moves", np.abs(pts(tube) - p0).max() < 1e-4 and abs(a.ddm.closed - c0) > .04 and follow.pending(Vehicle(sc).ram(a)))
    bpy.ops.ddm.check()
    ok("the check says so", any(p.fix == "ramfit" for p in sc.ddm.problems), [p.text for p in sc.ddm.problems])
    bpy.ops.ddm.ram_fit(); up()
    r = Vehicle(sc).ram(a)
    ok("one click fits it", line(tube, r.A, r.B)[0] < .02 and not follow.pending(r))
    move(sc, a, (-.05, 0, 0)); p1 = pts(tube)
    sc.ddm.ram_follow = True; build.draw_rams(sc); up()
    ok("switched on again: the model stays until the next move", np.abs(pts(tube) - p1).max() < 1e-4)
    bpy.ops.ddm.ram_fit(); move(sc, a, (.05, 0, 0)); bpy.ops.ddm.ram_model(name=a.name); up()
    ok("modelled new, as thick as it was", not a.ddm.own_tube and a.ddm.draw_ram and .09 < a.ddm.tube_r < .15 and .05 < a.ddm.rod_r < a.ddm.tube_r and a.ddm.mount == b.ddm.mount == "PIN", (a.ddm.tube_r, a.ddm.rod_r))
    mesh = lambda k: next(o for o in sc.objects if o.ddm.role == "RAMMESH" and o.ddm.made == k and o.ddm.partner is a)
    a.ddm.stages = 1; a.ddm.tube_r, a.ddm.rod_r = .2, .05; build.draw_rams(sc); up()
    P = pts(mesh("Rod")); r = Vehicle(sc).ram(a); u = np.array((r.B - r.A).normalized()); s = (P - np.array(r.B)) @ u; q = np.linalg.norm(P - np.array(r.B) - s[:, None] * u, axis=1)
    ok("sizes are followed", abs(q[s < -.5].max() - .05) < .002, q[s < -.5].max())
    a.ddm.tube_r, a.ddm.rod_r = .14, .09
    t = time.perf_counter()
    for k in range(5):
        a.matrix_world.translation.x += .01; up(); build.draw_rams(sc, live=True)
    t = (time.perf_counter() - t) / 5
    ok("quick enough while dragging", t < .08, t); print("     one step of a drag takes %.0f ms" % (t * 1000))
    build.draw_rams(sc); up()
    for k in ("PIN", "BALL", "FIXED"):
        for e in (a, b):
            e.ddm.mount, e.ddm.mount_size, e.ddm.pin_size = k, 1.2, .9
            build.draw_rams(sc); up()
            o = next(o for o in sc.objects if o.ddm.partner is a and o.ddm.made == ("EAR_A" if e is a else "EAR_B"))
            P = pts(o); d = np.linalg.norm(P - np.array(e.matrix_world.translation), axis=1)
            ok("%s at the %s" % (k, "tube" if e is a else "rod"), len(o.data.polygons) > 8 and d.min() < .35 and np.isfinite(P).all(), (len(o.data.polygons), d.min()))
            e.ddm.mount = "PIN"
    sc.ddm.ram_stop = False                                  # anything goes, see t_reach for the other way
    a.ddm.mount = b.ddm.mount = "FIXED"; bpy.ops.ddm.check()
    ok("fixed at both ends is stopped", any(p.fix == "rampin" and p.level == "STOP" for p in sc.ddm.problems))
    b.ddm.mount = "PIN"; bpy.ops.ddm.check()
    ok("a swinging cylinder can't be fixed: warned", any(p.fix == "rampin" and p.level == "WARN" for p in sc.ddm.problems), [p.text for p in sc.ddm.problems])
    S = build.compile_scene(sc).sheet["cylinders"]["Hoist"]
    ok("fixed: the sheet has no moving tube", "barrel" not in S and "rod_mesh" in S, S)
    a.ddm.mount, b.ddm.mount = "PIN", "FIXED"; build.draw_rams(sc); up()
    st = playtest.Stage(sc, (), False); c = st.car; n = [k for k in c.show if "Hoist" in k and "Rod" in k]
    w0 = (c.matrix().inverted() @ c.show[n[0]].matrix_basis) if n else None
    for k in range(60 * 5): st.step(1 / 60, levers={"tip": 1, "bed": 1})
    st.draw()
    bed = c.D[c.bed.part]
    ok("in the playtest a fixed rod moves with the bed", n and c.bed_angle() > 20 and max(abs(x - y) for p, q in zip(c.matrix() @ bed @ w0, c.show[n[0]].matrix_basis) for x, y in zip(p, q)) < .01, (n, c.bed_angle()))
    st.close(); b.ddm.mount = "PIN"; build.draw_rams(sc); up()
    b.ddm.mount = "FIXED"; build.draw_rams(sc); up()
    f = os.path.join(os.environ.get("DDM_OUT") or os.path.dirname(__file__), "follow_fixed.zip")
    with zipfile.ZipFile(f, "w") as z:
        pass
    r = bpy.ops.ddm.export(filepath=f)
    good, words = boot.official(f)
    ok("a mod with a fixed end passes the kit's checker", r == {"FINISHED"} and good, words[-600:])
    b.ddm.mount = "PIN"; build.draw_rams(sc); up()
    sc.ddm.ram_stop = True
    # a point moved while the bed is up
    v = Vehicle(sc); bed = v.one("BED"); gate = v.one("GATE"); hook = next((p for p in v.role("MOVING") if "Hook" in p.name), None)
    sc.ddm.pose_block = True
    bed.ddm.pose = 60; up()
    ok("the hook keeps the gate shut and its slider at zero", gate.ddm.pose < 12, gate.ddm.pose)
    g0 = gate.ddm.pose
    if hook:
        hook.ddm.pose = 100; up()
    far = moving.ends(v.hinge(gate))[0]
    ok("unblocked: the slider shows where the gate is", gate.ddm.pose > g0 + 10 and abs(gate.ddm.pose / 100 * abs(far) - abs(moving.angles(Vehicle(sc))[gate])) < .6, (gate.ddm.pose, moving.angles(Vehicle(sc)).get(gate), far))
    b.matrix_world.translation += Vector((.1, 0, 0)); up()
    ok("a move in the tipped vehicle is noticed", moving.dragged(sc))
    moving.again(sc); up()
    A, B = a.matrix_world.translation, b.matrix_world.translation
    ok("and fitted, still tipped", sc.ddm.posing and abs(bed.ddm.pose - 60) < .1 and line(mesh("Tube"), A, B)[0] < .03 and line(mesh("Rod"), B, A)[0] < .03 and not moving.dragged(sc), (line(mesh("Tube"), A, B), line(mesh("Rod"), B, A)))
    bed.ddm.pose = 0; up()
    if hook: hook.ddm.pose = 0
    up()
    ok("bed down: gate shut, everything at rest", gate.ddm.pose == 0 and not sc.ddm.posing, (gate.ddm.pose, sc.ddm.posing))
    # pairs
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "test_10x10.zip")); sc = bpy.context.scene
    L, R = [next(o for o in sc.objects if o.ddm.role == "RAM_A" and "Hoist_%s" % k in o.name) for k in "LR"]
    move(sc, L, (.2, .05, -.04))
    p, q = L.matrix_world.translation, R.matrix_world.translation
    ok("the other one of a pair goes along", (p - q * Vector((1, -1, 1))).length < .001, (p, q))
    r = Vehicle(sc).ram(R); tube = R.ddm.own_tube or next(o for o in sc.objects if o.ddm.role == "RAMMESH" and o.ddm.made == "Tube" and o.ddm.partner is R)
    ok("with its model", line(tube, r.A, r.B)[0] < .03 and bool(L.ddm.own_tube) == bool(R.ddm.own_tube), line(tube, r.A, r.B))
    bpy.ops.ddm.check(); ok("still a vehicle that can be exported", not [p.text for p in sc.ddm.problems if p.level == "STOP" and "triangles" not in p.text], [p.text for p in sc.ddm.problems])


def t_reach():
    """Inner stages, the tube that runs on below its pin, stopping where a cylinder can't work, and red marks."""
    import glob, time
    import numpy as np
    from dirt_digger_mod_maker import follow, make, moving, overlay, reach
    up = lambda: bpy.context.view_layer.update()
    bad = []
    for f in sorted(glob.glob(os.path.join(boot.MODS, "*.zip"))):
        try:
            bpy.ops.ddm.open_mod(filepath=f)
        except RuntimeError:                                 # paint, blocks or a map
            continue
        sc = bpy.context.scene; v = Vehicle(sc)
        bad += [(os.path.basename(f), r.a.name, reach.why(r)) for r in v.rams() if r.ok and reach.why(r) and r.a.name != "CYL_Cannon_A"]        # the water cannon really turns back at -36 degrees
        bad += [(os.path.basename(f), p.text) for p in check.run(sc) if p.fix == "ramreach"]
        if any(a.ddm.held or a.ddm.own_tube and a.ddm.own_tube.name not in sc.objects for a in v.role("RAM_A")):
            bad.append((f, "changed"))
    ok("no finished mod gets a red mark or is changed", not bad, bad)
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "euro_8x4.zip")); sc = bpy.context.scene
    a = next(o for o in sc.objects if o.ddm.role == "RAM_A" and "Hoist" in o.name); b, d = a.ddm.partner, a.ddm
    start = a.matrix_world.translation.copy()
    mesh = lambda k: next((o for o in sc.objects if o.ddm.role == "RAMMESH" and o.ddm.made == k and o.ddm.partner is a), None)

    def move(p):
        M = a.matrix_world.copy(); M.translation = p; a.matrix_world = M; up(); build.draw_rams(sc); up()

    def along(o, p, u):
        M = np.array(o.matrix_world); P = np.array([v.co for v in o.data.vertices]) @ M[:3, :3].T + M[:3, 3]
        return (P - np.array(p)) @ np.array(u)
    move(start + Vector((.6, 0, .0)))
    r = Vehicle(sc).ram(a)
    ok("where one tube and rod are too short it becomes a telescope by itself", not d.own_tube and not d.own_rod and d.draw_ram and mesh("Tube") and mesh("Rod") and not d.why, (d.why, r.closed, r.stroke))
    tube, rod, tail, shown = reach.plan(r)
    ok("with stages and a tube that runs on below its pin", tail > .02 and reach.stages(d, r.closed, r.stroke) > 1, (tube, rod, tail, r.closed, r.stroke))
    n = reach.stages(d, r.closed, r.stroke)
    for pose in (0, 30, 60, 100):                            # no gap anywhere on the way, and nothing sticks out of the bottom
        next(o for o in sc.objects if o.ddm.role == "BED").ddm.pose = pose; up()
        A, B = a.matrix_world.translation, b.matrix_world.translation
        u = (B - A).normalized()
        t, q = along(mesh("Tube"), A, u), along(mesh("Rod"), A, u)
        low = min((mesh("Tube").matrix_world @ v.co).z for v in mesh("Tube").data.vertices)
        ok("bed at %d %%: the rod still sits in the tube" % pose, t.max() > q.min() + .04 and q.min() > t.min() - .001 and low > .1, (t.min(), t.max(), q.min(), q.max(), low))
    bpy.ops.ddm.rest(); up()
    d.stages = 1; build.draw_rams(sc); k1 = len(mesh("Rod").data.vertices); d.stages = 4; build.draw_rams(sc)
    ok("the number of stages can be chosen", len(mesh("Rod").data.vertices) > k1); d.stages = 0
    # blocking
    good = a.matrix_world.translation.copy(); far = Vector((b.matrix_world.translation.x - .25, good.y, good.z))
    move(far); p = a.matrix_world.translation
    ok("an end doesn't go where the cylinder can't work", (p - far).length > .05 and not reach.why(Vehicle(sc).ram(a)) and d.held and not d.why, (tuple(p), tuple(far), d.held, d.why))
    ok("it stops at the nearest place, not further away", (p - far).length <= (good - far).length + .01, ((p - far).length, (good - far).length))
    T = [t[1] for t in overlay.build(sc)[1]] if hasattr(overlay, "build") else None
    move(good); ok("back in good ground the note is gone", not d.held and (a.matrix_world.translation - good).length < 1e-4, d.held)
    t = time.perf_counter(); h = reach.Pull(sc, a); t0 = time.perf_counter()
    for k in range(20): q = h.at(good.lerp(far, k / 19))
    t1 = (time.perf_counter() - t0) / 20
    ok("pulling with the mouse is held back too, and quick", (q - far).length > .05 and reach.Probe(Vehicle(sc).ram(a)).good(np.array(q)[None], np.array(b.matrix_world.translation)[None])[0] and t1 < .03, (t0 - t, t1)); print("     hold back: %.1f ms a step, %.0f ms at the start" % (t1 * 1000, (t0 - t) * 1000))
    M = a.matrix_world.copy(); M.translation = q; a.matrix_world = M; h.put(); up(); build.draw_rams(sc); up()
    ok("the reason stays readable after the mouse is let go", d.held and not d.why, d.held)
    move(good); ok("and goes with the next move", not d.held, d.held)
    bed = next(o for o in sc.objects if o.ddm.role == "BED"); bed.ddm.pose = 70; up()
    h = reach.Pull(sc, b); w = b.matrix_world.translation.copy()
    ok("also tipped: a good place is kept", (h.at(w) - w).length < 1e-4 and abs(bed.ddm.pose - 70) < .1 and (b.matrix_world.translation - w).length < 1e-5)
    bpy.ops.ddm.rest(); up()
    # switched off: red
    sc.ddm.ram_stop = False; move(far); bpy.ops.ddm.check()
    ok("switched off it can go anywhere, but is marked as an error", (a.matrix_world.translation - far).length < 1e-4 and d.why and any(p.fix == "ramreach" and p.level == "STOP" and "physically not work" in p.text for p in sc.ddm.problems), (d.why, [p.text for p in sc.ddm.problems]))
    r = Vehicle(sc).ram(a); h = r.hinge.matrix_world.translation
    move(h + Vector((.3, 0, -.02))); ok("pointing at its hinge is red too", "hinge" in d.why or "push" in d.why, d.why); move(far)
    d.auto_size, d.bore = False, .05; build.draw_rams(sc); move(good); ok("and so is one that is far too weak", "push with" in d.why, d.why)
    d.bore = .365; move(far); bpy.ops.ddm.check()
    check.fix(sc, "ramreach", a.name); up(); build.draw_rams(sc); up(); bpy.ops.ddm.check()
    ok("one click puts it where it works", not d.why and not any(p.fix == "ramreach" for p in sc.ddm.problems), d.why)
    sc.ddm.ram_stop = True; move(good)
    a.ddm.mount = "FIXED"; build.draw_rams(sc)
    ok("a fixed end that has to swing is refused, with the reason", a.ddm.mount == "PIN" and "swing" in d.held, (a.ddm.mount, d.held))
    f = os.path.join(boot.OUT, "reach.zip"); x = bpy.ops.ddm.export(filepath=f, check_existing=False); good_, words = boot.official(f)
    ok("the kit's checker takes it without a warning", x == {"FINISHED"} and good_ and "WARN" not in words.upper(), words[-500:])
    # the other trucks and the templates: try many places, always a working cylinder
    for name in ("test_10x10", "euro_dump_trailer", "test_c4_tipper"):
        bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, name + ".zip")); sc = bpy.context.scene
        a = next(o for o in sc.objects if o.ddm.role == "RAM_A" and "Hoist" in o.name); d, b = a.ddm, a.ddm.partner; s0, bad = a.matrix_world.translation.copy(), []
        for dx, dz in ((.5, 0), (1, .1), (-.6, 0), (0, .4), (2.5, 0), (-2, .2)):
            move(s0 + Vector((dx, 0, dz)))
            if d.why: bad.append((dx, dz, d.why))
        ok(name + ": wherever an end is put, the cylinder works", not bad, bad)


def now(sc):
    """The sheet as it would be exported, sorted."""
    q = build.compile_scene(sc).sheet
    return dict(q, wheels=sorted(q["wheels"], key=lambda w: w["node"]), lamps=sorted(q.get("lamps", []), key=lambda w: w["node"]))


def t_gear():
    """What game 0.5.5 brought: steering wheel, finishes, ramps, winch, rings."""
    from dirt_digger_mod_maker import make, points
    bpy.ops.ddm.template(kind="TIPPER")
    sc = bpy.context.scene
    v = Vehicle(sc)
    w = v.one("STEERWHEEL")
    ok("the ready truck has a steering wheel", w is not None)
    q = now(sc)
    ok("it is in the sheet as a drawn part", q["bodies"][q["steering_wheel"]["body"]].get("drawn") is True and q["steering_wheel"]["turns"] == 1.75, q.get("steering_wheel"))
    at = w.matrix_world.copy()
    sc.ddm.pose_steer = 60
    bpy.context.view_layer.update()
    ok("it turns with the steering", (w.matrix_world.to_3x3() @ Vector((1, 0, 0)) - at.to_3x3() @ Vector((1, 0, 0))).length > .1 or (w.matrix_world.to_3x3() @ Vector((0, 1, 0)) - at.to_3x3() @ Vector((0, 1, 0))).length > .1)
    moving.rest(sc)
    bpy.context.view_layer.update()
    ok("and goes back", max(abs(a - b) for r, t in zip(at, w.matrix_world) for a, b in zip(r, t)) < 1e-4)
    one = build.compile_scene(sc).matrix[q["steering_wheel"]["body"]].to_3x3() @ Vector((0, 0, 1))
    w.ddm.away = not w.ddm.away
    two = build.compile_scene(sc).matrix[q["steering_wheel"]["body"]].to_3x3() @ Vector((0, 0, 1))
    ok("turning it the other way flips its column", one.dot(two) < -.99, (one, two))
    from dirt_digger_mod_maker.model import column
    ok("by default it is the kit's way, up the column towards the driver", one.dot(column(w)[1]) > .99, (one, column(w)[1]))
    for turned in (True, False):                             # an opened mod keeps its steering wheel as it was built
        w.ddm.away = turned
        f = os.path.join(boot.OUT, "steer_%d.zip" % turned)
        bpy.ops.ddm.export(filepath=f, check_existing=False)
        bpy.ops.ddm.open_mod(filepath=f)
        o = Vehicle(bpy.context.scene).one("STEERWHEEL")
        ok("opened again, it stays turned %s" % ("round" if turned else "the kit's way"), o is not None and o.ddm.away == turned, o and o.ddm.away)
        bpy.context.window.scene = sc
    c = w.copy()
    sc.collection.objects.link(c)
    bpy.context.view_layer.update()
    ok("a second one is found", any("two steering wheels" in p.text for p in check.run(sc)))
    check.fix(sc, "detail", c.name)
    ok("and becomes a detail", not any("two steering wheels" in p.text for p in check.run(sc)))
    for a, b, want in (("Petrol", "MIRROR", "Petrol mirror"), ("Cab glass", "PAINT", "Cab"), ("Petrol mirror", "CHROME", "Petrol chrome")):
        ok("name for a finish: %s" % want, rules.named(a, b) == want and rules.finish(rules.named(a, b))[0] == b, rules.named(a, b))
    ok("wear words", rules.finish(rules.named("Petrol", wear="WORN")) == ("PAINT", "WORN") and rules.finish(rules.named("Petrol worn", wear="OWN")) == ("PAINT", "OWN"))
    f = v.frame
    pick(f)
    old = f.material_slots[0].material.name
    ok("the finish button renames the colour", bpy.ops.ddm.finish(kind="", wear="HEAVY") == {"FINISHED"} and rules.finish(f.active_material.name)[1] == "HEAVY", (old, f.active_material.name))
    ship(sc, "gear_truck")

    bpy.ops.ddm.template(kind="FLATTRAILER")
    sc = bpy.context.scene
    ok("loading ramps", bpy.ops.ddm.add(kind="RAMPS") == {"FINISHED"})
    v = Vehicle(sc)
    R = [o for o in v.role("MOVING") if o.ddm.ramp]
    ok("two of them, upright", len(R) == 2 and all(o.dimensions.z > o.dimensions.x * 3 for o in R), [tuple(o.dimensions) for o in R])
    ok("their tips reach the ground", all(-.05 < check.ramp_low(v, o, v.hinge(o), v.hinge(o).ddm.lo) < .06 for o in R), [check.ramp_low(v, o, v.hinge(o), v.hinge(o).ddm.lo) for o in R])
    v.hinge(R[0]).ddm.lo = -60
    ok("a ramp that hangs in the air is found", any(p.fix == "rampangle" for p in check.run(sc)))
    check.fix(sc, "rampangle", R[0].name)
    ok("and repaired", not any(p.fix == "rampangle" for p in check.run(sc)))
    ok("rings in rows", bpy.ops.ddm.point(role="TIE", how="ROWS") == {"FINISHED"} and len(Vehicle(sc).role("TIE")) == 2 * sc.ddm.rings, len(Vehicle(sc).role("TIE")))
    ok("winch", bpy.ops.ddm.point(role="WINCH", how="PLACE") == {"FINISHED"})
    bpy.context.view_layer.update()
    ok("nothing in the way", not stops(sc), stops(sc))
    q = now(sc)
    ok("ramps, winch and rings in the sheet", len(q["ramps"]["pins"]) == 2 and q["winch"]["node"].startswith("WINCH_") and len(q["tiedowns"]["rings"]) == 8, {k: q.get(k) for k in ("ramps", "winch", "tiedowns")})
    ok("the ramps have motors", all(q["pins"][n]["motor"]["lever"] == "ramps" for n in q["ramps"]["pins"]))
    from dirt_digger_mod_maker.shapes import attach
    w = Vehicle(sc).one("WINCH")
    t = Vehicle(sc).role("TIE")[3]
    attach(t, t.parent, Matrix.Translation(w.matrix_world.translation + Vector((.2, .5, 0))))
    bpy.context.view_layer.update()
    ok("two Use places too close are found", any(p.fix == "spots" for p in check.run(sc)))
    check.fix(sc, "spots")
    ok("and get room", not points.crowded(Vehicle(sc)) and not any(p.fix == "spots" for p in check.run(sc)), points.crowded(Vehicle(sc)))
    for o in Vehicle(sc).role("TIE")[:5]:
        bpy.data.objects.remove(o)
    ok("three rings are too few", any("rings" in t for t in stops(sc)))
    check.fix(sc, "ties", Vehicle(sc).role("TIE")[0].name)
    ok("repaired to rows", not stops(sc) and len(Vehicle(sc).role("TIE")) == 8, stops(sc))
    f = ship(sc, "gear_trailer")
    a = sheet(f)
    bpy.ops.ddm.open_mod(filepath=f)
    d = diff(a, now(bpy.context.scene))
    ok("opened again it is the same", not d, d[:6])
    st = playtest.Stage(sc, [], False)
    c = next(c for c in st.sim.cars() if c.ramps)
    t0 = [j.th for j in c.ramps]
    for q in st.sim.cars():
        q.fold() if q.ramps else None
    for i in range(420):
        st.step(1 / 60)
    ok("in the playtest they fold down", all(abs(j.th - t) > 1.2 for j, t in zip(c.ramps, t0)), [math.degrees(j.th) for j in c.ramps])
    st.close() if hasattr(st, "close") else None


def t_axles():
    from dirt_digger_mod_maker import axles as A
    bpy.ops.ddm.template(kind="TIPPER")
    sc = bpy.context.scene
    v = Vehicle(sc)
    n = len(v.axles())
    ok("a true wheel is called true", not any(A.wobbles(w) for w in v.wheels()), [(w.ddm.tilt, w.ddm.off) for w in v.wheels()])
    w = v.wheels()[0]
    at = w.matrix_world.copy()
    w.data = w.data.copy()
    w.data.transform(Matrix.Rotation(math.radians(4), 4, "Z"))
    bpy.context.view_layer.update()
    P = check.run(sc)
    ok("a crooked wheel is found", any(p.fix == "straight" for p in P) and 3 < w.ddm.tilt < 5, (w.ddm.tilt, [p.text for p in P]))
    check.fix(sc, "straight", w.name)
    ok("and straightened", not any(p.fix == "straight" for p in check.run(sc)), (w.ddm.tilt, w.ddm.off))
    v = Vehicle(sc)
    back = n - 1
    for what, test in (("STEER", lambda ax: all(q.ddm.steer for q in ax)), ("YES", lambda ax: all(q.ddm.drive == "YES" for q in ax)), ("NO", lambda ax: all(q.ddm.drive == "NO" for q in ax))):
        bpy.ops.ddm.axle(index=back, what=what)
        ok("axle button " + what, test(A.wheels_at(Vehicle(sc), back)))
    bpy.ops.ddm.axle(index=back, what="YES")
    q = A.wheels_at(Vehicle(sc), back)
    q[0].ddm.rock = 9
    ok("both wheels of the axle rock", all(abs(x.ddm.rock - 9) < 1e-4 for x in q))
    s = now(sc)
    ok("and it is in the sheet", sum(x.get("oscillate_deg") == 9 for x in s["wheels"]) == 2, s["wheels"])
    z = [x.matrix_world.translation.z for x in q]
    sc.ddm.pose_rock = 100
    bpy.context.view_layer.update()
    d = [x.matrix_world.translation.z - a for x, a in zip(q, z)]
    ok("the slider tips the axle", d[0] * d[1] < 0 and abs(d[0]) > .05, d)
    sc.ddm.pose_rock = 0
    bpy.context.view_layer.update()
    M = [x.matrix_world.to_3x3() for x in q]
    hub = [x.matrix_world.translation.copy() for x in q]
    sc.ddm.pose_roll = 25
    bpy.context.view_layer.update()
    ok("the slider rolls the wheels on the spot", all((x.matrix_world.to_3x3() @ Vector((1, 0, 0)) - m @ Vector((1, 0, 0))).length > 1 and (x.matrix_world.translation - h).length < .01 for x, m, h in zip(q, M, hub)))
    moving.rest(sc)
    bpy.ops.ddm.axle(index=back, what="COPY")
    ok("copied", len(Vehicle(sc).axles()) == n + 1, Vehicle(sc).axles())
    bpy.ops.ddm.axle(index=n, what="REMOVE")
    ok("and removed", len(Vehicle(sc).axles()) == n, Vehicle(sc).axles())
    ok("nothing in the way", not stops(sc), stops(sc))
    axle_group(A)
    bpy.context.window.scene = sc
    f = ship(sc, "axles")
    a = sheet(f)
    bpy.ops.ddm.open_mod(filepath=f)
    d = diff(a, now(bpy.context.scene))
    ok("opened again it is the same", not d, d[:6])
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "test_a6_hauler.zip"))
    st = playtest.Stage(bpy.context.scene, [], False)
    c, low = st.car, 1e9
    for i in range(200):
        st.step(1 / 60, throttle=.3, steer=1)
        low = min(low, c.rot()[2][2])
    ok("an articulated truck bends without falling over", low > .97 and c.kmh > 5, (low, c.kmh))


def axle_group(A):
    """An axle moves with its beam, springs and what was added."""
    for kind in ("TIPPER", "TRAILER", "euro_8x8_offroad.zip", "test_10x10.zip"):
        bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, kind)) if kind.endswith("zip") else bpy.ops.ddm.template(kind=kind)
        sc = bpy.context.scene
        s, v = sc.ddm, Vehicle(sc)
        n, f, t0 = len(v.axles()), v.frame, {o: len(v.corners(o)) for o in v.parts()}
        cloud = lambda: np.sort(Vehicle(sc).corners(f).reshape(-1, 3).round(3).view("f4,f4,f4"), axis=0)
        c0, i = cloud(), n - 1
        s.axle = i
        ws = A.wheels_at(v, i)
        bpy.ops.ddm.axle(index=i, what="MOVE")
        M = A.members(Vehicle(sc), ws)
        P = np.array(Vehicle(sc).corners(f)).reshape(-1, 3)
        ok(kind + ": beam and springs come out of the frame", len(M) == 1 and len(M[0].data.polygons) > 40 and M[0].parent is f, (M, n))
        if not M:
            continue
        B = np.array([M[0].matrix_world @ Vector(c) for c in M[0].bound_box])
        ok("it is the axle: wide, low, short", np.ptp(B[:, 1]) > 1.0 and np.ptp(B[:, 0]) < 2 * ws[0].ddm.radius and B[:, 2].min() < wheel_centre_(ws[0]).z, (B.min(0), B.max(0)))
        ok("its springs too, up to the frame", B[:, 2].max() > wheel_centre_(ws[0]).z + .4 * ws[0].ddm.radius, B.max(0))
        ok("nothing looks different", (cloud() == c0).all() and {o: len(Vehicle(sc).corners(o)) for o in t0} == t0)
        ok("the whole axle is selected, a wheel is active", set(bpy.context.selected_objects) == set(M + ws) and bpy.context.object in ws)
        a0 = [o.matrix_world.translation.copy() for o in M + ws]
        x = s.axle_x
        s.axle_x = x - .4
        bpy.context.view_layer.update()
        ok("all of it moves by the same", all(((o.matrix_world.translation - a) - Vector((-.4, 0, 0))).length < 1e-3 for o, a in zip(M + ws, a0)) and abs(s.axle_x - x + .4) < 1e-3, (x, s.axle_x))
        s.axle_x = 50
        bpy.context.view_layer.update()
        ok("it stops before the next axle", len(Vehicle(sc).axles()) == n and A.index_of(Vehicle(sc), ws[0]) == i, Vehicle(sc).axles())
        s.axle_x = x
        bpy.context.view_layer.update()
        bpy.ops.ddm.axle(index=i, what="COPY")
        v = Vehicle(sc)
        new = A.wheels_at(v, s.axle)
        ok("a copy brings its own parts", len(v.axles()) == n + 1 and not set(new) & set(ws) and len(A.members(v, new)) == 1 and A.members(v, new) != M and A.members(v, ws) == M, (v.axles(), A.members(v, new), M))
        bpy.ops.ddm.axle(index=s.axle, what="REMOVE")
        c1 = cloud()
        far = np.abs(np.sort(c1.view("f4").reshape(-1, 3), axis=0) - np.sort(c0.view("f4").reshape(-1, 3), axis=0)).max() if len(c1) == len(c0) else 9
        ok("and takes them away again", far < .002 and len(Vehicle(sc).axles()) == n, (kind, len(c1), len(c0), far, Vehicle(sc).axles(), n))
    b = box("Toolbox", 0, .3, .9, 1.2, .8, 1.0)
    b.parent = f
    b.matrix_parent_inverse = f.matrix_world.inverted()
    bpy.context.view_layer.update()
    s.axle = 0
    pick(ws[0])
    bpy.context.view_layer.update()
    ok("a clicked wheel opens its axle", s.axle == i, (s.axle, i))
    pick(b)
    bpy.context.view_layer.update()
    ok("it stays open when a part is clicked", s.axle == i, (s.axle, i))
    ok("a part is added by hand", b not in A.members(Vehicle(sc), ws) and bpy.ops.ddm.axle(index=i, what="JOIN") == {"FINISHED"} and b in A.members(Vehicle(sc), ws))
    pick(M[0])
    ok("and one taken out", bpy.ops.ddm.axle(index=i, what="LEAVE") == {"FINISHED"} and A.members(Vehicle(sc), ws) == [b])
    bpy.ops.ddm.scratch()
    bpy.ops.ddm.add(kind="WHEELS", axles=2, at=.5, drive="YES", beam=True)
    sc = bpy.context.scene
    v = Vehicle(sc)
    ok("a ready axle knows its beam", [len(A.members(v, A.wheels_at(v, k))) for k in (0, 1)] == [1, 1])


def wheel_centre_(w):
    from dirt_digger_mod_maker.model import wheel_centre
    return wheel_centre(w)


def t_livery():
    from dirt_digger_mod_maker import livery as V, panel, view, overlay
    bpy.ops.ddm.template(kind="TIPPER")
    home = bpy.context.scene
    before = {m.name: build.colour(m)[1] for m in bpy.data.materials}
    ok("paint mod for this vehicle", bpy.ops.ddm.paint_new(source="SCENE") == {"FINISHED"})
    sc = bpy.context.scene
    s = sc.ddm
    ok("made for it", s.shown == "%s/%s" % (home.ddm.mod_id, home.ddm.mod_id) and V.machines(V.current(sc)) == [s.shown], (s.shown, V.machines(V.current(sc))))
    ok("the vehicle's own colours stay", all(build.colour(bpy.data.materials[n])[1] == c for n, c in before.items()))
    L = V.current(sc)
    L.body = (.5, .02, .03)
    b = [m for o in V.shown(sc) for m in o.data.materials if m.get("ddm") == "body"]
    ok("the model takes the colour", b and all(abs(build.colour(m)[1][0] - .5) < 1e-5 for m in b))
    L.body_on = False
    ok("switched off it is the factory colour", all(abs(build.colour(m)[1][0] - m["rgb"][0]) < 1e-5 for m in b))
    L.body_on = True
    for h in ("#2F5D3A", "#000000", "#FFFFFF", "#D4581A"):
        ok("colour %s there and back" % h, V.hexed(V.linear(h)) == h, V.hexed(V.linear(h)))
    for k, _ in V.READY[:3]:
        bpy.ops.ddm.sticker(kind=k)
    L = V.current(sc)
    ok("three stickers on paint", len(L.stickers) == 3 and not any("hits no paint" in p.text for p in check.run(sc)), [p.text for p in check.run(sc)])
    L.stickers[0].both = True
    ok("on both sides it counts twice", V.count(L) == 4 and sum(o.ddm.role == "STICKER" for o in sc.objects) == 4)
    ok("a fifth is refused", bpy.ops.ddm.sticker(kind="CHECK") == {"CANCELLED"})
    bpy.ops.ddm.sticker_edit(what="REMOVE", index=2)
    ok("text as a picture", bpy.ops.ddm.sticker(kind="TEXT", text="07") == {"FINISHED"} and V.current(sc).stickers[2].image.size[0] > 60)
    # where a picture lands and which way it reads
    host = max(V.shown(sc), key=lambda o: o.dimensions.x * o.dimensions.z)
    for side, (r, u, n) in V.SIDES.items():
        P = V.print_on(host, side, .5, .5, 1.5, .5)
        if P:
            q = __import__("numpy").concatenate(P)
            i, j = q[:, 3].argmin(), q[:, 3].argmax()
            ok("%s: reads from left to right" % side, (Vector(q[j, :3].tolist()) - Vector(q[i, :3].tolist())).dot(Vector(r)) > 1)
            ok("%s: nothing beyond the picture" % side, q[:, 3:].min() > -1e-4 and q[:, 3:].max() < 1.0001)
    k = V.current(sc).stickers[0]
    c = host.matrix_world @ Vector(((host.bound_box[0][0] + host.bound_box[6][0]) / 2, host.bound_box[6][1], host.bound_box[6][2] * .5 + host.bound_box[0][2] * .5))
    ok("a click puts it there", V.land(sc, k, host, c, Vector((0, 1, 0))) == "" and k.side == "left" and abs(k.u - .5) < .01 and abs(k.v - .5) < .01, (k.side, k.u, k.v))
    ok("not from below", V.land(sc, k, host, c, Vector((0, 0, -1))) != "")
    big = bpy.data.images.new("Far too big", 3000, 1200, alpha=True)
    big.pixels.foreach_set(__import__("numpy").random.default_rng(1).random(3000 * 1200 * 4).astype("f4"))
    d = V.file_of(big)
    w, h = __import__("struct").unpack(">II", d[16:24])
    ok("big pictures shrink by themselves", max(w, h) <= 1024 and len(d) <= 1024 * 1024 and abs(w / h - 2.5) < .02, (w, h, len(d)))
    bpy.ops.ddm.paint_edit(what="COPY")
    ok("a copy with an id of its own", len(s.liveries) == 2 and s.liveries[0].lid != s.liveries[1].lid and len(s.liveries[1].stickers) == 3)
    s.liveries[1].lid = s.liveries[0].lid
    s.liveries[1].title = ""
    ok("double ids and empty names are found", len(stops(sc)) >= 2, stops(sc))
    bpy.ops.ddm.fix_all()
    ok("and repaired", not stops(sc), stops(sc))
    for a, _ in view.steps(sc):
        s.step = a
        overlay.lines(sc)
        for t in ("STEP", "PART", "BUILD", "VIEW"):
            panel.fill(bpy.context, t)
    f = ship(sc, "livery", False)
    with zipfile.ZipFile(f) as z:
        A = {n: z.read(n) for n in z.namelist()}
    bpy.ops.ddm.open_mod(filepath=f)
    g = ship(bpy.context.scene, "livery_again", False)
    with zipfile.ZipFile(g) as z:
        B = {n: z.read(n) for n in z.namelist()}
    ok("opened again it is the same", set(A) == set(B) and all(not diff(json.loads(A[n]), json.loads(B[n])) if n.endswith(".json") else n == "preview.png" or A[n] == B[n] for n in A), sorted(set(A) ^ set(B)))
    kit = os.path.join(boot.HOME, "modding-kit-v7", "examples", "example_liveries")
    f = os.path.join(boot.OUT, "kit_liveries.zip")
    with zipfile.ZipFile(f, "w") as z:
        for r, _, fs in os.walk(kit):
            for n in fs:
                z.write(os.path.join(r, n), "example_liveries/" + os.path.relpath(os.path.join(r, n), kit).replace(os.sep, "/"))
    bpy.ops.ddm.open_mod(filepath=f)
    ok("the kit's example opens", len(bpy.context.scene.ddm.liveries) == 2 and not stops(bpy.context.scene), stops(bpy.context.scene))


def t_blocks():
    from dirt_digger_mod_maker import blocks as K, panel, view, overlay
    import numpy as np, subprocess
    ok("new building blocks", bpy.ops.ddm.blocks_new() == {"FINISHED"})
    sc = bpy.context.scene
    for k, _ in K.READY[1:]:
        ok("add " + k, bpy.ops.ddm.block_add(kind=k) == {"FINISHED"})
    ok("all fine", not stops(sc) and len(K.pieces(sc)) == len(K.READY), stops(sc))
    G = {o.ddm.piece.kind: o for o in K.pieces(sc)}
    ok("weights as in the guide", abs(K.weigh(G["fence"]) - 48) < 8 and abs(K.weigh(G["ramp"]) - 4200) < 300, (K.weigh(G["fence"]), K.weigh(G["ramp"])))
    r = G["ramp"].ddm.piece
    r.height = 5
    r.length = 3
    ok("too steep a ramp is found", any("45 degrees" in t for t in stops(sc)))
    bpy.ops.ddm.fix_all()
    ok("and made longer", not stops(sc) and r.length > r.height, stops(sc))
    r.auto_mass, r.mass = False, 200000
    G["wall"].ddm.piece.auto_mass = False
    G["wall"].ddm.piece.mass = 90000
    ok("heavier than steel is found", any("solid steel" in t for t in stops(sc)))
    bpy.ops.ddm.fix_all()
    r.auto_mass = True
    # a model of its own: an arch, away from the middle
    from dirt_digger_mod_maker.shapes import Builder
    b = Builder("Arch", ("Granite", (.2, .2, .2)))
    b.box(10, 11, 3, 4, 2, 4, "Paint", .01), b.box(13, 14, 3, 4, 2, 4, "Paint", .01), b.box(10, 14, 3, 4, 4, 4.6, "Paint", .01)
    o = b.object(sc)
    ok("a loose model is noticed", any("belongs to no piece" in p.text for p in check.run(sc)))
    pick(o)
    ok("own model becomes a piece", bpy.ops.ddm.block_own() == {"FINISHED"})
    sh, H = K.shape_of(o)
    ok("its zero point is the middle of its base", np.abs(sh.pos.min(0) - (-2, -.5, 0)).max() < 1e-3, sh.pos.min(0))
    inside = lambda p: any(all(((P[t[1]] - P[t[0]])[[1, 2, 0]] * 0 + np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]])).dot(p - P[t[0]]) * np.sign(np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]]).dot(P[t[0]] - P.mean(0))) < 1e-5 for t in T) for P, T in H)
    ok("the arch stays open", len(H) >= 3 and not inside(np.array([0, 0, 1.0])) and inside(np.array([-1.5, 0, 1.0])) and inside(np.array([0, 0, 2.3])), len(H))
    ok("weighs like stone or concrete", 12000 < K.weigh(o) < 20000, K.weigh(o))
    ok("own collision to change", bpy.ops.ddm.block_hull(what="OWN") == {"FINISHED"} and len(K.own_hulls(o)) == len(H))
    pick(o)
    bpy.ops.ddm.block_hull(what="AUTO")
    ok("and automatic again", not K.own_hulls(o) and len(K.shape_of(o)[1]) == len(H))
    me = bpy.data.meshes.new("dense")
    bm = __import__("bmesh").new()
    __import__("bmesh").ops.create_uvsphere(bm, u_segments=180, v_segments=90, radius=1)
    bm.to_mesh(me)
    d = bpy.data.objects.new("Boulder", me)
    sc.collection.objects.link(d)
    pick(d)
    bpy.ops.ddm.block_own()
    for q in K.pieces(sc):
        q.ddm.piece.text = q.ddm.piece.text or "Test"
    ok("too many triangles are found", any("20,000" in t for t in stops(sc)))
    bpy.ops.ddm.fix_all()
    ok("and made fewer", not stops(sc), stops(sc))
    for a, _ in view.steps(sc):
        sc.ddm.step = a
        overlay.lines(sc)
        for t in ("STEP", "PART", "BUILD", "VIEW"):
            panel.fill(bpy.context, t)
    f = ship(sc, "blocks", False)

    def other(f):                                            # the check another session wrote for own models
        p = os.path.join(boot.PROJECT, "building-blocks", "scripts", "check_blocks.py")
        if not os.path.isfile(p):
            return True, ""
        import shutil
        g = f[:-4] + "_models.zip"
        with zipfile.ZipFile(f) as a, zipfile.ZipFile(g, "w") as b:
            for n in a.namelist():
                if not n.startswith("blocks/") or "model" in json.loads(a.read(n))["shape"]:
                    b.writestr(n, a.read(n))
        r = subprocess.run([bpy.app.binary_path, "-b", "--factory-startup", "-P", p, "--", g], capture_output=True, text=True, encoding="utf-8", errors="replace")
        return "BLOCK RULES: PASS" in r.stdout, "\n".join(x for x in r.stdout.splitlines() if x.startswith("  -"))[:900]
    good, words = other(f)
    ok("own models follow the rules of the guide", good, words)
    with zipfile.ZipFile(f) as z:
        A = {n: z.read(n) for n in z.namelist()}
    bpy.ops.ddm.open_mod(filepath=f)
    g = ship(bpy.context.scene, "blocks_again", False)
    with zipfile.ZipFile(g) as z:
        B = {n: z.read(n) for n in z.namelist()}
    ok("opened again it is the same", set(A) == set(B) and not [n for n in A if n.endswith(".json") and diff(json.loads(A[n]), json.loads(B[n]))], [diff(json.loads(A[n]), json.loads(B[n])) for n in A if n.endswith(".json") and n in B])
    kit = os.path.join(boot.HOME, "modding-kit-v7", "examples", "example_construction")
    f = os.path.join(boot.OUT, "kit_blocks.zip")
    with zipfile.ZipFile(f, "w") as z:
        for r, _, fs in os.walk(kit):
            for n in fs:
                z.write(os.path.join(r, n), os.path.relpath(os.path.join(r, n), kit).replace(os.sep, "/"))
    bpy.ops.ddm.open_mod(filepath=f)
    sc = bpy.context.scene
    ok("the kit's example opens", len(K.pieces(sc)) == 7 and not stops(sc), stops(sc))
    ok("with the same numbers", not [x for o in K.pieces(sc) for x in diff({k: v for k, v in json.loads(zipfile.ZipFile(f).read("blocks/%s.json" % o.ddm.piece.pid)).items()}, K.sheet(o)) if not x.endswith("--") and ": -- ->" not in x],
       [x for o in K.pieces(sc) for x in diff(json.loads(zipfile.ZipFile(f).read("blocks/%s.json" % o.ddm.piece.pid)), K.sheet(o))])


def t_bed():
    """A bed can stand still: no hinge, no cylinder, part of the frame. And back again. Rings come along."""
    up = lambda: bpy.context.view_layer.update()

    def blocks(v):
        return [b for b in build.auto_blocks(v, v.frame)]

    def free(v):
        """No solid block of the frame reaches into the bed."""
        (c, l, w, h, part) = v.load_box()
        import numpy as np
        from mathutils.bvhtree import BVHTree
        hit = 0
        for P in blocks(v):
            Q, T = build.hull(np.asarray(P, "f4"))
            Q = np.asarray(Q); T = np.asarray(T).reshape(-1, 3)
            N = np.cross(Q[T[:, 1]] - Q[T[:, 0]], Q[T[:, 2]] - Q[T[:, 0]]); m = Q.mean(0)
            N *= np.sign((N * (Q[T[:, 0]] - m)).sum(1))[:, None]
            for a in (.1, .3, .5, .7, .9):
                for b in (-.4, 0, .4):
                    for d in (.1, .5, .9):
                        x = np.array((c.x + a * l, c.y + b * w, c.z + d * h))
                        hit += bool((((x - Q[T[:, 0]]) * N).sum(1) < -1e-6).all())
        return hit

    def has(sc, rings):
        v = Vehicle(sc)
        return v.one("BED") is None and v.bed().ddm.fixed == "BED" and not v.hinge(v.bed()) and not v.role("RAM_A", "GATE", "HINGE") and len(v.role("TIE")) == rings and v.load_box()[4] is v.frame
    for kind in ("wheeled", "trailer"):
        bpy.ops.ddm.scratch(kind=kind, name="Fixed " + kind, length=7)
        sc = bpy.context.scene
        if kind == "wheeled":
            bpy.ops.ddm.add(kind="WHEELS", at=2.4, steer=True, drive="4WD")
            bpy.ops.ddm.add(kind="CAB", at=2.2, height=1.2)
        bpy.ops.ddm.add(kind="WHEELS", axles=2, at=-1.2 if kind == "wheeled" else .3, drive="YES" if kind == "wheeled" else "NO")
        if kind == "trailer":
            bpy.ops.ddm.point(role="HITCH", how="PLACE")
        m = Vehicle(sc).frame.ddm.mass
        ok(kind + ": add a fixed bed", bpy.ops.ddm.add(kind="TUB", length=4.2, at=-1.3, height=1.22, wall=.8, rings=4) == {"FINISHED"})
        v = Vehicle(sc)
        ok("the new bed is the clicked part", bpy.context.object is Vehicle(sc).bed() and len(bpy.context.selected_objects) == 1, [o.name for o in bpy.context.selected_objects])
        ok("no hinge, no cylinder, rings on it", has(sc, 8) and len(v.parts()) == 1 + len(v.role("WHEEL", "STEERWHEEL")), (len(v.role("TIE")), [o.name for o in v.role("HINGE", "RAM_A", "GATE")]))
        lo, hi = rig.box_of(v.bed())
        T = [o.matrix_world.translation for o in v.role("TIE")]
        ok("the rings lie on the bed, on both sides", all(lo.x < t.x < hi.x and abs(t.z - 1.22) < .03 and .6 < abs(t.y) < hi.y for t in T) and sum(t.y > 0 for t in T) == 4, [tuple(round(x, 2) for x in t) for t in T])
        ok("its weight counts", v.frame.ddm.mass > m + 200, (m, v.frame.ddm.mass))
        ok("the bed is hollow for the game", free(v) == 0, free(v))
        n = blocks(v)
        ok("and the rest stays solid", len(n) > 5 and min(float(b[:, 0].min()) for b in map(__import__("numpy").asarray, n)) < -3 and len(n) <= rules.MAX_SHAPES, len(n))
        bpy.ops.ddm.check()
        ok("nothing to repair", not stops(sc), stops(sc))
        q = build.compile_scene(sc, False).sheet
        ok("the sheet has a bed that doesn't tip", q["bed"]["body"] and "tip" not in q["bed"] and "tailgate" not in q["bed"] and not q["pins"] and not q["cylinders"] and len(q["tiedowns"]["rings"]) == 8, q.get("bed"))
        ship(sc, "fixed_" + kind, False)                        # check_game.py only knows beds that tip
        ok("no second bed", bpy.ops.ddm.add(kind="BED") == {"CANCELLED"})
        for k in range(2):
            m1 = Vehicle(sc).mass()
            bpy.ops.ddm.bed(tips=True); up()
            v = Vehicle(sc)
            ok("now it tips", v.one("BED") and v.hinge(v.one("BED")) and v.one("GATE") and v.role("RAM_A") and not stops(sc), stops(sc))
            ok("and weighs the same", abs(v.mass() - m1) < 1, (m1, v.mass()))
            bpy.ops.ddm.bed(tips=False); up()
            ok("and stands still again", has(sc, 8) and not Vehicle(sc).role("RAMMESH") and not stops(sc) and abs(Vehicle(sc).mass() - m1) < 1, stops(sc))
    # a bed of one's own
    bpy.ops.ddm.scratch(kind="trailer", name="Own", length=6)
    sc = bpy.context.scene
    bpy.ops.ddm.add(kind="WHEELS", axles=2, at=.3, drive="NO")
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 1.5)); o = bpy.context.object
    o.scale = (4, 2.2, .8)
    up(); pick(o)
    bpy.ops.ddm.mark(role="FIXED"); up()
    ok("my own bed stands still", has(sc, 0) and Vehicle(sc).bed() is o)
    pick(o); bpy.ops.ddm.mark(role="BED"); up()
    ok("marked as tipping it gets its hinge", o.ddm.role == "BED" and Vehicle(sc).hinge(o))
    m = Vehicle(sc).mass()
    pick(o); bpy.ops.ddm.mark(role="FIXED"); up()
    ok("and back by marking", has(sc, 0) and abs(Vehicle(sc).mass() - m) < 1)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(-2.05, 0, 1.5)); g = bpy.context.object
    g.scale = (.06, 2.2, .8); up(); pick(g)
    bpy.ops.ddm.mark(role="GATE"); up()
    ok("a tailgate on it swings freely", g.ddm.gate == "FREE" and not any("tailgate" in t for t in stops(sc)), stops(sc))
    pick(o); bpy.ops.ddm.mark(role="NONE"); up()
    ok("as a detail it is no bed any more", Vehicle(sc).bed() is Vehicle(sc).frame and not Vehicle(sc).role("LOAD"))
    # brackets go along with the cylinder, nothing stays behind
    for kind in ("TIPPER", "TRAILER", "OWN", "TUB"):
        if kind == "TUB":
            bpy.ops.ddm.scratch(kind="wheeled", name="Moved", length=7)
            bpy.ops.ddm.add(kind="TUB", length=4.2, at=-1.3, height=1.372, wall=.8)
            bpy.ops.ddm.bed(tips=True)
        elif kind == "OWN":
            bpy.ops.ddm.scratch(kind="trailer", name="Moved", length=6)
            bpy.ops.ddm.add(kind="BED", length=4.2, at=0, height=1.372, wall=.8)
        else:
            bpy.ops.ddm.template(kind=kind)
        sc = bpy.context.scene; up()
        a = Vehicle(sc).one("RAM_A")
        ears = lambda: {o.ddm.made: o.matrix_world.translation.copy() for o in sc.objects if o.ddm.made in ("EAR_A", "EAR_B")}
        e0, body = ears(), {o.name: len(o.data.vertices) for o in sc.objects if o.type == "MESH" and o.ddm.role in ("FRAME", "BED")}
        ok(kind + ": both ends have a bracket of their own", set(e0) == {"EAR_A", "EAR_B"} and a.ddm.mount == a.ddm.partner.ddm.mount == "PIN", (e0, a.ddm.mount))
        b = a.ddm.partner
        p0 = b.matrix_world.translation.copy()
        b.matrix_world.translation = p0 + Vector((.5, 0, 0)); up(); build.draw_rams(sc); up()
        went, e1 = b.matrix_world.translation - p0, ears()
        ok("the bracket goes along", went.length > .2 and (e1["EAR_B"] - e0["EAR_B"] - went).length < .02 and len(e1) == 2, (went, e0, e1))
        near = [o.name for o in sc.objects if o.type == "MESH" and o.ddm.role in ("BED", "NONE") and not o.ddm.made and o.visible_get() for q in o.data.vertices if (o.matrix_world @ q.co - p0).length < .10]
        p0 = a.matrix_world.translation.copy()
        a.matrix_world.translation = p0 + Vector((-.35, 0, 0)); up(); build.draw_rams(sc); up()
        went, e2 = a.matrix_world.translation - p0, ears()
        ok("the lower one too", went.length > .1 and (e2["EAR_A"] - e1["EAR_A"] - went).length < .02, (went, e1, e2))
        ok("and nothing stays at the old place", not near, set(near))
    # a flat deck with rings, and an opened truck whose bed gets fixed
    bpy.ops.ddm.scratch(kind="trailer", name="Deck", length=6)
    sc = bpy.context.scene
    bpy.ops.ddm.add(kind="DECK", length=5, at=0, height=1.3, rings=5)
    T = [x.matrix_world.translation for x in Vehicle(sc).role("TIE")]
    ok("a flat deck brings its rings", len(T) == 10 and all(abs(t.z - 1.3) < .03 and abs(t.x) < 2.5 for t in T), [tuple(t) for t in T])
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "euro_8x8_offroad.zip"))
    sc = bpy.context.scene
    bpy.ops.ddm.bed(tips=False); up()
    ok("an opened truck's bed stands still", Vehicle(sc).one("BED") is None and not stops(sc), stops(sc))
    bpy.ops.ddm.bed(tips=True); up()
    ok("and tips again", Vehicle(sc).one("BED") and not stops(sc), stops(sc))


parts = {k[2:]: f for k, f in list(globals().items()) if k.startswith("t_")}
for k in (sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []) or list(parts):
    print("==", k)
    try:
        parts[k]()
    except Exception:
        traceback.print_exc()
        bad.append(k + " crashed")
print("\nRESULT in Blender", bpy.app.version_string + ":", "ALL GOOD" if not bad else "%d FAILED: %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
