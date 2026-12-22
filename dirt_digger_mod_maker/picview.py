# SPDX-License-Identifier: GPL-3.0-or-later
"""The baked pictures of a mod, shown on the model in the 3D view (Material Preview), the way the game lays them: base, livery, wear, dirt.

While it is on, every paint material that the sheet's textures block names (or every paint, when it names none) is swapped for a copy called ddm_pic_<material>.
Glass, lamps, mirrors, chrome and rubber never get pictures. The pictures come from the text blocks that build.tex_put keeps (build.tex_get): each one is written to a temporary file once,
loaded, packed into an image called ddm_pic_<path> and shared by all copies. The images are made when the look is switched on, never at open time with it off.

Layers of a copy (all read through the UV map "UVMap" of the part):  base colour picture (or the plain colour when "Base picture" is off)
  -> livery colour over it (by the picture's alpha when it has one, else it replaces the base)  -> wear colour by wear alpha x Wear
  -> dirt colour by dirt alpha x Dirt.  Roughness and metallic go the same way (the pictures' red channel; a number in the sheet where it has no picture), the base normal map feeds a Normal Map node.
Wear, Dirt, the livery and the base switch are nodes named ddm_wear, ddm_dirt, ddm_liv_img ... so a change of the sliders is only a number set in the nodes.

Where things are remembered (survives saving, undo, reloading): the material a slot had is in the custom property ddm_pic_orig ({"slot": "material name"}) on the mesh (slot linked to the data) or on
the object (slot linked to the object); the 3D views' earlier shading is in the scene property ddm_pic_prev. Around saving everything is put back (save_pre) and shown again (save_post); a file
saved with it on shows it again when opened (load_post). build.compile_scene, build.export and check.run are wrapped while this module is registered: the originals are in the slots while they run.
"""
import json
import os
import shutil
import tempfile
import zlib
from itertools import chain

import bpy
from bpy.app.handlers import persistent

PREFIX = "ddm_pic_"
KEY = "ddm_pic_orig"
KEY_PREV = "ddm_pic_prev"
NO_PICTURE = {"MIRROR", "GLASS", "LENS", "CHROME", "RUBBER"}  # what the game never puts pictures on
HINT = "This shows the pictures of the mod the way the game lays them: base, livery, wear, dirt. Switch it off before you export."
UVNAME = "UVMap"

_held = []
_depth = [0]
_orig = {}
_quiet = [0]
_items = [("-", "No livery", "")]
_made = {}                                                   # {image name: key} of the pictures made this session, to tell a changed picture


# ---------------------------------------------------------------- the sheet
def block(scene):
    from . import build
    b = build.tex_block(scene)
    return b if isinstance(b, dict) and isinstance(b.get("base"), dict) and isinstance(b["base"].get("color"), str) else {}


def has_pictures(scene):
    return bool(block(scene))


def liveries(scene):
    L = block(scene).get("liveries")
    return [x for x in L if isinstance(x, dict) and isinstance(x.get("id"), str)] if isinstance(L, list) else []


def paths(scene):
    """The picture files the look needs: {path: srgb?} (the liveries are loaded when picked)."""
    b = block(scene)
    out = {}
    if not b:
        return out
    for layer in ("base", "wear", "dirt"):
        d = b.get(layer)
        if isinstance(d, dict):
            for k in ("color", "roughness", "metallic", "normal"):
                if isinstance(d.get(k), str):
                    out[d[k]] = k == "color"
    return out


def amount(scene, layer):
    d = block(scene).get(layer)
    a = d.get("amount", 1.0) if isinstance(d, dict) else 1.0
    return float(a) if isinstance(a, (int, float)) and not isinstance(a, bool) else 1.0


def part_objects(scene):
    from . import texpreview
    return texpreview.part_objects(scene)


def uv_share(scene):
    """The share (0..1) of the parts that have a UV map."""
    P = part_objects(scene)
    return sum(1 for o in P if len(o.data.uv_layers)) / len(P) if P else 0.0


