"""Generic layers: turns the lay_all_*.npy passes into the game's pictures and textures.json (kit 7).
Run: blender -b unwrapped.blend --factory-startup -P layers.py -- job.json"""
import json
import os
import shutil
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

job = common.load_job()
S = job["settings"]
W = job["work"]
G = os.path.join(W, "game")
shutil.rmtree(G, ignore_errors=True)
os.makedirs(os.path.join(G, "textures"))


def ld(n, f32=True):
    p = os.path.join(W, "lay_all_%s.npy" % n)
    if not os.path.isfile(p):
        return None
    a = np.load(p)
    return a.astype(np.float32) if f32 and a.dtype != bool else a


cover = ld("cover")
size = cover.shape[0]
base, mask, clean = ld("base"), ld("mask"), ld("clean")
wearb, wearw, dustb, dustw = ld("wearb"), ld("wearw"), ld("dustb"), ld("dustw")
gloss, glossc, ao, normal, inside = ld("gloss"), ld("glossclean"), ld("ao"), ld("normal"), ld("inside")
wear_s, dirt_s = float(S.get("wear", 1.0)), float(S.get("dirt", 1.0))
want_livery = bool(S.get("livery", True))
common.progress(0.05)
notes = []
files = {}                                                  # relative path -> bytes


def put(name, arr_u8, kind):
    p = "textures/" + name
    full = os.path.join(G, p)
    if kind == "jpg":
        common.save_jpeg(full, arr_u8)
    else:
        common.save_png(full, arr_u8)
    return p


def solid_cover(c):
    return c if c.any() else np.ones_like(c)


AO = (1.0 - 0.4 * (1.0 - ao[..., :1])) if ao is not None else 1.0       # ambient occlusion, gently
sh = lambda a, to: common.shrink(a, min(a.shape[0], to))


def colour(rgb, cov):
    """linear colour -> margin filled -> sRGB bytes"""
    img, _ = common.dilate(rgb, cov, 12)
    return common.to_u8(common.to_srgb(img))


def grey(ch, cov):
    img, _ = common.dilate(ch[..., None], cov, 12)
    return common.to_u8(np.repeat(img, 3, axis=2))


block = {"mapping": "uv", "normal_format": "opengl", "materials": job.get("texture_materials", [])[:16]}
cov = solid_cover(cover)
# ---- base
bc = put("base_c.jpg", colour(base * AO, cov), "jpg")
c2 = sh(cov.astype(np.float32), 2048) > 0.5
bl = {"color": bc}
if glossc is not None:
    bl["roughness"] = put("base_r.jpg", grey(sh(glossc[..., 1], 2048), c2), "jpg")
    bl["metallic"] = put("base_m.jpg", grey(sh(glossc[..., 2], 2048), c2), "jpg")
if normal is not None and float(np.abs(normal - np.array([0.5, 0.5, 1.0], np.float32)).max()) > 0.02:
    n, _ = common.dilate(normal, cov, 12)
    bl["normal"] = put("base_n.png", common.to_u8(n), "png")
else:
    notes.append("No normal picture: the bake had nothing to take a normal from, so the surface stays smooth.")
block["base"] = bl
common.progress(0.3)
# ---- livery
if want_livery:
    m = mask[..., 1:2] > 0.5
    rgb = np.concatenate([clean * AO, m.astype(np.float32)], axis=2)
    img, _ = common.dilate(rgb, cov, 12)
    px = np.concatenate([common.to_srgb(img[..., :3]), (img[..., 3:] > 0.5).astype(np.float32)], axis=2)
    lv = put("livery_c.png", common.to_u8(px), "png")
    pl = put("plain_c.png", np.zeros((4, 4, 4), np.uint8), "png")
    block["liveries"] = [{"id": "factory", "name": "Factory", "color": lv}, {"id": "plain", "name": "Plain", "color": pl}]
common.progress(0.5)


def layer(name, b, w, strength, rough_src):
    """over black / over white -> colour + alpha. alpha = 1 - (white - black); colour = black / alpha."""
    a = np.clip(1.0 - (w - b).mean(axis=2, keepdims=True), 0.0, 1.0)
    c = np.where(a > 0.01, b / np.maximum(a, 0.01), 0.0)
    wt = (a * cov[..., None]).sum()
    mean = (c * a * cov[..., None]).sum(axis=(0, 1)) / max(float(wt), 1e-6) if wt > 0 else np.array([0.3, 0.3, 0.3])
    c = np.where(a > 0.01, np.clip(c, 0, 1), mean)
    a = np.clip(a * strength, 0.0, 1.0) * cov[..., None]
    if inside is not None and S.get("inside_clean", True):
        a = a * (1.0 - (inside[..., :1] > 0.5))
    img, _ = common.dilate(np.concatenate([c, a], axis=2), cov, 12)
    px = np.concatenate([common.to_srgb(img[..., :3]), img[..., 3:]], axis=2)
    d = {"color": put(name + "_c.png", common.to_u8(px), "png"), "amount": 1.0}
    if rough_src is not None:
        d["roughness"] = put(name + "_r.jpg", grey(sh(rough_src[..., 1], 2048), c2), "jpg")
        d["metallic"] = put(name + "_m.jpg", grey(sh(rough_src[..., 2], 2048), c2), "jpg")
    return d


if wear_s > 0:
    block["wear"] = layer("wear", wearb, wearw, wear_s, gloss)
common.progress(0.75)
if dirt_s > 0:
    d = layer("dirt", dustb, dustw, dirt_s, None)
    d["roughness"] = 0.95
    block["dirt"] = d
# the picture limits (sides up to 4096, 120 megapixels) hold for sizes up to 4096: four full-size pictures and a few 2K ones; check.py verifies them
with open(os.path.join(G, "textures.json"), "w", encoding="utf-8") as fh:
    json.dump(block, fh, indent=1)
with open(os.path.join(G, "layers_report.json"), "w", encoding="utf-8") as fh:
    json.dump({"notes": notes, "size": size, "wear": wear_s, "dirt": dirt_s, "livery": want_livery}, fh, indent=1)
common.say("layers done: %s" % ", ".join(sorted(os.listdir(os.path.join(G, "textures")))))
common.progress(1.0)
