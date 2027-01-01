"""Estimate visible color film exposure and interimage inhibition.

Small cached tables shared by CPU and OpenCL. See PROCESS.md for limits.
"""
from functools import lru_cache

import numpy as np
from scipy.ndimage import map_coordinates

from corrections import BRADFORD, REC2020_TO_XYZ
from development import spectral_records
from spectral_data import ILLUMINANTS, OBSERVER, SENSITIVITY
from stocks import COLOR_RESPONSE

LIGHTS = {'original': 'Original', 'daylight': 'Daylight D65', 'shade': 'Shade D75',
          'tungsten': 'Tungsten A', 'fluorescent': 'Fluorescent FL11', 'led': 'LED-B3'}


def response_settings(data):
    light = data.get('spectral_light', 'original')
    if not isinstance(light, str) or light not in LIGHTS:
        raise ValueError('Choose an available spectral light.')
    if type(data.get('response_on', True)) is not bool:
        raise ValueError('Choose whether to use film color.')
    values = {'spectral_light': light}
    for key, default, maximum in (('chemistry', 0, 200), ('spectral_amount', 100, 100)):
        v = data.get(key, default)
        if type(v) not in (int, float) or not 0 <= v <= maximum or int(v) != v:
            raise ValueError(f'{key} must be a whole percentage from 0 to {maximum}.')
        values[key] = int(v)
    if not data.get('response_on', True):
        values.update(chemistry=0, spectral_light='original')
    return values


def uses_light(settings):
    return (settings.spectral_light != 'original' and settings.spectral_amount > 0
            and settings.stock in COLOR_RESPONSE)


# Chromaticity is independent of intensity. A multiple of three keeps a
# perfectly neutral sample on the grid. Wavelengths run from 400 to 700 nm.
_GRID = 96
_WAVE = np.arange(400, 701, 5)
_BASIS = np.exp(-.5 * ((_WAVE[:, None] - _WAVE[None, ::3]) / 14.)**2)
_BASIS /= _BASIS.sum(axis=1, keepdims=True)


@lru_cache(maxsize=5)
def _reflectance(light):
    """Fit smooth, nonnegative relative reflectances for white-balanced RGB.

    Bradford-adapt the observer to the selected illuminant, retaining the
    camera white balance. Fit one set of coefficients per chromaticity.
    Relative spectra need no upper bound as exposure is factored out.
    """
    lamp = np.asarray(ILLUMINANTS[light])
    observer = OBSERVER * lamp
    observer /= observer[1].sum()
    source = observer.sum(axis=1)
    target = REC2020_TO_XYZ.sum(axis=1)
    adaptation = np.linalg.solve(BRADFORD, ((BRADFORD @ target) / (BRADFORD @ source))[:, None] * BRADFORD)
    matrix = np.linalg.solve(REC2020_TO_XYZ, adaptation @ observer @ _BASIS)
    r, g = np.indices((_GRID+1, _GRID+1)).reshape(2, -1) / _GRID
    rgb = np.maximum(np.column_stack((r, g, 1-r-g)), 0.)
    rgb /= rgb.sum(axis=1, keepdims=True)

    # Least squares with a first-difference penalty and projected, accelerated
    # gradient steps at the gamut boundary. Flat coefficients give neutral gray.
    diff = np.diff(np.eye(matrix.shape[1]), axis=0)
    gram = matrix.T @ matrix + .0004 * diff.T @ diff
    step = 1. / np.linalg.eigvalsh(gram)[-1]
    rhs = rgb @ matrix
    current = np.maximum(rhs @ np.linalg.inv(gram), 0.)
    trial = current
    for i in range(48):
        nxt = np.maximum(trial + step * (rhs - trial @ gram), 0.)
        trial = nxt + (i / (i+3.)) * (nxt - current)
        current = nxt
    return current


@lru_cache(maxsize=35)
def _spectral_table(key, light):
    log_s = np.array([np.interp(_WAVE, _WAVE[::2], row) for row in SENSITIVITY[key]])
    weights = (10.**log_s * ILLUMINANTS[light]) @ _BASIS
    weights /= weights.sum(axis=1, keepdims=True)
    result = (weights @ _reflectance(light).T).reshape(3, _GRID+1, _GRID+1)
    return result.astype('f')


def spectral_exposure(rgb, stock, settings):
    """Integrate film records via the table, then mix exposures before optics."""
    table = _spectral_table(settings.stock, settings.spectral_light)
    x = np.maximum(rgb, 0.)
    total = x.sum(axis=2)
    uv = np.moveaxis(x[..., :2], -1, 0) * (_GRID / np.maximum(total, 1e-30))
    # Retain the stock's own neutral rendering (including the 800T balance).
    gains = stock.sensitivity.sum(axis=1)
    out = np.empty_like(x, order='C')
    for c, plane in enumerate(table):
        map_coordinates(plane, uv, order=1, mode='nearest', prefilter=False, output=out[..., c])
        out[..., c] *= total * gains[c]
    if settings.spectral_amount == 100:
        return out
    original = (spectral_records(rgb) if settings.spectral and settings.stock == 'portra400'
                else rgb @ stock.sensitivity.T)
    return original + (out - original) * (settings.spectral_amount * .01)


# Effective log H change for complete donor development. Each pair is the
# relative contribution from the next and previous records in R,G,B order.
# These are tunable estimates, not published coupler or diffusion constants.
_INHIBITION = {
    'portra400':      ((.30, .12), (.20, .16), (.09, .27)),
    'gold200':        ((.29, .13), (.22, .20), (.12, .30)),
    'pro400h':        ((.24, .12), (.16, .15), (.08, .22)),
    'ektar100':       ((.34, .16), (.24, .19), (.11, .31)),
    'ektachrome100':  ((.16, .07), (.11, .09), (.06, .15)),
    'velvia50':       ((.18, .09), (.13, .11), (.06, .16)),
    'cinestill800t':  ((.29, .15), (.21, .16), (.12, .29)),
}


def couple_records(log_h, stock, settings):
    """Estimate development inhibition relative to the neutral sensitometry.

    For each receiver compare the two donors' development with what those
    same donors would have produced in a neutral exposure of this brightness.
    The published neutral curves already include any common inhibition.
    Shift effective exposure before the final curve lookup, edge response and
    grain. All donors are evaluated before writing to any receiver.
    """
    # Reversal densities run in the opposite direction to first development.
    low, high = stock.curves[0, 0], stock.curves[-1, 0]
    table = stock.density_table
    progress = (table - table[:, :1]) / (table[:, -1:] - table[:, :1])
    np.clip(progress, 0., 1., out=progress)
    bias = np.log10(stock.sensitivity.sum(axis=1))
    scale = np.float32((table.shape[1] - 1) / (high - low))
    positions = [(log_h[..., i] - low) * scale for i in range(3)]

    def sample(row, x):
        return map_coordinates(row, (x,), order=1, mode='nearest', prefilter=False)

    donors = [sample(row, x) for row, x in zip(progress, positions)]
    strength = settings.chemistry * .01
    for i, (u, v) in enumerate(_INHIBITION[settings.stock]):
        j, k = (i+1) % 3, (i+2) % 3
        x = positions[i]
        a = sample(progress[j], x + (bias[j] - bias[i]) * scale)
        b = sample(progress[k], x + (bias[k] - bias[i]) * scale)
        shift = u * (a - donors[j]) + v * (b - donors[k])
        # Smoothly limit extreme exposure separations. No change to the
        # neutral axis, no jump at zero and no dependence on band boundaries.
        log_h[..., i] += strength * shift / (1. + 3. * np.abs(shift))