def usable(scene):
    """True when the mod has pictures and its parts have a UV map."""
    return has_pictures(scene) and uv_share(scene) > 0


def is_on(scene):
    return bool(scene.ddm.pics_on)


def livery_items(self, context):
    sc = self.id_data if isinstance(self.id_data, bpy.types.Scene) else (context.scene if context else bpy.context.scene)
    it = [(x["id"], str(x.get("name") or x["id"])[:40], "") for x in liveries(sc)] if sc is not None else []
    _items[:] = it + [("-", "No livery", "The machine's own colours")]
    return _items


# ---------------------------------------------------------------- pictures
def has_alpha(data):
    """True when a PNG has an alpha channel (colour type 4 or 6, or a transparency chunk). JPEG never has one."""
    if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 26:
        return False
    return data[25] in (4, 6) or b"tRNS" in data[:4096]


def _key(data):
    return "%d:%08x" % (len(data), zlib.crc32(data) & 0xFFFFFFFF)


def image_for(scene, path, srgb, tmp):
    """The shared packed image of one kept picture (made when missing or when the picture changed). None when the picture isn't kept."""
    from . import build
    e = build.tex_list(scene).get(path)
    if e is None:
        return None
    name = (PREFIX + path)[:63]
    img = bpy.data.images.get(name)
    if img is not None and img.get(PREFIX + "size") == e[1] and img.has_data is not None and img.packed_file is not None:
        return img
    data = build.tex_get(scene, path)
    if data is None:
        return None
    if img is not None:
        bpy.data.images.remove(img)
    f = os.path.join(tmp, "%d_%s" % (len(os.listdir(tmp)), os.path.basename(path)))
    with open(f, "wb") as fh:
        fh.write(data)
    img = bpy.data.images.load(f, check_existing=False)
    img.name = name
    img.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    img.alpha_mode = "STRAIGHT" if has_alpha(data) else "NONE"
    img.pack()
    img[PREFIX + "size"] = e[1]
    img[PREFIX + "crc"] = _key(data)
    img[PREFIX + "alpha"] = has_alpha(data)
    img.filepath = ""
    img.use_fake_user = False
    return img


def drop_images():
    for img in [i for i in bpy.data.images if i.name.startswith(PREFIX)]:
        bpy.data.images.remove(img)


# ---------------------------------------------------------------- the copy
def is_pic(m):
    return m is not None and m.get(PREFIX[:-1]) is not None


def real(m):
    if is_pic(m):
        return bpy.data.materials.get(m[PREFIX[:-1]]) or m
    from . import texpreview
    return texpreview.real(m)


def _value(nt, v, name="", x=0):
    n = nt.nodes.new("ShaderNodeValue")
    n.outputs[0].default_value = v
    if name:
        n.name = n.label = name
    n.location = (x, -900)
    return n.outputs[0]


def _mixc(nt, fac, a, b, x):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.blend_type = "MIX"
    n.clamp_factor = True
    n.location = (x, 0)
    for i, v in ((0, fac), (6, a), (7, b)):
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, n.inputs[i])
        elif isinstance(v, (tuple, list)):
            n.inputs[i].default_value = v
        else:
            n.inputs[i].default_value = v
    return n.outputs[2]


def _mixf(nt, fac, a, b, x):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "FLOAT"
    n.clamp_factor = True
    n.location = (x, -300)
    for i, v in ((0, fac), (2, a), (3, b)):
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, n.inputs[i])
        else:
            n.inputs[i].default_value = v
    return n.outputs[0]


def _mul(nt, a, b, x, clamp=True):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = "MULTIPLY"
    n.use_clamp = clamp
    n.location = (x, -600)
    for i, v in ((0, a), (1, b)):
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, n.inputs[i])
        else:
            n.inputs[i].default_value = v
    return n.outputs[0]


def _tex(nt, img, uv, x, y, name=""):
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = img
    n.interpolation = "Linear"
    n.extension = "REPEAT"
    n.location = (x, y)
    if name:
        n.name = n.label = name
    nt.links.new(uv, n.inputs["Vector"])
    return n


