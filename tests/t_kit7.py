"""Modding kit 7 (game 0.5.6): pictures, tipping keys, tailgate, support leg, levers, rolling frames, decks, lamps.
Run:  b.sh tests/t_kit7.py   (DDM_MODS is not needed: the kit's own example packs are the finished mods)"""
import json
import os
import struct
import sys
import traceback
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot
import bpy
from mathutils import Vector
from dirt_digger_mod_maker import build, check, glb, importer, panel, rules
from dirt_digger_mod_maker.model import Vehicle
bad = 0


def ok(what, good, more=""):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", what, "" if good else more)


KIT = os.path.join(os.path.dirname(boot.ROOT), "modding-kit-v7")
PACKS = os.path.join(KIT, "examples", "packs")


def png(w, h, rgb=(200, 30, 30)):
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def save(name, data):
    p = os.path.join(boot.OUT, name)
    with open(p, "wb") as fh:
        fh.write(data)
    return p


def sheet(f):
    return importer.read_zip(f)[1][0]


def pics(f):
    return importer.read_zip(f)[5]


def export(name):
    f = os.path.join(boot.OUT, name)
    r = bpy.ops.ddm.export(filepath=f, check_existing=False)
    assert r == {"FINISHED"}, [p.text for p in check.run(bpy.context.scene) if p.level == "STOP"]
    return f


def opened(z):
    r = bpy.ops.ddm.open_mod(filepath=os.path.join(PACKS, z + ".zip"))
    assert r == {"FINISHED"}, z
    return bpy.context.scene


def made(kind):
    bpy.ops.ddm.template(kind=kind)
    return bpy.context.scene


def official(f, what):
    good, words = boot.official(f)
    ok(what + ": the kit's own checker", good, words[-400:])


def texts(sc, level=None):
    return [p.text for p in check.run(sc) if level is None or p.level == level]


def leaves(p):
    for k in p.kids:
        if isinstance(k, panel.Leaf):
            yield k
        else:
            yield from leaves(k)


def drawn(sc, step):
    """Draws a step the way the panel does, with every fold open: nothing may break."""
    for k in ("ddm_c_pics", "ddm_c_finish", "ddm_levers", "ddm_key_table", "ddm_ram_table", "ddm_ram_keys", "ddm_hinge", "ddm_rams", "ddm_move_more", "ddm_p_load", "ddm_p_seat", "ddm_p_lamp"):
        panel.opened[k] = True
    sc.ddm.step = step
    return len(list(leaves(panel.fill(bpy.context, "STEP"))))


def drawn_part(sc, o):
    """The panel for one clicked object (Selected tab) and for step 3 with it chosen."""
    select(o)
    a = len(list(leaves(panel.fill(bpy.context, "PART"))))
    return a + drawn(sc, "MOVE")


def select(*obs):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
        bpy.context.view_layer.objects.active = o


def refused(fn):
    try:
        return fn() != {"FINISHED"}
    except RuntimeError:
        return True


