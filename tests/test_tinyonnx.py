"""Checks the numpy ONNX engine's building blocks against straightforward references."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from bugsy import tinyonnx  # noqa: E402


def naive_conv(x, w, b, stride, pad):
    x = np.pad(x, ((0, 0), (0, 0), (pad, pad), (pad, pad)))
    n, c, h, wd = x.shape
    o, _, k, _ = w.shape
    oh, ow = (h - k) // stride + 1, (wd - k) // stride + 1
    out = np.zeros((n, o, oh, ow), np.float32)
    for i in range(oh):
        for j in range(ow):
            patch = x[:, :, i * stride:i * stride + k, j * stride:j * stride + k]
            out[:, :, i, j] = np.einsum("nckl,ockl->no", patch, w)
    return out + b.reshape(1, -1, 1, 1)


class TinyOnnxTests(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(0)

    def test_conv_3x3_and_patch(self):
        x = self.rng.standard_normal((1, 3, 12, 12)).astype(np.float32)
        for k, s, p in ((3, 1, 1), (3, 2, 1), (4, 4, 0)):
            w = self.rng.standard_normal((5, 3, k, k)).astype(np.float32)
            b = self.rng.standard_normal(5).astype(np.float32)
            got = tinyonnx._conv(x, w, b, strides=(s, s), pads=(p, p, p, p))
            np.testing.assert_allclose(got, naive_conv(x, w, b, s, p), rtol=1e-4, atol=1e-4)

    def test_conv_transpose_inverts_layout(self):
        x = self.rng.standard_normal((1, 2, 3, 3)).astype(np.float32)
        w = self.rng.standard_normal((2, 4, 2, 2)).astype(np.float32)
        got = tinyonnx._conv_transpose(x, w, None, strides=(2, 2))
        self.assertEqual(got.shape, (1, 4, 6, 6))
        np.testing.assert_allclose(got[0, :, 2, 3], np.einsum("c,co->o", x[0, :, 1, 1], w[:, :, 0, 1]),
                                   rtol=1e-5)

    def test_resize_align_corners(self):
        x = np.array([[[[0.0, 10.0]]]], np.float32)
        got = tinyonnx._resize(x, sizes=np.array([1, 1, 1, 5]), mode="linear",
                               coordinate_transformation_mode="align_corners")
        np.testing.assert_allclose(got.ravel(), [0, 2.5, 5, 7.5, 10])

    def test_erf_and_layernorm(self):
        import math
        xs = np.linspace(-3, 3, 13).astype(np.float32)
        np.testing.assert_allclose(tinyonnx._erf(xs), [math.erf(v) for v in xs], atol=2e-6)
        x = self.rng.standard_normal((2, 7)).astype(np.float32)
        y = tinyonnx._layer_norm(x, np.ones(7, np.float32), np.zeros(7, np.float32), epsilon=1e-6)
        np.testing.assert_allclose(y.mean(-1), 0, atol=1e-5)
        np.testing.assert_allclose(y.std(-1), 1, atol=1e-3)

    def test_slice_and_reshape(self):
        x = np.arange(24).reshape(2, 3, 4)
        np.testing.assert_array_equal(tinyonnx._slice(x, [1], [9223372036854775807], [2]), x[:, :, 1:])
        np.testing.assert_array_equal(tinyonnx._slice(x, [-2], [-1], [1]), x[:, -2:-1])
        self.assertEqual(tinyonnx._reshape(x, np.array([0, -1])).shape, (2, 12))


if __name__ == "__main__":
    unittest.main()