def _red(nt, tex, x):
    n = nt.nodes.new("ShaderNodeSeparateColor")
    n.location = (x, -400)
    nt.links.new(tex.outputs["Color"], n.inputs["Color"])
    return n.outputs["Red"]


class Pics:
    """Images of one build, by path."""
    def __init__(self, scene, tmp):
        self.scene, self.tmp, self.img = scene, tmp, {}

    def get(self, path, srgb):
        if path not in self.img:
            self.img[path] = image_for(self.scene, path, srgb, self.tmp)
        return self.img[path]


def number_or_path(d, k):
    v = d.get(k) if isinstance(d, dict) else None
    if isinstance(v, str):
        return "path", v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return "num", float(v)
    return None, None


def build_copy(base, scene, pics):
    """The ddm_pic_<name> copy of one paint material."""
    from . import build
    name = (PREFIX + base.name)[:63]
    old = bpy.data.materials.get(name)
    if old is not None:
        bpy.data.materials.remove(old)
    m = base.copy()
    m.name = name
    for k in [k for k in m.keys() if k.startswith("ddm_")]:
        del m[k]
    m[PREFIX[:-1]] = base.name
    _, rgb, met0, rough0, _ = build.colour(base)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    b = block(scene)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (1700, 0)
    bs = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bs.location = (1400, 0)
    nt.links.new(bs.outputs["BSDF"], out.inputs["Surface"])
    uvn = nt.nodes.new("ShaderNodeUVMap")
    uvn.uv_map = UVNAME
    uvn.location = (-900, 0)
    uv = uvn.outputs["UV"]
    V_base = _value(nt, 1.0, "ddm_base", -600)
    V_wear = _value(nt, amount(scene, "wear"), "ddm_wear", -600)
    V_dirt = _value(nt, amount(scene, "dirt"), "ddm_dirt", -600)
    plain = nt.nodes.new("ShaderNodeRGB")
    plain.outputs[0].default_value = (*rgb, 1)
    plain.location = (-600, 200)

    # ---- the machine
    d = b["base"]
    timg = pics.get(d["color"], True)
    col = plain.outputs[0]
    if timg is not None:
        t = _tex(nt, timg, uv, -300, 400, "ddm_base_c")
        col = _mixc(nt, V_base, plain.outputs[0], t.outputs["Color"], 0)
    rough, metal = rough0, met0
    for k in ("roughness", "metallic"):
        kind, v = number_or_path(d, k)
        r = None
        if kind == "path":
            im = pics.get(v, False)
            if im is not None:
                r = _mixf(nt, V_base, rough0 if k == "roughness" else met0, _red(nt, _tex(nt, im, uv, -300, 100 if k == "roughness" else -200), 0), 0)
        elif kind == "num":
            r = v
        if r is not None:
            if k == "roughness":
                rough = r
            else:
                metal = r
    nrm = None
    kind, v = number_or_path(d, "normal")
    if kind == "path":
        im = pics.get(v, False)
        if im is not None:
            t = _tex(nt, im, uv, -300, -500)
            c = t.outputs["Color"]
            if b.get("normal_format") == "directx":
                sp = nt.nodes.new("ShaderNodeSeparateColor")
                sp.location = (-100, -500)
                nt.links.new(c, sp.inputs["Color"])
                inv = nt.nodes.new("ShaderNodeMath")
                inv.operation = "SUBTRACT"
                inv.inputs[0].default_value = 1.0
                inv.location = (50, -500)
                nt.links.new(sp.outputs["Green"], inv.inputs[1])
                cb = nt.nodes.new("ShaderNodeCombineColor")
                cb.location = (200, -500)
                nt.links.new(sp.outputs["Red"], cb.inputs["Red"])
                nt.links.new(inv.outputs[0], cb.inputs["Green"])
                nt.links.new(sp.outputs["Blue"], cb.inputs["Blue"])
                c = cb.outputs["Color"]
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nm.space = "TANGENT"
            nm.uv_map = UVNAME
            nm.inputs["Strength"].default_value = 1.0
            nm.location = (400, -500)
            nt.links.new(c, nm.inputs["Color"])
            nrm = nm.outputs["Normal"]

    # ---- the livery (its picture is put in by set_livery)
    V_flag = _value(nt, 1.0, "ddm_liv_alpha", -600)            # 1: the picture's alpha is the mask, 0: it replaces the base
    V_on = _value(nt, 0.0, "ddm_liv_on", -600)                  # 1: a livery is picked
    V_rn = _value(nt, 0.0, "ddm_liv_rough_on", -600)            # 1: the livery has a roughness
    V_rv = _value(nt, 0.5, "ddm_liv_rough", -600)
    lt = _tex(nt, None, uv, -300, 800, "ddm_liv_img")
    lr = _tex(nt, None, uv, -300, 650, "ddm_liv_rough_img")
    mask = _mul(nt, _mixf(nt, V_flag, 1.0, lt.outputs["Alpha"], 150), V_on, 300)
    col = _mixc(nt, mask, col, lt.outputs["Color"], 400)
    lrr = _red(nt, lr, 150)
    V_rp = _value(nt, 0.0, "ddm_liv_rough_pic", -600)          # 1: the livery's roughness is a picture, 0: a number
    lval = _mixf(nt, V_rp, V_rv, lrr, 250)
    rough = _mixf(nt, _mul(nt, mask, V_rn, 450), rough, lval, 500)

    # ---- wear and dirt: colour by alpha x amount, roughness and metallic with the same factor
    for layer, V, x in (("wear", V_wear, 600), ("dirt", V_dirt, 900)):
        d = b.get(layer)
        if not isinstance(d, dict) or not isinstance(d.get("color"), str):
            continue
        im = pics.get(d["color"], True)
        if im is None:
            continue
        y = 1000 if layer == "wear" else 1250
        t = _tex(nt, im, uv, x - 300, y, "ddm_%s_c" % layer)
        f = _mul(nt, t.outputs["Alpha"], V, x)
        col = _mixc(nt, f, col, t.outputs["Color"], x + 100)
        for k in ("roughness", "metallic"):
            kind, v = number_or_path(d, k)
            tv = None
            if kind == "path":
                ri = pics.get(v, False)
                if ri is not None:
                    tv = _red(nt, _tex(nt, ri, uv, x - 300, y - 150 if k == "roughness" else y - 300), x + 100)
            elif kind == "num":
                tv = v
            if tv is not None:
                if k == "roughness":
                    rough = _mixf(nt, f, rough, tv, x + 200)
                else:
                    metal = _mixf(nt, f, metal, tv, x + 200)
    nt.links.new(col, bs.inputs["Base Color"])
    for k, v in (("Roughness", rough), ("Metallic", metal)):
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, bs.inputs[k])
        else:
            bs.inputs[k].default_value = v
    if nrm is not None:
        nt.links.new(nrm, bs.inputs["Normal"])
    m.diffuse_color = base.diffuse_color
    return m


