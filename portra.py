"""Stock-based film pipeline with selectable enlargement. See PROCESS.md for calibration."""
from dataclasses import dataclass
from functools import lru_cache
from math import erf, exp, pi, sqrt

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter
from scipy.optimize import brentq
from scipy.special import gammaln, xlogy

from corrections import LUMA, SRGB_LUMA, saturate
from development import portra_variant, spectral_records
from emulsion import clump_field, grain_geometry, grain_modulation, shape_detail
from film_density import density_color, density_detail, density_scales, density_table
from film_calibration import calibration_ev
from film_lab import meter_densities, meter_strip, printer_offsets, process_exposure
from infrared import sensor_records
from monochrome import filter_records
from optics import apply_optics
from optical_print import SILVER, expose_paper, print_fraction, silver_print
from stocks import STOCKS, COLOR_RESPONSE
from film_response import couple_records, spectral_exposure, uses_light
from virtual_scanner import apply_scanner

# A virtual scan, expressed as linear output vs. balanced negative log exposure.
# The print shoulder is a rendering choice, separate from Kodak's film curves.
SCAN = PchipInterpolator(
    [-2., -1.4, -1.24, -1.10, -.85, -.6, -.3, 0., .3, .6, .75, .9, 1.2, 1.5, 2., 3.],
    [.0009, .0028, .0046, .0088, .020, .040, .084, .184, .377, .655, .791, .878,
     .947, .977, .993, .999])
SAMPLES = 16384
SCAN_LUT = SCAN(np.linspace(-2, 3, SAMPLES)).astype('f')

# Keep the original framing. Only the optical scale of the simulated film changes.
FILM_WIDTH_UM = {'645': 56000, '35mm': 36000}
CLOUD_RATIOS = (1.60, 1., .65)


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
    emulsion: str = "classic"
    film_scale: str = "645"
    interlayer: bool = False
    vibrance: float = 0.
    crossover: float = 0.
    development: str = "normal"
    spectral: bool = False
    contrast: float = 0.
    texture: float = 0.
    clarity: float = 0.
    microcontrast: float = 0.
    gradation: float = 0.
    black_point: int = 0
    white_point: int = 0
    print_toe: int = 0
    print_contrast: int = 0
    print_shoulder: int = 0
    print_fade: int = 0
    tone_curve: tuple[tuple[int, int], ...] = ()
    mono_filter: str = 'none'
    filter_strength: int = 100
    filter_compensate: bool = True
    print_tone: str = 'neutral'
    tone_amount: int = 60
    halation: str = 'stock'
    halo_amount: int = 70
    halo_radius: int = 55
    halo_threshold: float = 1.5
    halo_tint: int = 85
    bloom: int = 0
    diffusion: int = 0
    highlight_color: int = 0
    grade_hues: tuple[int, ...] = (220, 35, 45)
    grade_amounts: tuple[int, ...] = (0, 0, 0)
    grade_balance: int = 0
    grade_overlap: int = 50
    grade_strength: int = 100
    hsl: tuple[tuple[int, ...], ...] = ((0, 0, 0),) * 8

    # Optional light exposure and film presentation, after photographic edits.
    film_border: str = 'off'
    border_labels: bool = True
    frame_number: int = 1
    leak_style: str = 'off'
    leak_amount: int = 55
    leak_width: int = 38
    leak_side: str = 'left'
    leak_seed: int = 0
    roll_side: str = 'off'
    roll_cut: int = 25
    roll_finish: str = 'burn'
    scanner: str = 'original'
    scanner_amount: int = 100
    master_negative: bool = False
    paper: str = 'off'
    paper_amount: int = 100
    paper_ev: float = 0.
    paper_contrast: int = 0
    paper_yellow: int = 0
    paper_magenta: int = 0
    paper_enlargement: int = 6
    chemistry: int = 0
    spectral_light: str = 'original'
    spectral_amount: int = 100
    grain_size: int = 100
    grain_clump: int = 0
    grain_tone: int = 0
    dye_spread: int = 0
    film_detail: int = 0
    film_toe: int = 0
    film_midtones: int = 0
    film_shoulder: int = 0
    density_color: int = 0
    density_detail: int = 0
    scatter_amount: int = 0
    scatter_radius: int = 100
    scatter_color: int = 60
    scatter_backing: int = 100
    scatter_threshold: int = 0
    lab_mode: str = 'off'
    lab_lock: tuple[float, ...] = ()
    lab_compensation: int = 75
    lab_balance: int = 35
    lab_red: int = 0
    lab_green: int = 0
    lab_blue: int = 0
    lab_ei: float = 0.
    lab_process: int = 0
    calibration_stock: int = 0
    calibration_amount: int = 0
    calibration_curve: tuple[int, ...] = ()

    def film_pitch(self, reference_pitch):
        if self.film_scale == '645':
            return reference_pitch
        return reference_pitch * (FILM_WIDTH_UM[self.film_scale] / FILM_WIDTH_UM['645'])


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


