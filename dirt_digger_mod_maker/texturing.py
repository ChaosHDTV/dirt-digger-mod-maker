# SPDX-License-Identifier: GPL-3.0-or-later
"""Texture and bake: gives any vehicle plain material kinds and bakes the game's four picture layers (base, livery, wear, dirt) in background Blender processes.

Steps: prepare (optional) -> unwrap -> bake -> layers -> check, then pack (in this session). Each step runs as
`blender -b <work.blend> --factory-startup -P <script> -- <job.json>`, so the open session never blocks and a crash can't hurt it.
A personal template folder (see texfolder.py) can replace prepare, unwrap, bake and layers; check and pack are always this add-on's own.

For the panel:  kinds(scene), set_kind, kind_of, status, needs_confirm/confirm, make_job, start, poll, run_all, pack.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix

from . import build, rules, texfolder

HERE = os.path.dirname(os.path.abspath(__file__))
STEPS_DIR = os.path.join(HERE, "texsteps")
ORDER = ("prepare", "unwrap", "bake", "layers", "check")
ALL_STEPS = ORDER + ("pack",)
PREVIEW = "preview"                                         # optional template step: the template's own live preview (not part of ORDER: it makes no pictures)
CORE_VERSION = 1

# ---------------------------------------------------------------- the built-in material kinds
# class: how wear and dirt behave. livery: the livery layer paints it.
def _k(i, label, group, colour, rough, metal, cls, livery=False):
    return {"id": i, "label": label, "group": group, "colour": list(colour), "roughness": rough, "metallic": metal, "class": cls, "livery": livery}


BUILTIN = [
    _k("paint", "Paint (body)", "Paint", (.12, .30, .42), .42, 0.0, "paint", True),
    _k("paint_trim", "Paint (trim)", "Paint", (.62, .62, .60), .45, 0.0, "paint", True),
    _k("steel", "Steel", "Metal", (.30, .30, .31), .6, 1.0, "steel"),
    _k("dark_steel", "Dark steel", "Metal", (.07, .07, .08), .5, 1.0, "steel"),
    _k("chrome", "Chrome", "Metal", (.80, .81, .83), .12, 1.0, "none"),
    _k("light_metal", "Light metal", "Metal", (.55, .56, .58), .35, 1.0, "light_metal"),
    _k("rubber", "Rubber", "Other", (.02, .02, .02), .9, 0.0, "rubber"),
    _k("glass", "Glass", "Other", (.04, .06, .07), .05, 0.0, "none"),
    _k("lens", "Lamp lens", "Other", (.85, .30, .06), .2, 0.0, "none"),
    _k("wood", "Wood", "Other", (.35, .22, .12), .8, 0.0, "wood"),
    _k("seat", "Seat fabric", "Other", (.03, .032, .038), .95, 0.0, "cloth"),
    _k("plastic", "Plastic", "Other", (.02, .02, .025), .5, 0.0, "plastic"),
]
NO_TEXTURE = {"glass", "lens", "chrome", "rubber"}          # the game never puts the pictures on these
GUESS = (("lens", "lens"), ("glass", "glass"), ("mirror", "chrome"), ("chrome", "chrome"), ("rubber", "rubber"), ("tyre", "rubber"), ("tire", "rubber"), ("seat", "seat"),
         ("dark steel", "dark_steel"), ("steel", "steel"), ("silver", "light_metal"), ("alu", "light_metal"), ("wood", "wood"), ("plastic", "plastic"), ("black", "plastic"))


def real(m):
    """The material the user made, when `m` is the live preview's copy of it."""
    if m is not None and m.get("ddm_look") is not None:
        return bpy.data.materials.get(m["ddm_look"]) or m
    if m is not None and m.get("ddm_pic") is not None:      # the baked-pictures look (picview)
        return bpy.data.materials.get(m["ddm_pic"]) or m
    return m


def kinds(scene=None, folder=None):
    """[dict] built-in kinds, then the template's (a template kind of the same id replaces the built-in one)."""
    out = {k["id"]: dict(k) for k in BUILTIN}
    f = texfolder.resolve(folder)
    if f:
        for k in texfolder.read(f)["kinds"]:
            out[k["id"]] = k
    return list(out.values())


def kind_table(scene=None, folder=None):
    return {k["id"]: k for k in kinds(scene, folder)}


