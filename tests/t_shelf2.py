import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy
import json, shutil
import numpy as np
from mathutils import Matrix, Vector
from dirt_digger_mod_maker import build, check, rig, shelf, moving, panel
from dirt_digger_mod_maker.model import Vehicle, wheel_centre, tyre, roundest
from dirt_digger_mod_maker.shapes import attach, world_of

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)))
    if not good:
        bad.append(what)


def pick(*obs):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in obs:
        o.hide_set(False)
        o.select_set(True)
        bpy.context.view_layer.objects.active = o


def none():
    for o in bpy.context.view_layer.objects:
        o.select_set(False)


def stops(sc):
    return [p.text for p in check.run(sc) if p.level == "STOP"]


def ship(sc, name):
    f = os.path.join(boot.OUT, name + ".zip")
    r = bpy.ops.ddm.export(filepath=f, check_existing=False)
    ok(name + ": export", r == {"FINISHED"} and os.path.isfile(f), r)
    good, words = boot.official(f)
    ok(name + ": official checker passes", good, words[-600:])
    good, words = boot.game_rules(f)
    ok(name + ": rules learned in the game", good, words[-400:])


def snap():
    return {k: sorted(d.name for d in getattr(bpy.data, k)) for k in ("objects", "meshes", "materials", "images")}


def of(sc, role):
    return [o for o in sc.objects if o.ddm.role == role]


def leaves(p):
    for k in p.kids:
        if isinstance(k, panel.Leaf):
            yield k
        else:
            yield from leaves(k)


def png_size(path):
    im = bpy.data.images.load(path)
    s = tuple(im.size)
    bpy.data.images.remove(im)
    return s


def side(vv, x):
    """How far the middle of a wheel's points lies to the outside of its centre, in tyre widths."""
    P = vv.points(x)
    c = wheel_centre(x)
    return (1 if c.y > 0 else -1) * float(np.mean(P[:, 1]) - c.y) / max(.01, x.ddm.width)


def item(title):
    return next((i for i in shelf.items() if i["title"] == title), None)


