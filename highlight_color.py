"""A color-dependent output shoulder for extended linear RGB highlights."""
import numpy as np

from stocks import STOCKS


def retain_highlights(rgb, settings, to_output=None):
    """Round bright chromatic peaks without clipping the channels independently.

    Input and output are linear sRGB. Measure headroom using the actual export
    primaries. The additive offset is neutral in both D65 sRGB and adapted D50
    ROMM RGB, so we can apply the same affine map to the input, without an
    inverse matrix or a round trip through display encoding.
    """
    if not settings.highlight_color:
        return rgb

    # Creative knees in destination-linear units. Negatives start sooner
    # than slides. Blend from the clean knee at partial film strength.
    stock = STOCKS[settings.stock]
    knee = .62 + min(1., settings.strength) * (.06 if stock.reversal else -.04)
    pixels = rgb if to_output is None else rgb @ to_output.T
    r, g, b = np.moveaxis(pixels, -1, 0)
    peak = np.maximum(np.maximum(r, g), b)
    low = np.minimum(np.minimum(r, g), b)
    # Suppress casts in pale reflections and grain around neutral white.
    mask = (peak > knee) & (low < .96 * peak)
    if not np.any(mask):
        return rgb

    p = peak[mask]
    chroma = (p - low[mask]) / p
    gate = np.clip((chroma - .04) / .31, 0., 1.)
    amount = gate * gate * (3. - 2. * gate) * (settings.highlight_color / 100.)

    # The curve joins the identity with unit slope and approaches 1
    # monotonically, preserving separation between over-white peaks.
    t = (p - knee) / (1. - knee)
    mapped = knee + (p - knee) / np.sqrt(1. + t * t)

    # Scale every channel difference by one factor. As the peak approaches
    # white, let a fraction of the compressed light lift the other records.
    # If the lowest channel is negative, ease it into gamut by peak = 1.
    scale = mapped / (p + .30 * (p - mapped))
    edge = np.minimum(1., t)
    scale *= 1. - (1. - 1. / np.maximum(chroma, 1.)) * edge * edge * (3. - 2. * edge)
    offset = mapped - p * scale
    result = rgb.copy()
    result[mask] = (rgb[mask] * (1. + amount * (scale - 1.))[..., None]
                    + (amount * offset)[..., None])
    return result
