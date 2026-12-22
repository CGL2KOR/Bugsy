"""Convert the Depth Anything V2 ONNX file into Bugsy's numpy format (.npz).

Run once on any machine that has `onnx` installed:
    python tools/convert_depth_model.py depth_anything_v2_vits.onnx models/depth_anything_v2_vits.npz

The result holds the weights (float16) and a flat list of graph steps that
bugsy/tinyonnx.py runs with numpy alone, so Bugsy needs no onnxruntime.
"""
import json
import sys

import numpy as np
import onnx
from onnx import helper, inliner, numpy_helper


def attr_value(a):
    v = helper.get_attribute_value(a)
    if isinstance(v, bytes):
        return v.decode()
    if isinstance(v, (list, tuple)):
        return [x.decode() if isinstance(x, bytes) else x for x in v]
    return v


def convert(src, dst):
    model = inliner.inline_local_functions(onnx.load(src))
    g = model.graph
    arrays = {}
    for t in g.initializer:
        a = numpy_helper.to_array(t)
        arrays["w::" + t.name] = a.astype(np.float16) if a.dtype == np.float32 else a
    nodes = []
    for i, n in enumerate(g.node):
        attrs = {}
        for a in n.attribute:
            if a.name == "value" and n.op_type == "Constant":
                key = f"c::{i}"
                arr = numpy_helper.to_array(a.t)
                arrays[key] = arr
                attrs["ref"] = key
            else:
                attrs[a.name] = attr_value(a)
        nodes.append({"op": n.op_type, "in": list(n.input), "out": list(n.output), "attrs": attrs})
    graph = {"inputs": [i.name for i in g.input if not i.name.startswith("w::")],
             "outputs": [o.name for o in g.output],
             "weights": [t.name for t in g.initializer],
             "nodes": nodes}
    arrays["__graph__"] = np.frombuffer(json.dumps(graph).encode(), dtype=np.uint8)
    np.savez_compressed(dst, **arrays)
    print(f"wrote {dst}: {len(nodes)} steps, {len(g.initializer)} weights")


if __name__ == "__main__":
    convert(sys.argv[1], sys.argv[2])