def guess_kind(name):
    n = (name or "").lower()
    for word, k in GUESS:
        if word in n:
            return k
    return "paint"


def kind_of(material, table=None):
    """The kind id of a material: its ddm_kind property, else a guess from its name."""
    if material is None:
        return "paint"
    k = material.get("ddm_kind")
    t = table or {x["id"]: x for x in BUILTIN}
    return k if isinstance(k, str) and k in t else guess_kind(material.name)


def principled(material):
    material.use_nodes = True
    nt = material.node_tree
    n = next((x for x in nt.nodes if x.type == "BSDF_PRINCIPLED"), None)
    if n is None:
        n = nt.nodes.new("ShaderNodeBsdfPrincipled")
        o = next((x for x in nt.nodes if x.type == "OUTPUT_MATERIAL"), None) or nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(n.outputs["BSDF"], o.inputs["Surface"])
    return n


def set_kind(material, kind, keep_colour=False, folder=None):
    """Gives the material a kind and a plain Principled set-up (colour, roughness, metallic) that looks right in Blender. Raises ValueError for an unknown kind."""
    k = kind_table(None, folder).get(kind)
    if k is None:
        raise ValueError("There is no material kind \"%s\"" % kind)
    material["ddm_kind"] = kind
    p = principled(material)
    if not keep_colour:
        p.inputs["Base Color"].default_value = tuple(k["colour"]) + (1.0,)
        material.diffuse_color = tuple(k["colour"]) + (1.0,)
    p.inputs["Roughness"].default_value = k["roughness"]
    p.inputs["Metallic"].default_value = k["metallic"]
    return k


