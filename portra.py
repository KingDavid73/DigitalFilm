"""Stock-based film pipeline on a 56 × 42 mm gate. See PROCESS.md for calibration."""
from dataclasses import dataclass
from functools import lru_cache
from math import erf, exp, pi, sqrt

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter
from scipy.optimize import brentq
from scipy.special import gammaln, xlogy

from corrections import LUMA, SRGB_LUMA, saturate
from infrared import sensor_records
from stocks import STOCKS

# A virtual scan, expressed as linear output vs. balanced negative log exposure.
# The print shoulder is a rendering choice, separate from Kodak's film curves.
SCAN = PchipInterpolator(
    [-2., -1.4, -1.24, -1.10, -.85, -.6, -.3, 0., .3, .6, .75, .9, 1.2, 1.5, 2., 3.],
    [.0009, .0028, .0046, .0088, .020, .040, .084, .184, .377, .655, .791, .878,
     .947, .977, .993, .999])
SAMPLES = 16384
SCAN_LUT = SCAN(np.linspace(-2, 3, SAMPLES)).astype('f')


@dataclass(frozen=True)
class Adjustments:
    exposure: float = 0.0
    shadows: float = 0.0
    highlights: float = 0.0
    grain: float = 1.0
    auto: bool = True
    stock: str = "portra400"
    strength: float = 1.0
    temperature: int | None = None
    tint: float = 0.
    saturation: float = 0.
    sharpen: bool | None = None
    denoise: bool | None = None
    variation: int = 1
    ir_separation: float = 100.
    ir_gain: float = 0.
    ir_balance: float = 0.
    ir_point: tuple[float, float] | None = None
    ir_filter: str = '16'
    # Independent of exposure, emulsion granularity and film strength.
    scan_enabled: bool = False
    scan_amount: int = 100
    scan_size: int = 100
    scan_roughness: int = 50
    scan_color: int = 20
    scan_seed: int = 0


def lookup(values, lo, hi, table):
    index = np.clip((values - lo) * ((len(table) - 1) / (hi - lo)), 0, len(table) - 1)
    i = np.minimum(index.astype(np.int32), len(table) - 2)
    return table[i] + (index - i.astype('f')) * (table[i + 1] - table[i])


def exposure_adjust(rgb, settings, meter, track=False):
    """The same pre-emulsion exposure changes are used for the clean comparison."""
    factor = 2.0 ** (settings.exposure + (meter if settings.auto else 0))
    rgb *= factor
    if settings.shadows or settings.highlights:
        stops = np.log2(np.maximum(rgb @ LUMA, 1e-7) / .18)
        # Smooth zone masks have bounded slopes even at the slider extremes.
        shadows = np.clip(-stops / 4.0, 0, 1)
        lights = np.clip(stops / 3.25, 0, 1)
        delta = (settings.shadows * shadows**2 * (3 - 2 * shadows)
                 + settings.highlights * lights**2 * (3 - 2 * lights))
        zone = np.exp2(delta)
        rgb *= zone[..., None]
        if track:
            return factor * zone
    return factor


def develop(records, pitch, stock, boost=0.):
    """Interpolate the stock curves and approximate the measured MTF."""
    if stock.halo:
        # Bright sources expose nearby red-sensitive sites through the base.
        # Diffuse whites stay below threshold. A second, wider reflection
        # gives isolated light sources a soft peripheral halo.
        mono = records.shape[2] == 1
        bright = np.maximum(records.max(axis=2) - (.36 if mono else .78), 0)
        inner = gaussian_filter(bright, stock.halo * .32 / pitch, truncate=3.5)
        outer = gaussian_filter(bright, stock.halo / pitch, truncate=3.5)
        reflected = np.maximum(.65 * inner + .35 * outer - bright, 0) * (1 + 2 * boost)
        if mono:
            records[..., 0] += .24 * reflected
        else:
            records[..., 0] += .17 * reflected
            records[..., 1] += .025 * reflected
    ref = np.asarray(stock.reference, dtype='f') if isinstance(stock.reference, tuple) else stock.reference
    log_h = np.log10(np.maximum(records, 1e-8)) + (ref - np.log10(.18).item())
    density = []
    for c, (soften, acutance) in enumerate(zip(stock.softening, stock.acutance)):
        layer = lookup(log_h[..., c], float(stock.curves[0, 0]), float(stock.curves[-1, 0]),
                       stock.density_table[c])
        fine = gaussian_filter(layer, stock.blur / pitch, truncate=3.5)
        wide = gaussian_filter(layer, stock.spread / pitch, truncate=3.5)
        density.append(layer + soften * (fine - layer) + acutance * (layer - wide))
    return density


