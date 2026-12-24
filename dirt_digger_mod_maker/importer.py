# SPDX-License-Identifier: GPL-3.0-or-later
"""Opens a finished mod zip as an ordinary, editable vehicle. Everything the panel has no field for is kept and written back on export."""
import base64
import json
import math
import zipfile

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from . import belt, build, engine, glb, groups, kit9, rig, rules
from .model import Vehicle
from .shapes import attach

MOST = 600 * 1024 * 1024                                     # unpacked; more is no honest mod


class ModError(Exception):
    """Says in plain words why a file can't be opened."""


def read_zip(path):
    """(manifest, [sheets], {name: bytes of the models}, preview bytes or None, names of everything else, {path: bytes of the pictures in textures/})"""
    try:
        with zipfile.ZipFile(path) as z:
            info = z.infolist()
            if sum(i.file_size for i in info) > MOST or len(info) > 5000:
                raise ModError("This zip is far too big for a mod")
            names = [i.filename for i in info if not i.is_dir()]
            if "manifest.json" not in names:                 # zipped with its folder: look one level down
                top = [n for n in names if n.endswith("/manifest.json") and n.count("/") == 1]
                if len(top) == 1:
                    return read_folder(z, names, top[0][:-13])
            return read_folder(z, names, "")
    except (zipfile.BadZipFile, OSError):
        raise ModError("This file can't be read as a zip")
    except (ValueError, RecursionError):
        raise ModError("The mod's text files are damaged")


def read_folder(z, names, pre):
    names = [n[len(pre):] for n in names if n.startswith(pre)]
    text = lambda n: json.loads(z.read(pre + n).decode("utf-8-sig"))
    if "manifest.json" not in names:
        raise ModError("This zip has no manifest.json, so it isn't a Dirt Digger mod")
    man = text("manifest.json")
    sheets, used = [], {"manifest.json", "preview.png"}
    for n in sorted(names):
        if n.startswith("machines/") and n.endswith(".json"):
            q = text(n)
            if isinstance(q, dict):
                sheets.append(q)
                used.add(n)
    if not sheets:
        raise ModError("There is no vehicle in this mod. It may hold paint, building blocks or a map")
    models = {}
    for q in sheets:
        m = q.get("mesh")
        if isinstance(m, str) and m in names:
            models[m] = z.read(pre + m)
            used.add(m)
    tex = {n: z.read(pre + n) for n in names if n.startswith("textures/") and n.lower().endswith((".png", ".jpg", ".jpeg"))}
    used |= set(tex)
    return man, sheets, models, z.read(pre + "preview.png") if "preview.png" in names else None, [n for n in names if n not in used], tex


def matrices(r):
    """World matrix of every node, in Blender's axes."""
    up, local = r.parents(), []
    for n in r.nodes:
        if "matrix" in n:
            m = n["matrix"]
            L = Matrix([[m[c * 4 + k] for c in range(4)] for k in range(4)])
        else:
            q = n.get("rotation", [0, 0, 0, 1])
            L = Matrix.LocRotScale(Vector(n.get("translation", (0, 0, 0))), Quaternion((q[3], q[0], q[1], q[2])), Vector(n.get("scale", (1, 1, 1))))
        local.append(L)
    done = {}

    def world(i):
        if i not in done:
            done[i] = local[i] if up[i] < 0 else world(up[i]) @ local[i]
        return done[i]
    inv = build.SWAP.inverted()
    return [inv @ world(i) @ build.SWAP for i in range(len(r.nodes))]