def material_values(m):
    """Colour, roughness and metallic as the material shows them now."""
    if m is None:
        return [.5, .5, .5], .5, 0.0
    if m.use_nodes and m.node_tree:
        p = next((x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED"), None)
        if p is not None:
            return [float(x) for x in p.inputs["Base Color"].default_value[:3]], float(p.inputs["Roughness"].default_value), float(p.inputs["Metallic"].default_value)
    return [float(x) for x in m.diffuse_color[:3]], float(m.roughness), float(m.metallic)


# ---------------------------------------------------------------- settings, folders
DEFAULTS = {"size": 1024, "samples": 16, "wear": 1.0, "dirt": 1.0, "livery": True, "inside_clean": True, "parts": None, "use_template": True, "template": "", "plain_uv": True, "work": "", "tpl_sliders": {}}


def merged(settings=None):
    s = dict(DEFAULTS)
    s.update(settings or {})
    s["size"] = min(max(int(s["size"]), 256), 4096)
    s["samples"] = min(max(int(s["samples"]), 1), 4096)
    s["wear"], s["dirt"] = min(max(float(s["wear"]), 0.0), 2.0), min(max(float(s["dirt"]), 0.0), 2.0)
    sl = {}
    for k, v in (s.get("tpl_sliders") or {}).items():              # the template preview's sliders (1.0 = as made, the same as not set)
        try:
            v = round(min(max(float(v), 0.0), 2.0), 3)
        except (TypeError, ValueError):
            continue
        if v != 1.0:
            sl[str(k)] = v
    s["tpl_sliders"] = sl
    return s


def documents():
    from . import ops
    return ops.documents()


def work_dir(scene, settings=None):
    s = merged(settings)
    if s["work"]:
        return os.path.abspath(s["work"])
    mid = re.sub(r"[^A-Za-z0-9_-]+", "_", scene.ddm.mod_id or scene.name).strip("_") or "vehicle"
    return os.path.join(os.environ.get("DDM_BAKE") or os.path.join(documents(), "Dirt Digger Mod Maker", "Bake"), mid)


def template_of(settings=None):
    """The template folder's data for these settings, or None."""
    s = merged(settings)
    if not s["use_template"]:
        return None
    f = texfolder.resolve(s["template"] or None)
    return texfolder.read(f) if f else None


def part_objects(scene, settings=None):
    """The mesh objects that go into the work file, each shared mesh once."""
    from .props import BODY, MESHY
    s = merged(settings)
    want = set(s["parts"]) if s["parts"] else None
    out, seen = [], set()
    for o in sorted(scene.objects, key=lambda q: q.name):
        if o.type != "MESH" or o.name.startswith("UCX_") or o.get("ddm_decal") or o.ddm.role not in BODY | MESHY or (want is not None and o.name not in want):
            continue
        if o.data in seen or not len(o.data.polygons):
            continue
        seen.add(o.data)
        out.append(o)
    return out


def _h(*a):
    return hashlib.sha1(json.dumps(a, sort_keys=True, default=str).encode()).hexdigest()[:16]


def geometry_stamp(objs):
    out = []
    for o in objs:
        me = o.data
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        w = np.arange(len(co), dtype=np.float64)
        out.append([o.name, me.name, len(me.vertices), len(me.polygons), round(float(co.sum()), 3), round(float((co * w).sum() % 1e6), 2), [round(x, 3) for r in o.matrix_world for x in r]])
    return _h(out)


def face_values(me, name):
    """The per-face amounts of a mesh (float array), or None when there are none or all are 1.0 (the same as no attribute)."""
    a = me.attributes.get(name)
    if a is None or a.domain != "FACE" or a.data_type != "FLOAT" or not len(me.polygons):
        return None
    v = np.empty(len(me.polygons), np.float32)
    a.data.foreach_get("value", v)
    return None if bool(np.all(v == 1.0)) else v


def amount_keys(me):
    """{key: attribute name} of the per-face amounts a mesh carries: wear, dirt (the classes) and a_<Type> for each type."""
    out = {}
    for a in me.attributes:
        if a.domain == "FACE" and a.data_type == "FLOAT" and a.name in ("ddm_wear", "ddm_dirt") or a.name.startswith("ddm_a_") and a.domain == "FACE" and a.data_type == "FLOAT":
            out[a.name[4:] if a.name in ("ddm_wear", "ddm_dirt") else a.name[4:]] = a.name
    return out


def material_amounts(m):
    """{type: amount} the user set on a material (only the ones that are not 1.0)."""
    col = getattr(m, "ddm_amounts", None)
    return {it.name: round(float(it.value), 3) for it in col if round(float(it.value), 3) != 1.0} if col is not None else {}


def amounts_stamp(objs):
    """What the per-face wear and dirt amounts are, as a stamp. Missing and all-1.0 are the same thing."""
    out = []
    for o in objs:
        for which, name in sorted(amount_keys(o.data).items()):
            v = face_values(o.data, name)
            if v is not None:
                out.append([o.name, which, len(v), hashlib.sha1(np.round(v, 3).tobytes()).hexdigest()[:12]])
    return _h(out)


def write_amounts(job, objs):
    """<work>/amounts.npz: the amounts of each part as the work copy sees it (a part with modifiers: its evaluated mesh). The bake step reads it, so a change of the amounts needs no new unwrap."""
    arrs = {}
    dg = bpy.context.evaluated_depsgraph_get()
    for o, p in zip(objs, job["parts"]):
        keys = amount_keys(o.data)
        if not any(face_values(o.data, nm) is not None for nm in keys.values()):
            continue
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg)) if o.modifiers else o.data
        try:
            for w, nm in keys.items():
                v = face_values(me, nm)
                if v is not None:
                    arrs["%s__%s" % (p["object"], w)] = v
        finally:
            if me is not o.data:
                bpy.data.meshes.remove(me)
    f = os.path.join(job["work"], "amounts.npz")
    if arrs:
        np.savez(f, **arrs)
    elif os.path.isfile(f):
        os.remove(f)


# ---------------------------------------------------------------- the job
def decal_objects(scene):
    """Loose view-only objects of an opened .blend (stripes, vents, marks): not part of the game model, but part of the bake. Each mesh once."""
    out, seen = [], set()
    for o in sorted(scene.objects, key=lambda q: q.name):
        if o.type == "MESH" and o.get("ddm_decal") and o.data not in seen and len(o.data.polygons):
            seen.add(o.data)
            out.append(o)
    return out


