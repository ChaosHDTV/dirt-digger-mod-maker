"""UV quality numbers for Blender mesh objects: stretch, texel density, overlap. Plain functions, only bpy and numpy, no add-on imports.

    report(objects, res=1024, uv_name=None) -> dict      the whole report (what unwrap writes to uv_report.json)
    face_stats(obj, uv_name=None) -> dict of numpy arrays per polygon (stretch, density, uv_area, uv centre ...)
    overlap_pct(uv_triangles, res=1024) -> float         % of covered texels that more than one triangle covers
"""
import numpy as np


def _world(obj):
    return np.array(obj.matrix_world, dtype=np.float64)


def tri_data(obj, uv_name=None):
    """(world positions n x 3 x 3, uv n x 3 x 2, polygon index n) of the mesh's triangles; None without UVs."""
    me = obj.data
    layer = me.uv_layers.get(uv_name) if uv_name else (me.uv_layers.active or (me.uv_layers[0] if len(me.uv_layers) else None))
    if layer is None or not len(me.polygons):
        return None
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    if not n:
        return None
    tl = np.empty(n * 3, np.int32)
    me.loop_triangles.foreach_get("loops", tl)
    tp = np.empty(n, np.int32)
    me.loop_triangles.foreach_get("polygon_index", tp)
    nl = len(me.loops)
    lv = np.empty(nl, np.int32)
    me.loops.foreach_get("vertex_index", lv)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3).astype(np.float64)
    M = _world(obj)
    co = co @ M[:3, :3].T + M[:3, 3]
    uv = np.empty(nl * 2, np.float32)
    layer.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2).astype(np.float64)
    tl = tl.reshape(n, 3)
    return co[lv[tl]], uv[tl], tp


def _jac(P, U):
    """Singular values (big, small) of the map from the 3D triangle to its UV triangle, and the 3D area."""
    e1, e2 = P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]
    l1 = np.linalg.norm(e1, axis=1)
    nrm = np.cross(e1, e2)
    area = np.linalg.norm(nrm, axis=1) * 0.5
    ok = (l1 > 1e-9) & (area > 1e-12)
    a = e1 / np.maximum(l1, 1e-12)[:, None]
    nn = nrm / np.maximum(area * 2, 1e-18)[:, None]
    b = np.cross(nn, a)
    # 3D triangle in its own plane: p1 = (l1, 0), p2 = (e2.a, e2.b)
    p2x, p2y = (e2 * a).sum(1), (e2 * b).sum(1)
    u1, u2 = U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]
    det = l1 * p2y
    det = np.where(np.abs(det) < 1e-18, 1e-18, det)
    # J = [u1 u2] * inverse([[l1, p2x], [0, p2y]])
    i00, i01, i10, i11 = 1.0 / l1.clip(1e-12), -p2x / det, 0.0, l1 / det
    j00 = u1[:, 0] * i00 + u2[:, 0] * i10
    j01 = u1[:, 0] * i01 + u2[:, 0] * i11
    j10 = u1[:, 1] * i00 + u2[:, 1] * i10
    j11 = u1[:, 1] * i01 + u2[:, 1] * i11
    s = j00 ** 2 + j01 ** 2 + j10 ** 2 + j11 ** 2
    d = j00 * j11 - j01 * j10
    r = np.sqrt(np.maximum(s * s - 4 * d * d, 0))
    big = np.sqrt(np.maximum((s + r) / 2, 0))
    small = np.sqrt(np.maximum((s - r) / 2, 0))
    return big, small, area, ok


def face_stats(obj, uv_name=None):
    """Per polygon: stretch (anisotropy, worst of its triangles), density (uv length per metre), 3D area, uv area. None without UVs."""
    t = tri_data(obj, uv_name)
    if t is None:
        return None
    P, U, tp = t
    big, small, area, ok = _jac(P, U)
    stretch = np.where(ok, np.minimum(big / np.maximum(small, 1e-9), 1000.0), 1.0)
    dens = np.sqrt(big * small)
    uva = np.abs((U[:, 1, 0] - U[:, 0, 0]) * (U[:, 2, 1] - U[:, 0, 1]) - (U[:, 2, 0] - U[:, 0, 0]) * (U[:, 1, 1] - U[:, 0, 1])) * 0.5
    n = len(obj.data.polygons)
    st = np.ones(n)
    np.maximum.at(st, tp, stretch)
    a3 = np.zeros(n)
    np.add.at(a3, tp, np.where(ok, area, 0.0))
    au = np.zeros(n)
    np.add.at(au, tp, uva)
    dn = np.where(a3 > 1e-12, np.sqrt(au / np.maximum(a3, 1e-12)), 0.0)
    centre = np.zeros((n, 2))
    cnt = np.zeros(n)
    np.add.at(centre, tp, U.mean(1))
    np.add.at(cnt, tp, 1)
    return {"stretch": st, "density": dn, "area": a3, "uv_area": au, "uv_centre": centre / np.maximum(cnt, 1)[:, None], "uv_tris": U, "tri_poly": tp, "valid": a3 > 1e-12}


