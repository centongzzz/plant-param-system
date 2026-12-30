# -*- coding: utf-8 -*-
"""最小 glTF 2.0 / GLB 写入器（docs/216 §14）。

只做本管线需要的事：顶点色 / UV / α 卡贴图 / 材质段 / 实例化扩展。
写 GLB 的原因：Blender 导出器不会写 `EXT_mesh_gpu_instancing`，
而「一朵花的几何 + N 个实例矩阵」是把整株 GLB 从 9 MB 压到 2 MB 级的唯一手段。
"""
from __future__ import annotations

import json
import struct

import numpy as np

GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

_INSTANCE_EXT = "EXT_mesh_gpu_instancing"


class _Buf:
    def __init__(self):
        self.data = bytearray()
        self.views = []
        self.accessors = []

    def add_view(self, arr: np.ndarray, target=None, minmax=False):
        b = arr.tobytes()
        while len(self.data) % 4:
            self.data.append(0)
        off = len(self.data)
        self.data.extend(b)
        v = {"buffer": 0, "byteOffset": off, "byteLength": len(b)}
        if target:
            v["target"] = target
        self.views.append(v)
        return len(self.views) - 1

    def add_acc(self, arr: np.ndarray, ctype: int, atype: str, target=None,
                minmax=False, normalized=False):
        arr = np.ascontiguousarray(arr)
        vi = self.add_view(arr, target=target)
        acc = {"bufferView": vi, "componentType": ctype, "count": int(len(arr)),
               "type": atype}
        if normalized:
            acc["normalized"] = True
        if minmax:
            acc["min"] = [float(x) for x in np.min(arr.reshape(len(arr), -1), axis=0)]
            acc["max"] = [float(x) for x in np.max(arr.reshape(len(arr), -1), axis=0)]
        self.accessors.append(acc)
        return len(self.accessors) - 1


def _decompose(M: np.ndarray):
    """4×4 → (translation, quaternion xyzw, scale)。"""
    A = np.asarray(M, np.float64)[:3, :3]
    t = np.asarray(M, np.float64)[:3, 3]
    sx = np.linalg.norm(A[:, 0])
    sy = np.linalg.norm(A[:, 1])
    sz = np.linalg.norm(A[:, 2])
    det = float(np.linalg.det(A))
    if det < 0:
        sx = -sx
    # 逐**列**归一（A 的每一列是一条基向量）；写成 [[sx,sy,sz]] 会按行除，
    # 旋转矩阵被压成错的姿态 —— 实例化花朵整体偏出 3–14 m（实测中位 3.68 m）。
    R = A / np.array([sx, sy, sz])[None, :]
    # 正交化（Kabsch 结果可能有 1e-6 级噪声）
    u, _, vt = np.linalg.svd(R)
    R = u @ vt
    if np.linalg.det(R) < 0:
        u[:, -1] *= -1
        R = u @ vt
    tr = float(np.trace(R))
    if tr > 0:
        w = np.sqrt(max(0.0, 1.0 + tr)) * 0.5
        x = (R[2, 1] - R[1, 2]) / (4.0 * w)
        y = (R[0, 2] - R[2, 0]) / (4.0 * w)
        z = (R[1, 0] - R[0, 1]) / (4.0 * w)
    else:
        # 180° 附近：以**最大对角项所在轴**为主轴（通用四分支，不能写死 x）
        i = int(np.argmax(np.diag(R)))
        j, k = (i + 1) % 3, (i + 2) % 3
        r = np.sqrt(max(1e-12, 1.0 + R[i, i] - R[j, j] - R[k, k])) * 0.5
        v = [0.0, 0.0, 0.0, 0.0]
        v[i] = r
        v[3] = (R[k, j] - R[j, k]) / (4.0 * r)
        v[j] = (R[j, i] + R[i, j]) / (4.0 * r)
        v[k] = (R[k, i] + R[i, k]) / (4.0 * r)
        n = np.linalg.norm(v)
        x, y, z, w = (np.array(v) / n).tolist()
    q = np.array([x, y, z, w], np.float64)
    q /= np.linalg.norm(q)
    return t, q, np.array([sx, sy, sz])