def collect(scene, settings=None):
    """Everything the steps need as plain data (not written yet). (job dict, objects)"""
    s = merged(settings)
    tpl = template_of(s)
    table = kind_table(None, tpl["path"] if tpl else None) if tpl else kind_table()
    objs = part_objects(scene, s)
    mats, parts = {}, []
    for o in objs:
        parts.append({"object": ("p%02d_%s" % (len(parts), o.name))[:55], "scene_object": o.name, "mesh_src": o.data.name, "mesh": "ddmtex_%d" % len(parts), "modifiers": len(o.modifiers) > 0})
        for sl in o.material_slots:
            m = real(sl.material)
            if m is not None and m.name not in mats:
                c, r, mt = material_values(m)
                mats[m.name] = {"kind": kind_of(m, table), "colour": c, "rough": r, "metal": mt}
                am = material_amounts(m)
                if am:
                    mats[m.name]["amounts"] = am                       # the user's per-material amounts of each type (part of the bake's stamp, not of the preview's)
    steps = {}
    for st in ORDER:
        tp = tpl["steps"].get(st) if tpl else None
        steps[st] = {"script": tp or os.path.join(STEPS_DIR, st + ".py"), "source": "template" if tp else "core"}
        if st == "prepare" and not tp:
            steps[st]["script"] = ""
        if tp and tpl["blender"] and tpl["blender_exists"]:
            steps[st]["exe"] = tpl["blender"]
        steps[st]["hash"] = texfolder.file_hash(steps[st]["script"]) if steps[st]["script"] else ""
    tp = tpl["steps"].get(PREVIEW) if tpl else None                 # optional: only a template can have one
    steps[PREVIEW] = {"script": tp or "", "source": "template" if tp else "core", "hash": texfolder.file_hash(tp) if tp else ""}
    if tp and tpl["blender"] and tpl["blender_exists"]:
        steps[PREVIEW]["exe"] = tpl["blender"]
    tex_mats = [n for n, m in mats.items() if m["kind"] not in NO_TEXTURE]
    job = {"version": CORE_VERSION, "work": work_dir(scene, s), "settings": {k: v for k, v in s.items() if k not in ("work",)}, "texsteps": STEPS_DIR,
           "kinds": {m["kind"]: table.get(m["kind"], table["paint"]) for m in mats.values()} | {"paint": table["paint"]},
           "materials": mats, "texture_materials": tex_mats, "parts": parts, "decals": [{"object": o.name, "mesh": "ddmdecal_%d" % i} for i, o in enumerate(decal_objects(scene))], "geom": geometry_stamp(objs + decal_objects(scene)), "amounts": amounts_stamp(objs), "steps": steps,
           "template": {"folder": tpl["path"] if tpl else "", "name": tpl["name"] if tpl else "", "version": tpl["version"] if tpl else 0, "rows_top_first": bool(tpl and tpl.get("rows_top_first") and "bake" in tpl["steps"])}, "mod_id": scene.ddm.mod_id}
    job["stamps"] = chain(job)
    return job, objs


def chain(job):
    """The content stamp of each step: what it is made from, including the step before it."""
    s, st, c = job["settings"], job["steps"], {}
    c["prepare"] = _h("prepare", job["geom"], st["prepare"]["hash"])
    c["unwrap"] = _h("unwrap", c["prepare"], st["unwrap"]["hash"], s["size"], job["parts"] and len(job["parts"]))
    c["bake"] = _h("bake", c["unwrap"], st["bake"]["hash"], s["size"], s["samples"], job["materials"], job["kinds"], s["inside_clean"], job.get("amounts", ""), s.get("tpl_sliders") or {})
    c["layers"] = _h("layers", c["bake"], st["layers"]["hash"], s["wear"], s["dirt"], s["livery"], s["inside_clean"], job["texture_materials"])
    c["check"] = _h("check", c["layers"], CORE_VERSION)
    c["pack"] = _h("pack", c["check"])
    c[PREVIEW] = _h("preview", c["prepare"], st[PREVIEW]["hash"], {n: {k: v for k, v in d.items() if k != "amounts"} for n, d in job["materials"].items()}, job["kinds"])      # the sliders and the amounts are live: they are not part of it
    return c


def job_file(work):
    return os.path.join(work, "job.json")