P_LEVELS = 2048
QUANTILES = 4096


@lru_cache(maxsize=2)
def count_table(n, capacity):
    """Inverse binomial CDF. Reusing latent quantiles keeps edits registered."""
    p = np.arange(P_LEVELS + 1, dtype=np.float64)[:, None] / P_LEVELS
    k = np.arange(n + 1, dtype=np.float64)
    log_choose = gammaln(n + 1) - gammaln(k + 1) - gammaln(n - k + 1)
    pmf = np.exp(log_choose + xlogy(k, p) + xlogy(n - k, 1 - p))
    cdfs = np.cumsum(pmf, axis=1)
    targets = (np.arange(QUANTILES) + .5) / QUANTILES
    deviations = np.empty((P_LEVELS + 1, QUANTILES), dtype=np.float32)
    for i, row in enumerate(cdfs):
        counts = np.searchsorted(row, targets)
        deviations[i] = (counts - counts.mean()) * (capacity / n)
    return deviations


def latent_field(shape, xy, seed, normal):
    """Coordinates refer to the whole output, including when viewing a small crop."""
    x0, y0 = xy
    h, w = shape
    field = np.empty((4, h, w), np.float32 if normal else np.uint16)
    tile = 256
    for y in range(y0 // tile * tile, y0 + h, tile):
        for x in range(x0 // tile * tile, x0 + w, tile):
            rng = np.random.default_rng([seed, x, y])
            if normal:
                block = rng.standard_normal((4, tile, tile), dtype=np.float32)
            else:
                block = rng.integers(QUANTILES, size=(4, tile, tile), dtype=np.uint16)
            top, left = max(y, y0), max(x, x0)
            bottom, right = min(y + tile, y0 + h), min(x + tile, x0 + w)
            field[:, top-y0:bottom-y0, left-x0:right-x0] = block[:, top-y:bottom-y, left-x:right-x]
    return field


@lru_cache(maxsize=16)
def cloud_sigma(pitch, radius):
    """Match the variance of a Gaussian dye cloud integrated over a square pixel.

    In one dimension, integrate its autocorrelation against the triangular
    autocorrelation of a box aperture. Match this ratio with the sum of squared
    discrete filter weights, so subpixel blurs still attenuate the grain.
    """
    a = pitch / (2 * radius)
    target = erf(a) - (1 - exp(-a*a)) / (a * sqrt(pi))
    positions = np.arange(-12, 13)

    def error(sigma):
        kernel = np.exp(-.5 * (positions / sigma)**2)
        return np.sum((kernel / kernel.sum())**2) - target

    return brentq(error, .01, max(3., 2 * radius / pitch))


def add_grain(layers, pitch, xy, seed, strength, stock):
    # At D=1, var(D)=(capacity-1)/N. N scales with sampled emulsion area.
    n = max(1, round((stock.capacity - 1) / stock.rms**2 * pitch**2 / (np.pi * 24**2)))
    # Use the large-population limit for smaller web images, where one pixel
    # collects many more developed sites than a native GFX pixel.
    normal = n > 1100
    field = latent_field(layers[0].shape, xy, seed, normal)
    if not normal:
        table = count_table(n, stock.capacity)
    for c, layer in enumerate(layers):
        p = np.clip((layer - stock.base[c]) / stock.capacity, 0, 1)
        if normal:
            fluctuation = (field[0] * .96 + field[c+1] * .28) * stock.capacity * np.sqrt(p * (1-p) / n)
        else:
            idx = np.rint(p * P_LEVELS).astype(np.int32)
            fluctuation = .96 * table[idx, field[0]] + .28 * table[idx, field[c+1]]
        # Dye spread averages spatially adjacent clouds. The shared component
        # represents the luminance-dominant scanner texture after color filtering.
        layer += strength * gaussian_filter(fluctuation, cloud_sigma(pitch, stock.cloud), truncate=3.5)


def clean_conversion(rgb):
    return rgb @ np.array([[1.660491, -.587641, -.072850],
                           [-.124551, 1.132900, -.008349],
                           [-.018151, -.100579, 1.118730]], dtype='f').T


def mix_lightness(start, end, amount):
    # Signed square roots retain out-of-gamut colors until ICC output. This
    # also makes a half-strength fade look even in the shadows.
    a = np.copysign(np.sqrt(np.abs(start)), start)
    b = np.copysign(np.sqrt(np.abs(end)), end)
    mixed = a + amount * (b - a)
    return mixed * np.abs(mixed)


def creative_print(scan, look, protect_chroma=False):
    """Grade the positive. Preserve excursions outside sRGB for the TIFF path."""
    result = np.empty_like(scan)
    for c, table in enumerate(look.table):
        channel = scan[..., c]
        result[..., c] = lookup(channel, 0., 1., table) + (channel - np.clip(channel, 0., 1.))
    if protect_chroma and look.saturation > 1.:
        # For the most saturated prints, use the same smooth limit as the
        # manual control. Retain the original 200% rolloff below this range.
        vivid = saturate(result, 100. * (look.saturation - 1.))
        # Leave a little room for the darkest channel in an 8-bit export.
        shadow = np.clip(result.min(axis=2) / .018, 0., 1.)
        return result + shadow[..., None] * (vivid - result)
    if look.saturation != 1.:
        gray = result @ np.array([.2126, .7152, .0722], dtype='f')
        chroma = result - gray[..., None]
        gain = look.saturation - 1.
        if gain > 0.:
            # Ease off additional saturation near the display gamut boundary.
            margin = np.minimum(result.min(axis=2), 1. - result.max(axis=2))
            gain = gain * np.clip(margin / .12, 0., 1.)[..., None]
        result += chroma * gain
    return result


def smoothstep(x):
    x = np.clip(x, 0., 1.)
    return x * x * (3. - 2. * x)


def infrared_records(rgb, mono):
    """An RGB interpretation of foliage reflectance. There is no measured NIR."""
    red, green, blue = np.moveaxis(np.maximum(clean_conversion(rgb), 0.), -1, 0)
    # Use two continuous color ratios to catch yellow-green as well as green
    # leaves while largely rejecting neutral surfaces, skin and blue hues.
    gr = (green - red) / (green + red + .007)
    gb = (green - blue) / (green + blue + .007)
    leaf = smoothstep((gr + .175) / .30) * smoothstep((gb - .012) / .42)
    sky = smoothstep((-gb + .016) / .40)
    warm = smoothstep((-gr - .15) / .58)
    ir = (.57 * red + .41 * green + .02 * blue)
    ir *= (1. - .90 * sky) * (1. - .67 * warm)
    ir += (2.65 * green + .20 * red) * leaf
    if mono:
        # A small visible red contribution keeps texture in dark skies.
        return (.94 * ir + .06 * red)[..., None]
    # Approximate the effect of a yellow filter. Route synthetic IR to red,
    # visible red to green and green to blue. Compress the log exposure
    # slightly for the steep aerial curves, pivoting at 18% gray.
    records = np.stack((ir, (.94*red + .06*green) * (1. - .29*leaf),
                        green * (1. - .31*leaf)), axis=2)
    return .18 * (records / .18)**.82


def kolor_exposure(records, xy, size, seed, variation, boost):
    """Add broad colored exposures in film space, anchored to the full frame."""
    # Repeatable across thumbnails, crop boundaries and worker threads.
    rng = np.random.default_rng([seed, 617, variation])
    width, height = size
    x = (np.arange(records.shape[1], dtype='f') + (xy[0] + .5)) / width - .5
    y = (np.arange(records.shape[0], dtype='f')[:, None] + (xy[1] + .5)) / height - .5
    angle = rng.uniform(0, 2*np.pi)
    u = np.cos(angle).astype('f') * x + np.sin(angle).astype('f') * y
    v = -np.sin(angle).astype('f') * x + np.cos(angle).astype('f') * y
    # Overlapping broad exposures avoid the hard edge of a digital split.
    u += .19 * np.sin(v * 4.3 + float(rng.uniform(0, 6.28)))
    palette = np.array([[1., .012, .080], [1., .235, .007], [.018, .93, .16],
                        [.008, .65, 1.], [.12, .025, 1.], [1., .015, .57]], dtype='f')
    first = int(rng.integers(len(palette)))
    strength = .055 * (1. + .70 * boost)
    for idx, center, energy in ((first, -.44, 1.), (first+2, .39, .91), (first+4, .02, .37)):
        slope = float(rng.uniform(-.55, .55))
        glow = strength * energy * np.exp(-9. * (u + slope * v - center)**2)
        for c, gain in enumerate(palette[idx % len(palette)]):
            records[..., c] += gain * glow


def metropolis_scan(scan):
    """Hold red details against the lower chroma of the rest of the scene."""
    r, g, b = np.moveaxis(scan, -1, 0)
    red = smoothstep((r - np.maximum(g, b)) / (np.maximum(r, 0.) + .04) * 1.7)
    gray = (scan @ SRGB_LUMA)[..., None]
    return gray + (scan - gray) * (.43 + .49 * red)[..., None]


def render(rgb, settings, meter, pitch, xy, seed, before=False, full_size=None, xe1_ir=False):
    """Accept a writable float32 band, return display-linear sRGB (extended gamut)."""
    stock = STOCKS[settings.stock]
    exposure_scale = exposure_adjust(rgb, settings, meter, track=stock.infrared)
    if before or settings.strength == 0:
        return rgb if stock.infrared else clean_conversion(rgb)
    boost = max(0., settings.strength - 1.)
    # Let very bright sources bloom further in Bold, but ease the additional
    # base reflection. Multipliers at 100/200/300% are 1x, 3x and 4x.
    reflection = boost if boost <= 1. else 1. + .5 * (boost - 1.)
    if stock.infrared:
        records = sensor_records(rgb, settings, pitch, exposure_scale, xe1=xe1_ir)
    elif settings.stock in ('aerochrome', 'hie'):
        records = infrared_records(rgb, settings.stock == 'hie')
    else:
        records = rgb @ stock.sensitivity.T
    if settings.stock == 'revologkolor':
        kolor_exposure(records, xy, full_size or rgb.shape[1::-1], seed,
                       settings.variation, boost)
    layers = develop(records, pitch, stock, reflection)
    del records
    if settings.grain:
        amount = settings.grain
        if xe1_ir and settings.stock == 'ir590aero':
            # The scan has stronger texture than the digital garden edit.
            # Bias the emulsion grain moderately, without trying to duplicate
            # compression artifacts or infer a film format from a web image.
            amount *= {'river': 1.45, 'garden': .48}.get(settings.ir_filter, 1.)
        add_grain(layers, pitch, xy, seed, amount, stock)
    for c, layer in enumerate(layers):
        # A scanner reads transmittance T=10**(-D). In log space its correction
        # for the mid-gray patch is exactly D - D_gray, including mask removal.
        if stock.reversal:
            # Project the positive slide directly. Normalize clear film and
            # balance the neutral reference at 18% above the black floor.
            span = stock.gray[c] - stock.base[c]
            depth = np.maximum(layer - stock.base[c], 0) / span
            layers[c] = .001 + .992 * np.power(.18, depth)
        else:
            balanced = (layer - stock.gray[c]) / np.float32(stock.gamma[c])
            layers[c] = lookup(balanced * stock.contrast, -2., 3., SCAN_LUT)
    scan = np.stack(layers, axis=2) @ stock.scanner.T
    if xe1_ir and settings.stock == 'ir590aero' and settings.ir_filter != 'classic':
        # E-6 reference scans show much purer reds at medium density than
        # in pale pink highlights. Suppress scanner cross-talk smoothly
        # where the red record dominates. Leave whites and blues alone.
        r, g, b = np.moveaxis(scan, -1, 0)
        dominance = np.maximum(0., r - np.maximum(g, b)) / (r + .015)
        purity = dominance * (1. - smoothstep((r - .28) / .42))
        g *= 1. - .82 * purity
        b *= 1. - .76 * purity
        if settings.ir_filter == 'river':
            # The scan has clean, bright blues with little red flare. Ease
            # diffuse whites toward paper white without clipping a channel.
            r *= 1. - .29 * smoothstep((np.minimum(g, b) - r) / .20)
            white = .47 * smoothstep((np.minimum(np.minimum(r, g), b) - .38) / .48)
            scan += white[..., None] * (1. - scan)
    if settings.stock == 'metropolis':
        scan = metropolis_scan(scan)
    if settings.strength < 1.:
        return mix_lightness(rgb if stock.infrared else clean_conversion(rgb), scan, settings.strength)
    if boost > 1.:
        # Both print curves read the same scan. Blending independent endpoints
        # avoids double processing the grain or extrapolating clipped colors.
        bold = creative_print(scan, stock.bold_look, protect_chroma=True)
        if boost >= 2.:
            return bold
        return mix_lightness(creative_print(scan, stock.print_look), bold, boost - 1.)
    if boost:
        return mix_lightness(scan, creative_print(scan, stock.print_look), boost)
    return scan