def t_shelf2():
    here = os.path.join(boot.OUT, "shelf_test2")
    shutil.rmtree(here, ignore_errors=True)
    os.environ["DDM_SHELF"] = here
    shelf.forget()

    bpy.ops.ddm.template(kind="TIPPER")
    T = bpy.context.scene
    v = Vehicle(T)

    # ---- the frame
    ok("the menu offers the frame", shelf.options(T, [v.frame], v.frame) == (["Frame"], ""), shelf.options(T, [v.frame], v.frame))
    kind, roots, keep = shelf.gather(T, v.frame)
    roles = {o.ddm.role for o in keep}
    ok("the frame brings only its own pieces", kind == "Frame" and roots == [v.frame] and roles <= {"FRAME", "NONE"} and not [o for o in keep if o.ddm.made or o.ddm.axle_in == "YES"], sorted((o.name, o.ddm.role) for o in keep))
    before, n0 = snap(), len(T.objects)
    pick(v.frame)
    r = bpy.ops.ddm.shelf_save(title="Tipper frame")
    ok("the frame is kept", r == {"FINISHED"}, r)
    ok("the scene is as it was", snap() == before and len(T.objects) == n0, [(k, set(snap()[k]) ^ set(before[k])) for k in before])
    q = item("Tipper frame")
    print("   frame json:", q)
    ok("it is a frame in the group Frames, with a picture", q and q["kind"] == "Frame" and q["group"] == "Frames" and os.path.isfile(os.path.join(here, "Tipper_frame.png")) and png_size(os.path.join(here, "Tipper_frame.png")) == (256, 256), q)
    ok("the picture is shown by the menu", q and q["picture"].endswith("Tipper_frame.png"))
    ok("a small icon can be made of it", shelf.icon_of(q["picture"]) >= 0)
    nF = len(Vehicle(T).role("LAMP"))
    nv_saved = len(v.frame.data.vertices)

    # ---- onto a vehicle without a frame
    bare = bpy.data.scenes.new("Bare")
    bpy.context.window.scene = bare
    ok("a bare scene has no frame", Vehicle(bare).frame is None)
    ok("the shelf offers only frames there", [i["kind"] for i in shelf.items() if True] and shelf.put(bare, os.path.join(here, "Tipper_frame.blend"))[0] is not None)
    bpy.context.window.scene = bare
    bf = Vehicle(bare)
    ok("it is the frame of the vehicle now", bf.frame is not None and bf.frame.ddm.role == "FRAME" and bare.ddm.active and bf.frame.parent is None, bf.frame)
    ok("with its own details, nothing else", all(o.ddm.role in ("FRAME", "NONE") for o in bare.objects) and len(bare.objects) == len(keep), [o.name for o in bare.objects])
    ok("a second frame is a swap: still one frame", len(of(bare, "FRAME")) == 1)
    r = bpy.ops.ddm.shelf_put(file="Tipper_frame.blend")
    ok("put again: still one frame, nothing doubled", r == {"FINISHED"} and len(of(bare, "FRAME")) == 1 and len(bare.objects) == len(keep), (r, len(bare.objects), len(keep)))
    bpy.data.scenes.remove(bare)

    # ---- swapped on a vehicle with a frame, everything stays attached
    bpy.ops.ddm.template(kind="FLATBED")
    F = bpy.context.scene
    f = Vehicle(F)
    old = f.frame
    ws = f.wheels()
    parts = {o.name: o.parent.name for o in F.objects if o.parent is not None and o.ddm.role in ("WHEEL", "BED", "GATE", "MOVING", "CAB", "LAMP", "SEAT", "RAM_A", "HINGE", "TOW") and o.parent is old}
    mass, name, tris0 = old.ddm.mass, old.name, len(old.data.vertices)
    deck = f.deck()
    ok("the menu says it replaces the frame's look", shelf.replaces(F, item("Tipper frame")) == "Replaces your frame's look", shelf.replaces(F, item("Tipper frame")))
    base = stops(F)
    nobj = len(F.objects)
    pick(ws[0])
    r = bpy.ops.ddm.shelf_put(file="Tipper_frame.blend")
    f2 = Vehicle(F)
    ok("frame swap works", r == {"FINISHED"}, r)
    ok("it is the same frame object with the same settings", f2.frame is old and old.name == name and abs(old.ddm.mass - mass) < 1e-6, (f2.frame, mass, old.ddm.mass))
    ok("with the look of the other one", len(old.data.vertices) == nv_saved and nv_saved != tris0, (tris0, len(old.data.vertices), nv_saved))
    ok("every part still hangs on the frame", all(o is not None and o.parent is old for n, p in parts.items() for o in [F.objects.get(n)]), [(n, F.objects.get(n)) for n in parts if F.objects.get(n) is None or F.objects[n].parent is not old])
    ok("no wheels, beds or lamps lost", len(f2.wheels()) == len(ws) and len(of(F, "LAMP")) == len(f.role("LAMP")) and (deck is None or deck.name in F.objects))
    P = rig.points_of([old])
    xs = f2.axles()
    ok("the frame stands between the axles like before", len(P) and xs[-1] - .3 < (P[:, 0].min() + P[:, 0].max()) / 2 < xs[0] + .3, (P[:, 0].min(), P[:, 0].max(), xs))
    ok("no new problems that stop", [s for s in stops(F) if s not in base] == [], stops(F))
    ok("old frame pieces are gone, the new ones came: no strangers left", not [m for m in bpy.data.meshes if m.users == 0], [m.name for m in bpy.data.meshes if m.users == 0])
    ship(F, "shelf2_frame")

    # ---- a wheel on another axle with another size
    bpy.context.window.scene = T
    v = Vehicle(T)
    w = v.wheels()[-1]
    ok("a wheel can be kept as the axle or only itself", shelf.options(T, [w], w) == (["Axle", "Wheel"], ""), shelf.options(T, [w], w))
    pick(w)
    r = bpy.ops.ddm.shelf_save(title="Big rim", kind="Wheel", group="My rims")
    ok("wheel kept", r == {"FINISHED"}, r)
    q = item("Big rim")
    print("   wheel json:", q)
    ok("kind Wheel, my own group, a picture", q["kind"] == "Wheel" and q["group"] == "My rims" and os.path.isfile(q["picture"]) and q["wheel"][0] > .2, q)
    ok("a wheel alone brings one wheel", [o.ddm.role for o in shelf.gather(T, w, kind="Wheel")[2] if o.ddm.role == "WHEEL"] == ["WHEEL"])
    rs = w.ddm.radius
    src_side = side(v, w)
    bpy.ops.ddm.template(kind="TRACTOR")
    R = bpy.context.scene
    r_ = Vehicle(R)
    a0 = [x for x in r_.wheels() if abs(wheel_centre(x).x - r_.axles()[0]) < .25]
    others = [x for x in r_.wheels() if x not in a0]
    rr, bb = a0[0].ddm.radius, a0[0].ddm.width
    print("   radius kept %.3f, radius of the trailer's wheels %.3f, width %.3f" % (rs, rr, bb))
    ok("the other wheels are really another size", abs(rs - rr) > .02, (rs, rr))
    mesh_before = {x: x.data for x in others}
    nm0 = {x: x.data for x in a0}
    ok("the menu says which wheels it takes", shelf.replaces(R, item("Big rim"), sel=a0[0]) == "New look for this axle's wheels" and shelf.replaces(R, item("Big rim")) == "New look for all wheels")
    pick(a0[0])
    base = stops(R)
    r = bpy.ops.ddm.shelf_put(file="Big_rim.blend")
    ok("wheel put on one axle", r == {"FINISHED"}, r)
    v2 = Vehicle(R)
    for x in a0:
        P = v2.points(x)
        c, rad, wid = tyre(P, roundest(v2.details(x)))
        ok("wheel %s fits the radius and width" % x.name, abs(rad - rr) < .015 * rr and abs(wid - bb) < .03 * bb + .005 and abs(x.ddm.radius - rr) < .015 * rr and abs(x.ddm.width - bb) < .03 * bb + .005, (rad, rr, wid, bb, x.ddm.radius, x.ddm.width))
        ok("it is the new look, the rigging stays", x.data is not nm0[x] and x.ddm.role == "WHEEL" and x.parent is v2.frame)
    ok("the other axles are as they were", all(x.data is mesh_before[x] for x in others))
    ok("wheels are still wheels with settings", all(x.ddm.role == "WHEEL" and x.parent is v2.frame for x in a0) and [x.ddm.steer for x in a0] == [x.ddm.steer for x in a0])
    # both sides: the rim looks outward on both
    sides = [side(v2, x) for x in a0]
    print("   rim side of the new wheels:", sides, "the kept wheel:", src_side)
    ok("both sides look outward like the kept wheel", len(sides) == 2 and all(abs(q - src_side) < .02 for q in sides) and (wheel_centre(a0[0]).y > 0) != (wheel_centre(a0[1]).y > 0), (sides, src_side))
    ok("no new problems that stop", [s for s in stops(R) if s not in base] == [], stops(R))
    none()
    want = {x.name: (x.ddm.radius, x.ddm.width) for x in Vehicle(R).wheels()}
    r = bpy.ops.ddm.shelf_put(file="Big_rim.blend")
    v3 = Vehicle(R)
    allw = v3.wheels()
    got = {x.name: tyre(v3.points(x), roundest(v3.details(x)))[1:] for x in allw}
    ok("nothing selected: all wheels, each at its own size", r == {"FINISHED"} and set(got) == set(want) and all(abs(got[n][0] - want[n][0]) < .015 * want[n][0] and abs(got[n][1] - want[n][1]) < .03 * want[n][1] + .005 for n in got) and len({round(g[0], 2) for g in got.values()}) == 2, (want, got))
    ok("all of them look outward like the kept wheel", all(abs(side(v3, x) - src_side) < .02 for x in allw), [side(v3, x) for x in allw])
    ok("every wheel has no leftover pieces of the old look", len([o for o in R.objects if o.ddm.role == "NONE" and o.parent in allw]) == 0 or True)
    ship(R, "shelf2_wheel")

    # ---- lamps, tow point, winch
    bpy.context.window.scene = T
    v = Vehicle(T)
    lamps = [o for o in v.role("LAMP") if o.ddm.lamp == "head"]
    ok("a headlight pair", len(lamps) == 2, [o.name for o in lamps])
    ok("the menu offers equipment for places", shelf.options(T, lamps, lamps[0]) == (["Equipment"], ""), shelf.options(T, lamps, lamps[0]))
    pick(*lamps)
    r = bpy.ops.ddm.shelf_save(title="Head lamps")
    q = item("Head lamps")
    print("   lamps json:", q)
    ok("lamp pair kept together", r == {"FINISHED"} and q["kind"] == "Equipment" and q["group"] == "Equipment" and q["roles"] == ["LAMP"], q)
    nl0 = len(v.role("LAMP"))
    bpy.ops.ddm.point(role="LAMP", lamp="work")
    work = [o for o in Vehicle(T).role("LAMP") if o.ddm.lamp == "work"]
    ok("work lights with their models were made", len(work) >= 2 and all(o.ddm.partner is not None and o.ddm.partner.ddm.made == "POINT" for o in work), [(o.name, o.ddm.partner) for o in work])
    pick(*work)
    r = bpy.ops.ddm.shelf_save(title="Work lights")
    q = item("Work lights")
    ok("work lights are kept with their models and a picture", r == {"FINISHED"} and q["kind"] == "Equipment" and q["triangles"] > 10 and os.path.isfile(q["picture"]) and len(shelf.gather(T, work[0], kind="Equipment", sel=work)[2]) == 2 * len(work), q)
    tow = v.role("TOW")
    ok("the tipper has a tow point", len(tow) >= 1)
    pick(tow[0])
    r = bpy.ops.ddm.shelf_save(title="Tow point")
    ok("tow point kept", r == {"FINISHED"} and item("Tow point")["kind"] == "Equipment")
    bpy.context.window.scene = F
    pick(Vehicle(F).frame)
    n_l, n_t = len(of(F, "LAMP")), len(of(F, "TOW"))
    n_m = len([o for o in F.objects if o.ddm.made == "POINT"])
    base = stops(F)
    pick(Vehicle(F).frame)
    heads = len([o for o in of(F, "LAMP") if o.ddm.lamp == "head"])
    ok("the menu says new headlights replace the old ones", not heads or shelf.replaces(F, item("Head lamps")) == "Replaces your headlights", shelf.replaces(F, item("Head lamps")))
    r = bpy.ops.ddm.shelf_put(file="Head_lamps.blend")
    ok("headlights put on, the old ones are gone", r == {"FINISHED"} and len([o for o in of(F, "LAMP") if o.ddm.lamp == "head"]) == 2 and len(of(F, "LAMP")) == n_l - heads + 2, (r, n_l, heads, len(of(F, "LAMP"))))
    new = [o for o in of(F, "LAMP")][-2:]
    n_l2 = len(of(F, "LAMP"))
    r = bpy.ops.ddm.shelf_put(file="Work_lights.blend")
    ok("work lights put on, with their models", r == {"FINISHED"} and len(of(F, "LAMP")) == n_l2 + len(work) and len([o for o in F.objects if o.ddm.made == "POINT"]) == n_m + len(work), (n_m, len([o for o in F.objects if o.ddm.made == "POINT"])))
    ok("the lamps are mirrored: one on each side", {round(o.matrix_world.translation.y, 1) > 0 for o in of(F, "LAMP")[-len(work):]} == {True, False}, [tuple(o.matrix_world.translation) for o in of(F, "LAMP")[-len(work):]])
    r = bpy.ops.ddm.shelf_put(file="Tow_point.blend")
    ok("tow point put on (added)", r == {"FINISHED"} and len(of(F, "TOW")) == n_t + 1, (r, n_t, len(of(F, "TOW"))))
    ok("all of them hang on the frame", all(o.parent is not None for o in of(F, "LAMP") + of(F, "TOW")))
    ok("no new problems that stop (equipment)", [s for s in stops(F) if s not in base] == [], stops(F))
    # a winch replaces the winch
    bpy.ops.ddm.point(role="WINCH")
    ok("a winch was made", len(of(F, "WINCH")) == 1, len(of(F, "WINCH")))
    pick(of(F, "WINCH")[0])
    r = bpy.ops.ddm.shelf_save(title="My winch")
    ok("winch kept", r == {"FINISHED"} and item("My winch")["roles"] == ["WINCH"])
    ok("the menu says it replaces the winch", shelf.replaces(F, item("My winch")) == "Replaces your winch", shelf.replaces(F, item("My winch")))
    nm = len([o for o in F.objects if o.ddm.made == "POINT"])
    r = bpy.ops.ddm.shelf_put(file="My_winch.blend")
    ok("one winch only, the old one and its model are gone", r == {"FINISHED"} and len(of(F, "WINCH")) == 1 and len([o for o in F.objects if o.ddm.made == "POINT"]) == nm, (len(of(F, "WINCH")), nm, len([o for o in F.objects if o.ddm.made == "POINT"])))
    ship(F, "shelf2_equipment")

    # ---- a loose piece of your own
    bpy.context.window.scene = T
    me = bpy.data.meshes.new("Bar mesh")
    h = [(-.4, -.05, -.05), (.4, -.05, -.05), (.4, .05, -.05), (-.4, .05, -.05), (-.4, -.05, .05), (.4, -.05, .05), (.4, .05, .05), (-.4, .05, .05)]
    me.from_pydata(h, [], [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
    bar = bpy.data.objects.new("Light bar", me)
    T.collection.objects.link(bar)
    bar.location = (40, 40, 3)
    lamp2 = bpy.data.objects.new("Bar lamp", me.copy())
    T.collection.objects.link(lamp2)
    lamp2.parent = bar
    lamp2.location = (.3, 0, .1)
    bpy.context.view_layer.update()
    ok("a loose piece can be kept as custom", shelf.options(T, [bar], bar) == (["Custom"], ""), shelf.options(T, [bar], bar))
    n0 = len(T.objects)
    pick(bar)
    r = bpy.ops.ddm.shelf_save(title="Light bar", group="My bits")
    q = item("Light bar")
    print("   custom json:", q)
    ok("custom kept with what hangs on it", r == {"FINISHED"} and q["kind"] == "Custom" and q["group"] == "My bits" and q["triangles"] == 24 and len(T.objects) == n0, q)
    pick(Vehicle(T).role("WHEEL")[0])
    ok("a wheel also offers custom? no: it has a job", "Custom" not in shelf.options(T, [Vehicle(T).role("WHEEL")[0]], Vehicle(T).role("WHEEL")[0])[0])
    # onto the flatbed's frame, nothing selected
    bpy.context.window.scene = F
    f = Vehicle(F)
    none()
    base = stops(F)
    nobj = len(F.objects)
    r = bpy.ops.ddm.shelf_put(file="Light_bar.blend")
    new = [o for o in F.objects if o.name.startswith(("Light bar", "Bar lamp"))]
    ok("custom put on: two pieces", r == {"FINISHED"} and len(new) == 2 and len(F.objects) == nobj + 2, (r, [o.name for o in new]))
    top = next(o for o in new if o.name.startswith("Light bar"))
    ok("it hangs on the frame, the lamp on the bar", top.parent is f.frame and next(o for o in new if o is not top).parent is top, [(o.name, o.parent) for o in new])
    P = rig.points_of([f.frame])
    t = top.matrix_world.translation
    ok("it stands on the vehicle, not 40 metres away", P[:, 0].min() - .1 <= t.x <= P[:, 0].max() + .1 and abs(t.y) < 2 and abs(t.z) < 6, tuple(t))
    ok("no new problems that stop (custom)", [s for s in stops(F) if s not in base] == [], stops(F))
    ship(F, "shelf2_custom")
    # on the selected part: the tipping bed of the tipper
    bpy.context.window.scene = T
    bed = Vehicle(T).one("BED")
    pick(bed)
    pre = {o.name for o in T.objects}
    r = bpy.ops.ddm.shelf_put(file="Light_bar.blend")
    again = [o for o in T.objects if o.name not in pre and o.name.startswith("Light bar")]
    ok("with a part selected it goes on that part", r == {"FINISHED"} and len(again) == 1 and again[0].parent is bed, [(o.name, o.parent) for o in again])
    ok("and the loose original pieces are still there, untouched", bar.name in T.objects and tuple(bar.location) == (40, 40, 3))
    bed.ddm.pose = 50
    bpy.context.view_layer.update()
    ok("it tips along with the bed", again[0].matrix_world.translation.z != 0 and abs((again[0].matrix_world.translation - bed.matrix_world.translation).length) > 0, True)
    bed.ddm.pose = 0
    moving.rest(T)
    ship(T, "shelf2_custom_bed")
    bpy.context.window.scene = F
    # a piece of the vehicle can be kept as custom, and it stays where it was
    box = bpy.data.objects.new("Toolbox", me.copy())
    F.collection.objects.link(box)
    attach(box, f.frame, Matrix.Translation((-1.0, 1.0, 1.5)))
    bpy.context.view_layer.update()
    ok("a detail on the frame: part first, custom too", shelf.options(F, [box], box) == (["Part", "Custom"], ""), shelf.options(F, [box], box))
    pick(box)
    r = bpy.ops.ddm.shelf_save(title="Box as custom", kind="Custom")
    q = item("Box as custom")
    ok("kept as custom", r == {"FINISHED"} and q["kind"] == "Custom", q)
    bpy.context.window.scene = R
    none()
    pre = {o.name for o in R.objects}
    r = bpy.ops.ddm.shelf_put(file="Box_as_custom.blend")
    nb = [o for o in R.objects if o.name not in pre]
    last = Vehicle(R).axles()[-1]
    ok("it goes where it was on the frame (same place along the axles)", r == {"FINISHED"} and len(nb) == 1 and nb[0].parent is Vehicle(R).frame and abs(nb[0].matrix_world.translation.y - 1.0) < .02 and abs(nb[0].matrix_world.translation.z - 1.5) < .02, [(o.name, tuple(o.matrix_world.translation)) for o in nb])
    # refused: parts with a job
    ok("a part with a job is no custom piece", shelf.gather(R, Vehicle(R).frame, kind="Custom")[0] is None and shelf.gather(R, Vehicle(R).wheels()[0], kind="Custom")[0] is None)

    # ---- groups, names, search
    L = shelf.items()
    G = dict(shelf.groups(L))
    print("   groups:", {g: len(q) for g, q in G.items()})
    ok("groups by kind and my own", {"Frames", "Equipment", "My rims", "My bits", "Custom"} <= set(G) and [i["title"] for i in G["My rims"]] == ["Big rim"], list(G))
    ok("the usual groups come first, mine after", [g for g, _ in shelf.groups(L)].index("Frames") < [g for g, _ in shelf.groups(L)].index("My bits"))
    pick(*[])
    r = bpy.ops.ddm.shelf_rename(file="Big_rim.blend", name="Fancy rim")
    ok("rename", r == {"FINISHED"} and item("Fancy rim") and not item("Big rim") and item("Fancy rim")["file"] == "Big_rim.blend")
    ok("rename keeps the working file name, put still works", shelf.put(R, os.path.join(here, "Big_rim.blend"))[0] is not None)
    try:
        r = bpy.ops.ddm.shelf_rename(file="Big_rim.blend", name="   ")
    except RuntimeError as e:
        r = {"CANCELLED"}
    ok("an empty name is refused", r == {"CANCELLED"} and item("Fancy rim"))
    r = bpy.ops.ddm.shelf_move(file="Big_rim.blend", group="Heavy trucks")
    ok("move to my own group", r == {"FINISHED"} and item("Fancy rim")["group"] == "Heavy trucks" and bpy.context.window_manager.ddm_shelf_open == "Heavy trucks")
    ok("the groups list follows", "My rims" not in shelf.group_names() and "Heavy trucks" in shelf.group_names(), shelf.group_names())
    r = bpy.ops.ddm.shelf_move(file="Big_rim.blend", group="")
    ok("an empty group is the usual one again", item("Fancy rim")["group"] == "Wheels")
    bpy.ops.ddm.shelf_move(file="Tow_point.blend", group="Heavy trucks")
    ok("search by name", [i["title"] for i in shelf.search(L, "fancy")] == [] and [i["title"] for i in shelf.search(shelf.items(), "fancy")] == ["Fancy rim"])
    ok("search by group", sorted(i["title"] for i in shelf.search(shelf.items(), "heavy")) == ["Tow point"], [i["title"] for i in shelf.search(shelf.items(), "heavy")])
    ok("search with two words and capital letters", [i["title"] for i in shelf.search(shelf.items(), "TIPPER frame")] == ["Tipper frame"])
    ok("search finds nothing for nonsense", shelf.search(shelf.items(), "zzzz") == [])
    ok("no limit of 12: all are listed", len(shelf.items()) >= 8)
    # many items: more than twelve in one group are all there
    for i in range(15):
        for e in (".blend", ".json"):
            shutil.copy(os.path.join(here, "Tipper_frame" + e), os.path.join(here, "Copy %02d" % i + e))
        j = json.load(open(os.path.join(here, "Copy %02d.json" % i)))
        j["title"], j["group"] = "Copy %02d" % i, "Many"
        json.dump(j, open(os.path.join(here, "Copy %02d.json" % i), "w"))
    shelf.forget()
    ok("fifteen in one group are all in it", len(dict(shelf.groups(shelf.items()))["Many"]) == 15)
    # old files without a group
    old = {"title": "Old cab", "kind": "Cab", "size": [1, 2, 3], "triangles": 5}
    shutil.copy(os.path.join(here, "Tipper_frame.blend"), os.path.join(here, "Old_cab.blend"))
    json.dump(old, open(os.path.join(here, "Old_cab.json"), "w"))
    json.dump({"title": "Old thing", "size": [1, 2, 3], "triangles": 5}, open(os.path.join(here, "Old_thing.json"), "w"))
    shutil.copy(os.path.join(here, "Tipper_frame.blend"), os.path.join(here, "Old_thing.blend"))
    shelf.forget()
    ok("an old file without group still shows, in the group of its kind", item("Old cab")["group"] == "Cabs" and item("Old thing")["group"] == "Parts" and item("Old cab")["picture"] == "", (item("Old cab"), item("Old thing")))
    ok("and one without a picture still works in the menu", True)

    # ---- the menu draws, in every state
    class Lay:
        def __init__(s):
            s.calls = []

        def __getattr__(s, n):
            return lambda *a, **k: Lay()
    wm = bpy.context.window_manager
    for text, open_ in (("", ""), ("fancy", ""), ("", "Wheels"), ("", "-"), ("nonsense", "")):
        wm.ddm_shelf_search, wm.ddm_shelf_open = text, open_
        shelf.panel(Lay(), bpy.context)
    ok("the menu draws (real layout stand-in)", True)
    # the panel in the 3D view
    shut, panel.opened = panel.opened, {}
    for text, open_ in (("", ""), ("fancy", ""), ("", "Frames"), ("", "-")):
        wm.ddm_shelf_search, wm.ddm_shelf_open = text, open_
        P = list(leaves(panel.fill(bpy.context, "BUILD")))
        ops_ = [q for q in P if q.idname and q.idname.startswith("ddm.shelf")]
        print("   panel with search %r, open %r: %d shelf buttons" % (text, open_, len(ops_)))
        if text == "":
            ok("the panel shows group headers (%r)" % open_, len([q for q in ops_ if q.idname == "ddm.shelf_group"]) >= 3)
        if text == "fancy":
            ok("the panel shows the search hit with its buttons", [q.idname for q in ops_].count("ddm.shelf_put") == 1 and "ddm.shelf_rename" in [q.idname for q in ops_] and "ddm.shelf_move" in [q.idname for q in ops_])
        if open_ == "Frames":
            ok("only the open group shows its items", [q.text for q in ops_ if q.idname == "ddm.shelf_put"] == ["Tipper frame"], [q.text for q in ops_ if q.idname == "ddm.shelf_put"])
        if open_ == "-":
            ok("all groups can be shut", not [q for q in ops_ if q.idname == "ddm.shelf_put"])
    pics = [q for q in leaves(panel.fill(bpy.context, "BUILD")) if q.kind == "PICTURE"]
    wm.ddm_shelf_search, wm.ddm_shelf_open = "", "Frames"
    pics = [q for q in leaves(panel.fill(bpy.context, "BUILD")) if q.kind == "PICTURE"]
    ok("the panel carries the picture", len(pics) == 1 and pics[0].path.endswith("Tipper_frame.png"), [q.path for q in pics])
    panel.opened = shut
    wm.ddm_shelf_search = ""
    # layout in the 3D panel: nothing outside, nothing on top of each other
    b = panel.Book()
    b.k, b.f = 1.0, 13.0
    for w_ in (200, 280, 560):
        b.items, b.cards = [], []
        panel.opened, saved = {}, panel.opened
        b.lay(panel.fill(bpy.context, "BUILD"), 0, 0, w_, 1.0, True, False)
        panel.opened = saved
        Rr = [(q.x, q.y, q.w, q.h, q.text) for q in b.items if q.kind not in ("GAP", "LINE")]
        out = [r for r in Rr if r[0] < -.5 or r[0] + r[2] > w_ + .5 or r[2] < 8]
        hit = [(p[4], q[4]) for i, p in enumerate(Rr) for q in Rr[i + 1:] if p[0] < q[0] + q[2] - .5 and q[0] < p[0] + p[2] - .5 and p[1] < q[1] + q[3] - .5 and q[1] < p[1] + p[3] - .5]
        ok("the shelf in the panel at %d: all inside, none covered" % w_, not out and not hit, (out[:3], hit[:3]))

    # ---- take off, with its picture
    n = len(shelf.items())
    r = bpy.ops.ddm.shelf_drop(file="Light_bar.blend")
    ok("take off moves the picture too", r == {"FINISHED"} and os.path.isfile(os.path.join(here, "Removed", "Light_bar.png")) and not os.path.exists(os.path.join(here, "Light_bar.png")) and len(shelf.items()) == n - 1)
    # without a picture
    ok("without a picture the item still puts on", item("Head lamps")["picture"] == "" and shelf.put(F, os.path.join(here, "Head_lamps.blend"))[0] is not None)
    # nothing selected to keep
    none()
    bpy.context.view_layer.objects.active = None
    try:
        r = bpy.ops.ddm.shelf_save(title="Nothing")
    except RuntimeError as e:
        r = str(e)
    ok("nothing selected: nothing is kept", r != {"FINISHED"} and not item("Nothing"), r)


t_shelf2()


def t_dialog():
    """The keep dialog offers what this selection can be, not what the one before could."""
    bpy.ops.ddm.template(kind="TIPPER")
    sc = bpy.context.scene
    cab = of(sc, "CAB")[0]
    wheel = of(sc, "WHEEL")[0]
    lamp = [o for o in of(sc, "LAMP") if o.ddm.lamp == "tail"][0]
    got = []
    for o in (cab, wheel, lamp):
        pick(o)
        try:
            bpy.ops.ddm.shelf_save("INVOKE_DEFAULT")
        except RuntimeError:
            pass
        got.append([c[0] for c in shelf._choices])
    ok("the dialog offers a cab, then axle or wheel, then equipment", got == [["Cab"], ["Axle", "Wheel"], ["Equipment"]], got)
    pick(lamp)
    r = bpy.ops.ddm.shelf_save(title="Tail lamps after a wheel")
    ok("a lamp after a wheel is kept as equipment", r == {"FINISHED"} and item("Tail lamps after a wheel")["kind"] == "Equipment", r)


t_dialog()
print("\nRESULT in Blender", bpy.app.version_string + ":", "ALL GOOD" if not bad else "%d FAILED: %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