def film_exposure(records, pitch, stock, boost, settings):
    """Share the log conversion to keep discrete grain indices stable across devices."""
    if settings and (settings.lab_ei or settings.calibration_stock):
        records *= np.float32(2. ** (settings.lab_ei + calibration_ev(settings)))
    apply_optics(records, pitch, stock, boost, settings)
    ref = np.asarray(stock.reference, dtype='f') if isinstance(stock.reference, tuple) else stock.reference
    log_h = np.log10(np.maximum(records, 1e-8)) + (ref - np.log10(.18).item())
    if settings and settings.chemistry and settings.stock in COLOR_RESPONSE:
        couple_records(log_h, stock, settings)
    if settings and settings.density_color and log_h.shape[2] == 3:
        density_color(log_h, settings)
    if settings and settings.lab_process:
        process_exposure(log_h, stock, settings.lab_process)
    return log_h


def develop(records, pitch, stock, boost=0., interlayer=False, settings=None):
    """Interpolate the stock curves and approximate the measured MTF."""
    log_h = film_exposure(records, pitch, stock, boost, settings)
    table = density_table(stock, settings)
    if settings and settings.density_detail:
        left, right = density_scales(stock)
    density = []
    couple = interlayer and records.shape[2] == 3
    if couple:
        # Express the edge excursions on the same scale as the virtual scan.
        scales = stock.gray - stock.base if stock.reversal else np.asarray(stock.gamma, 'f')
        edges = []
    for c, (soften, acutance) in enumerate(zip(stock.softening, stock.acutance)):
        layer = lookup(log_h[..., c], float(stock.curves[0, 0]), float(stock.curves[-1, 0]),
                       table[c])
        fine = gaussian_filter(layer, stock.blur / pitch, truncate=3.5)
        wide = gaussian_filter(layer, stock.spread / pitch, truncate=3.5)
        edge = layer - wide
        developed = layer + soften * (fine - layer) + acutance * edge
        if settings and (settings.film_detail or settings.dye_spread):
            shape_detail(developed, layer, edge, wide, stock.base[c], stock.capacity, settings)
        if settings and settings.density_detail:
            density_detail(developed, fine, wide, stock.gray[c], left[c], right[c], settings.density_detail)
        density.append(developed)
        if couple:
            edges.append(edge / scales[c])
    if couple:
        # Approximate the spatial component of interimage inhibition. Transfer
        # part of the existing adjacency response to the other records. A
        # common response cancels, and flat patches keep their fitted curves.
        for c, target in enumerate(density):
            other = .5 * (edges[(c + 1) % 3] + edges[(c + 2) % 3])
            p = np.clip((target - stock.base[c]) / stock.capacity, 0., 1.)
            delta = (.18 * stock.acutance[c] * scales[c]) * (other - edges[c])
            # Limit the change to .025 optical density and ease it at both ends.
            target += np.clip(delta, -.025, .025) * (4. * p * (1. - p))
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


