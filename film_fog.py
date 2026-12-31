"""Procedural light leaks, a fogged leader and an unexposed roll end.

Distances are measured on the complete, cropped picture. Only the affected
part of the current band is evaluated. No full-frame masks or images are kept.
"""
import numpy as np


def _edge(rgb, side, x0, y0, width, height, extent):
    """Turn the chosen edge to the left. The returned pixels are a writable view."""
    if side in ('top', 'bottom'):
        rgb = rgb.swapaxes(0, 1)
        x0, y0, width, height = y0, x0, height, width
    if side in ('right', 'bottom'):
        rgb = rgb[:, ::-1]
        x0 = width - x0 - rgb.shape[1]
    count = min(rgb.shape[1], int(np.ceil(width * extent)) - x0)
    if count <= 0:
        return None
    x = (np.arange(x0, x0 + count, dtype='f') + .5) / width
    y = (np.arange(y0, y0 + rgb.shape[0], dtype='f') + .5) / height
    return rgb[:, :count], x, y[:, None]


def _wobble(rng, y, cells):
    """Smooth random values along the edge, reproducible at any scale."""
    knots = rng.uniform(-1., 1., cells + 1).astype('f')
    pos = y * cells
    i = pos.astype(np.int32)
    t = pos - i.astype('f')
    return knots[i] + (knots[i + 1] - knots[i]) * t*t*(3. - 2.*t)


def _bell(t):
    return np.exp(-t*t)


def _expose(channel, dose):
    """Saturating exposure in linear light, preserving existing white."""
    np.negative(dose, out=dose)
    np.expm1(dose, out=dose)
    channel -= np.maximum(1. - channel, 0.) * dose


# Relative channel exposure of scattered light, a soft streak and its core.
# The violet and cyan streaks of Prism separate as they spread into the frame.
_PALETTES = {
    'amber': ((1., .095, .025), (1.55, .51, .06), (1.7, 1.18, .34)),
    'ruby':  ((.89, .005, .039), (1.54, .046, .025), (1.59, .35, .072)),
    'prism': ((.26, .025, .83), (.08, .68, 1.44), (1.5, .22, 1.29)),
}


def _leak(edge, settings, seed, mono):
    rgb, x, y = edge
    rng = np.random.default_rng([seed, int(settings.leak_seed), 0xF17E])
    x = x / (settings.leak_width * .01)

    # Light coming through a gap in the back varies along the seal. A
    # broad wash and a narrower reflected line share its slight curvature.
    peak = rng.uniform(.05, .95)
    hot = _bell((y - peak) / rng.uniform(.22, .47))
    bounce = _bell((y - (1. - peak)) / rng.uniform(.16, .32))
    center = (rng.uniform(.045, .40) + rng.uniform(-.13, .13) * (y - .5)
              + .062 * _wobble(rng, y, 3) + .004 * _wobble(rng, y, 15))
    spread = rng.uniform(.095, .18) + .05 * hot + .018 * _wobble(rng, y, 5)
    energy = (.32 + .84 * hot + .23 * bounce) * (1. + .08 * _wobble(rng, y, 9))
    # Fade the far tail smoothly to zero at the requested extent.
    gain = settings.leak_amount * .01
    taper = np.clip((1. - x) / .31, 0., 1.)
    energy = energy * (gain * taper*taper * (3. - 2.*taper))
    veil = _bell((x - .46 * center) / (.28 + .20 * hot + .07 * bounce))
    veil *= energy
    streak = _bell((x - center) / spread)
    streak *= energy
    shift = .21 + .09 * bounce if settings.leak_style == 'prism' else -.18 * spread
    core = _bell((x - center - shift) / (spread * (.26 + .18 * hot)))
    core *= energy * (.11 + 1.38 * hot + .22 * bounce)

    colors = _PALETTES[settings.leak_style]
    for c in range(3):
        a, b, d = (.34, .72, .89) if mono else (color[c] for color in colors)
        _expose(rgb[..., c], veil * a + streak * b + core * d)


def _roll_end(edge, settings, seed, mono, blank):
    rgb, x, y = edge
    rng = np.random.default_rng([seed, 0xB07E])
    # Keep the requested cut centred even with a slightly crooked gate.
    boundary = (settings.roll_cut * .01 + rng.uniform(-.013, .013) * (y - .5)
                + .0017 * _wobble(rng, y, 11) + .00086 * _wobble(rng, y, 61)
                + .0005 * _wobble(rng, y, 267) + .00023 * _wobble(rng, y, 1241))
    # The unexposed base prints near black. Both finishes have the same
    # opaque region and soft gate edge, only the leader scatters light.
    if blank:
        base = (.004,) * 3 if mono else (.005, .0038, .003)
    else:
        base = (.936,) * 3 if mono else (.957, .938, .902)
    stop = int(np.searchsorted(x, boundary.min()))
    rgb[:, :stop] = base
    if stop == x.size:
        return
    rgb = rgb[:, stop:]
    depth = np.maximum(x[stop:] - boundary, 0.)
    spread = 1. + .28 * _wobble(rng, y, 4) + .16 * _wobble(rng, y, 28)
    distance = depth / spread
    # Long red scatter into the live picture, short yellow-white transition.
    # The very faint outer tail is tapered so an edge band can end cleanly.
    if not blank:
        tail = np.clip((.071 - depth) / .023, 0., 1.)
        dyes = ((2.6, .0045),) * 3 if mono else ((3.2, .009), (2.7, .0029), (1.7, .0014))
        for c, (amount, length) in enumerate(dyes):
            _expose(rgb[..., c], np.exp(-distance / length) * (amount * tail))
    fade = np.minimum(1., distance / .004)
    fade = fade*fade * (3. - 2.*fade)
    for c in range(3):
        channel = rgb[..., c]
        channel *= fade
        channel += base[c] * (1. - fade)


def apply_fog(rgb, settings, x0, y0, width, height, seed, mono=False):
    """Apply optional fog in-place to a display-linear RGB band at (x0, y0)."""
    if settings.leak_style != 'off' and settings.leak_amount:
        edge = _edge(rgb, settings.leak_side, x0, y0, width, height,
                     settings.leak_width * .01)
        if edge is not None:
            _leak(edge, settings, int(seed), mono)
    if settings.roll_side != 'off':
        blank = getattr(settings, 'roll_finish', 'burn') == 'blank'
        # Include the maximum gate wobble plus either penumbra or light bleed.
        extent = settings.roll_cut * .01 + (.016 if blank else .081)
        edge = _edge(rgb, settings.roll_side, x0, y0, width, height, extent)
        if edge is not None:
            _roll_end(edge, settings, int(seed), mono, blank)
