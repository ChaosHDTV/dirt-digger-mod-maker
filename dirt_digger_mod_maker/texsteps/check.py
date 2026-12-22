"""The check every bake goes through (also a template's): stretch, overlap, holes, back faces, picture limits, and a preview of all layers as the game lays them.
Writes check_report.json and preview_all.png (+ preview_layers.png) into the work folder.
Run: blender -b unwrapped.blend --factory-startup -P check.py -- job.json"""
import json
import os
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import uvstats  # noqa: E402

job = common.load_job()
W = job["work"]
sc = common.link_all()
objs = common.mesh_objects(job)
problems, warnings = [], []
rep = {}
common.progress(0.05)
lay = {}
for o in objs:                                                 # the UVs as plain numbers (loop order of the mesh), so the add-on can put them on the vehicle's own meshes
    L = o.data.uv_layers.active or (o.data.uv_layers[0] if len(o.data.uv_layers) else None)
    if L is not None:
        a = np.empty(len(o.data.loops) * 2, np.float32)
        L.data.foreach_get("uv", a)
        lay[o.name] = a.reshape(-1, 2)
        at = o.data.attributes.get("ddm_src")                 # a template that cut quads into triangles says which face each triangle came from
        if at is not None and at.domain == "FACE":
            s = np.empty(len(o.data.polygons), np.int32)
            at.data.foreach_get("value", s)
            v = np.empty(len(o.data.loops), np.int32)
            o.data.loops.foreach_get("vertex_index", v)
            lay[o.name + "__src"], lay[o.name + "__vert"] = s, v
np.savez_compressed(os.path.join(W, "uv_layout.npz"), **lay)

# ---------------------------------------------------------------- UV stretch, density, overlap
uv = uvstats.report(objs, res=1024)
rep["uv"] = {k: uv[k] for k in ("faces", "stretch_max", "pct_over2", "pct_over4", "density_pct_off4", "overlap_pct", "uv_area_pct", "out_of_range_tris", "worst")}
nouv = [p["name"] for p in uv["parts"] if p.get("no_uv")]
if nouv:
    problems.append("These parts have no UV map: %s." % ", ".join(nouv[:5]))
worst = ", ".join("%s (%.0f %%)" % (w["name"], w["pct_over4"]) for w in uv["worst"] if w["pct_over4"] > 0)
if uv["pct_over4"] > 2.0:
    problems.append("UV stretch: %.1f %% of the faces are stretched more than 4 times (2 %% is the limit); worst parts: %s." % (uv["pct_over4"], worst or "see the report"))
elif uv["pct_over2"] > 5.0:
    warnings.append("UV stretch: %.1f %% of the faces are stretched more than 2 times%s." % (uv["pct_over2"], "; worst parts: " + worst if worst else ""))
if uv["density_pct_off4"] > 2.0:
    problems.append("Texel density: %.1f %% of the faces are 4 times sharper or blurrier than the rest, so some parts show coarse or tiny pictures." % uv["density_pct_off4"])
if uv["overlap_pct"] > 0.5:
    warnings.append("UV overlap: %.1f %% of the used picture area is covered twice, so those faces share paint." % uv["overlap_pct"])
if uv["out_of_range_tris"]:
    warnings.append("%d UV triangles lie outside the 0 to 1 square." % uv["out_of_range_tris"])
common.progress(0.25)