def make_job(scene, settings=None, blend=True):
    """Writes <work>/job.json and (blend=True) <work>/work.blend: a copy of the vehicle's meshes with their materials, placed as in the scene. Returns the job dict."""
    job, objs = collect(scene, settings)
    if not objs:
        raise ValueError("There are no parts with surfaces to texture")
    w = job["work"]
    os.makedirs(w, exist_ok=True)
    if blend or not os.path.isfile(os.path.join(w, "work.blend")):
        tmp = bpy.data.scenes.new("ddm_tex")
        made = []
        dg = bpy.context.evaluated_depsgraph_get()
        try:
            for o, p in list(zip(objs, job["parts"])) + list(zip(decal_objects(scene), job["decals"])):
                me = bpy.data.meshes.new_from_object(o.evaluated_get(dg)) if o.modifiers else o.data.copy()
                me.name = p["mesh"]
                for i, mt in enumerate(me.materials):                 # the live preview's copies go back to the real materials
                    if real(mt) is not mt:
                        me.materials[i] = real(mt)
                loc, rot, scl = o.matrix_world.decompose()
                me.transform(Matrix.Diagonal((abs(scl.x), abs(scl.y), abs(scl.z), 1.0)))
                n = bpy.data.objects.new(p["object"], me)
                n.rotation_mode = "QUATERNION"
                n.location, n.rotation_quaternion = loc, rot
                n.scale = (1.0 if scl.x >= 0 else -1.0, 1.0 if scl.y >= 0 else -1.0, 1.0 if scl.z >= 0 else -1.0)
                tmp.collection.objects.link(n)
                made.append((n, me))
            bpy.data.libraries.write(os.path.join(w, "work.blend"), {tmp}, compress=False)
        finally:
            for n, me in made:
                bpy.data.objects.remove(n)
                bpy.data.meshes.remove(me)
            bpy.data.scenes.remove(tmp)
    with open(job_file(w), "w", encoding="utf-8") as fh:
        json.dump(job, fh, indent=1)
    return job


# ---------------------------------------------------------------- state of the steps
CONTRACT = ["cover", "base", "mask", "clean", "wearb", "wearw", "dustb", "dustw", "gloss", "glossclean", "ao", "normal"]
OUTS = {"preview": ["preview_materials.blend", "preview.json"], "prepare": [], "unwrap": ["unwrapped.blend", "uv_report.json"], "bake": ["lay_all_%s.npy" % n for n in CONTRACT], "layers": [os.path.join("game", "textures.json")],
        "check": ["check_report.json", "preview_all.png", "uv_layout.npz"]}
CLEAN = {"preview": ["preview_materials.blend", "preview.json", "_preview"], "unwrap": ["unwrapped.blend", "uv_report.json"], "bake": ["lay_all_*.npy"], "layers": ["game"], "check": ["check_report.json", "preview_all.png", "preview_layers.png", "uv_layout.npz"]}


def state_file(work):
    return os.path.join(work, "state.json")