# ---------------------------------------------------------------- the words
def t_rules():
    ok("kit 7, game 0.5.6", rules.KIT == 7 and rules.GAME == "0.5.6", (rules.KIT, rules.GAME))
    ok("aux levers have their keys now", "O / U" in rules.LEVERS["aux1"] and "Home" in rules.LEVERS["aux2"] and "known" not in rules.LEVERS["aux1"])
    from dirt_digger_mod_maker import props
    ok("no lever text says game 0.5.5", not any("0.5.5" in x for i in props.LEVER_ITEMS for x in i))
    ok("PNG size", rules.image_size(png(8, 4)) == (8, 4))
    im = bpy.data.images.new("jj", 16, 8)
    im.filepath_raw = os.path.join(boot.OUT, "jj.jpg")
    im.file_format = "JPEG"
    im.save()
    with open(im.filepath_raw, "rb") as fh:
        ok("JPEG size", rules.image_size(fh.read()) == (16, 8))
    ok("a text has no size", rules.image_size(b"hello world, not a picture") is None and rules.image_size(b"") is None)
    good = {"textures/a.png": (100, 8, 8)}
    b = {"base": {"color": "textures/a.png"}}
    ok("a good block has no problem", rules.tex_problems(b, good) == [])
    ok("a missing file", any("not in the mod" in t for t in rules.tex_problems({"base": {"color": "textures/b.png"}}, good)))
    ok("a side that is no power of two", any("3 x 8" in t for t in rules.tex_problems(b, {"textures/a.png": (100, 3, 8)})))
    ok("a side over 4096", any("8192" in t for t in rules.tex_problems(b, {"textures/a.png": (100, 8192, 8)})))
    ok("a side under 4", any("2 x 2" in t for t in rules.tex_problems(b, {"textures/a.png": (100, 2, 2)})))
    ok("a file over 48 MB", any("48 MB" in t for t in rules.tex_problems(b, {"textures/a.png": (49 << 20, 8, 8)})))
    big = {"textures/c%d.png" % i: (1, 4096, 4096) for i in range(8)}
    many = {"base": {"color": "textures/c0.png", "roughness": "textures/c1.png", "normal": "textures/c2.png"}, "wear": {"color": "textures/c3.png"}, "dirt": {"color": "textures/c4.png"},
            "liveries": [{"id": "x%d" % i, "name": "x", "color": "textures/c%d.png" % (5 + i)} for i in range(3)]}
    ok("over 120 megapixels", any("megapixels" in t for t in rules.tex_problems(many, big)))
    ok("seven 4K maps are fine", not any("megapixels" in t for t in rules.tex_problems(dict(many, liveries=many["liveries"][:2]), big)))
    ok("17 materials", any("17 materials" in t for t in rules.tex_problems(dict(b, materials=["m%d" % i for i in range(17)]), good)))
    ok("16 materials are fine", not rules.tex_problems(dict(b, materials=["m%d" % i for i in range(16)]), good))
    ok("7 liveries", any("7 liveries" in t for t in rules.tex_problems(dict(b, liveries=[{"id": "l%d" % i, "name": "n", "color": "textures/a.png"} for i in range(7)]), good)))
    for lid in ("", "UPPER", "has space", "x" * 21):
        ok("livery id %r is refused" % lid, any("livery id" in t for t in rules.tex_problems(dict(b, liveries=[{"id": lid, "name": "n", "color": "textures/a.png"}]), good)))
    for n in ("", "x" * 41):
        ok("livery name of %d letters is refused" % len(n), any("name of 1 to 40" in t for t in rules.tex_problems(dict(b, liveries=[{"id": "ok", "name": n, "color": "textures/a.png"}]), good)))
    ok("a file name with capitals", any("must be a-z" in t for t in rules.tex_problems({"base": {"color": "textures/Big.PNG"}}, {"textures/Big.PNG": (100, 8, 8)})))
    ok("an unreadable block", bool(rules.tex_problems("nonsense", {})))


