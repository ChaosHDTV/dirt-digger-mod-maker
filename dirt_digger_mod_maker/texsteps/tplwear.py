"""Generic helpers for a template's own live preview and bake: per-face wear and dirt amounts and sliders on a node group that a template names.
Only bpy and numpy. Imported as `.texsteps.tplwear` by the add-on and as `tplwear` by template step scripts (the job names this folder as job["texsteps"]).

A template's preview step writes <work>/preview.json:
  {"group": "<node group name>", "node": "<name of the group node in each material>", "mode": "multiply_inputs",
   "sliders": [{"input": "<input name>", "label": "<text>", "value": 1.0, "min": 0.0, "max": 2.0, "base": <number>}, ...],
   "classes": {"<input name>": "wear" | "dirt"}, "materials": ["<material name>", ...]}
and <work>/preview_materials.blend holding those materials; each carries the custom property ddm_orig (the name of the user's material).
Each input listed in "classes" is multiplied by two per-face attributes: the one of its class (ddm_wear or ddm_dirt) and its own (ddm_a_<input>, 0..2, 1.0 where missing);
the amount of the input itself is set from outside (global slider x the material's amount x the class master): set_multipliers.
"""
import json
import os

import bpy
import numpy as np

ATTR = {"wear": "ddm_wear", "dirt": "ddm_dirt"}
TYPE_ATTR = "ddm_a_"
PREFIX = "ddm_amt_"                                            # the Value node that holds an input's own amount (times its slider)
MARK = "ddm_wrapped"