def write_glb(path, *, meshes, materials, images=None, nodes, extras=None,
              asset_extra=None):
    """meshes: [{name, prims:[{attrs:{...arrays}, indices:ndarray, material:str,
       extras:dict}]}]；materials: {name: {...}}，支持 "_baseColorImage" /
    "_occlusionImage" 指向 images 名；nodes: [{name, mesh, instances:[4×4]}]
    """
    buf = _Buf()
    images = images or {}
    gl_materials, gl_textures, gl_images, gl_samplers = [], [], [], []
    img_index = {}
    for nm, spec in images.items():
        while len(buf.data) % 4:
            buf.data.append(0)
        off = len(buf.data)
        buf.data.extend(spec["data"])
        buf.views.append({"buffer": 0, "byteOffset": off, "byteLength": len(spec["data"])})
        gl_images.append({"bufferView": len(buf.views) - 1, "mimeType": spec.get("mimeType", "image/png"),
                          "name": nm})
        img_index[nm] = len(gl_images) - 1
    mat_index = {}
    for nm, spec in materials.items():
        spec = dict(spec)
        texs = {}
        for key, tkey in (("_baseColorImage", "baseColorTexture"),
                          ("_occlusionImage", "occlusionTexture")):
            if key in spec:
                iname = spec.pop(key)
                tex = {"index": len(gl_textures), "source": img_index[iname]}
                if tkey == "occlusionTexture":
                    tex["texCoord"] = 0
                gl_textures.append({"sampler": 0, "source": img_index[iname]})
                texs[tkey] = {"index": len(gl_textures) - 1}
        if "baseColorTexture" in texs:
            spec.setdefault("pbrMetallicRoughness", {})["baseColorTexture"] = texs["baseColorTexture"]
        if "occlusionTexture" in texs:
            spec["occlusionTexture"] = texs["occlusionTexture"]
        if "KHR_materials_unlit" in spec.pop("unlit", []):
            pass
        mat_index[nm] = len(gl_materials)
        gl_materials.append(spec)
    gl_samplers.append({"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497})

    gl_meshes = []
    for m in meshes:
        prims = []
        for pr in m["prims"]:
            at = {}
            P = np.ascontiguousarray(np.asarray(pr["attrs"]["POSITION"], np.float32))
            at["POSITION"] = buf.add_acc(P, 5126, "VEC3", target=34962, minmax=True)
            _SUF = "COLOR_"
            for _k, _v in pr["attrs"].items():
                if _k == "POSITION" or _v is None:
                    continue
                _arr = np.ascontiguousarray(np.asarray(_v, np.float32))
                if _k.startswith("TEXCOORD"):
                    _t = "VEC2"
                elif _arr.ndim == 1 or _arr.shape[1] == 1:
                    _t = "SCALAR"
                elif _arr.shape[1] == 3:
                    _t = "VEC3"
                else:
                    _t = "VEC4"
                at[_k] = buf.add_acc(_arr, 5126, _t, target=34962)
            idx = np.asarray(pr["indices"], np.uint32).reshape(-1)
            at_i = buf.add_acc(idx, 5125, "SCALAR", target=34963)
            prim = {"attributes": at, "indices": at_i, "mode": 4}
            if pr.get("material") in mat_index:
                prim["material"] = mat_index[pr["material"]]
            if pr.get("extras"):
                prim["extras"] = pr["extras"]
            prims.append(prim)
        gl_meshes.append({"name": m.get("name", "mesh"), "primitives": prims})

    gl_nodes = []
    for n in nodes:
        node = {"name": n.get("name", "node")}
        if n.get("mesh") is not None:
            node["mesh"] = n["mesh"]
        if n.get("instances"):
            ts, rs, ss = [], [], []
            for M in n["instances"]:
                t, q, s = _decompose(M)
                ts.append(t); rs.append(q); ss.append(s)
            node["extensions"] = {_INSTANCE_EXT: {"attributes": {
                "TRANSLATION": buf.add_acc(np.asarray(ts, np.float32), 5126, "VEC3"),
                "ROTATION": buf.add_acc(np.asarray(rs, np.float32), 5126, "VEC4"),
                "SCALE": buf.add_acc(np.asarray(ss, np.float32), 5126, "VEC3"),
            }}}
        gl_nodes.append(node)

    doc = {
        "asset": {"version": "2.0", "generator": "plant-param-system glb writer",
                  **(asset_extra or {})},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(gl_nodes)))}],
        "nodes": gl_nodes,
        "meshes": gl_meshes,
        "materials": gl_materials,
        "accessors": buf.accessors,
        "bufferViews": buf.views,
        "buffers": [{"byteLength": len(buf.data)}],
        "extensionsUsed": [_INSTANCE_EXT],
    }
    if gl_images:
        doc["images"] = gl_images
        doc["textures"] = gl_textures
        doc["samplers"] = gl_samplers
    if extras:
        doc["extras"] = extras

    js = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    while len(js) % 4:
        js += b" "
    bn = bytes(buf.data)
    while len(bn) % 4:
        bn += b"\x00"
    total = 12 + 8 + len(js) + 8 + len(bn)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", GLB_MAGIC, 2, total))
        fh.write(struct.pack("<II", len(js), CHUNK_JSON))
        fh.write(js)
        fh.write(struct.pack("<II", len(bn), CHUNK_BIN))
        fh.write(bn)
    return {"bytes": total, "nodes": len(gl_nodes), "meshes": len(gl_meshes),
            "materials": len(gl_materials), "images": len(gl_images)}
