"""A tiny ONNX runner in pure numpy, just big enough for Depth Anything V2.

Bugsy uses it when onnxruntime is not installed (for example on Python versions
that onnxruntime does not support yet). The model comes pre-converted by
tools/convert_depth_model.py into an .npz: weights + a flat list of steps.
"""
import json
import math

import numpy as np

F32 = np.float32


# ---------------------------------------------------------------------------
# operations
# ---------------------------------------------------------------------------
def _erf(x):
    # Abramowitz & Stegun 7.1.26, max error 1.5e-7: plenty for GELU
    s = np.sign(x)
    a = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * a)
    y = 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t
               + 0.254829592) * t * np.exp(-a * a)
    return (s * y).astype(x.dtype)


def _conv(x, w, b=None, strides=(1, 1), pads=(0, 0, 0, 0), dilations=(1, 1), group=1, **_):
    if group != 1:
        raise NotImplementedError("grouped convolution")
    n, c, h, wd = x.shape
    o, _, kh, kw = w.shape
    sh, sw = strides
    dh, dw = dilations
    x = np.pad(x, ((0, 0), (0, 0), (pads[0], pads[2]), (pads[1], pads[3])))
    oh = (x.shape[2] - dh * (kh - 1) - 1) // sh + 1
    ow = (x.shape[3] - dw * (kw - 1) - 1) // sw + 1
    if kh == sh and kw == sw and dh == dw == 1:          # patch embedding: no overlap
        xs = x[:, :, :oh * sh, :ow * sw].reshape(n, c, oh, kh, ow, kw)
        out = np.einsum("ncikjl,ockl->noij", xs, w, optimize=True)
    else:
        out = np.zeros((n, o, oh, ow), F32)
        for i in range(kh):
            for j in range(kw):
                xs = x[:, :, i * dh: i * dh + sh * (oh - 1) + 1: sh,
                       j * dw: j * dw + sw * (ow - 1) + 1: sw]
                out += np.einsum("ncij,oc->noij", xs, w[:, :, i, j], optimize=True)
    if b is not None:
        out += b.reshape(1, -1, 1, 1)
    return out


def _conv_transpose(x, w, b=None, strides=(1, 1), pads=(0, 0, 0, 0), group=1,
                    output_padding=(0, 0), **_):
    if group != 1 or any(pads) or any(output_padding):
        raise NotImplementedError("conv transpose variant")
    n, c, h, wd = x.shape
    _, o, kh, kw = w.shape
    sh, sw = strides
    out = np.zeros((n, o, (h - 1) * sh + kh, (wd - 1) * sw + kw), F32)
    for i in range(kh):
        for j in range(kw):
            out[:, :, i: i + sh * (h - 1) + 1: sh, j: j + sw * (wd - 1) + 1: sw] += \
                np.einsum("ncij,co->noij", x, w[:, :, i, j], optimize=True)
    if b is not None:
        out += b.reshape(1, -1, 1, 1)
    return out


def _linear_axis(x, axis, out_len, align_corners):
    n = x.shape[axis]
    if out_len == n:
        return x
    if align_corners:
        src = np.zeros(out_len) if out_len == 1 else np.arange(out_len) * ((n - 1) / (out_len - 1))
    else:
        src = np.clip((np.arange(out_len) + 0.5) * (n / out_len) - 0.5, 0, n - 1)
    i0 = np.floor(src).astype(np.int64)
    i1 = np.minimum(i0 + 1, n - 1)
    f = (src - i0).astype(F32)
    shape = [1] * x.ndim
    shape[axis] = out_len
    f = f.reshape(shape)
    return np.take(x, i0, axis=axis) * (1 - f) + np.take(x, i1, axis=axis) * f


def _resize(x, roi=None, scales=None, sizes=None, mode="nearest",
            coordinate_transformation_mode="half_pixel", **_):
    if sizes is not None and len(sizes):
        out = [int(s) for s in sizes]
    else:
        out = [int(math.floor(d * s)) for d, s in zip(x.shape, scales)]
    if mode == "linear":
        ac = coordinate_transformation_mode == "align_corners"
        for axis in range(x.ndim):
            if out[axis] != x.shape[axis]:
                x = _linear_axis(x, axis, out[axis], ac)
        return x.astype(F32)
    for axis in range(x.ndim):                          # nearest, floor
        if out[axis] != x.shape[axis]:
            idx = np.minimum(np.floor(np.arange(out[axis]) * x.shape[axis] / out[axis]).astype(np.int64),
                             x.shape[axis] - 1)
            x = np.take(x, idx, axis=axis)
    return x


def _slice(x, starts, ends, axes=None, steps=None):
    axes = list(range(len(starts))) if axes is None else [int(a) for a in axes]
    steps = [1] * len(starts) if steps is None else [int(s) for s in steps]
    sl = [slice(None)] * x.ndim
    for s, e, a, st in zip(starts, ends, axes, steps):
        a = a % x.ndim
        dim = x.shape[a]
        s, e = int(s), int(e)
        s = max(0, min(dim, s + dim if s < 0 else s))
        e = max(-1, min(dim, e + dim if e < 0 else e)) if st < 0 else max(0, min(dim, e + dim if e < 0 else e))
        sl[a] = slice(s, e if e >= 0 else None, st)
    return x[tuple(sl)]