def latent_field(shape, xy, seed, normal, planes=4):
    """Coordinates refer to the whole output, including when viewing a small crop."""
    x0, y0 = xy
    h, w = shape
    field = np.empty((planes, h, w), np.float32 if normal else np.uint16)
    tile = 256
    for y in range(y0 // tile * tile, y0 + h, tile):
        for x in range(x0 // tile * tile, x0 + w, tile):
            rng = np.random.default_rng([seed, x, y])
            if normal:
                block = rng.standard_normal((planes, tile, tile), dtype=np.float32)
            else:
                block = rng.integers(QUANTILES, size=(planes, tile, tile), dtype=np.uint16)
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
    reach = max(12, int(np.ceil(4 * radius / pitch)))
    positions = np.arange(-reach, reach + 1)

    def error(sigma):
        kernel = np.exp(-.5 * (positions / sigma)**2)
        return np.sum((kernel / kernel.sum())**2) - target

    return brentq(error, .01, max(3., 2 * radius / pitch))


def grain_count(stock, pitch):
    # At D=1, var(D)=(capacity-1)/N. N scales with sampled emulsion area.
    return max(1, round((stock.capacity - 1) / stock.rms**2 * pitch**2 / (np.pi * 24**2)))


def grain_clusters(shape, stock, settings, pitch, xy, seed):
    if not settings.grain_clump:
        return None
    noise = latent_field(shape, xy, seed ^ 0x7C91668B, True, planes=1)[0]
    return clump_field(noise, stock, pitch, settings.grain_clump)


def add_grain(layers, pitch, xy, seed, strength, stock, *, radius=None, gains=None):
    if radius is None:
        radius = stock.cloud
    if gains is None:
        gains = [None] * len(layers)
    n = grain_count(stock, pitch)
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
        if gains[c] is not None:
            fluctuation *= gains[c]
        layer += strength * gaussian_filter(fluctuation, cloud_sigma(pitch, radius), truncate=3.5)


# Three speed groups are an experiment. These parameters are hypotheses,
# not sublayer measurements for any commercial emulsion.
def population_response(density, reversal):
    """Fast, medium and slow contributions with unchanged combined density."""
    u = 1 - density if reversal else density
    response = np.stack((1 - (1 - u)**3, u**2 * (3 - 2*u), u**3))
    return 1 - response if reversal else response


@lru_cache(maxsize=128)
def population_tables(capacity, rms, cloud, pitch, reversal):
    # All three records contribute equally to the expected density.
    # Only their fluctuations are needed because develop() supplies the mean.
    p = np.linspace(0, 1, 8193)
    q = population_response(p, reversal)
    radius = cloud * np.array(CLOUD_RATIOS)
    weights = np.array([1.40, 1., .78])
    variance = q * (1. - q) * weights[:, None]**2
    # Match the existing unit-density target before spatial integration.
    # Approximate binomial fluctuations by their normal limit at all sizes.
    reference = np.interp(1 / capacity, p, variance.sum(axis=0))
    scale = rms * sqrt(pi * 24**2 / reference) / pitch
    return tuple(((np.sqrt(v) * scale).astype('f'), cloud_sigma(pitch, r))
                 for r, v in zip(radius, variance))


@lru_cache(maxsize=32)
def preview_population_table(*args):
    """Combine independent variances after dye spread for a fast preview."""
    combined = 0.
    for amplitude, sigma in population_tables(*args):
        extent = int(3.5 * sigma + .5)
        x = np.arange(-extent, extent + 1)
        kernel = np.exp(-.5 * (x / sigma)**2)
        # Separable 2D Gaussian, RMS gain is the squared 1D norm.
        gain = np.square(kernel / kernel.sum()).sum()
        combined += (amplitude * gain)**2
    return np.sqrt(combined).astype('f')


@lru_cache(maxsize=1)
def preview_field(shape, xy, seed):
    # Keep at most one screen-sized noise field, independent of user photos.
    planes = latent_field(shape, xy, seed, True)
    return .28 * planes[1:] + .96 * planes[0]


def add_populations(layers, pitch, xy, seed, amount, stock, quick, *, radius=None, gains=None):
    if radius is None:
        radius = stock.cloud
    if gains is None:
        gains = [None] * len(layers)
    key = stock.capacity, stock.rms, radius, pitch, stock.reversal
    # Evaluate all groups at the same underlying density, never at a noisy result.
    indices = [np.clip(np.rint((d - stock.base[c]) * (8192 / stock.capacity)),
                       0, 8192).astype(np.int32) for c, d in enumerate(layers)]
    if quick:
        table = preview_population_table(*key)
        field = preview_field(layers[0].shape, xy, seed)
        for c, layer in enumerate(layers):
            dose = amount * table[indices[c]] * field[c]
            if gains[c] is not None:
                dose *= gains[c]
            layer += dose
        return
    # Stream each speed group separately so a 51 MP frame need not keep
    # nine extra full-size planes in memory. Use absolute image coordinates.
    for j, (table, sigma) in enumerate(population_tables(*key)):
        noise = latent_field(layers[0].shape, xy, seed ^ (0x3141592 * (j+1)), True)
        for c, layer in enumerate(layers):
            v = noise[c+1]
            v *= .28
            v += noise[0] * .96
            v *= table[indices[c]]
            if gains[c] is not None:
                v *= gains[c]
            layer += amount * gaussian_filter(v, sigma, truncate=3.5)
        del noise, v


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


def scan_slopes(stock, crossover):
    """Interpolate scan gains around the stock's own gray reference."""
    slopes = stock.gray - stock.base if stock.reversal else stock.gamma
    if not crossover or len(slopes) == 1:
        return slopes
    # Account for the scanner's color mixing. Some experimental stocks
    # deliberately tint neutrals. Cancel their overall luminance gain.
    weights = np.array([.2126, .7152, .0722]) @ stock.scanner
    if not np.isclose(weights.sum(), 1.):
        weights /= weights.sum()
    slopes = np.asarray(slopes, dtype=float)
    shared = weights @ slopes
    # At 100% every layer uses the same divisor. At 200% double
    # the change in reciprocal slope, preserving the middle-gray pivot.
    gain = 1. + (crossover / 100.) * (slopes / shared - 1.)
    return (slopes / gain).astype('f')


def _stock_scan(layers, stock, settings, slopes):
    # A partial paper blend reads these same developed records. Replacing
    # list entries here does not change any of the density planes in place.
    for c, layer in enumerate(layers):
        # A scanner reads transmittance T=10**(-D). In log space its correction
        # for the mid-gray patch is exactly D - D_gray, including mask removal.
        if stock.reversal:
            # Project the positive slide directly. Normalize clear film and
            # balance the neutral reference at 18% above the black floor.
            if settings.crossover and len(layers) == 3:
                # Pivot at density for middle gray, not at clear film.
                depth = np.maximum(1. + (layer - stock.gray[c]) / slopes[c], 0.)
            else:
                depth = np.maximum(layer - stock.base[c], 0) / slopes[c]
            layers[c] = .001 + .992 * np.power(.18, depth)
        else:
            balanced = (layer - stock.gray[c]) / np.float32(slopes[c])
            layers[c] = lookup(balanced * stock.contrast, -2., 3., SCAN_LUT)
    scan = np.stack(layers, axis=2) @ stock.scanner.T
    return scan


def _scan_finish(scan, stock, settings, pitch, xe1_ir):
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
    if settings.scanner != 'original' and settings.scanner_amount:
        scan = apply_scanner(scan, settings, pitch, mono=stock.sensitivity.shape[0] == 1)
    return scan


def _film_records(rgb, settings, stock, pitch, exposure_scale, xy, full_size, seed, xe1_ir):
    if settings.stock == 'portra400' and settings.development != 'normal':
        stock = portra_variant(settings.development)
    boost = max(0., settings.strength - 1.)
    # Let very bright sources bloom further in Bold, but ease the additional
    # base reflection. Multipliers at 100/200/300% are 1x, 3x and 4x.
    reflection = boost if boost <= 1. else 1. + .5 * (boost - 1.)
    if stock.infrared:
        records = sensor_records(rgb, settings, pitch, exposure_scale, xe1=xe1_ir)
    elif settings.stock in ('aerochrome', 'hie'):
        records = infrared_records(rgb, settings.stock == 'hie')
    elif uses_light(settings):
        records = spectral_exposure(rgb, stock, settings)
    elif settings.stock == 'portra400' and settings.spectral:
        records = spectral_records(rgb)
    else:
        records = rgb @ stock.sensitivity.T
        records = filter_records(records, rgb, settings, stock)
    if settings.stock == 'revologkolor':
        kolor_exposure(records, xy, full_size or rgb.shape[1::-1], seed,
                       settings.variation, boost)
    # IR noise cleanup works on the calibrated input grid. Only apply the
    # virtual enlargement to emulsion, lens-side reflections and grain.
    pitch = settings.film_pitch(pitch)
    return stock, records, pitch, boost, reflection


def meter_negative(rgb, settings, meter, pitch, seed, xe1_ir=False):
    """Read a small, white-balanced proof of the film before grain and printing."""
    stock = STOCKS[settings.stock]
    factor = exposure_adjust(rgb, settings, meter, track=stock.infrared)
    stock, records, pitch, _, reflection = _film_records(
        rgb, settings, stock, pitch, factor, (0, 0), None, seed, xe1_ir)
    layers = develop(records, pitch, stock, reflection, settings.interlayer, settings)
    return meter_densities(layers, stock, scan_slopes(stock, settings.crossover), settings)


def render(rgb, settings, meter, pitch, xy, seed, before=False, full_size=None, xe1_ir=False,
           preview_proxy=False, lighting=None, lens=None, mask_proof=None, accelerator=None):
    """Accept a writable float32 band, return display-linear sRGB (extended gamut)."""
    stock = STOCKS[settings.stock]
    exposure_scale = exposure_adjust(rgb, settings, meter, track=stock.infrared)
    ir_color = {} if stock.infrared and lighting else None
    if lighting is not None:
        size = full_size or rgb.shape[1::-1]
        gain = (lens.gain(*xy, *rgb.shape[1::-1], *size, lighting.lens_frame)
                if lens and lens.custom_vignette else None)
        gain = lighting.apply(rgb, *xy, *size, infrared=stock.infrared,
                              proof=mask_proof, ir_color=ir_color, custom_gain=gain)
        if stock.infrared:
            exposure_scale = exposure_scale * gain
        del gain
    if before or settings.strength == 0:
        if ir_color:
            return lighting.finish_ir(rgb, ir_color)
        return rgb if stock.infrared else clean_conversion(rgb)
    stock, records, pitch, boost, reflection = _film_records(
        rgb, settings, stock, pitch, exposure_scale, xy, full_size, seed, xe1_ir)
    amount = settings.grain
    if settings.lab_process:
        amount *= 2. ** (.20 * settings.lab_process)
    if amount and xe1_ir and settings.stock == 'ir590aero':
        # The scan has stronger texture than the digital garden edit.
        amount *= {'river': 1.45, 'garden': .48}.get(settings.ir_filter, 1.)
    slopes = scan_slopes(stock, settings.crossover)
    lock = settings.lab_lock if settings.lab_mode == 'locked' else ()
    if settings.lab_mode == 'auto':
        # Direct, standalone render callers can provide a complete input image.
        # Frame.photo resolves auto once for every band before dispatching.
        strip = meter_strip(records)
        strip_pitch = pitch * (max(records.shape[:2]) / max(strip.shape[:2]))
        sample = develop(strip, strip_pitch, stock, reflection, settings.interlayer, settings)
        lock = meter_densities(sample, stock, slopes, settings)
        del strip, sample
    offsets = printer_offsets(stock, slopes, settings, lock)
    fraction = print_fraction(settings)
    layers = None
    if accelerator is not None and not preview_proxy:
        exposure = film_exposure(records, pitch, stock, reflection, settings)
        del records
        args = (exposure, pitch, stock, settings, slopes, xy, seed, amount)
        if fraction or offsets is not None:
            layers = accelerator.simulate(*args, return_density=True)
        else:
            scan = accelerator.simulate(*args)
        del args
        del exposure
    else:
        layers = develop(records, pitch, stock, reflection, settings.interlayer, settings)
        del records
        if amount:
            spacing, radius = grain_geometry(stock, settings, pitch)
            field = grain_clusters(layers[0].shape, stock, settings, spacing, xy, seed)
            gains = grain_modulation(layers, stock, settings, field)
            if settings.emulsion == 'classic':
                add_grain(layers, spacing, xy, seed, amount, stock, radius=radius, gains=gains)
            else:
                add_populations(layers, spacing, xy, seed, amount, stock, radius=radius, gains=gains,
                                quick=preview_proxy and settings.emulsion == 'auto')
            del field, gains
    if offsets is not None:
        for layer, offset in zip(layers, offsets):
            layer += offset
    if fraction:
        paper = expose_paper(layers, stock, slopes, settings, pitch)
    if fraction == 1.:
        scan = paper
    else:
        if layers is not None:
            scan = _stock_scan(layers, stock, settings, slopes)
        scan = _scan_finish(scan, stock, settings, pitch, xe1_ir)
        if fraction:
            scan += (paper - scan) * fraction
    if settings.strength < 1.:
        scan = mix_lightness(rgb if stock.infrared else clean_conversion(rgb), scan, settings.strength)
    elif boost > 1.:
        # Both print curves read the same scan. Blending independent endpoints
        # avoids double processing the grain or extrapolating clipped colors.
        bold = creative_print(scan, stock.bold_look, protect_chroma=True)
        scan = bold if boost >= 2. else mix_lightness(creative_print(scan, stock.print_look), bold, boost - 1.)
    elif boost:
        scan = mix_lightness(scan, creative_print(scan, stock.print_look), boost)
    if boost and fraction and settings.paper in SILVER:
        # Retain the stronger stock contrast without re-tinting silver prints.
        gray = (scan @ SRGB_LUMA)[..., None]
        scan = scan * (1. - fraction) + gray * fraction
    if ir_color:
        mono = settings.strength >= 1. and (stock.sensitivity.shape[0] == 1 or silver_print(settings))
        return lighting.finish_ir(scan, ir_color, mono=mono)
    return scan
