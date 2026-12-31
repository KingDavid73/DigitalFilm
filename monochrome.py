"""Taking filters in linear Rec.2020 and silver print tones in linear sRGB."""
import numpy as np

from corrections import SRGB_LUMA


MONO_STOCKS = ('trix400', 'hp5plus', 'delta3200')

# Effective broad-band transmission at full strength. These are creative
# approximations in the input RGB basis. Retain some out-of-band response
# so a saturated subject can still have texture behind a deep filter.
_TRANSMISSION = {
    'yellow': (.86, .78, .19),
    'orange': (.84, .36, .05),
    'red':    (.69, .045, .008),
    'green':  (.04, .63, .09),
    'blue':   (.025, .19, .70),
}
FILTERS = ('none', *_TRANSMISSION)
PRINT_TONES = ('neutral', 'warm', 'selenium')


def filter_records(records, rgb, settings, stock):
    """Change the light reaching a panchromatic emulsion before development."""
    if (settings.stock not in MONO_STOCKS or settings.strength <= 0.
            or settings.mono_filter == 'none' or not settings.filter_strength):
        return records

    # Strength scales optical density, so half strength costs half as many
    # stops in each band. Balance a neutral patch using this stock's response
    # so the same compensation applies in any crop of the scene.
    transmission = np.array(_TRANSMISSION[settings.mono_filter], dtype='f')
    weights = stock.sensitivity * transmission ** (settings.filter_strength / 100.)
    if settings.filter_compensate:
        weights *= stock.sensitivity.sum() / weights.sum()
    return rgb @ weights.T


def tone_print(rgb, settings):
    """Tone the silver image, leaving paper white and maximum black alone."""
    if (settings.stock not in MONO_STOCKS or settings.strength <= 0.
            or settings.print_tone == 'neutral' or not settings.tone_amount):
        return rgb

    # Use available headroom on both sides. On a neutral print this gives
    # Y(1-Y)^2 for warm silver. At partial film strength the same bounds
    # protect any residual color and preserve extended-gamut values.
    r, g, b = np.moveaxis(rgb, -1, 0)
    low = np.maximum(np.minimum(np.minimum(r, g), b), 0.)
    room = np.maximum(1. - np.maximum(np.maximum(r, g), b), 0.)
    room *= room
    if settings.print_tone == 'selenium':
        # A violet shift concentrated in denser silver deposits.
        room *= room
        red, blue = .27, .40
    else:
        red, blue = .26, -.38
    # Balance the tint to preserve linear sRGB luminance and tonal detail.
    wr, wg, wb = SRGB_LUMA
    green = -(red * wr + blue * wb) / wg
    amount = min(settings.strength, 1.) * settings.tone_amount / 100.
    cast = np.array([red, green, blue], dtype='f') * amount
    low *= room
    result = low[..., None] * cast
    result += rgb
    return result