def read_state(work):
    try:
        with open(state_file(work), "r", encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {"steps": {}}
    except (OSError, ValueError):
        return {"steps": {}}


def record(work, step, state, stamp, log=None):
    d = read_state(work)
    d.setdefault("steps", {})[step] = {"state": state, "stamp": stamp, "time": time.time(), "log": log or []}
    tmp = state_file(work) + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    os.replace(tmp, state_file(work))


def _clean(work, step):
    import glob
    import shutil
    for pat in CLEAN.get(step, []):
        for p in glob.glob(os.path.join(work, pat)):
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
            else:
                try:
                    os.remove(p)
                except OSError:
                    pass


_confirmed = set()


def confirm(folder_or_settings=None):
    """The user said yes to running the template folder's Python in background Blender for this session."""
    t = template_of(folder_or_settings if isinstance(folder_or_settings, dict) else {"template": folder_or_settings or ""})
    if t:
        _confirmed.add(t["path"])


def needs_confirm(settings=None):
    """True when a template step would run now and the user has not yet said yes in this session."""
    t = template_of(settings)
    return bool(t and t["steps"] and t["path"] not in _confirmed)


def status(scene=None, folder=None, settings=None):
    """Plain data for the panel: template found, steps, kinds, notes, and the state of each step (todo | done | stale | failed)."""
    s = dict(settings or {})
    if folder is not None:
        s["template"] = folder
    s = merged(s)
    t = template_of(s)
    notes = []
    out = {"template": None, "needs_confirm": needs_confirm(s), "notes": notes, "steps": {}, "kinds": [k["id"] for k in kinds(None, t["path"] if t else None)], "work": "", "verdict": None, "problems": [], "warnings": []}
    exe0 = bpy.app.binary_path
    if t is None:
        notes.append("No personal template folder found: plain built-in materials are used; set the folder in the add-on's preferences.")
    else:
        out["template"] = {"path": t["path"], "name": t["name"], "version": t["version"], "steps": sorted(t["steps"]), "kinds": [k["id"] for k in t["kinds"]], "blender": t["blender"] if t["blender_exists"] else "", "problems": t["problems"]}
        notes.append("Template \"%s\"%s found in %s." % (t["name"], " (version %d)" % t["version"] if t["version"] else "", t["path"]))
        rep = sorted((x for x in t["steps"] if x in ORDER), key=ORDER.index)
        notes.append("It replaces the steps: %s. The other steps are the add-on's own." % (", ".join(rep) if rep else "none (only its kinds are added)"))
        if PREVIEW in t["steps"]:
            notes.append("It also makes its own live preview.")
        if t["steps"]:
            notes.append("Running it means running the Python in that folder in a background Blender; you are asked before the first run in each session.")
        if t["blender"] and not t["blender_exists"]:
            notes.append("The template names a Blender that is not there (%s): the current Blender is used for its steps." % t["blender"])
        notes += t["problems"]
    if scene is None:
        for st in ALL_STEPS:
            out["steps"][st] = {"state": "todo", "source": "template" if t and st in t["steps"] else "core", "exe": ""}
        out[PREVIEW] = {"available": bool(t and PREVIEW in t["steps"]), "state": "todo", "source": "template", "exe": ""}
    else:
        job, objs = collect(scene, s)
        w = job["work"]
        out["work"] = w
        rec = read_state(w).get("steps", {})
        for st in ALL_STEPS:
            src = job["steps"][st]["source"] if st in job["steps"] else "core"
            r = rec.get(st)
            if st == "prepare" and src == "core":
                state = "done"
            elif r is None:
                state = "todo"
            elif r.get("stamp") != job["stamps"][st]:
                state = "stale"
            else:
                state = r.get("state", "todo")
            if src == "template":
                exe = job["steps"][st].get("exe", exe0)
            else:
                exe = exe0 if st in ("unwrap", "bake", "layers", "check") or (st == "prepare" and job["steps"][st]["script"]) else ""
            out["steps"][st] = {"state": state, "source": src, "exe": exe, "log": (r or {}).get("log", [])}
        pv, r = job["steps"][PREVIEW], rec.get(PREVIEW)
        state = "todo" if r is None else ("stale" if r.get("stamp") != job["stamps"][PREVIEW] else r.get("state", "todo"))
        if state == "done" and not all(os.path.isfile(os.path.join(w, f)) for f in OUTS[PREVIEW]):
            state = "todo"
        out[PREVIEW] = {"available": bool(pv["script"]), "state": state, "source": pv["source"], "exe": pv.get("exe", exe0), "log": (r or {}).get("log", []), "stamp": job["stamps"][PREVIEW]}
        if t:
            for st in ORDER:
                if out["steps"][st]["source"] == "template":
                    notes.append("Template step %s uses Blender at %s." % (st, out["steps"][st]["exe"]))
        if out["steps"]["check"]["state"] == "done":
            try:
                with open(os.path.join(w, "check_report.json"), "r", encoding="utf-8") as fh:
                    cr = json.load(fh)
                out["verdict"], out["problems"], out["warnings"] = cr.get("verdict"), cr.get("problems", []), cr.get("warnings", [])
            except (OSError, ValueError):
                pass
    return out


# ---------------------------------------------------------------- running a step
class Handle:
    def __init__(self, step, work, proc, logf, stamp, source):
        self.step, self.work, self.proc, self.logf, self.stamp, self.source = step, work, proc, logf, stamp, source
        self.state, self.lines, self.progress, self.finished = "running", [], 0.0, False
        self.log_path = logf.name

    def cancel(self):
        if self.proc.poll() is None:
            self.proc.kill()


def start(scene, step, settings=None, confirmed=False):
    """Starts one step in a background Blender and returns a handle for poll(). Raises ValueError/PermissionError with plain words."""
    if step not in ORDER and step != PREVIEW:
        raise ValueError("Unknown step \"%s\"" % step)
    s = merged(settings)
    job = make_job(scene, s, blend=False)
    if step == PREVIEW and not job["steps"][PREVIEW]["script"]:
        raise ValueError("The template has no preview step")
    if step == "prepare" or (step in ("unwrap", PREVIEW) and not job["steps"]["prepare"]["script"]):       # the work file is made anew by the first step that runs; a template's prepare changes it and later steps must keep that
        job = make_job(scene, s, blend=True)
    w = job["work"]
    sp = job["steps"][step]
    if sp["source"] == "template":
        if confirmed:
            confirm(s)
        if needs_confirm(s):
            raise PermissionError("The template folder's own Python would run in a background Blender. Confirm that first.")
    stamp = job["stamps"][step]
    if not sp["script"]:                                       # the generic prepare does nothing
        record(w, step, "done", stamp)
        h = Handle.__new__(Handle)
        h.step, h.work, h.proc, h.stamp, h.source, h.state, h.lines, h.progress, h.finished, h.log_path = step, w, None, stamp, "core", "done", [], 1.0, True, ""
        return h
    blend = os.path.join(w, "work.blend")
    if step not in ("prepare", "unwrap", PREVIEW) and os.path.isfile(os.path.join(w, "unwrapped.blend")):
        blend = os.path.join(w, "unwrapped.blend")
    if not os.path.isfile(blend):
        raise ValueError("The work file is missing: run the first steps again")
    _clean(w, step)
    if step == "bake":
        write_amounts(job, part_objects(scene, s))
    exe = sp.get("exe") or bpy.app.binary_path
    env = dict(os.environ, DDM_WORK=w, PYTHONIOENCODING="utf-8")
    cwd = w
    if sp["source"] == "template":
        env["DDM_TEMPLATE"] = job["template"]["folder"]
        cwd = job["template"]["folder"]
    logf = open(os.path.join(w, "log_%s.txt" % step), "wb")
    cmd = [exe, "-b", blend, "--factory-startup", "--python-exit-code", "1", "-P", sp["script"], "--", job_file(w)]
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=0x08000000 if sys.platform == "win32" else 0)
    return Handle(step, w, proc, logf, stamp, sp["source"])