def mesh_of(r, i, name, plain=False, turn=None):
    """A Blender mesh of one glTF mesh: doubled corners are joined, so it can be edited, and the shading is kept."""
    P, N, T, K, cols = [], [], [], [], []
    turn = build.SWAP3 if turn is None else turn
    n = 0
    U, has = [], False
    for cname, rgb, met, ro, pos, nor, tri, tc in r.mesh(i, uv=True):
        U.append(tc if tc is not None else np.zeros((len(pos), 2), "f4"))
        has = has or tc is not None
        P.append(pos @ turn)
        N.append((nor if nor is not None else np.zeros_like(pos)) @ turn)
        T.append(tri + n)
        key = (cname, rgb, met, ro)
        if key not in cols:
            cols.append(key)
        K.append(np.full(len(tri), cols.index(key), "i4"))
        n += len(pos)
    me = bpy.data.meshes.new(name)
    if not P:
        return me
    P, N, T, K = np.concatenate(P), np.concatenate(N), np.concatenate(T), np.concatenate(K)
    _, first, inv = np.unique(np.round(P * 20000).astype("i8"), axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    W = inv[T]
    ok = (W[:, 0] != W[:, 1]) & (W[:, 1] != W[:, 2]) & (W[:, 0] != W[:, 2])
    T, W, K = T[ok], W[ok], K[ok]
    if not plain:
        for c in cols:
            me.materials.append(build.make_material(*c))
    t = len(W)
    me.vertices.add(len(first))
    me.vertices.foreach_set("co", P[first].astype("f4").reshape(-1))
    me.loops.add(t * 3)
    me.loops.foreach_set("vertex_index", W.astype("i4").reshape(-1))
    me.polygons.add(t)
    me.polygons.foreach_set("loop_start", np.arange(t, dtype="i4") * 3)
    if not plain:
        me.polygons.foreach_set("material_index", K)
        me.polygons.foreach_set("use_smooth", np.ones(t, dtype=bool))
    me.update(calc_edges=True)
    if not plain and np.abs(N).max() > 0:
        me.normals_split_custom_set(N[T].reshape(-1, 3).tolist())
    if not plain and has and len(me.loops) == t * 3:      # the file's own UV map (glTF's v runs down, Blender's up)
        UV = np.concatenate(U)
        L = me.uv_layers.new(name="UVMap")
        L.data.foreach_set("uv", (UV[T] * np.array([1, -1], "f4") + np.array([0, 1], "f4")).astype("f4").reshape(-1))
        me.uv_layers.active = L
    return me


def read_lever(d, name, o):
    """One lever of the sheet's levers into its settings. Returns what could not be taken."""
    say = []
    d.name, d.raw = name[:32], json.dumps(o)
    k = o.get("keys")
    if isinstance(k, list) and len(k) == 2 and all(isinstance(x, str) and len(x) <= 20 for x in k):
        d.plus, d.minus = k
    elif "keys" in o:
        say.append("The keys of the lever \"%s\" are not usable and were left out." % name[:20])
    p = o.get("pad")
    ps = [p] if isinstance(p, str) else p if isinstance(p, list) else []
    low = [x.lower() for x in ps if isinstance(x, str)]
    if len(low) == 1 and (low[0] == "none" or low[0] in rules.LEVER_STICKS):
        d.pad = low[0]
    elif len(low) == 2 and all(x in rules.LEVER_PADS for x in low) and low[0] != low[1]:
        d.pad, d.pad_a, d.pad_b = "PAIR", low[0], low[1]
    elif "pad" in o:
        say.append("The controller buttons of the lever \"%s\" are not usable and were left out." % name[:20])
    d.invert = o.get("invert") is True
    if str(o.get("mode")).lower() in ("hold", "press"):
        d.mode = str(o["mode"]).lower()
    if isinstance(o.get("label"), str):
        d.label = o["label"][:32]
    return say


def open_any(scene, path):
    """Opens a mod of any kind this add-on can make into an empty scene. Returns things worth telling."""
    try:
        with zipfile.ZipFile(path) as z:
            info = z.infolist()
            names = [i.filename for i in info if not i.is_dir()]
            if sum(i.file_size for i in info) > MOST or len(info) > 5000:
                raise ModError("This zip is far too big for a mod")
            top = [n for n in names if n.endswith("manifest.json") and n.count("/") <= 1]
            pre = min(top, key=len)[:-13] if top else ""
            names = [n[len(pre):] for n in names if n.startswith(pre)]
            has = {k: any(n.startswith(k) and n.endswith(".json") for n in names) for k in ("machines/", "paint/", "blocks/")}
            if not top or has["machines/"] or not (has["paint/"] or has["blocks/"]):
                return open_mod(scene, path)
            from . import blocks, livery
            s, man = scene.ddm, json.loads(z.read(pre + "manifest.json").decode("utf-8-sig"))
            s.active, s.auto_id, s.mod = True, False, "PAINT" if has["paint/"] else "BLOCKS"
            s.name, s.mod_id = str(man.get("name") or "Mod")[:60], str(man.get("id") or "mod")[:40]
            s.author, s.text = str(man.get("author") or "")[:40], str(man.get("description") or "")[:2000]
            v = man.get("version", 1)
            s.version, s.manifest = v if isinstance(v, int) and v > 0 else 1, json.dumps(man)
            if "preview.png" in names:
                s.old_picture, s.keep_picture = base64.b64encode(z.read(pre + "preview.png")).decode(), True
            say = (livery if has["paint/"] else blocks).read(scene, z, pre, names)
            s.step = "PAINTS" if has["paint/"] else "PIECES"
            if has["paint/"] and has["blocks/"]:
                say.append("The mod holds building blocks too. They are not kept.")
            return say
    except (zipfile.BadZipFile, OSError):
        raise ModError("This file can't be read as a zip")
    except glb.GlbError as e:
        raise ModError("This mod can't be opened: %s" % e)
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, StopIteration, RecursionError) as e:
        raise ModError("This mod has something unexpected in it (%s: %s)" % (type(e).__name__, e))


