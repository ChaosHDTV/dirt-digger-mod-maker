# SPDX-License-Identifier: GPL-3.0-or-later
"""The user's own template folder for the texture and bake pipeline (the add-on's `templates.py` is the vehicle templates, so this one has another name).

Only the folder named in the add-on's preferences (field `templates`) or <Documents>/Dirt Digger Mod Maker/Templates is ever used: nothing is downloaded or searched for elsewhere,
and its Python only ever runs in background Blender processes, never inside the add-on.

Folder contents, all optional:
  ddm_template.json  {"name": str, "version": int, "blender": "<path to blender.exe>", "kinds": [{"id","label","group","colour":[r,g,b],"roughness","metallic","class"}]}
  steps/prepare.py, steps/unwrap.py, steps/bake.py, steps/layers.py   each replaces the generic step of that name
  steps/preview.py   optional: builds the template's own materials for the live preview (<work>/preview_materials.blend + preview.json, see texsteps/tplwear.py)
  anything else is the template's own
"""
import hashlib
import json
import os

STEPS = ("prepare", "unwrap", "bake", "layers", "preview")          # check and pack are always the add-on's own; preview is optional: the template's own live look (see texsteps/tplwear.py)
FILE = "ddm_template.json"


def pref_folder():
    """The folder from the add-on's preferences, '' when unset or unreadable."""
    try:
        import bpy
        p = bpy.context.preferences.addons[__package__].preferences
        v = getattr(p, "templates", "") or ""
        return bpy.path.abspath(v) if v else ""
    except Exception:
        return ""


def default_folder():
    try:
        from . import ops
        return os.path.join(ops.documents(), "Dirt Digger Mod Maker", "Templates")
    except Exception:
        return os.path.join(os.path.expanduser("~"), "Documents", "Dirt Digger Mod Maker", "Templates")


def resolve(folder=None):
    """The template folder to use, or None. An explicit folder wins (None when it doesn't exist)."""
    if folder:
        return os.path.abspath(folder) if os.path.isdir(folder) else None
    p = pref_folder()
    if p and os.path.isdir(p):
        return os.path.abspath(p)
    d = default_folder()
    return d if os.path.isdir(d) else None


def read(folder):
    """What the folder provides: {"path","name","version","blender","blender_exists","steps":{step: script path},"kinds":[dict],"problems":[text]}."""
    out = {"path": folder, "name": os.path.basename(folder.rstrip("/\\")), "version": 0, "blender": "", "blender_exists": False, "steps": {}, "kinds": [], "problems": []}
    j = os.path.join(folder, FILE)
    if os.path.isfile(j):
        try:
            with open(j, "r", encoding="utf-8") as fh:
                d = json.load(fh)
            if not isinstance(d, dict):
                raise ValueError("not an object")
            out["name"] = str(d.get("name") or out["name"])[:60]
            out["version"] = int(d.get("version") or 0)
            out["rows_top_first"] = bool(d.get("rows_top_first"))
            b = d.get("blender")
            if isinstance(b, str) and b.strip():
                out["blender"] = os.path.abspath(os.path.expanduser(b.strip()))
                out["blender_exists"] = os.path.isfile(out["blender"])
            for k in d.get("kinds") or []:
                k = clean_kind(k)
                if k:
                    out["kinds"].append(k)
                else:
                    out["problems"].append("A kind in %s is missing its id, label, colour, roughness, metallic or class and was left out." % FILE)
        except (OSError, ValueError, TypeError) as e:
            out["problems"].append("%s could not be read (%s): its kinds are not used." % (FILE, str(e)[:60]))
    for s in STEPS:
        p = os.path.join(folder, "steps", s + ".py")
        if os.path.isfile(p):
            out["steps"][s] = p
    return out


CLASSES = ("paint", "steel", "light_metal", "rubber", "cloth", "plastic", "wood", "none")


def clean_kind(k):
    try:
        c = [float(x) for x in k["colour"]][:3]
        if len(c) != 3:
            return None
        i = str(k["id"]).strip().lower()
        if not i or not all(ch.isalnum() or ch == "_" for ch in i):
            return None
        return {"id": i, "label": str(k.get("label") or i)[:40], "group": str(k.get("group") or "Other")[:30], "colour": [min(max(x, 0.0), 1.0) for x in c],
                "roughness": min(max(float(k.get("roughness", .5)), 0.0), 1.0), "metallic": min(max(float(k.get("metallic", 0.0)), 0.0), 1.0),
                "class": k.get("class") if k.get("class") in CLASSES else "none", "livery": bool(k.get("livery", k.get("class") == "paint"))}
    except (KeyError, TypeError, ValueError):
        return None


def file_hash(p):
    try:
        with open(p, "rb") as fh:
            return hashlib.sha1(fh.read()).hexdigest()[:16]
    except OSError:
        return ""