def _tail(path, n=8):
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            sz = fh.tell()
            fh.seek(max(0, sz - 6000))
            txt = fh.read().decode("utf-8", "replace")
    except OSError:
        return []
    return [l.rstrip() for l in txt.splitlines() if l.strip() and not l.startswith("Fra:") and not l.startswith("Saved:")][-n:]


def poll(h):
    """(state, last log lines, progress 0..1): state is running, done or failed."""
    if h.finished:
        return h.state, h.lines, h.progress
    rc = h.proc.poll()
    lines = _tail(h.log_path, 40)
    for l in reversed(lines):
        if l.startswith("PROGRESS "):
            try:
                h.progress = float(l.split()[1])
            except ValueError:
                pass
            break
    h.lines = [l for l in lines if not l.startswith("PROGRESS ")][-8:]
    if rc is None:
        return "running", h.lines, h.progress
    h.finished = True
    try:
        h.logf.close()
    except OSError:
        pass
    missing = [f for f in OUTS.get(h.step, []) if not os.path.isfile(os.path.join(h.work, f))]
    if h.step == "layers" and not missing:                      # every picture the sheet names must be there
        try:
            with open(os.path.join(h.work, "game", "textures.json"), "r", encoding="utf-8") as fh:
                missing = [p for p in rules.tex_files(json.load(fh)) if not os.path.isfile(os.path.join(h.work, "game", p))]
        except (OSError, ValueError):
            missing = ["game/textures.json"]
    if rc == 0 and not missing:
        h.state, h.progress = "done", 1.0
    else:
        h.state = "failed"
        h.lines = ([("The step ended with code %d." % rc)] if rc else []) + (["Missing: " + ", ".join(missing[:4])] if missing else []) + h.lines
        _clean(h.work, h.step)                                  # nothing half written stays
    record(h.work, h.step, h.state, h.stamp, h.lines)
    return h.state, h.lines, h.progress


def run_all(scene, settings=None, steps=None, timeout=1800, confirmed=True, tick=None):
    """Runs the steps in order and waits for each (for tests and scripts). Stops at the first failure. Returns {step: (state, lines)}."""
    out = {}
    s = merged(settings)
    for st in steps or ORDER:
        h = start(scene, st, s, confirmed=confirmed)
        t0 = time.time()
        while True:
            state, lines, pr = poll(h)
            if tick:
                tick(st, state, pr)
            if state != "running":
                break
            if time.time() - t0 > timeout:
                h.cancel()
                state, lines = "failed", ["Timed out"]
                record(h.work, st, "failed", h.stamp, lines)
                break
            time.sleep(0.4)
        out[st] = (state, lines)
        if state == "failed":
            break
    return out