def set_livery(scene, m, pics, want):
    """Puts the picked livery into the nodes of one copy."""
    nt = m.node_tree
    L = {x["id"]: x for x in liveries(scene)}
    x = L.get(want)
    n = nt.nodes
    if x is None or not isinstance(x.get("color"), str):
        n["ddm_liv_on"].outputs[0].default_value = 0.0
        n["ddm_liv_rough_on"].outputs[0].default_value = 0.0
        n["ddm_liv_img"].image = None
        return
    im = pics.get(x["color"], True)
    n["ddm_liv_img"].image = im
    n["ddm_liv_on"].outputs[0].default_value = 1.0 if im is not None else 0.0
    n["ddm_liv_alpha"].outputs[0].default_value = 1.0 if im is not None and im.get(PREFIX + "alpha") else 0.0
    kind, v = number_or_path(x, "roughness")
    n["ddm_liv_rough_on"].outputs[0].default_value = 1.0 if kind else 0.0
    n["ddm_liv_rough_pic"].outputs[0].default_value = 0.0
    n["ddm_liv_rough_img"].image = None
    if kind == "num":
        n["ddm_liv_rough"].outputs[0].default_value = max(0.0, min(1.0, v))
    elif kind == "path":
        ri = pics.get(v, False)
        n["ddm_liv_rough_img"].image = ri
        n["ddm_liv_rough_pic"].outputs[0].default_value = 1.0 if ri is not None else 0.0
        if ri is None:
            n["ddm_liv_rough_on"].outputs[0].default_value = 0.0