# ---------------------------------------------------------------- coverage holes
holes = {"pct": 0.0, "faces": 0, "by_part": {}}
cp = os.path.join(W, "lay_all_cover.npy")
if os.path.isfile(cp):
    cover = np.load(cp)
    if job.get("template", {}).get("rows_top_first"):          # a template's bake may write the top row first (like a picture file); the add-on's own steps write Blender's bottom-first order
        cover = cover[::-1]
    H, Wd = cover.shape
    _c = np.pad(cover, 1)                                      # a pixel next to a baked one counts: a small face rarely holds a pixel centre
    cover = _c[1:-1, 1:-1] | _c[:-2, 1:-1] | _c[2:, 1:-1] | _c[1:-1, :-2] | _c[1:-1, 2:]
    tot = bad = hidden = 0
    from mathutils.bvhtree import BVHTree as _BVH
    _P, _T = [], []
    for o in objs:                                             # every face once, to tell the faces nobody can see (a layout may give those no room) from real holes
        _t = uvstats.tri_data(o)
        if _t is not None:
            _T += [[len(_P) + i * 3 + k for k in range(3)] for i in range(len(_t[0]))]
            _P += _t[0].reshape(-1, 3).tolist()
    _P = [x for x in _P]
    _tree = _BVH.FromPolygons(_P, _T, all_triangles=True) if _T else None
    _g = (1 + 5 ** .5) / 2
    _D = np.array([[np.cos(2 * np.pi * k / _g) * np.sqrt(1 - (1 - (2 * k + 1) / 96) ** 2), np.sin(2 * np.pi * k / _g) * np.sqrt(1 - (1 - (2 * k + 1) / 96) ** 2), 1 - (2 * k + 1) / 96] for k in range(96)])

    def _visible(tree, c, n):
        """Can the face be seen from anywhere outside? Looks out along many directions around its normal."""
        for d in _D:
            if float(np.dot(d, n)) > 0.12 and tree.ray_cast((c + n * 0.004).tolist(), d.tolist())[0] is None:
                return True
        return False
    pts = np.array([[1 / 3, 1 / 3, 1 / 3], [.6, .2, .2], [.2, .6, .2], [.2, .2, .6], [.4, .4, .2], [.4, .2, .4], [.2, .4, .4]])
    for o in objs:
        t = uvstats.tri_data(o)
        if t is None:
            continue
        U = t[1]
        area = np.abs((U[:, 1, 0] - U[:, 0, 0]) * (U[:, 2, 1] - U[:, 0, 1]) - (U[:, 2, 0] - U[:, 0, 0]) * (U[:, 1, 1] - U[:, 0, 1])) * 0.5 * H * Wd
        e = np.stack([np.linalg.norm((U[:, (k + 1) % 3] - U[:, k]) * [Wd, H], axis=1) for k in range(3)], axis=1).max(axis=1)
        q = (area >= 9.0) & (2 * area / np.maximum(e, 1e-9) >= 2.5)   # smaller than a few texels or a thin strip: it may legitimately catch none
        mi = np.empty(len(o.data.polygons), np.int32)
        o.data.polygons.foreach_get("material_index", mi)
        slots = [(((job.get("materials", {}).get(m.name) or {}).get("kind") or m.get("ddm_kind")) if m else "") in ("glass", "lens", "chrome", "rubber") for m in o.data.materials] or [False]
        notex = np.array([slots[min(i, len(slots) - 1)] for i in mi], bool)[t[2]]     # the game never puts the pictures on glass, lamps, chrome and rubber
        q &= ~notex
        if not q.any():
            continue
        S_ = np.einsum("pk,tkc->tpc", pts, U[q])
        x = np.clip((S_[..., 0] * Wd).astype(int), 0, Wd - 1)
        y = np.clip((S_[..., 1] * H).astype(int), 0, H - 1)
        miss = ~cover[y, x].any(axis=1)
        tot += int(q.sum())
        if miss.any() and _tree is not None:                    # a missed face counts only when something outside can see it
            P3 = t[0][q][miss]
            nn = np.cross(P3[:, 1] - P3[:, 0], P3[:, 2] - P3[:, 0])
            nn /= np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-12)
            cc = P3.mean(axis=1)
            seen = np.array([_visible(_tree, cc[i], nn[i]) for i in range(len(cc))])
            hidden += int((~seen).sum())
            nm = int(seen.sum())
        else:
            nm = int(miss.sum())
        if nm:
            holes["by_part"][o.name] = nm
        bad += nm
    holes["faces"], holes["pct"], holes["hidden_faces_without_texels"] = bad, round(100.0 * bad / max(tot, 1), 3), hidden
    if holes["pct"] > 5.0:
        problems.append("Coverage holes: %.1f %% of the faces got no picture texels (limit 5 %%); parts: %s." % (holes["pct"], ", ".join("%s %d" % kv for kv in sorted(holes["by_part"].items(), key=lambda kv: -kv[1])[:4])))
    elif holes["pct"] > 0.5:
        warnings.append("%.1f %% of the faces got no picture texels (thin strips, or a layout that gave hidden faces no room)." % holes["pct"])