# ---------------------------------------------------------------- pack
def tri_to_loops(me, uv, src, vert):
    """UVs per corner of triangles (src: the face each came from, vert: vertex of each corner) -> UVs per corner of the mesh's own faces, or None when they do not fit."""
    if len(src) * 3 != len(uv) or len(src) == 0 or int(src.max()) >= len(me.polygons):
        return None
    first = {}
    for i, (p, v) in enumerate(zip(np.repeat(src, 3).tolist(), vert.tolist())):
        first.setdefault((p, v), i)
    vi = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", vi)
    out = np.zeros((len(me.loops), 2), np.float32)
    for p in me.polygons:
        for li in range(p.loop_start, p.loop_start + p.loop_total):
            j = first.get((p.index, int(vi[li])))
            if j is None:
                return None
            out[li] = uv[j]
    return out


def pack(scene, force=False, settings=None):
    """Puts the baked pictures and the textures block into the scene (replacing earlier pictures of the same names). Returns (ok, [plain messages])."""
    s = merged(settings)
    if settings is None:                                        # the settings of the last run
        try:
            with open(job_file(work_dir(scene, None)), "r", encoding="utf-8") as fh:
                s = merged(json.load(fh)["settings"] | {"work": ""})
        except (OSError, ValueError, KeyError):
            pass
    job, objs = collect(scene, s)
    w = job["work"]
    rec = read_state(w).get("steps", {})
    for st in ("layers", "check"):
        r = rec.get(st)
        if r is None or r.get("state") != "done":
            return False, ["The %s step has not finished well: run the steps again." % st]
        if r.get("stamp") != job["stamps"][st]:
            return False, ["The vehicle, its materials or the settings changed since the %s step ran: run the steps again." % st]
    try:
        with open(os.path.join(w, "check_report.json"), "r", encoding="utf-8") as fh:
            cr = json.load(fh)
        with open(os.path.join(w, "game", "textures.json"), "r", encoding="utf-8") as fh:
            block = json.load(fh)
    except (OSError, ValueError):
        return False, ["The check report or the textures sheet is missing: run the steps again."]
    msgs = list(cr.get("problems", [])) + list(cr.get("warnings", []))
    if cr.get("verdict") == "fail" and not force:
        return False, ["The check found problems, so the pictures were not put in:"] + cr.get("problems", []) + ["Fix them, or pack anyway."]
    files = {}
    for p in rules.tex_files(block):
        try:
            with open(os.path.join(w, "game", p), "rb") as fh:
                files[p] = fh.read()
        except OSError:
            return False, ["The picture %s is missing: run the steps again." % p]
    bad = rules.tex_problems(block, {p: rules.tex_meta(d) for p, d in files.items()})
    if bad and not force:
        return False, ["The pictures break the game's rules:"] + bad
    for p, d in files.items():
        build.tex_put(scene, p, d)
    build.tex_set_block(scene, block)                           # drops earlier pictures nothing names any more
    done, skipped = 0, []
    try:
        lay = np.load(os.path.join(w, "uv_layout.npz"))
        for part in job["parts"]:
            o = scene.objects.get(part["scene_object"])
            if o is None or part["object"] not in lay.files or part.get("modifiers"):
                skipped.append(part["object"])
                continue
            uv = lay[part["object"]]
            me = o.data
            if len(me.loops) != len(uv) and part["object"] + "__src" in lay.files:       # the unwrap ran on triangles: back onto the vehicle's own faces
                uv = tri_to_loops(me, uv, lay[part["object"] + "__src"], lay[part["object"] + "__vert"])
            if uv is None or len(me.loops) != len(uv):
                skipped.append(part["object"])
                continue
            L = me.uv_layers.get("UVMap") or me.uv_layers.new(name="UVMap")
            L.data.foreach_set("uv", uv.astype(np.float32).ravel())
            me.uv_layers.active = L
            done += 1
    except (OSError, ValueError):
        skipped = [p["object"] for p in job["parts"]]
    record(w, "pack", "done", job["stamps"]["pack"])
    out = ["The pictures are kept with the vehicle: %d files, %.0f megapixels." % (len(files), sum(m[1] * m[2] for m in map(rules.tex_meta, files.values())) / 1e6),
           "The UV maps went onto %d parts." % done]
    if skipped:
        out.append("No UV map could be put on: %s." % ", ".join(sorted(set(skipped))[:6]))
    return True, out + msgs