def open_mod(scene, path, which=0):
    """Builds the vehicle of a mod zip into an empty scene. Returns things worth telling: [text]."""
    man, sheets, models, png, rest, tex = read_zip(path)
    q = sheets[min(which, len(sheets) - 1)]
    if q.get("kind") not in rules.KINDS:
        raise ModError("This mod is a \"%s\". The add-on can open wheeled and tracked machines, trailers and attachments" % str(q.get("kind"))[:30])
    if q.get("mesh") not in models:
        raise ModError("The vehicle's model is missing in this mod")
    try:
        if len(sheets) > 1:                                  # the pictures of the vehicle that is opened
            tex = {k: b for k, b in tex.items() if k in rules.tex_files(q.get("textures"))}
        return _open(scene, man, q, glb.Reader(models[q["mesh"]]), png, rest, len(sheets), tex)
    except glb.GlbError as e:
        raise ModError("This mod can't be opened: %s" % e)
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as e:
        raise ModError("This mod's spec sheet has something unexpected in it (%s: %s)" % (type(e).__name__, e))


def _open(scene, man, q, r, png, rest, many, tex=None):
    say = []
    if many > 1:
        say.append("The mod holds %d vehicles, the first one was opened. Exporting writes only this one." % many)
    if rest:
        say.append("The mod holds other files too (%s%s). They are not kept." % (", ".join(rest[:3]), " ..." if len(rest) > 3 else ""))
    s = scene.ddm
    s.active = True
    W = matrices(r)
    node = {}
    for i, n in enumerate(r.nodes):
        node.setdefault(n.get("name", "node%d" % i), i)
    bodies, pins, cyls, wheels = q["bodies"], q.get("pins") or {}, q.get("cylinders") or {}, q.get("wheels") or []
    bed = q.get("bed") or {}
    s.kind = q["kind"]
    used, obj, shared = set(), {}, {}
    turning = belt.jobs(q) if s.kind == "tracked" else {}
    link = (q.get("tracks") or {}).get("link_mesh") if s.kind == "tracked" else None
    root = next((n for n, b in bodies.items() if not b.get("parent")), None)
    if root is None or root not in node:
        raise ModError("The mod's main body is missing in its model")
    wheel_of = {w["mesh"]: w for w in wheels if w.get("mesh")}
    rams = {c[k] for c in cyls.values() for k in ("barrel", "rod_mesh") if c.get(k)}
    gate = (bed.get("tailgate") or {}).get("body")
    pinned = {p["child"] for p in pins.values()}

    if link in node and link not in bodies:                  # the game refuses such a pack; here it is put right
        bodies[link] = {"parent": root, "drawn": True}
        say.append("The track link \"%s\" was missing in the list of parts. The game doesn't load such a mod, so it was added." % link)
    for n, b in bodies.items():
        if n not in node:
            say.append("Part \"%s\" has no shape in the model and was left out." % n)
            continue
        i = node[n]
        used.add(i)
        m = r.nodes[i].get("mesh")
        if m not in shared:
            shared[m] = mesh_of(r, m, n) if m is not None else bpy.data.meshes.new(n)
        o = bpy.data.objects.new(n, shared[m])
        scene.collection.objects.link(o)
        obj[n] = o
        o.matrix_basis = W[i]
        d = o.ddm
        if n == root:
            d.role = "FRAME"
        elif n in wheel_of:
            d.role = "WHEEL"
        elif n in rams:
            d.role = "RAMOWN"
        elif n == (q.get("steering_wheel") or {}).get("body"):
            d.role = "STEERWHEEL"
            up_ = W[i].to_3x3() @ Vector((0, 0, 1))
            d.away = up_.dot(Vector((-.6, 0, 1))) < 0
            d.column, d.center = (0, 0, -1 if d.away else 1), (0, 0, 0)
        elif n == link and b.get("drawn"):
            d.role, d.link_fixed = "TRACKLINK", True
        elif n in turning and b.get("drawn"):
            d.role, d.track_job = "TRACKWHEEL", turning[n]
        elif n == (q.get("hitch") or {}).get("jack_leg") and b.get("drawn") and b.get("parent"):
            d.role = "JACKLEG"
        elif n == gate:
            d.role, d.gate, d.gate_max = "GATE", "GAME", min(150, max(10, bed["tailgate"].get("max_deg", 100)))
            tg = bed["tailgate"]
            d.gate_swing, d.gate_locked = "tail" if tg.get("swing") == "tail" else "free", tg.get("locked") is True
        elif b.get("drawn"):
            d.role = "NONE"
        elif n == bed.get("body"):
            d.role = "BED"
        elif b.get("parent") == bed.get("body") and any(x in n.lower() for x in ("gate", "tail", "flap")):
            d.role, d.gate = "GATE", "FREE"
        else:
            d.role = "MOVING"
        if b.get("mass_kg"):
            d.mass = b["mass_kg"]
        x = {k: v for k, v in b.items() if k not in ("mass_kg", "parent", "drawn")}
        if x and n not in wheel_of:
            d.extra = json.dumps(x)
    frame = obj[root]
    for n, o in obj.items():
        par = bodies[n].get("parent")
        if par in obj:
            attach(o, obj[par], W[node[n]])

    def spot(name):
        if name not in node:
            raise ModError("The place \"%s\" is missing in the model" % name)
        used.add(node[name])
        return W[node[name]]

    up = r.parents()

    def on(name, want=None):
        """The part a place hangs on."""
        if want in obj:
            return obj[want]
        i = up[node[name]]
        while i >= 0:
            o = obj.get(r.nodes[i].get("name"))
            if o is not None:
                return o
            i = up[i]
        return frame

    def put(role, name, part=None):
        M = spot(name)
        return rig.handle(scene, role, name, M.translation, part or on(name), M.to_quaternion().to_matrix().to_4x4())

    # ---- hinges
    for n, p in pins.items():
        c = obj.get(p["child"])
        if c is None:
            continue
        h = put("HINGE", n, obj.get(p.get("parent")) or on(n))
        d = h.ddm
        d.target, d.axis = c, p.get("axis", "y")
        lim = p.get("limits_deg") or [-180, 180]
        d.lo, d.hi, d.start = lim[0], lim[1], p.get("start_deg", 0)
        x = {k: v for k, v in p.items() if k not in ("parent", "child", "axis", "limits_deg", "start_deg", "roll_deg")}
        if isinstance(p.get("roll_deg"), (int, float)) and not isinstance(p.get("roll_deg"), bool):
            d.roll_deg = min(30, max(0, p["roll_deg"]))
        elif "roll_deg" in p:
            x["roll_deg"] = p["roll_deg"]
        if n in ((q.get("ramps") or {}).get("pins") or ()):
            m = p.get("motor") or {}
            c.ddm.ramp, c.ddm.ramp_speed, c.ddm.ramp_nm = True, m.get("deg_per_s", 24), m.get("torque_nm", 0)
        if x:
            d.extra = json.dumps(x)
    if gate in obj and gate not in pinned:                   # the game's own tailgate swings round its own zero point
        g = obj[gate]
        h = rig.handle(scene, "HINGE", "PIN_" + gate, W[node[gate]].translation, g.parent)
        h.ddm.target, h.ddm.axis, h.ddm.lo, h.ddm.hi = g, "y", 0, 75
    for n, o in obj.items():                                 # a solid part without a pin is fixed: it becomes a detail
        if o.ddm.role in ("MOVING", "BED") and n not in pinned:
            if o.ddm.role == "MOVING":
                o.ddm.role = "NONE"
                frame.ddm.mass += bodies[n].get("mass_kg", 0)
                say.append("Part \"%s\" has no hinge, so it now belongs to the frame." % n)

    # ---- cylinders
    for n, c in cyls.items():
        A = put("RAM_A", c["from"], on(c["from"], c.get("from_body")))
        B = put("RAM_B", c["to"], on(c["to"], c.get("to_body")))
        A.ddm.partner, B.ddm.partner = B, A
        d = A.ddm
        d.auto_size = False
        d.bore, d.rod, d.closed, d.stroke = c.get("bore", .1), c.get("rod", .06), c.get("closed", 0), c.get("stroke", 0)
        d.flip = bool(c.get("reverse"))
        x = {k: v for k, v in c.items() if k not in ("from", "to", "barrel", "rod_mesh", "bore", "rod", "closed", "stroke", "reverse", "lever")}
        x["name"] = n
        lever = c.get("lever", "tip")
        if lever in rules.LEVERS:
            d.lever = lever
        elif isinstance(lever, str) and len(lever) <= 24:
            d.lever_own = lever
        else:
            x["lever"] = lever
        if c.get("spool_flow"):
            d.seconds = min(60, max(.2, math.pi / 4 * d.bore ** 2 * d.stroke / c["spool_flow"]))
        d.own_tube, d.own_rod = obj.get(c.get("barrel")), obj.get(c.get("rod_mesh"))
        d.draw_ram = False
        for o in (d.own_tube, d.own_rod):
            if o is not None:
                o.ddm.partner = A
        d.extra = json.dumps(x)

    # ---- wheels
    M = q.get("machine") or {}
    for w in wheels:
        o = obj.get(w.get("mesh"))
        if o is None:
            say.append("A wheel without a shape of its own was left out.")
            continue
        W0 = spot(w["node"])
        d = o.ddm
        part = obj.get(w.get("frame"))
        if part is not None and o.parent is not part:
            attach(o, part, W[node[w["mesh"]]])
        d.center = W[node[w["mesh"]]].inverted() @ W0.translation
        d.radius, d.width = w.get("radius") or M.get("wheel_radius", .5), w.get("width") or M.get("tyre_width", .3)
        d.steer = bool(w.get("steer"))
        dr = w.get("driven")
        d.drive = "4WD" if dr == "4wd" else "YES" if dr else "NO"
        x = {k: v for k, v in w.items() if (k == "frame" and v == root) or k not in ("axle", "steer", "driven", "radius", "width", "mesh", "frame", "oscillate_deg")}
        d["rock"] = float(w.get("oscillate_deg") or 0)
        d.extra = json.dumps(x)

    # ---- places
    seat = q.get("seat") or {}
    for k, role in (("node", "SEAT"), ("camera", "CAM"), ("exit", "EXIT")):
        if seat.get(k):
            put(role, seat[k])
    for l in q.get("lamps") or []:
        h = put("LAMP", l["node"])
        if l.get("kind") in ("head", "tail", "reverse", "work", "beacon"):
            h.ddm.lamp = l["kind"]
    if q.get("hitch"):
        h = put("HITCH", q["hitch"]["node"])
        h.ddm.hitch = "ball" if q["hitch"].get("type") == "ball" else "eye"
        if q["hitch"].get("jack"):
            j = put("JACK", q["hitch"]["jack"])
            j.ddm.jack_travel = q["hitch"].get("jack_travel_m") or 0
            j.ddm.jack_stow = min(.6, max(0, q["hitch"].get("jack_stow_m") or 0))
            if "jack_m" in q["hitch"]:
                j.ddm.extra = json.dumps({"jack_m": q["hitch"]["jack_m"]})
    if q.get("tow"):
        t = put("TOW", q["tow"]["node"])
        if q["tow"].get("type") in ("ball", "pintle", "eye"):
            t.ddm.tow = q["tow"]["type"]
    if q.get("winch"):
        d = put("WINCH", q["winch"]["node"]).ddm
        d.winch_kn, d.winch_rope, d.winch_speed = q["winch"].get("pull_kn", 40), q["winch"].get("rope_m", 20), q["winch"].get("speed_mps", .12)
    for n in (q.get("tiedowns") or {}).get("rings") or ():
        put("TIE", n)
    s.wheel_turns = (q.get("steering_wheel") or {}).get("turns", 1.5)
    if bed:
        c = spot(bed["node"]).translation
        l, w, h = bed["length"], bed["width"], bed["height"]
        box = rig.load_box(scene, obj.get(bed.get("body")) or frame, (c.x, c.x + l, c.y - w / 2, c.y + w / 2, c.z, c.z + h))
        box.name = bed["node"]
        box.ddm.tail_lip = bed.get("tail_lip", 0)
        box.ddm.tail_open = (bed.get("tip") or {}).get("tail_open_deg", 6)
        box.ddm.tip_control = "press" if (bed.get("tip") or {}).get("control") == "press" else "hold"
    if M.get("com"):
        rig.handle(scene, "COM", "Weight_centre", Vector(M["com"]), frame)

    # ---- solid blocks
    solid = [n for n, b in bodies.items() if not b.get("drawn") and n in obj]
    blocks = {}
    for i, n in enumerate(r.nodes):
        name = n.get("name", "")
        if not name.startswith("UCX_") or n.get("mesh") is None:
            continue
        used.add(i)
        own = [b for b in solid if name[4:] == b or name[4:].startswith(b + "_")]
        if not own:
            continue
        part = obj[max(own, key=len)]
        if n["mesh"] not in blocks:
            blocks[n["mesh"]] = mesh_of(r, n["mesh"], name, plain=True)
        o = bpy.data.objects.new(name, blocks[n["mesh"]])
        scene.collection.objects.link(o)
        o.ddm.role, o.display_type, o.hide_render = "SHAPE", "WIRE", True
        o.color = (.1, .9, .4, 1)
        attach(o, part, W[i])
        part.ddm.collision = "MANUAL"
        o.hide_set(True) if o.name in bpy.context.view_layer.objects else None
    for i, n in enumerate(r.nodes):                          # places the panel doesn't know are kept as they are
        if i not in used and n.get("mesh") is None and n.get("name", "").startswith(rules.PLACES):
            put("OTHER", n["name"])

    # ---- numbers
    s.auto_id = False
    s.name, s.mod_id = str(q.get("name") or man.get("name") or "Vehicle")[:60], str(q.get("id") or man.get("id") or "vehicle")[:40]
    s.author, s.text = str(man.get("author") or "")[:40], str(man.get("description") or "")[:2000]
    v = man.get("version", 1)
    s.version = v if isinstance(v, int) and v > 0 else 1
    s.price = int(q.get("price") or 0)
    s.source, s.manifest = json.dumps(q), json.dumps(man)
    for k, b in (tex or {}).items():
        build.tex_put(scene, k, b)
    if isinstance(q.get("deck"), bool):
        s.deck = "YES" if q["deck"] else "NO"
    lv = q.get("levers")
    if isinstance(lv, dict) and all(isinstance(o, dict) for o in lv.values()):
        for name, o in lv.items():
            say += read_lever(s.levers.add(), name, o)
    s.drive = "OWN"
    e, su, br = M.get("engine") or {}, M.get("suspension") or {}, M.get("brake_nm") or {}
    if isinstance(e, dict) and s.kind == "wheeled":
        s.power_kw, s.torque = (e.get("power_w") or e.get("power") or 100000) / 1000, e.get("peak_torque_nm") or 1000
    s.top_speed, s.max_steer, s.steer_ratio = M.get("road_speed_limit_kmh") or 90, M.get("max_steer_deg") or 35, M.get("steer_ratio") or 15
    s.fuel_tank = q.get("fuel_tank_l") or 100
    s.auto_ride = False
    s.static_front, s.static_rear = su.get("static_front", .06), su.get("static_rear", .04)
    s.damping, s.travel = su.get("damping", .38), su.get("travel", .13)
    s.auto_brake = False
    if isinstance(br, dict):
        s.brake_front, s.brake_rear = br.get("front", 10000), br.get("rear", 10000)
    else:
        s.brake_front = s.brake_rear = br or 10000
    s.park_auto = not isinstance(M.get("park_brake_nm"), (int, float))
    if not s.park_auto:
        s.park_brake = M["park_brake_nm"]
    if s.kind == "wheeled":
        engine.from_sheet(s, M)                              # the fields of the Engine and brakes step show the mod's own numbers
    s.pressure = (q.get("system_pressure") or 32e6) / 1e5
    bpy.context.view_layer.update()
    s.payload = round(bed["length"] * bed["width"] * bed["height"] * 1900, -2) if bed else round(sum(b.get("mass_kg", 0) for b in bodies.values()) * .6, -2)
    if png:
        s.old_picture, s.keep_picture = base64.b64encode(png).decode(), True
    kit9.take(scene, q, man)
    s.mass_given, s.mass_sum = M["mass"] if isinstance(M.get("mass"), (int, float)) else 0, Vehicle(scene).mass()      # the mod's own weight stays until a part's weight changes
    # an axle the game calls front or rear against our own reading keeps its name
    vv = Vehicle(scene)
    for w in wheels:
        o = obj.get(w.get("mesh"))
        if o is not None and w.get("axle") in ("front", "rear") and (w["axle"] == "front") != vv.is_front(o):
            x = json.loads(o.ddm.extra or "{}")
            x["axle"] = w["axle"]
            o.ddm.extra = json.dumps(x)
    bpy.context.view_layer.update()
    groups.auto(scene)                                       # left and right pairs belong together; nothing changes by it
    return say