else:
    warnings.append("No coverage picture was written, so holes could not be checked.")
rep["holes"] = holes
common.progress(0.4)

# ---------------------------------------------------------------- back faces
verts, tris, tri_comp, tri_obj = [], [], [], []
info = []                                                      # per object: dict
comp_base = 0
flipped = {}
enclosed = 0
vol_flipped = 0
for oi, o in enumerate(objs):
    me = o.data
    me.calc_loop_triangles()
    nf = len(me.polygons)
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    comp = np.full(nf, -1, np.int32)
    closed = []
    c = 0
    for f in bm.faces:
        if comp[f.index] >= 0:
            continue
        stack, ok = [f], True
        comp[f.index] = c
        while stack:
            g = stack.pop()
            for e in g.edges:
                if len(e.link_faces) != 2:
                    ok = False
            for v in g.verts:
                for h in v.link_faces:
                    if comp[h.index] < 0:
                        comp[h.index] = c
                        stack.append(h)
        closed.append(ok)
        c += 1
    bm.free()
    nt = len(me.loop_triangles)
    tl = np.empty(nt * 3, np.int32)
    me.loop_triangles.foreach_get("loops", tl)
    tp = np.empty(nt, np.int32)
    me.loop_triangles.foreach_get("polygon_index", tp)
    lv = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", lv)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3).astype(np.float64)
    tv = lv[tl.reshape(nt, 3)]
    a, b_, c_ = co[tv[:, 0]], co[tv[:, 1]], co[tv[:, 2]]
    vol = np.zeros(max(c, 1))
    np.add.at(vol, comp[tp], np.einsum("ij,ij->i", a, np.cross(b_, c_)) / 6.0)
    neg = [bool(closed[k] and vol[k] < -1e-9) for k in range(c)]
    M = np.array(o.matrix_world, np.float64)
    det = np.linalg.det(M[:3, :3])
    wv = co @ M[:3, :3].T + M[:3, 3]
    off = len(verts)
    verts.append(wv)
    t3 = tv + sum(len(v) for v in verts[:-1])
    if det < 0:
        t3 = t3[:, [0, 2, 1]]
    tris.append(t3)
    tri_comp.append(comp[tp] + comp_base)
    # face data
    nrm = np.empty(nf * 3, np.float32)
    me.polygons.foreach_get("normal", nrm)
    cen = np.empty(nf * 3, np.float32)
    me.polygons.foreach_get("center", cen)
    ar = np.empty(nf, np.float32)
    me.polygons.foreach_get("area", ar)
    NM = np.linalg.inv(M[:3, :3]).T
    nrm = nrm.reshape(-1, 3).astype(np.float64) @ NM.T
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-12)[:, None]
    cen = cen.reshape(-1, 3).astype(np.float64) @ M[:3, :3].T + M[:3, 3]
    info.append({"o": o, "comp": comp + comp_base, "neg": neg, "n": nrm, "c": cen, "area": ar, "base": comp_base})
    comp_base += c