def _reshape(x, shape, allowzero=0):
    shape = [int(s) for s in shape]
    if not allowzero:
        shape = [x.shape[i] if s == 0 else s for i, s in enumerate(shape)]
    return x.reshape(shape)


def _layer_norm(x, scale, bias=None, axis=-1, epsilon=1e-5, **_):
    axes = tuple(range(axis % x.ndim, x.ndim))
    mean = x.mean(axis=axes, keepdims=True)
    var = ((x - mean) ** 2).mean(axis=axes, keepdims=True)
    y = (x - mean) / np.sqrt(var + epsilon) * scale
    return y + bias if bias is not None else y


def _softmax(x, axis=-1):
    e = np.exp(x - x.max(axis=axis, keepdims=True))
    return e / e.sum(axis=axis, keepdims=True)


def _gemm(a, b, c=None, alpha=1.0, beta=1.0, transA=0, transB=0):
    a = a.T if transA else a
    b = b.T if transB else b
    y = alpha * (a @ b)
    return y + beta * c if c is not None else y


_ONNX_DTYPES = {1: np.float32, 6: np.int32, 7: np.int64, 9: np.bool_, 10: np.float16, 11: np.float64}


def _constant(attrs, consts):
    if "ref" in attrs:
        return consts[attrs["ref"]]
    for key, dtype in (("value_float", F32), ("value_floats", F32),
                       ("value_int", np.int64), ("value_ints", np.int64)):
        if key in attrs:
            return np.array(attrs[key], dtype=dtype)
    raise NotImplementedError(f"Constant {attrs}")


OPS = {
    "Abs": lambda x: np.abs(x),
    "Add": lambda a, b: a + b,
    "Sub": lambda a, b: a - b,
    "Mul": lambda a, b: a * b,
    "Div": lambda a, b: (a // b) if np.issubdtype(a.dtype, np.integer) and np.issubdtype(b.dtype, np.integer) else a / b,
    "Erf": _erf,
    "Relu": lambda x: np.maximum(x, 0),
    "Sqrt": np.sqrt,
    "Identity": lambda x: x,
    "MatMul": lambda a, b: np.matmul(a, b),
    "Gemm": _gemm,
    "Concat": lambda *xs, axis: np.concatenate([np.asarray(x) for x in xs], axis=axis),
    "Gather": lambda x, idx, axis=0: np.take(x, idx.astype(np.int64), axis=axis),
    "Expand": lambda x, shape: np.broadcast_to(x, np.broadcast_shapes(x.shape, tuple(int(s) for s in shape))),
    "Transpose": lambda x, perm=None: np.transpose(x, perm),
    "Reshape": _reshape,
    "Slice": _slice,
    "Softmax": _softmax,
    "LayerNormalization": _layer_norm,
    "Conv": _conv,
    "ConvTranspose": _conv_transpose,
    "Resize": _resize,
    "Cast": lambda x, to: np.asarray(x).astype(_ONNX_DTYPES[to]),
    "CastLike": lambda x, like: np.asarray(x).astype(like.dtype),
}


class Model:
    def __init__(self, path):
        data = np.load(path, allow_pickle=False)
        graph = json.loads(bytes(data["__graph__"]).decode())
        self.inputs, self.outputs = graph["inputs"], graph["outputs"]
        self.nodes = graph["nodes"]
        self.weights = {}
        for name in graph["weights"]:
            a = data["w::" + name]
            self.weights[name] = a.astype(F32) if a.dtype == np.float16 else a
        self.consts = {k: data[k] for k in data.files if k.startswith("c::")}
        # free each intermediate after its last use, to keep memory low
        last = {}
        for i, n in enumerate(self.nodes):
            for name in n["in"]:
                last[name] = i
        self.free_after = {}
        for name, i in last.items():
            if name not in self.weights and name not in self.outputs:
                self.free_after.setdefault(i, []).append(name)

    def run(self, feeds):
        env = dict(self.weights)
        env.update(feeds)
        for i, n in enumerate(self.nodes):
            op, attrs = n["op"], n["attrs"]
            if op == "Constant":
                result = _constant(attrs, self.consts)
            elif op == "Shape":
                shape = np.array(env[n["in"][0]].shape, dtype=np.int64)
                result = shape[attrs.get("start", 0): attrs.get("end", len(shape))]
            else:
                args = [env[name] if name else None for name in n["in"]]
                fn = OPS.get(op)
                if fn is None:
                    raise NotImplementedError(f"ONNX op {op}")
                if op == "Resize":
                    names = ("roi", "scales", "sizes")
                    kw = {k: v for k, v in zip(names, args[1:]) if v is not None}
                    result = _resize(args[0], **kw, **attrs)
                elif op in ("Conv", "ConvTranspose"):
                    result = fn(*args[:3], **attrs)
                else:
                    result = fn(*args, **attrs)
            out = n["out"]
            if isinstance(result, tuple):
                for name, val in zip(out, result):
                    if name:
                        env[name] = val
            else:
                env[out[0]] = result          # extra optional outputs (e.g. LayerNorm mean) unused
            for name in self.free_after.get(i, ()):
                env.pop(name, None)
        return [env[o] for o in self.outputs]