def set_values(scene):
    """The sliders and ticks into the nodes of every copy (a number set, no rebuild)."""
    s = scene.ddm
    for m in bpy.data.materials:
        if not is_pic(m) or m.node_tree is None:
            continue
        n = m.node_tree.nodes
        for k, v in (("ddm_base", 1.0 if s.pics_base else 0.0), ("ddm_wear", s.pics_wear), ("ddm_dirt", s.pics_dirt)):
            if k in n:
                n[k].outputs[0].default_value = v


def wanted(scene, base):
    """True when this material gets pictures."""
    from . import rules
    if base is None or rules.finish(base.name)[0] in NO_PICTURE:
        return False
    names = block(scene).get("materials")
    return not (isinstance(names, list) and names) or base.name in names


# ---------------------------------------------------------------- swapping the slots
def _read(owner):
    try:
        d = json.loads(owner.get(KEY, "{}"))
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _owners():
    return [x for x in chain(bpy.data.objects, bpy.data.meshes) if KEY in x]


def _slots(owner):
    return owner.material_slots if isinstance(owner, bpy.types.Object) else owner.materials


def _set(owner, i, m):
    if isinstance(owner, bpy.types.Object):
        if i < len(owner.material_slots):
            owner.material_slots[i].material = m
    elif i < len(owner.materials):
        owner.materials[i] = m


def _get(owner, i):
    if isinstance(owner, bpy.types.Object):
        return owner.material_slots[i].material if i < len(owner.material_slots) else None
    return owner.materials[i] if i < len(owner.materials) else None


def restore(delete=True, hold=False):
    """The slots get the materials they had. delete: copies, records and pictures go. hold: remember the slots for resume()."""
    for owner in _owners():
        d = _read(owner)
        for idx in d:
            m = _get(owner, int(idx))
            if not is_pic(m):
                continue
            if hold:
                _held.append((isinstance(owner, bpy.types.Object), owner.name, int(idx), m.name, d[idx]))
            back = bpy.data.materials.get(d[idx]) or bpy.data.materials.get(m[PREFIX[:-1]])
            if back is not None:
                _set(owner, int(idx), back)
        del owner[KEY]
    if delete:
        for m in [m for m in bpy.data.materials if is_pic(m)]:
            bpy.data.materials.remove(m)
        drop_images()


def apply(scene):
    """Shows the pictures of one scene. Returns how many slots show them."""
    from . import texpreview
    if not usable(scene):
        return 0
    s = scene.ddm
    cand = []
    for o in part_objects(scene):
        for i, slot in enumerate(o.material_slots):
            m = slot.material
            if m is None or is_pic(m) or texpreview.is_look(m) or not wanted(scene, m):
                continue
            cand.append((o, i, slot, m))
    if not cand:
        return 0
    tmp = tempfile.mkdtemp(prefix="ddm_pics_")
    try:
        pics = Pics(scene, tmp)
        copies = {}
        for o, i, slot, m in cand:
            if m.name not in copies:
                copies[m.name] = build_copy(m, scene, pics)
                set_livery(scene, copies[m.name], pics, s.pics_livery)
        for o, i, slot, m in cand:
            owner = o if slot.link == "OBJECT" else o.data
            d = _read(owner)
            d[str(i)] = m.name
            slot.material = copies[m.name]
            owner[KEY] = json.dumps(d)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    set_values(scene)
    return len(cand)


def refresh_all():
    restore()
    n = 0
    for sc in bpy.data.scenes:
        if sc.ddm.pics_on:
            n += apply(sc)
    return n


def showing():
    return sum(len(_read(o)) for o in _owners())


