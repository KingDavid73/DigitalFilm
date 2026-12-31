"""Rebuild the Portra D65 table offline using the January 2025 Kodak E-4050 PDF.

Use NumPy 2.3.5, SciPy 1.16.3 and PyMuPDF 1.26.6. The wheel supplies data only.
python tools/build_portra_table.py colour_science-0.4.7-py3-none-any.whl e4050.pdf portra_d65.npy
"""
import argparse
import ast
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pymupdf
from scipy.linalg import qr
from scipy.optimize import nnls

WAVE = np.arange(380, 781, dtype=float)
RGB_TO_XYZ = np.array([[.6369580483, .1446169036, .1688809752],
                       [.2627002120, .6779980715, .0593017165],
                       [0., .0280726930, 1.0609850577]])


def dataset(wheel, module, name):
    tree = ast.parse(wheel.read(f'colour/colorimetry/datasets/{module}.py'))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, 'id', None) == name:
            return ast.literal_eval(node.value)
    raise ValueError(f'Cannot find {name} in the supplied wheel')


def sensitivity(pdf):
    # Page 4 plot bounds and path order depend on this edition.
    if sha256(pdf.read_bytes()).hexdigest() != '70b15171673c5d01505f58ace448995ad72acbe5e401d1966563a61ac0712838':
        raise ValueError('Expected the January 2025 E-4050 PDF referenced in PROCESS.md')
    with pymupdf.open(pdf) as doc:
        blue, red, green = [p for p in doc[3].get_drawings()
                            if p['width'] and 390 < p['rect'][1] < 400 and len(p['items']) > 4]
    channels = []
    t = np.linspace(0., 1., 257)[:, None]
    for path in (red, green, blue):
        points = []
        for cmd, a, b, c, d in path['items']:
            if cmd != 'c':
                raise ValueError('Expected a cubic Bézier curve')
            points.append((1-t)**3*np.array(a) + 3*(1-t)**2*t*np.array(b)
                          + 3*(1-t)*t**2*np.array(c) + t**3*np.array(d))
        x, y = np.concatenate(points).T
        wave = 250 + 500 * (x - 76.214) / (276.727 - 76.214)
        log_sens = (494.555 - y) * 4 / (494.555 - 343.059)
        channels.append(np.interp(WAVE, wave, 10.**log_sens, left=0, right=0))
    return np.array(channels)


def normalize(rows):
    return rows / rows.sum(axis=1, keepdims=True)


def build(wheel, pdf):
    with ZipFile(wheel) as data:
        obs = dataset(data, 'cmfs', 'DATA_CMFS_STANDARD_OBSERVER')['CIE 1931 2 Degree Standard Observer']
        d65 = dataset(data, 'illuminants/sds', 'DATA_ILLUMINANTS_CIE')['D65']
    sun = np.interp(WAVE, list(d65), list(d65.values()))
    observer = np.array([obs[w] for w in WAVE]).T
    rec2020 = normalize(np.linalg.solve(RGB_TO_XYZ, observer * sun))
    # Fit smooth nonnegative spectra to each chromaticity using a slope penalty.
    centers = np.arange(380, 781, 10)
    basis = normalize(np.exp(-.5 * ((WAVE[:, None] - centers) / 10.)**2))
    q, r = qr(np.vstack((rec2020 @ basis, .001 * np.diff(basis, axis=0))), mode='economic')
    film = normalize(sensitivity(pdf) * sun) @ basis
    n = 96
    table = np.zeros((n + 1, n + 1, 3))
    for i in range(n + 1):
        for j in range(n + 1 - i):
            rgb = np.array([i, j, n - i - j], float) / n
            coeff, _ = nnls(r, q[:3].T @ rgb, maxiter=1500)
            table[i, j] = film @ coeff
    # Extend one cell for bilinear interpolation at the triangle's boundary.
    for i in range(1, n + 1):
        j = n + 1 - i
        table[i, j] = table[i-1, j] + table[i, j-1] - table[i-1, j-1]
    table[n//3, n//3] = 1/3
    return table.transpose(2, 0, 1).astype('<f4', order='C')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('wheel', 'pdf', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.output.suffix != '.npy':
        parser.error('Output must be a .npy file')
    np.save(args.output, build(args.wheel, args.pdf), allow_pickle=False)