def overlap_pct(tris, res=1024):
    """tris: n x 3 x 2 UV triangles. Percentage of the covered texels that two or more triangles cover."""
    cnt = np.zeros((res, res), np.uint8)
    T = np.asarray(tris, np.float64) * res
    lo = np.floor(T.min(1) - 0.5).astype(np.int64)
    hi = np.ceil(T.max(1) - 0.5).astype(np.int64)
    for k in range(len(T)):
        x0, y0 = max(lo[k, 0], 0), max(lo[k, 1], 0)
        x1, y1 = min(hi[k, 0], res - 1), min(hi[k, 1], res - 1)
        if x1 < x0 or y1 < y0:
            continue
        (ax, ay), (bx, by), (cx, cy) = T[k]
        den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(den) < 1e-12:
            continue
        xs = np.arange(x0, x1 + 1) + 0.5
        ys = np.arange(y0, y1 + 1) + 0.5
        X, Y = np.meshgrid(xs, ys)
        w0 = ((by - cy) * (X - cx) + (cx - bx) * (Y - cy)) / den
        w1 = ((cy - ay) * (X - cx) + (ax - cx) * (Y - cy)) / den
        w2 = 1 - w0 - w1
        m = (w0 > 1e-9) & (w1 > 1e-9) & (w2 > 1e-9)
        cnt[y0:y1 + 1, x0:x1 + 1] += m.astype(np.uint8)
    used = int((cnt >= 1).sum())
    return 100.0 * int((cnt >= 2).sum()) / used if used else 0.0


def _wmedian(v, w):
    if not len(v):
        return 1.0
    i = np.argsort(v)
    c = np.cumsum(w[i])
    return float(v[i][np.searchsorted(c, c[-1] / 2)])


def report(objects, res=1024, uv_name=None):
    """Whole report for the mesh objects: per part and in total. All numbers are plain python."""
    parts, allst, alld, allw, tris = [], [], [], [], []
    stats = []
    for o in objects:
        f = face_stats(o, uv_name)
        stats.append((o, f))
    for o, f in stats:
        if f is not None and f["valid"].any():
            alld.append(f["density"][f["valid"]])
            allw.append(f["area"][f["valid"]])
    med = _wmedian(np.concatenate(alld), np.concatenate(allw)) if alld else 1.0
    nfaces = n2 = n4 = nd4 = nout = 0
    for o, f in stats:
        if f is None:
            parts.append({"name": o.name, "faces": len(o.data.polygons), "no_uv": True, "stretch_max": 0.0, "pct_over2": 100.0, "pct_over4": 100.0, "density_pct_off4": 100.0, "out_of_range": 0})
            nfaces += len(o.data.polygons)
            n2 += len(o.data.polygons)
            n4 += len(o.data.polygons)
            continue
        v = f["valid"]
        st, dn = f["stretch"][v], f["density"][v]
        off = np.maximum(dn / max(med, 1e-12), max(med, 1e-12) / np.maximum(dn, 1e-12))
        U = f["uv_tris"]
        out = int(((U < -1e-4) | (U > 1 + 1e-4)).any(axis=(1, 2)).sum())
        nf = int(v.sum())
        c2, c4, cd = int((st > 2).sum()), int((st > 4).sum()), int((off > 4).sum())
        parts.append({"name": o.name, "faces": nf, "stretch_max": round(float(st.max()) if nf else 0.0, 3), "stretch_p95": round(float(np.percentile(st, 95)) if nf else 0.0, 3),
                      "pct_over2": round(100.0 * c2 / max(nf, 1), 3), "pct_over4": round(100.0 * c4 / max(nf, 1), 3),
                      "density_pct_off4": round(100.0 * cd / max(nf, 1), 3), "out_of_range": out})
        nfaces += nf
        n2 += c2
        n4 += c4
        nd4 += cd
        nout += out
        tris.append(U)
    uva = sum(float(np.abs((U[:, 1, 0] - U[:, 0, 0]) * (U[:, 2, 1] - U[:, 0, 1]) - (U[:, 2, 0] - U[:, 0, 0]) * (U[:, 1, 1] - U[:, 0, 1])).sum()) * 0.5 for U in tris)
    ov = overlap_pct(np.concatenate(tris), res) if tris else 0.0
    worst = sorted(parts, key=lambda p: (p["pct_over4"], p["stretch_max"]), reverse=True)[:5]
    return {"parts": parts, "faces": nfaces, "stretch_max": max([p["stretch_max"] for p in parts] or [0.0]),
            "pct_over2": round(100.0 * n2 / max(nfaces, 1), 3), "pct_over4": round(100.0 * n4 / max(nfaces, 1), 3),
            "density_pct_off4": round(100.0 * nd4 / max(nfaces, 1), 3), "median_density": round(med, 5),
            "overlap_pct": round(ov, 3), "uv_area_pct": round(100.0 * uva, 2), "out_of_range_tris": nout, "worst": [{"name": p["name"], "pct_over4": p["pct_over4"], "stretch_max": p["stretch_max"]} for p in worst]}