def changed(scene):
    """The scene's switch was changed (the property's update)."""
    if _quiet[0]:
        return
    if scene.ddm.pics_on:
        from . import texpreview
        texpreview.off(scene)
    refresh_all()
    _redraw()


def values_changed(scene):
    if _quiet[0]:
        return
    set_values(scene)
    _redraw()


def livery_changed(scene):
    if _quiet[0]:
        return
    if showing():
        tmp = tempfile.mkdtemp(prefix="ddm_pics_")
        try:
            pics = Pics(scene, tmp)
            for m in bpy.data.materials:
                if is_pic(m) and m.node_tree is not None:
                    set_livery(scene, m, pics, scene.ddm.pics_livery)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    _redraw()


def _redraw():
    try:
        from . import view
        view.redraw()
    except Exception:
        pass


# ---------------------------------------------------------------- opening and baking
def start(scene):
    """The sheet's own amounts into the sliders, the first livery picked."""
    s = scene.ddm
    _quiet[0] += 1
    try:
        s.pics_wear, s.pics_dirt = min(1.5, amount(scene, "wear")), min(1.5, amount(scene, "dirt"))
        s.pics_base = True
        it = livery_items(s, None)
        s.pics_livery = it[0][0]
    finally:
        _quiet[0] -= 1


def after_open(scene):
    """A mod was opened (or its pictures were packed): shows them when it has pictures and a UV map. Returns a plain line, or ""."""
    if not has_pictures(scene):
        return ""
    if not usable(scene):
        return "This mod has pictures, but its model has no UV map (an older kit), so they can't be shown here."
    start(scene)
    scene.ddm.pics_on = True                                    # its update builds the look
    return "Showing the baked pictures (UV map from the file)"


def after_pack(scene):
    """The Pack step succeeded: the new pictures show (when they were showing, or for the first time)."""
    if not usable(scene):
        return ""
    if scene.ddm.pics_on:
        start(scene) if scene.ddm.pics_livery not in {i[0] for i in livery_items(scene.ddm, None)} else None
        refresh_all()
        _redraw()
        return "Showing the baked pictures (UV map from the bake)"
    return after_open(scene)


def views(scene):
    from . import texpreview
    return texpreview._views(scene)


def to_material_preview(scene):
    """The views show Material Preview; what they showed is remembered."""
    sp = [v for v in views(scene)]
    if scene.get(KEY_PREV) is None:
        scene[KEY_PREV] = json.dumps({"shading": [v.shading.type for v in sp]})
    for v in sp:
        if v.shading.type not in ("MATERIAL", "RENDERED"):
            v.shading.type = "MATERIAL"


def back_from_preview(scene):
    try:
        prev = json.loads(scene.get(KEY_PREV, "{}"))
    except ValueError:
        prev = {}
    if scene.get(KEY_PREV) is not None:
        del scene[KEY_PREV]
    for v, st in zip(views(scene), prev.get("shading", [])):
        if isinstance(st, str) and v.shading.type in ("MATERIAL", "RENDERED"):
            v.shading.type = st


def line(scene):
    """One plain line for the panel."""
    if not has_pictures(scene):
        return ""
    if not usable(scene):
        return "The model has no UV map (an older kit), so the pictures can't be shown here."
    if not is_on(scene):
        return "The baked pictures are not shown."
    if any(v.shading.type == "SOLID" or v.shading.type == "WIREFRAME" for v in views(scene)):
        return "Switch the viewport to Material Preview to see them."
    return "Showing the baked pictures (UV map from the file): %d slot%s." % (showing(), "" if showing() == 1 else "s")


# ---------------------------------------------------------------- around export, check and saving
def suspend():
    _depth[0] += 1
    if _depth[0] == 1 and (any(sc.ddm.pics_on for sc in bpy.data.scenes) or showing()):
        _held.clear()
        restore(delete=False, hold=True)