# ---------------------------------------------------------------- the official packs
def t_packs():
    sc = opened("example_textured_pickup")
    src = importer.read_zip(os.path.join(PACKS, "example_textured_pickup.zip"))
    ok("the pictures are kept with the vehicle", len(build.tex_list(sc)) == 9 and all(build.tex_get(sc, k) == v for k, v in src[5].items()))
    ok("no 'other files' message for them", not any(n.startswith("textures/") for n in src[4]))
    f = export("k7_textured.zip")
    ok("every picture is byte for byte the same", pics(f) == src[5] and len(pics(f)) == 9, [k for k in src[5] if pics(f).get(k) != src[5][k]])
    ok("the textures block is the same", sheet(f)["textures"] == src[1][0]["textures"])
    official(f, "textured pickup")
    ok("opened textured pickup has no picture warning", not [t for t in texts(sc) if t.startswith("Pictures")], texts(sc))
    ok("textured pickup draws step 6", drawn(sc, "COLOURS") > 10)
    blend = os.path.join(boot.OUT, "k7_textured.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend)
    sc = next(x for x in bpy.data.scenes if x.ddm.mod_id == "example_textured_pickup")
    bpy.context.window.scene = sc
    ok("the pictures survive saving and opening", len(build.tex_list(sc)) == 9 and all(build.tex_get(sc, k) == v for k, v in src[5].items()))
    f = export("k7_textured2.zip")
    ok("and export the same again", pics(f) == src[5] and sheet(f)["textures"] == src[1][0]["textures"])

    sc = opened("example_adt")
    h = next(o for o in sc.objects if o.ddm.role == "HINGE" and o.ddm.axis == "z")
    ok("adt: the steering hinge has roll_deg 15", h.ddm.roll_deg == 15 and h is Vehicle(sc).bends(), (h.name, h.ddm.roll_deg))
    f = export("k7_adt.zip")
    S = sheet(f)
    ok("adt: roll_deg 15 written again", S["pins"][h.name]["roll_deg"] == 15, S["pins"][h.name])
    ok("adt: nothing else of kit 7 appears", "control" not in S["bed"]["tip"] and "tailgate" not in S["bed"] and not any(k in S for k in ("levers", "deck", "textures")))
    official(f, "adt")
    h.ddm.roll_deg = 22
    f = export("k7_adt2.zip")
    ok("adt: roll_deg changed to 22", sheet(f)["pins"][h.name]["roll_deg"] == 22)
    official(f, "adt with roll 22")
    h.ddm.roll_deg = 0
    ok("adt: roll_deg 0 is still written, the sheet had it", sheet(export("k7_adt3.zip"))["pins"][h.name].get("roll_deg") == 0)
    o = next((o for o in sc.objects if o.ddm.role == "HINGE" and o.ddm.axis == "y"), None)
    if o is not None:
        o.ddm.roll_deg = 5
        ok("roll on a sideways hinge is warned about", any("only the upright hinge" in t for t in texts(sc, "WARN")), texts(sc, "WARN"))
        o.ddm.roll_deg = 0
    ok("adt draws steps 3 and 6, the steering hinge too", drawn(sc, "MOVE") > 5 and drawn(sc, "COLOURS") > 5 and drawn_part(sc, h.ddm.target) > 20)
    ok("the roll shows for the steering hinge", any(q.name == "roll_deg" for q in leaves(panel.fill(bpy.context, "PART"))), "no roll_deg")

    sc = opened("example_crane_truck")
    ok("crane: the lever is in the list", [(d.name, d.mode, d.label) for d in sc.ddm.levers] == [("outriggers", "press", "Outriggers")], [(d.name, d.mode) for d in sc.ddm.levers])
    f = export("k7_crane.zip")
    ok("crane: levers are written exactly", sheet(f)["levers"] == {"outriggers": {"mode": "press", "label": "Outriggers"}}, sheet(f).get("levers"))
    official(f, "crane truck")
    ok("crane draws step 3", drawn(sc, "MOVE") > 5)

    sc = opened("example_dump_trailer")
    f = export("k7_dump.zip")
    b = sheet(f)["bed"]
    ok("dump trailer: control, swing and locked are kept", b["tip"]["control"] == "hold" and b["tailgate"]["swing"] == "free" and b["tailgate"]["locked"] is False, b)
    official(f, "dump trailer")
    g = next(o for o in sc.objects if o.ddm.role == "GATE")
    ok("dump trailer: the gate settings are in the panel", g.ddm.gate_swing == "free" and g.ddm.gate_locked is False and Vehicle(sc).one("LOAD").ddm.tip_control == "hold")
    g.ddm.gate_swing, g.ddm.gate_locked = "tail", True
    Vehicle(sc).one("LOAD").ddm.tip_control = "press"
    f = export("k7_dump2.zip")
    b = sheet(f)["bed"]
    ok("dump trailer: changed to press, tail, locked", b["tip"]["control"] == "press" and b["tailgate"]["swing"] == "tail" and b["tailgate"]["locked"] is True, b)
    official(f, "dump trailer changed")
    ok("dump trailer draws step 3, the gate and the bed too", drawn(sc, "MOVE") > 5 and drawn_part(sc, g) > 20 and drawn_part(sc, next(o for o in sc.objects if o.ddm.role == "BED")) > 20)
    seen = {q.name for q in leaves(panel.fill(bpy.context, "PART"))}
    ok("the bed shows its tipping keys", "tip_control" in seen, seen)
    select(g)
    seen = {q.name for q in leaves(panel.fill(bpy.context, "PART"))}
    ok("the gate shows swing and lock", {"gate_swing", "gate_locked"} <= seen, seen)
    out = os.path.join(boot.OUT, "k7_dump_old.zip")
    with zipfile.ZipFile(os.path.join(PACKS, "example_dump_trailer.zip")) as zi, zipfile.ZipFile(out, "w") as zo:
        for i in zi.infolist():
            data = zi.read(i.filename)
            if i.filename.endswith("example_dump_trailer.json"):
                q = json.loads(data)
                del q["bed"]["tip"]["control"]
                del q["bed"]["tailgate"]["swing"], q["bed"]["tailgate"]["locked"]
                data = json.dumps(q).encode()
            zo.writestr(i.filename, data)
    bpy.ops.ddm.open_mod(filepath=out)
    b = sheet(export("k7_dump_old2.zip"))["bed"]
    ok("an older sheet stays without control, swing and locked", "control" not in b["tip"] and "swing" not in b["tailgate"] and "locked" not in b["tailgate"], b)

    sc = opened("example_equipment_trailer")
    v = Vehicle(sc)
    leg = v.one("JACKLEG")
    ok("equipment trailer: the leg is a moving part again", leg is not None and leg.name == "JackLeg" and abs(v.one("JACK").ddm.jack_stow - .2) < 1e-5 and sc.ddm.deck == "YES", (leg, v.one("JACK").ddm.jack_stow, sc.ddm.deck))
    f = export("k7_equip.zip")
    S = sheet(f)
    root = next(k for k, b in S["bodies"].items() if not b["parent"])
    ok("equipment trailer: hitch fields kept", S["hitch"].get("jack_leg") == "JackLeg" and S["hitch"].get("jack_stow_m") == .2 and S["hitch"].get("jack_travel_m") == .25, S["hitch"])
    ok("equipment trailer: the leg is a drawn body on the frame, deck true", S["bodies"]["JackLeg"].get("drawn") is True and S["bodies"]["JackLeg"]["parent"] == root and S.get("deck") is True, S["bodies"].get("JackLeg"))
    ok("the leg is counted among the bodies", len(S["bodies"]) == 8 and sc.ddm.bodies == 8, (len(S["bodies"]), sc.ddm.bodies))
    official(f, "equipment trailer")
    ok("equipment trailer draws steps 3 and 5, the leg and its place too", drawn(sc, "MOVE") > 5 and drawn(sc, "PLACES") > 5 and drawn_part(sc, leg) > 5 and drawn_part(sc, v.one("JACK")) > 5)
    select(v.one("JACK"))
    ok("the leg place shows winding up", "jack_stow" in {q.name for q in leaves(panel.fill(bpy.context, "PART"))})
    sc.ddm.deck = "AUTO"
    ok("deck auto writes nothing", "deck" not in sheet(export("k7_equip2.zip")))
    sc.ddm.deck = "NO"
    ok("deck no writes false", sheet(export("k7_equip3.zip")).get("deck") is False)

    for z in ("example_pickup", "example_textured_pickup"):
        sc = opened(z)
        f = export("k7_%s.zip" % z)
        S = sheet(f)
        ok(z + ": nothing of kit 7 appears out of nowhere", not any(k in S for k in ("levers", "deck")) and ("textures" in S) == (z != "example_pickup"))
        official(f, z)


# ---------------------------------------------------------------- new vehicles: defaults and the new fields
def t_new():
    sc = made("TIPPER")
    S = sheet(export("k7_tipper.zip"))
    ok("a new tipper: defaults write nothing new", not any(k in S for k in ("levers", "deck", "textures")) and set(S["bed"]["tip"]) <= {"pin", "lever", "max_deg", "tail_open_deg"} and set(S["bed"].get("tailgate", {})) <= {"body", "max_deg"}, S["bed"])
    ok("a new tipper has default properties", sc.ddm.deck == "AUTO" and len(sc.ddm.levers) == 0 and not sc.ddm.tex_files)
    official(os.path.join(boot.OUT, "k7_tipper.zip"), "new tipper")
    box = Vehicle(sc).one("LOAD")
    g = next(o for o in sc.objects if o.ddm.role == "GATE")
    box.ddm.tip_control, g.ddm.gate_swing, g.ddm.gate_locked = "press", "tail", True
    S = sheet(export("k7_tipper2.zip"))
    ok("a tipper with press, tail and locked", S["bed"]["tip"]["control"] == "press" and S["bed"]["tailgate"]["swing"] == "tail" and S["bed"]["tailgate"]["locked"] is True, S["bed"])
    ok("a press on a truck gets a hint", any("trailers" in t for t in texts(sc, "TIP")), texts(sc, "TIP"))
    official(os.path.join(boot.OUT, "k7_tipper2.zip"), "tipper changed")
    ok("tipper draws steps 3, 5, 6 and the export", all(drawn(sc, k) > 3 for k in ("MOVE", "PLACES", "COLOURS", "OUT")))

    # ---- the support leg
    sc = made("TRAILER")
    v = Vehicle(sc)
    j, fr = v.one("JACK"), v.frame
    S = sheet(export("k7_trailer.zip"))
    ok("a new trailer: no stow, no leg", "jack_stow_m" not in S["hitch"] and "jack_leg" not in S["hitch"])
    j.ddm.jack_stow = .3
    ok("jack_stow_m is written", sheet(export("k7_trailer2.zip"))["hitch"]["jack_stow_m"] == .3)
    me = bpy.data.meshes.new("legmesh")
    me.from_pydata([(-.05, -.05, -.9), (.05, -.05, -.9), (.05, .05, -.9), (-.05, .05, -.9), (-.05, -.05, .3), (.05, -.05, .3), (.05, .05, .3), (-.05, .05, .3)], [],
                   [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    me.materials.append(build.make_material("Steel", rules.COLOUR["Steel"]))
    leg = bpy.data.objects.new("Inner tube", me)
    sc.collection.objects.link(leg)
    leg.parent = fr
    leg.matrix_world.translation = j.matrix_world.translation + Vector((0, 0, -.3))
    bpy.context.view_layer.update()
    before = [tuple(round(x, 3) for x in (leg.matrix_world @ q.co)) for q in leg.data.vertices]
    select(leg)
    ok("the leg operator runs", bpy.ops.ddm.jack_leg() == {"FINISHED"})
    leg = next(o for o in sc.objects if o.name.startswith("JackLeg"))
    after = [tuple(round(x, 3) for x in (leg.matrix_world @ q.co)) for q in leg.data.vertices]
    ok("it is a moving leg, nothing moved on screen, its zero point is at the leg place", leg.ddm.role == "JACKLEG" and before == after and (leg.matrix_world.translation - j.matrix_world.translation).length < 1e-3, (leg.ddm.role, (leg.matrix_world.translation - j.matrix_world.translation).length))
    f = export("k7_trailer3.zip")
    S = sheet(f)
    root = next(k for k, b in S["bodies"].items() if not b["parent"])
    ok("exported as a drawn body on the frame, named in hitch", S["hitch"]["jack_leg"] == "JackLeg" and S["bodies"]["JackLeg"] == {"parent": root, "drawn": True}, (S["hitch"], S["bodies"].get("JackLeg")))
    ok("and counted among the 24", sc.ddm.bodies == len(S["bodies"]), (sc.ddm.bodies, len(S["bodies"])))
    official(f, "trailer with a moving leg")
    ok("trailer draws steps 3, 5, 6", all(drawn(sc, k) > 3 for k in ("MOVE", "PLACES", "COLOURS")))
    bpy.ops.ddm.open_mod(filepath=f)
    sc2 = bpy.context.scene
    ok("our own export opens again with the leg", Vehicle(sc2).one("JACKLEG") is not None and abs(Vehicle(sc2).one("JACK").ddm.jack_stow - .3) < 1e-5)
    S2 = sheet(export("k7_trailer4.zip"))
    ok("and writes the same hitch and leg", S2["hitch"] == S["hitch"] and S2["bodies"]["JackLeg"] == S["bodies"]["JackLeg"])
    bpy.context.window.scene = sc
    leg.matrix_world.translation.z += 1
    bpy.context.view_layer.update()
    ok("a leg away from the leg place is warned about", any("zero point" in t for t in texts(sc, "WARN")))
    bpy.ops.ddm.jack_leg(undo=True)
    ok("make it a detail again", leg.ddm.role == "NONE" and "jack_leg" not in sheet(export("k7_trailer5.zip"))["hitch"])

    # ---- levers
    sc = made("TIPPER")
    s = sc.ddm
    bpy.ops.ddm.lever_add(name="mast")
    bpy.ops.ddm.lever_add(name="outriggers")
    a, b = s.levers
    a.plus, a.minus, a.pad, a.mode, a.label = "O", "U", "PAIR", "press", "Light mast"
    b.mode = "press"
    b.name = "lightmast2"
    ok("levers: an own-name lever without keys or pad", any("lightmast2" in t and "no keys" in t for t in texts(sc, "WARN")), texts(sc, "WARN"))
    b.name = "outriggers"
    ok("levers: a known name needs no keys", not any("outriggers" in t and "no keys" in t for t in texts(sc)))
    a.name = "lightmast"
    f = export("k7_levers.zip")
    want = {"lightmast": {"keys": ["O", "U"], "pad": ["rb", "lb"], "mode": "press", "label": "Light mast"}, "outriggers": {"mode": "press"}}
    ok("levers are written", sheet(f)["levers"] == want, sheet(f).get("levers"))
    official(f, "levers")
    bpy.ops.ddm.open_mod(filepath=f)
    ok("our levers open again, the same", sheet(export("k7_levers2.zip"))["levers"] == want and len(bpy.context.scene.ddm.levers) == 2)
    bpy.context.window.scene = sc
    for plus in ("W", "SpaceBar", "PageUp", "F5", "Escape", "Tab", "Z", "Nope"):
        a.plus = plus
        ok("levers: %s is refused" % plus, any("is not a key it can use" in t for t in texts(sc, "STOP")), texts(sc, "STOP"))
    a.plus = "O"
    b.plus, b.minus = "O", "Insert"
    ok("levers: the same key on two levers", any("both use O" in t for t in texts(sc, "STOP")), texts(sc, "STOP"))
    b.plus = "Home"
    ok("levers: all fine again", not any("lever" in t.lower() for t in texts(sc, "STOP")))
    a.label = "x" * 32
    ok("levers: 32 letters of label are fine", not any("longer than 32" in t for t in texts(sc, "STOP")))
    for i in range(15):
        bpy.ops.ddm.lever_add(name="l%d" % i)
    ok("levers: the button stops at 16", len(s.levers) == 16 and refused(lambda: bpy.ops.ddm.lever_add(name="x")), len(s.levers))
    s.levers.add().name = "extra17"
    ok("levers: 17 in the list are a STOP", any("16 at most" in t for t in texts(sc, "STOP")))
    while len(s.levers):
        bpy.ops.ddm.lever_remove(index=0)
    ok("no levers: nothing written", "levers" not in sheet(export("k7_levers3.zip")))
    ok("levers draw in step 3 with the key table", drawn(sc, "MOVE") > 3)
    bpy.ops.ddm.lever_add(name="boom")
    s.levers[0].pad, s.levers[0].invert = "right_y", True
    ok("a stick with invert", sheet(export("k7_levers4.zip"))["levers"] == {"boom": {"pad": "right_y", "invert": True}})
    ok("draws with levers", drawn(sc, "MOVE") > 3)

    # ---- the deck
    sc = made("FLATTRAILER")
    ok("deck: a new trailer writes nothing", "deck" not in sheet(export("k7_deck.zip")))
    sc.ddm.deck = "YES"
    ok("deck yes", sheet(export("k7_deck2.zip"))["deck"] is True and any("flat collision" in t for t in texts(sc, "TIP")))
    official(os.path.join(boot.OUT, "k7_deck2.zip"), "deck")
    ok("deck draws (steps 3 and 5)", drawn(sc, "MOVE") > 3 and drawn(sc, "PLACES") > 3)


# ---------------------------------------------------------------- pictures on a new vehicle
def t_pictures():
    sc = made("TIPPER")
    s = sc.ddm
    base, wear, dirt, rough, norm, liv = (png(16, 16, (i * 30, 20, 20)) for i in range(6))
    r = lambda layer, kind, name, data, **k: bpy.ops.ddm.tex_add(layer=layer, kind=kind, filepath=save(name, data), **k)
    ok("a wear picture before the machine's own is refused", refused(lambda: r("wear", "color", "Wear One.png", wear)) and not s.tex_files)
    ok("add the base colour", r("base", "color", "Base Colour.png", base) == {"FINISHED"} and list(build.tex_list(sc)) == ["textures/base_colour.png"], list(build.tex_list(sc)))
    ok("roughness and normal", r("base", "roughness", "r.png", rough) == {"FINISHED"} and r("base", "normal", "n.png", norm) == {"FINISHED"})
    ok("wear and dirt", r("wear", "color", "w.png", wear) == {"FINISHED"} and r("dirt", "color", "d.png", dirt) == {"FINISHED"})
    s.tex_id, s.tex_name = "my_blue", "My Blue"
    ok("a livery with id and name", r("livery", "color", "blue.png", liv) == {"FINISHED"})
    S = build.tex_block(sc)
    ok("the block is as wanted", S == {"base": {"color": "textures/base_colour.png", "roughness": "textures/r.png", "normal": "textures/n.png"}, "wear": {"color": "textures/w.png"}, "dirt": {"color": "textures/d.png"},
                                       "liveries": [{"id": "my_blue", "name": "My Blue", "color": "textures/blue.png"}]}, S)
    ok("the same id twice is refused", refused(lambda: r("livery", "color", "blue2.png", liv)))
    s.tex_id = "Bad Id!"
    ok("a bad id is refused", refused(lambda: r("livery", "color", "blue3.png", liv)))
    s.tex_id, s.tex_name = "ok2", ""
    ok("an empty name is refused", refused(lambda: r("livery", "color", "blue3.png", liv)))
    ok("a text file is no picture", refused(lambda: bpy.ops.ddm.tex_add(layer="dirt", kind="color", filepath=save("t.png", b"not a picture"))))
    f = export("k7_pics.zip")
    ok("the pictures are in the mod, byte for byte", pics(f) == {"textures/base_colour.png": base, "textures/r.png": rough, "textures/n.png": norm, "textures/w.png": wear, "textures/d.png": dirt, "textures/blue.png": liv}, list(pics(f)))
    ok("and the sheet names them", sheet(f)["textures"] == S)
    official(f, "pictures on a tipper")
    ok("pictures of 16 x 16 pass the check", not [t for t in texts(sc) if t.startswith("Pictures")], texts(sc))
    ok("the Pictures fold draws", drawn(sc, "COLOURS") > 10)
    s.tex_mapping = "box"
    ok("and with boxes", "tex_tile" in {q.name for q in leaves(panel.fill(bpy.context, "STEP"))})
    s.tex_mapping = "uv"
    ok("replace the wear picture: the old one goes", r("wear", "color", "w2.png", png(32, 32)) == {"FINISHED"} and "textures/w.png" not in build.tex_list(sc) and "textures/w2.png" in build.tex_list(sc))
    ok("a name is used twice: it gets a number", r("dirt", "roughness", "w2.png", png(8, 8)) == {"FINISHED"} and build.tex_block(sc)["dirt"]["roughness"] == "textures/w2_2.png", build.tex_block(sc)["dirt"])
    bpy.ops.ddm.tex_remove(layer="dirt", kind="roughness")
    ok("remove a map", "roughness" not in build.tex_block(sc)["dirt"] and "textures/w2_2.png" not in build.tex_list(sc))
    bpy.ops.ddm.tex_remove(layer="livery", index=0)
    ok("remove a livery", "liveries" not in build.tex_block(sc) and "textures/blue.png" not in build.tex_list(sc))
    bpy.ops.ddm.tex_remove(layer="wear")
    ok("remove a layer", "wear" not in build.tex_block(sc))
    for i in range(6):
        s.tex_id, s.tex_name = "liv%d" % i, "Livery %d" % i
        r("livery", "color", "l%d.png" % i, png(8, 8, (i, i, i)))
    ok("six liveries are fine", len(build.tex_block(sc)["liveries"]) == 6)
    s.tex_id, s.tex_name = "seven", "Seven"
    ok("a seventh is refused", refused(lambda: r("livery", "color", "l7.png", png(8, 8))))
    s.tex_mapping, s.tex_tile, s.tex_normal = "box", 2.5, "directx"
    B = build.tex_block(sc)
    ok("mapping, tile and normal format are written", B["mapping"] == "box" and B["tile_m"] == 2.5 and B["normal_format"] == "directx" and s.tex_mapping == "box", B)
    s.tex_mapping, s.tex_tile, s.tex_normal = "uv", 1.0, "opengl"
    ok("and left out again at the defaults", not {"mapping", "tile_m", "normal_format"} & set(build.tex_block(sc)))
    select(sc.objects[next(o.name for o in sc.objects if o.ddm.role == "FRAME")])
    ok("materials of the selected", bpy.ops.ddm.tex_materials(what="SELECTED") == {"FINISHED"} and build.tex_block(sc)["materials"], build.tex_block(sc))
    bpy.ops.ddm.tex_materials(what="ALL")
    ok("every paint again", "materials" not in build.tex_block(sc))
    ok("a 3 x 3 picture is warned about", r("dirt", "color", "bad3.png", png(3, 3)) == {"FINISHED"} and any("3 x 3" in t for t in texts(sc, "WARN")), texts(sc, "WARN"))
    b = json.loads(s.source)
    b["textures"]["base"]["normal"] = "textures/ghost.png"
    s.source = json.dumps(b)
    ok("a picture the sheet names but nobody has", any("ghost.png" in t for t in texts(sc, "WARN")))
    b["textures"]["materials"] = ["m%d" % i for i in range(17)]
    s.source = json.dumps(b)
    ok("17 materials", any("17 materials" in t for t in texts(sc, "WARN")))
    mine = [e[0] for e in build.tex_list(sc).values()]
    bpy.ops.ddm.tex_remove(layer="all")
    ok("remove all pictures", not s.tex_files and "textures" not in json.loads(s.source or "{}") and mine and not [n for n in mine if n in bpy.data.texts], [t.name for t in bpy.data.texts])
    f = export("k7_pics2.zip")
    ok("and nothing is exported", "textures" not in sheet(f) and not pics(f))
    big = png(4096, 4096)
    r("base", "color", "big.png", big)
    ok("4096 x 4096 is kept and passes", build.tex_get(sc, "textures/big.png") == big and not [t for t in texts(sc, "WARN") if t.startswith("Pictures")], texts(sc, "WARN"))
    bpy.ops.ddm.tex_remove(layer="all")


# ---------------------------------------------------------------- lamps
def t_lamps():
    z = "example_adt"
    man, sheets, models, _, _, _ = importer.read_zip(os.path.join(PACKS, z + ".zip"))
    r = glb.Reader(models[sheets[0]["mesh"]])
    W = importer.matrices(r)
    names = {n.get("name"): i for i, n in enumerate(r.nodes)}
    kit = {l["node"]: round((W[names[l["node"]]].to_3x3() @ Vector((1, 0, 0))).x) for l in sheets[0]["lamps"]}
    ok("the kit's own head and work lamps shine forward", set(kit.values()) == {1}, kit)
    for k in ("TIPPER", "TRAILER", "TRACTOR"):
        made(k)
        man, sh, mo, _, _, _ = importer.read_zip(export("k7_lamp_%s.zip" % k))
        r2 = glb.Reader(mo[sh[0]["mesh"]])
        W2 = importer.matrices(r2)
        n2 = {n.get("name"): i for i, n in enumerate(r2.nodes)}
        aim = {l["node"]: round((W2[n2[l["node"]]].to_3x3() @ Vector((1, 0, 0))).x) for l in sh[0].get("lamps", [])}
        kind = {l["node"]: l["kind"] for l in sh[0].get("lamps", [])}
        ok("%s: lamp nodes shine as the kit's: head and work forward, tail and reversing rearward" % k, aim and all(a == (-1 if kind[n] in ("tail", "reverse") else 1) for n, a in aim.items() if kind[n] != "beacon"), aim)
    sc = made("TIPPER")
    lamp = next(o for o in sc.objects if o.ddm.role == "LAMP" and o.ddm.lamp == "head")
    lamp.rotation_euler = (0, 0, 3.14159)
    bpy.context.view_layer.update()
    ok("a head lamp turned backwards is warned about", any("shines" in t and "forward" in t for t in texts(sc, "WARN")), texts(sc, "WARN"))


for t in (t_rules, t_packs, t_new, t_pictures, t_lamps):
    try:
        t()
    except Exception:
        traceback.print_exc()
        ok(t.__name__ + " ran through", False)
print("RESULT", "ALL GOOD" if not bad else "%d BAD" % bad)
sys.exit(bool(bad))
