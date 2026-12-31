"""Portra 400 development variants and optional daylight response."""
from dataclasses import replace
from functools import lru_cache
from math import log10
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates

from stocks import PORTRA

# (virtual exposure index, signed push/pull in stops). Both controls
# include the rating change so Exposure remains an independent edit.
DEVELOPMENT = {
    'normal': (400, 0),
    'under': (800, 0),
    'push': (800, 1),
    'over': (200, 0),
    'pull': (200, -1),
}

# Kodak E-190 (2003), p. 13. Difference between Push 1 and normal
# Status M curves on 400UC with the base shift removed, sampled at
# E-4050 knots. A proxy for modern Portra 400. Pull is extrapolated.
# log10 H, relative change of red, green, blue Status M densities.
# Numeric precision is for interpolation and does not indicate measurement error.
_PUSH = np.array([
    [-3.397, 0.00000, 0.00000, 0.00000],
    [-3.194, 0.00227, 0.00157, 0.00182],
    [-3.004, 0.00388, 0.00371, 0.00394],
    [-2.801, 0.01042, 0.00966, 0.00877],
    [-2.598, 0.02178, 0.01993, 0.01655],
    [-2.394, 0.03517, 0.04083, 0.03072],
    [-2.205, 0.04864, 0.06181, 0.04663],
    [-2.001, 0.06026, 0.08357, 0.05950],
    [-1.798, 0.08017, 0.11201, 0.07401],
    [-1.595, 0.10083, 0.13664, 0.09054],
    [-1.446, 0.10965, 0.14992, 0.10338],
    [-1.405, 0.11154, 0.15333, 0.10729],
    [-1.202, 0.12584, 0.17186, 0.12562],
    [-0.999, 0.15021, 0.19026, 0.14496],
    [-0.795, 0.16367, 0.20067, 0.16936],
    [-0.606, 0.16577, 0.21100, 0.18130],
    [-0.402, 0.16839, 0.22557, 0.19745],
    [-0.199, 0.17029, 0.25636, 0.23015],
    [ 0.004, 0.17621, 0.26783, 0.25404],
    [ 0.194, 0.17668, 0.26539, 0.27401],
    [ 0.397, 0.17820, 0.27351, 0.26985],
    [ 0.546, 0.18560, 0.28535, 0.25785],
])


@lru_cache(maxsize=len(DEVELOPMENT))
def portra_variant(mode):
    """Separate immutable profile per mode, with the scan anchored to gray."""
    if mode == 'normal':
        return PORTRA
    ei, stops = DEVELOPMENT[mode]
    reference = PORTRA.reference - log10(ei / 400)
    curves = PORTRA.curves
    if stops:
        curves = curves.copy()
        for c in range(1, 4):
            curves[:, c] += stops * np.interp(curves[:, 0], _PUSH[:, 0], _PUSH[:, c])
    return replace(PORTRA, reference=reference, curves=curves)


@lru_cache(maxsize=1)
def _daylight_table():
    # Precomputed from Kodak E-4050 spectral sensitivities. See PROCESS.md.
    return np.load(Path(__file__).with_name('portra_d65.npy'), allow_pickle=False)


def spectral_records(rgb):
    """Map linear Rec.2020 chromaticity to estimated Portra layer exposures."""
    table = _daylight_table()
    x = np.maximum(rgb, 0)
    total = x[..., 0] + x[..., 1] + x[..., 2]
    scale = (table.shape[1] - 1) / np.maximum(total, 1e-30)
    uv = np.stack([x[..., 0] * scale, x[..., 1] * scale])
    out = np.empty_like(x, order='C')
    for c, plane in enumerate(table):
        map_coordinates(plane, uv, order=1, mode='nearest', prefilter=False, output=out[..., c])
    out *= total[..., None]
    return out