V = np.concatenate(verts)
T = np.concatenate(tris)
TC = np.concatenate(tri_comp)
bvh = BVHTree.FromPolygons(V.tolist(), T.tolist(), all_triangles=True)
flag_part = {}
encl_part = {}
for d in info:
    o = d["o"]
    nf = len(d["n"])
    isneg = np.array([d["neg"][int(k - d["base"])] for k in d["comp"]], bool) if nf else np.zeros(0, bool)
    bad = isneg.copy()
    en = 0
    for i in range(nf):
        if bad[i] or d["area"][i] < 1e-10:
            continue
        n = d["n"][i]
        hit = bvh.ray_cast((d["c"][i] + n * 1e-3).tolist(), n.tolist())
        if hit[0] is None:
            continue
        if float(np.dot(hit[1], n)) > 0:                       # we are looking at the back of something
            if TC[hit[2]] == d["comp"][i]:
                back = bvh.ray_cast((d["c"][i] - n * 1e-3).tolist(), (-n).tolist())     # a face buried in a welded part still looks out of it the other way
                if back[0] is not None and float(np.dot(back[1], n)) < 0 and TC[back[2]] == d["comp"][i]:
                    en += 1                                          # looking out the other way it is inside the same part too: welded in, not flipped
                else:
                    bad[i] = True
            else:
                en += 1
    if bad.any():
        flag_part[o.name] = int(bad.sum())
    if en:
        encl_part[o.name] = en
rep_total = sum(flag_part.values())
# two-sided pairs on one plane
same = opp = 0
seen = {}
for d in info:
    for i in range(len(d["n"])):
        if d["area"][i] < 1e-10:
            continue
        key = tuple(np.rint(d["c"][i] * 2000).astype(int))
        for j in seen.get(key, ()):
            dp = float(np.dot(j, d["n"][i]))
            if dp > 0.99:
                same += 1
            elif dp < -0.99:
                opp += 1
        seen.setdefault(key, []).append(d["n"][i])
rep["backfaces"] = {"flipped": rep_total, "by_part": flag_part, "enclosed_in_other_parts": int(sum(encl_part.values())), "same_plane_same_way": same, "same_plane_two_sided": opp}
if rep_total:
    allf = max(1, sum(len(d["n"]) for d in info))
    msg = "Flipped faces: %d faces point into the model (%s). Recalculate their normals outward." % (rep_total, ", ".join("%s %d" % kv for kv in sorted(flag_part.items(), key=lambda kv: -kv[1])[:5]))
    (warnings if rep_total <= 2 and rep_total / allf < 0.0005 else problems).append(msg)      # one stray face in a big model is a warning, not a failed bake
if same:
    warnings.append("%d faces lie exactly on top of another face looking the same way; they will flicker." % same)
if opp:
    warnings.append("%d two-sided pairs share one plane (a face and its back-to-back twin)." % opp)
common.progress(0.6)