def resume():
    _depth[0] = max(0, _depth[0] - 1)
    if _depth[0]:
        return
    held = list(_held)
    _held.clear()
    for is_obj, name, i, mat, prev in held:
        owner = (bpy.data.objects if is_obj else bpy.data.meshes).get(name)
        g = bpy.data.materials.get(mat)
        if owner is None or g is None:
            continue
        d = _read(owner)
        d[str(i)] = prev
        _set(owner, i, g)
        owner[KEY] = json.dumps(d)


def _guard(f):
    def run(*a, **k):
        suspend()
        try:
            return f(*a, **k)
        finally:
            resume()
    run._ddm_pic = True
    run.__wrapped__ = f
    run.__name__ = getattr(f, "__name__", "run")
    return run


def _modules():
    from . import build, check
    return (("build", build, "compile_scene"), ("build", build, "export"), ("check", check, "run"))


@persistent
def _save_pre(*a):
    if any(sc.ddm.pics_on for sc in bpy.data.scenes) or _owners():
        restore()


@persistent
def _save_post(*a):
    refresh_all()


@persistent
def _load_post(*a):
    if any(sc.ddm.pics_on for sc in bpy.data.scenes):
        try:
            refresh_all()
        except Exception:
            pass


# ---------------------------------------------------------------- the buttons
class DDM_OT_pics_toggle(bpy.types.Operator):
    """Shows the baked pictures of the mod on the model in the 3D view: base, livery, wear, dirt"""
    bl_idname = "ddm.pics_toggle"
    bl_label = "Show the baked pictures"

    def execute(self, context):
        sc = context.scene
        if not has_pictures(sc):
            self.report({"WARNING"}, "This vehicle has no pictures yet")
            return {"CANCELLED"}
        if not usable(sc):
            self.report({"WARNING"}, "The model has no UV map (an older kit), so the pictures can't be shown here")
            return {"CANCELLED"}
        if sc.ddm.pics_on:
            sc.ddm.pics_on = False
            back_from_preview(sc)
        else:
            sc.ddm.pics_on = True
            to_material_preview(sc)
            self.report({"INFO"}, "Showing the baked pictures (UV map from the file)")
        return {"FINISHED"}


def box(l, context):
    """The part of the pictures fold that drives the viewport look."""
    from . import ui
    sc = context.scene
    s = sc.ddm
    if not has_pictures(sc):
        return
    g = l.box()
    r = g.column()
    r.scale_y = 1.3
    r.operator("ddm.pics_toggle", text="Show the baked pictures", icon="SHADING_TEXTURE", depress=s.pics_on)
    t = line(sc)
    if t:
        ui.wrap(g, t, context, "ERROR" if "no UV" in t else ("INFO" if "Switch" in t else "CHECKMARK" if s.pics_on else "NONE"), 8)
    if usable(sc) and s.pics_on:
        if liveries(sc):
            g.prop(s, "pics_livery", text="Livery")
        g.prop(s, "pics_wear", text="Wear in the viewport", slider=True)
        g.prop(s, "pics_dirt", text="Dirt in the viewport", slider=True)
        g.prop(s, "pics_base", text="Base picture")
    ui.wrap(g, HINT, context, "NONE", 8)


classes = (DDM_OT_pics_toggle,)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    for lst, fn in ((bpy.app.handlers.save_pre, _save_pre), (bpy.app.handlers.save_post, _save_post), (bpy.app.handlers.load_post, _load_post)):
        if fn not in lst:
            lst.append(fn)
    for name, mod, fn in _modules():
        f = getattr(mod, fn)
        if not getattr(f, "_ddm_pic", False):
            _orig[(name, fn)] = f
            setattr(mod, fn, _guard(f))


def unregister():
    for name, mod, fn in _modules():
        f = getattr(mod, fn)
        if getattr(f, "_ddm_pic", False):
            setattr(mod, fn, _orig.pop((name, fn), getattr(f, "__wrapped__", f)))
    for lst, fn in ((bpy.app.handlers.save_pre, _save_pre), (bpy.app.handlers.save_post, _save_post), (bpy.app.handlers.load_post, _load_post)):
        if fn in lst:
            lst.remove(fn)
    try:
        restore()
    except Exception:
        pass
    _held.clear()
    _depth[0] = 0
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
