# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes and reads the one file kind the game takes for models: glTF 2 binary (.glb). Plain Python and numpy, no Blender."""
import json
import struct

import numpy as np


class GlbError(Exception):
    pass


class Writer:
    def __init__(self):
        self.g = {"asset": {"version": "2.0", "generator": "Dirt Digger Mod Maker"}, "scene": 0, "scenes": [{"name": "Scene", "nodes": []}],
                  "nodes": [], "meshes": [], "materials": [], "accessors": [], "bufferViews": [], "buffers": []}
        self.bin = bytearray()
        self.mats = {}

    def material(self, name, rgb, metallic=0.0, rough=0.5):
        key = (name, tuple(round(c, 4) for c in rgb), round(metallic, 3), round(rough, 3))
        if key not in self.mats:
            self.mats[key] = len(self.g["materials"])
            self.g["materials"].append({"name": name, "doubleSided": True, "pbrMetallicRoughness": {
                "baseColorFactor": [round(float(c), 5) for c in rgb] + [1], "metallicFactor": round(float(metallic), 3), "roughnessFactor": round(float(rough), 3)}})
        return self.mats[key]

    def _view(self, data, target):
        while len(self.bin) % 4:
            self.bin.append(0)
        self.g["bufferViews"].append({"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data), "target": target})
        self.bin += data
        return len(self.g["bufferViews"]) - 1

    def _acc(self, arr, kind, comp, target, box=False):
        a = {"bufferView": self._view(arr.tobytes(), target), "componentType": comp, "count": len(arr), "type": kind}
        if box:
            a["min"], a["max"] = [float(v) for v in arr.min(0)], [float(v) for v in arr.max(0)]
        self.g["accessors"].append(a)
        return len(self.g["accessors"]) - 1

    def mesh(self, name, prims):
        """prims: [(material index or None, positions n*3, normals n*3 or None, triangles m*3)]"""
        out = []
        for mat, pos, nor, tri, *more in prims:
            if not len(tri):
                continue
            p = {"attributes": {"POSITION": self._acc(np.asarray(pos, "<f4"), "VEC3", 5126, 34962, True)}}
            if nor is not None:
                p["attributes"]["NORMAL"] = self._acc(np.asarray(nor, "<f4"), "VEC3", 5126, 34962)
            if more and more[0] is not None:
                p["attributes"]["TEXCOORD_0"] = self._acc(np.asarray(more[0], "<f4"), "VEC2", 5126, 34962)
            p["indices"] = self._acc(np.asarray(tri, "<u4").reshape(-1), "SCALAR", 5125, 34963)
            if mat is not None:
                p["material"] = mat
            out.append(p)
        self.g["meshes"].append({"name": name, "primitives": out})
        return len(self.g["meshes"]) - 1

    def node(self, name, parent=None, t=None, q=None, mesh=None):
        """q is x, y, z, w"""
        n = {"name": name}
        if mesh is not None:
            n["mesh"] = mesh
        if t is not None and any(abs(v) > 1e-9 for v in t):
            n["translation"] = [round(float(v), 6) for v in t]
        if q is not None and abs(abs(q[3]) - 1) > 1e-9:
            n["rotation"] = [float(v) for v in q]
        i = len(self.g["nodes"])
        self.g["nodes"].append(n)
        if parent is None:
            self.g["scenes"][0]["nodes"].append(i)
        else:
            self.g["nodes"][parent].setdefault("children", []).append(i)
        return i

    def data(self):
        while len(self.bin) % 4:
            self.bin.append(0)
        self.g["buffers"] = [{"byteLength": len(self.bin)}]
        g = {k: v for k, v in self.g.items() if v != []}
        j = json.dumps(g, separators=(",", ":")).encode()
        j += b" " * (-len(j) % 4)
        return struct.pack("<4sII", b"glTF", 2, 28 + len(j) + len(self.bin)) + struct.pack("<I4s", len(j), b"JSON") + j + struct.pack("<I4s", len(self.bin), b"BIN\0") + bytes(self.bin)


COMP = {5120: "<i1", 5121: "<u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class Reader:
    """Reads a .glb from a stranger: every offset is checked before it is used."""
    def __init__(self, data):
        if len(data) < 28 or data[:4] != b"glTF":
            raise GlbError("the model isn't a binary glTF file")
        ver, length = struct.unpack_from("<II", data, 4)
        jl, jt = struct.unpack_from("<I4s", data, 12)
        if ver != 2 or length != len(data) or jt != b"JSON" or 20 + jl > len(data):
            raise GlbError("the model file is damaged or cut short")
        try:
            self.g = json.loads(data[20:20 + jl])
        except (ValueError, RecursionError):
            raise GlbError("the model file's description can't be read")
        self.bin = b""
        if 28 + jl <= len(data):
            bl = struct.unpack_from("<I", data, 20 + jl)[0]
            self.bin = data[28 + jl:28 + jl + bl]
        if self.g.get("extensionsRequired"):
            raise GlbError("the model uses a packed format (%s) this add-on can't open" % ", ".join(map(str, self.g["extensionsRequired"]))[:80])
        self.nodes = self.g.get("nodes", [])
        if len(self.nodes) > 4096:
            raise GlbError("the model has more than 4,096 parts")

    def accessor(self, i):
        try:
            a = self.g["accessors"][i]
            v = self.g["bufferViews"][a["bufferView"]]
            dt, w, n = np.dtype(COMP[a["componentType"]]), WIDTH[a["type"]], int(a["count"])
            start, step = v.get("byteOffset", 0) + a.get("byteOffset", 0), v.get("byteStride") or dt.itemsize * w
            if n < 0 or start < 0 or step < dt.itemsize * w or (n and start + step * (n - 1) + dt.itemsize * w > len(self.bin)):
                raise GlbError("the model file points outside its own data")
            if step == dt.itemsize * w:
                return np.frombuffer(self.bin, dt, n * w, start).reshape(n, w)
            return np.lib.stride_tricks.as_strided(np.frombuffer(self.bin, "u1")[start:], (n, dt.itemsize * w), (step, 1)).copy().reshape(-1).view(dt).reshape(n, w)
        except (KeyError, IndexError, TypeError, ValueError):
            raise GlbError("the model file is damaged (a list of points can't be read)")

    def mesh(self, i, uv=False):
        """[(name, rgb, metallic, rough, positions, normals or None, triangles)]; with uv=True one more item: the TEXCOORD_0 points (n,2) or None"""
        out = []
        for p in self.g["meshes"][i].get("primitives", []):
            if p.get("mode", 4) != 4:
                continue
            pos = self.accessor(p["attributes"]["POSITION"]).astype("f4")
            nor = self.accessor(p["attributes"]["NORMAL"]).astype("f4") if "NORMAL" in p["attributes"] else None
            tri = (self.accessor(p["indices"]).astype("i8") if "indices" in p else np.arange(len(pos))).reshape(-1)
            tri = tri[:len(tri) // 3 * 3].reshape(-1, 3)
            if len(tri) and (tri.max() >= len(pos) or tri.min() < 0):
                raise GlbError("the model file points outside its own data")
            m = self.g.get("materials", [])[p["material"]] if "material" in p else {}
            b = m.get("pbrMetallicRoughness", {})
            row = (m.get("name") or "Colour", tuple(b.get("baseColorFactor", [1, 1, 1, 1])[:3]), b.get("metallicFactor", 1.0), b.get("roughnessFactor", 1.0), pos, nor, tri)
            if uv:
                tc = None
                if "TEXCOORD_0" in p["attributes"]:
                    tc = self.accessor(p["attributes"]["TEXCOORD_0"]).astype("f4")
                    if tc.shape != (len(pos), 2):
                        tc = None
                row += (tc,)
            out.append(row)
        return out

    def parents(self):
        up = [-1] * len(self.nodes)
        for i, n in enumerate(self.nodes):
            for c in n.get("children", []):
                if not isinstance(c, int) or not 0 <= c < len(up) or up[c] != -1 or c == i:
                    raise GlbError("the model's parts hang on each other in a loop")
                up[c] = i
        for i in range(len(up)):
            j, k = i, 0
            while j != -1:
                j, k = up[j], k + 1
                if k > len(up):
                    raise GlbError("the model's parts hang on each other in a loop")
        return up
