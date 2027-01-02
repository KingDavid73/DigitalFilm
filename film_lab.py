"""Stock-aware lab processing, grainless strip metering and printer lights."""
from math import log10, log2

import numpy as np


_LAB_RANGES = {
    'lab_compensation': (75, 0, 100),
    'lab_balance': (35, 0, 100),
    'lab_red': (0, -25, 25),
    'lab_green': (0, -25, 25),
    'lab_blue': (0, -25, 25),
    'lab_process': (0, -2, 2),
}


def lab_settings(data):
    """Validate stored controls before resolving the group's bypass."""
    enabled = data.get('lab_on', True)
    if type(enabled) is not bool:
        raise ValueError('Choose whether to apply film lab settings.')
    mode = data.get('lab_mode', 'off')
    if mode not in ('off', 'auto', 'locked'):
        raise ValueError('Choose manual, automatic or locked lab correction.')
    lock = data.get('lab_lock', ())
    if (not isinstance(lock, (tuple, list)) or len(lock) not in (0, 3)
            or (mode == 'locked' and not lock)
            or any(type(v) not in (int, float) or not -4 <= v <= 4 for v in lock)):
        raise ValueError('Lock a measured correction from one photo before using it for a roll.')
    result = dict(lab_mode=mode if enabled else 'off',
                  lab_lock=tuple(float(v) for v in lock) if enabled and mode == 'locked' else ())
    ei = data.get('lab_ei', 0.)
    if (type(ei) not in (float, int) or not -2. <= ei <= 2.
            or abs(10 * ei - round(10 * ei)) > 1e-6):
        raise ValueError('Set film exposure between -2 and +2 EV in tenths of a stop.')
    result['lab_ei'] = round(float(ei), 1) if enabled else 0.
    for name, (default, low, high) in _LAB_RANGES.items():
        v = data.get(name, default)
        if type(v) not in (int, float) or not low <= v <= high or int(v) != v:
            raise ValueError(f'{name} must be a whole number from {low} to {high}.')
        result[name] = int(v) if enabled else default
    return result


def meter_strip(pixels):
    """Sample the full crop on a fixed grid without resizing a 51 MP negative."""
    h, w, c = pixels.shape
    if max(h, w) <= 320:
        return pixels.astype('f')

    def axis(length):
        cells = max(1, round(length * (320. / max(h, w))))
        count = min(4, length // cells)
        n = cells * count
        indices = (2 * np.arange(n) + 1) * length // (2 * n)
        return indices, cells, count

    x, nx, sx = axis(w)
    y, ny, sy = axis(h)
    # Average up to 16 samples per cell in linear light. Metering never
    # reads a preview buffer or depends on which export was requested first.
    grid = pixels[y[:, None], x].reshape(ny, sy, nx, sx, c)
    return grid.mean(axis=(1, 3), dtype='f')


def process_exposure(log_h, stock, process):
    """Approximate changing development time with the selected stock installed."""
    # In log-exposure space, a one-stop push buys about 2/3 stop at gray
    # and less than 1/8 stop in deep shadows. The offset changes the slope
    # too. At pull -2 the minimum derivative is 1-2*.17/.8 = .575.
    relative = (log_h - np.asarray(stock.reference, 'f')) * 1.25
    np.tanh(relative, out=relative)
    log_h += process * (.20 + .17 * relative)


def _density_per_stop(stock, slopes):
    # Image-side record convention. A slide's transmission falls as its
    # density rises. A negative is first inverted by the scanner/enlarger.
    scale = 1. / log2(.18) if stock.reversal else log10(2.) / stock.contrast
    return np.asarray(slopes, 'f') * np.float32(scale)


def meter_densities(layers, stock, slopes, settings):
    """Return the common exposure and chromatic offsets as three RGB stops."""
    stops = _density_per_stop(stock, slopes)
    sample = np.stack([(layer - gray) / unit for layer, gray, unit
                       in zip(layers, stock.gray, stops)], axis=-1).reshape(-1, len(layers))
    if settings.stock == 'switchazure':
        sample = sample[:, ::-1]
    # Log averaging in record space prevents a few very bright lamps from
    # controlling a complete print. Trim the outer deciles to avoid the
    # extremes of the stock curve and keep the correction within two stops.
    mono = len(layers) == 1
    value = sample[:, 0] if mono else sample @ np.array([.25, .50, .25], dtype='f')
    lo, mid, hi = np.percentile(value, (10, 50, 90))
    center = .5 * (mid + np.clip(value, lo, hi).mean(dtype='d'))
    exposure = float(np.clip(-center, -2., 2.))
    if mono:
        return (exposure,) * 3
    # Neutral-patch confidence falls off in saturated colors and at the
    # toe and shoulder. Regularization limits corrections for single-hue
    # scenes. A common scale preserves the direction of a measured cast.
    residual = sample - value[:, None]
    chroma = np.mean(residual * residual, axis=1)
    weight = 1. / ((1. + 2.5 * chroma)**2 * (1. + (.4 * value)**4))
    shift = -(weight[:, None] * residual).sum(axis=0, dtype='d')
    shift /= weight.sum(dtype='d') + .08 * len(sample)
    shift /= max(1., float(np.abs(shift).max()))
    return tuple(float(v) for v in exposure + shift)


def printer_offsets(stock, slopes, settings, lock):
    """Shift the virtual printer's density reference after grain formation."""
    if not (settings.lab_red or settings.lab_green or settings.lab_blue or
            (lock and (settings.lab_compensation or settings.lab_balance))):
        return None
    manual = np.array([settings.lab_red, settings.lab_green, settings.lab_blue]) / 12.
    mono = len(slopes) == 1
    ev = np.array([manual.mean()]) if mono else manual
    if lock:
        value = .25 * (lock[0] + lock[2]) + .5 * lock[1]
        ev += value * (.01 * settings.lab_compensation)
        if not mono:
            ev += (np.asarray(lock) - value) * (.01 * settings.lab_balance)
    if settings.stock == 'switchazure':
        ev = ev[::-1]
    if not ev.any():
        return None
    return ev.astype('f') * _density_per_stop(stock, slopes)