# ---------------------------------------------------------------- picture limits
def img_size(p):
    with open(p, "rb") as fh:
        d = fh.read()
    if d[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", d[16:24]), len(d)
    if d[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(d):
            if d[i] != 0xFF:
                i += 1
                continue
            m = d[i + 1]
            if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7 or m == 0xFF:
                i += 1 if m == 0xFF else 2
                continue
            if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", d[i + 5:i + 9])
                return (w, h), len(d)
            i += 2 + struct.unpack(">H", d[i + 2:i + 4])[0]
    return None, len(d)


pics = {}
tj = os.path.join(W, "game", "textures.json")
mp = 0.0
if not os.path.isfile(tj):
    problems.append("There is no game/textures.json: the layers step did not finish.")
    block = {}
else:
    with open(tj, "r", encoding="utf-8") as fh:
        block = json.load(fh)
    names = []
    for lay in ("base", "wear", "dirt"):
        for k in ("color", "roughness", "metallic", "normal"):
            if isinstance(block.get(lay), dict) and isinstance(block[lay].get(k), str):
                names.append(block[lay][k])
    for L in block.get("liveries", []):
        names.append(L.get("color"))
    for n in names:
        p = os.path.join(W, "game", n or "")
        if not n or not os.path.isfile(p):
            problems.append("The picture %s is missing." % n)
            continue
        wh, nb_ = img_size(p)
        if wh is None:
            problems.append("The picture %s is not a PNG or JPEG." % n)
            continue
        pics[n] = [nb_, wh[0], wh[1]]
        ok2 = lambda v: v >= 4 and v <= 4096 and (v & (v - 1)) == 0
        if not (ok2(wh[0]) and ok2(wh[1])):
            problems.append("%s is %d x %d: each side must be a power of two from 4 to 4096." % (n, wh[0], wh[1]))
        if nb_ > 48 * 1024 * 1024:
            problems.append("%s is %d MB, the game takes 48 MB a picture." % (n, nb_ >> 20))
        mp += wh[0] * wh[1] / 1e6
    if mp > 120:
        problems.append("The pictures add up to %.0f megapixels, the game takes 120 at most." % mp)
    if len(block.get("materials", [])) > 16:
        problems.append("Pictures go on %d materials, the game takes 16." % len(block["materials"]))
    if len(block.get("liveries", [])) > 6:
        problems.append("The machine has %d liveries, the game takes 6." % len(block["liveries"]))
rep["pictures"] = {"files": pics, "megapixels": round(mp, 2)}
common.progress(0.75)

# ---------------------------------------------------------------- preview of all four layers laid as the game does
prev = ""
try:
    gd = os.path.join(W, "game")
    base = common.load_image(os.path.join(gd, block["base"]["color"]))[..., :3]
    comp = base.copy()
    tiles = [base]
    chk = None

    def over(top, name):
        global comp, chk
        rgba = top
        if chk is None or chk.shape[0] != rgba.shape[0]:
            h = rgba.shape[0]
            yy, xx = np.mgrid[0:h, 0:h]
            chk = np.where(((yy // max(h // 32, 1) + xx // max(h // 32, 1)) % 2)[..., None] == 0, 0.35, 0.55).astype(np.float32) * np.ones((1, 1, 3), np.float32)
        a = rgba[..., 3:]
        comp = comp * (1 - a) + rgba[..., :3] * a
        tiles.append(chk * (1 - a) + rgba[..., :3] * a)
    for L in block.get("liveries", [])[:1]:
        over(common.load_image(os.path.join(gd, L["color"])), "livery")
    for lay in ("wear", "dirt"):
        if isinstance(block.get(lay), dict):
            over(common.load_image(os.path.join(gd, block[lay]["color"])), lay)
    cp_ = np.load(cp) if os.path.isfile(cp) else np.ones(base.shape[:2], bool)
    if job.get("template", {}).get("rows_top_first"):
        cp_ = cp_[::-1]
    bg = np.array([0.5, 0.5, 0.5], np.float32)
    comp = np.where(cp_[..., None], comp, bg)
    tiles.append(comp)
    t = min(512, comp.shape[0])
    sheet = np.concatenate([common.shrink(x, t) for x in tiles], axis=1)
    big = common.shrink(comp, min(1024, comp.shape[0]))
    common.save_png(os.path.join(W, "preview_all.png"), common.to_u8(big))
    common.save_png(os.path.join(W, "preview_layers.png"), common.to_u8(sheet))
    prev = "preview_all.png"
except Exception as e:                                         # a broken picture must not hide the other findings
    problems.append("The preview could not be made: %s" % str(e)[:120])
rep["preview"] = prev
verdict = "fail" if problems else ("warnings" if warnings else "ok")
rep.update({"verdict": verdict, "problems": problems, "warnings": warnings})
with open(os.path.join(W, "check_report.json"), "w", encoding="utf-8") as fh:
    json.dump(rep, fh, indent=1)
common.say("check: %s; %d problems, %d warnings" % (verdict, len(problems), len(warnings)))
for p_ in problems + warnings:
    common.say(" -", p_)
common.progress(1.0)