def clean_spec(d):
    """The preview.json data checked and completed, or None when it is not usable."""
    if not isinstance(d, dict) or d.get("mode") != "multiply_inputs" or not isinstance(d.get("node"), str) or not d["node"]:
        return None
    out = {"group": str(d.get("group") or d["node"]), "node": d["node"], "mode": "multiply_inputs", "sliders": [], "classes": {}, "materials": [str(x) for x in d.get("materials") or []]}
    for k, v in (d.get("classes") or {}).items():
        if v in ATTR:
            out["classes"][str(k)] = v
    for s in d.get("sliders") or []:
        try:
            i = str(s["input"])
            lo, hi = float(s.get("min", 0.0)), float(s.get("max", 2.0))
            out["sliders"].append({"input": i, "label": str(s.get("label") or i)[:30], "value": min(max(float(s.get("value", 1.0)), lo), hi), "min": lo, "max": hi, "base": float(s.get("base", 1.0))})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def read_spec(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return clean_spec(json.load(fh))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- the wrapping of the group node's inputs
def wrap_tree(nt, spec):
    """Every input of the template's group node(s) in this node tree that has a class gets: its own amount (Value) x the face attribute of its class. Safe to call twice. Returns the number of inputs wrapped."""
    n = 0
    for node in list(nt.nodes):
        if node.type != "GROUP" or not node.name.startswith(spec["node"]) or node.get(MARK):
            continue
        for inp in list(node.inputs):
            cls = spec["classes"].get(inp.name)
            if cls not in ATTR or not hasattr(inp, "default_value"):
                continue
            link = inp.links[0] if inp.is_linked else None
            base = 1.0 if link is not None else float(inp.default_value)
            v = nt.nodes.new("ShaderNodeValue")
            v.name = (PREFIX + node.name + "|" + inp.name)[:63]
            v.label = inp.name
            v.outputs[0].default_value = base
            v["ddm_base"] = base
            v.location = (node.location[0] - 520, node.location[1] - 40 * n)
            src = v.outputs[0]
            if link is not None:                                  # something feeds it already: keep that, scaled by the slider
                before = link.from_socket
                nt.links.remove(link)
                m0 = nt.nodes.new("ShaderNodeMath")
                m0.operation = "MULTIPLY"
                m0.location = (node.location[0] - 380, node.location[1] - 40 * n)
                nt.links.new(before, m0.inputs[0])
                nt.links.new(src, m0.inputs[1])
                src = m0.outputs[0]
            for k, an in enumerate((ATTR[cls], TYPE_ATTR + inp.name)):      # the class's face amount, then the input's own
                at = nt.nodes.new("ShaderNodeAttribute")
                at.attribute_type = "GEOMETRY"
                at.attribute_name = an
                at.location = (node.location[0] - 380 + 90 * k, node.location[1] - 40 * n - 120)
                m = nt.nodes.new("ShaderNodeMath")
                m.operation = "MULTIPLY"
                m.location = (node.location[0] - 200 + 60 * k, node.location[1] - 40 * n)
                nt.links.new(src, m.inputs[0])
                nt.links.new(at.outputs["Fac"], m.inputs[1])
                src = m.outputs[0]
            nt.links.new(src, inp)
            n += 1
        node[MARK] = 1
    return n


def set_multipliers(pairs):
    """pairs: [(node tree, {input: multiplier})]. Sets every wrapped input's Value to its own amount x the multiplier (1.0 where there is none). Returns how many were set."""
    k = 0
    for nt, mults in pairs:
        for node in nt.nodes:
            if node.type == "VALUE" and node.name.startswith(PREFIX) and "ddm_base" in node:
                node.outputs[0].default_value = float(node["ddm_base"]) * float(mults.get(node.label, 1.0))
                k += 1
    return k


# ---------------------------------------------------------------- the per-face amounts in a work file
def apply_amounts(objs, npz_path, types=(), log=None):
    """Gives every mesh the FACE attributes ddm_wear, ddm_dirt and ddm_a_<type> for each of `types`: the amounts of <work>/amounts.npz (keys "<object>__wear", "__dirt", "__a_<type>", one value per face of the vehicle's own mesh),
    1.0 where there is no entry. When the meshes were cut into triangles, the FACE int attribute ddm_src names the face each triangle came from. The file is authoritative: attributes the work copy
    may carry are replaced. Returns {object name: (wear array, dirt array)}."""
    z = np.load(npz_path) if npz_path and os.path.isfile(npz_path) else None
    out = {}
    for o in objs:
        me = o.data
        n = len(me.polygons)
        src = None
        a = me.attributes.get("ddm_src")
        if a is not None and a.domain == "FACE" and a.data_type == "INT" and n:
            src = np.empty(n, np.int32)
            a.data.foreach_get("value", src)
        got = []
        for which, name in dict(ATTR, **{"a_" + t: TYPE_ATTR + t for t in types}).items():
            arr = None
            key = "%s__%s" % (o.name, which)
            if z is not None and key in z.files:
                v = np.asarray(z[key], np.float32)
                if src is not None and src.min() >= 0 and src.max() < len(v):
                    arr = v[src]
                elif len(v) == n:
                    arr = v
                elif log:
                    log("amounts of %s do not fit its faces (%d numbers, %d faces): left at 1.0" % (o.name, len(v), n))
            old = me.attributes.get(name)
            if old is not None:
                me.attributes.remove(old)
            at = me.attributes.new(name, "FLOAT", "FACE")
            arr = np.ones(n, np.float32) if arr is None else arr.astype(np.float32)
            at.data.foreach_set("value", arr)
            got.append(arr)
        out[o.name] = tuple(got)
    return out


def wrap_materials(mats, spec, mults_of=None):
    """wrap_tree on every material; mults_of(material) -> {input: multiplier} goes in. Returns how many inputs were wrapped."""
    n = 0
    pairs = []
    for m in mats:
        if m is not None and m.use_nodes and m.node_tree is not None:
            n += wrap_tree(m.node_tree, spec)
            pairs.append((m.node_tree, mults_of(m) if mults_of else {}))
    set_multipliers(pairs)
    return n


# ---------------------------------------------------------------- EEVEE: no Bevel node, no Pointiness
def eevee_fix_tree(nt):
    """Makes a node tree work in EEVEE (the live Material Preview): every Bevel node is bypassed (its Normal output gets what feeds its Normal input, else the geometry normal) and
    every Geometry 'Pointiness' output is replaced by a term from ambient occlusion (inside), about 0.5 on flat surfaces and more at convex edges. Node types only. Returns how many nodes it changed."""
    n = 0
    for node in list(nt.nodes):
        if node.type == "BEVEL":
            ins = node.inputs.get("Normal")
            src = ins.links[0].from_socket if ins is not None and ins.is_linked else None
            if src is None:
                g = nt.nodes.new("ShaderNodeNewGeometry")
                src = g.outputs["Normal"]
            for lk in list(node.outputs["Normal"].links):
                to = lk.to_socket
                nt.links.remove(lk)
                nt.links.new(src, to)
            nt.nodes.remove(node)
            n += 1
        elif node.type == "NEW_GEOMETRY" and node.outputs.get("Pointiness") is not None and node.outputs["Pointiness"].links:
            ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
            ao.inside = True
            ao.samples = 4
            ao.inputs["Distance"].default_value = 0.05
            m = nt.nodes.new("ShaderNodeMath")
            m.operation = "MULTIPLY_ADD"
            nt.links.new(ao.outputs["AO"], m.inputs[0])
            m.inputs[1].default_value = -0.5
            m.inputs[2].default_value = 1.0
            for lk in list(node.outputs["Pointiness"].links):
                to = lk.to_socket
                nt.links.remove(lk)
                nt.links.new(m.outputs[0], to)
            n += 1
    return n
