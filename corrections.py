"""Camera corrections in linear Rec.2020 and output color in linear sRGB."""
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter, uniform_filter

LUMA = np.array([.2627, .6780, .0593], dtype='f')

SRGB_TO_2020 = np.array([[.627404, .329283, .043313],
                         [.069097, .919540, .011363],
                         [.016391, .088013, .895596]], dtype='f')
REC2020_TO_XYZ = np.array([
    [.636958, .144617, .168881],
    [.262700, .677998, .059302],
    [0., .028073, 1.060985],
])
# A generic adaptation space for rendered files and missing camera metadata.
BRADFORD = np.array([
    [.8951, .2664, -.1614],
    [-.7502, 1.7135, .0367],
    [.0389, -.0685, 1.0296],
])
SRGB_LUMA = np.array([.2126, .7152, .0722], dtype='f')


def illuminant(kelvin):
    """Planckian locus in XYZ with Y=1, using Kang et al. (2002)."""
    t = 1000. / kelvin
    if kelvin <= 4000:
        x = -.2661239*t**3 - .2343589*t**2 + .8776956*t + .179910
    else:
        x = -3.0258469*t**3 + 2.1070379*t**2 + .2226347*t + .24039
    if kelvin <= 2222:
        y = -1.1063814*x**3 - 1.34811020*x**2 + 2.18555832*x - .20219683
    elif kelvin <= 4000:
        y = -.9549476*x**3 - 1.37418593*x**2 + 2.09137015*x - .16748867
    else:
        y = 3.081758*x**3 - 5.8733867*x**2 + 3.75112997*x - .37001483
    return np.array([x / y, 1., (1. - x - y) / y])


def uv(xyz):
    x, y, z = xyz
    return np.array([4*x, 6*y]) / (x + 15*y + 3*z)


TEMPERATURES = np.arange(2000, 12001, 50)
LOCUS = np.array([uv(illuminant(k)) for k in TEMPERATURES])


@dataclass
class WhiteBalance:
    kelvin: int
    xyz_to_camera: np.ndarray

    @classmethod
    def from_camera(cls, camera_matrix, wb):
        # For the GFX, LibRaw supplies the daylight XYZ -> sensor matrix.
        # The balanced white in sensor space is proportional to 1 / WB.
        matrix = np.asarray(camera_matrix[:3], dtype=float)
        gains = np.asarray(wb[:3], dtype=float)
        if (matrix.shape == (3, 3) and np.isfinite(matrix).all()
                and np.isfinite(gains).all() and np.all(gains > 0)
                and np.linalg.cond(matrix) < 100):
            white = np.linalg.solve(matrix, 1. / gains)
            if np.all(white > 0):
                distance = np.sum((LOCUS - uv(white))**2, axis=1)
                return cls(int(TEMPERATURES[distance.argmin()]), matrix)
        return cls(6500, BRADFORD)

    def transform(self, temperature, tint):
        target = self.kelvin if temperature is None else temperature
        if target == self.kelvin and tint == 0:
            return None
        # The RAW decode already includes as-shot WB. Applying a ratio keeps
        # the camera's residual tint and avoids a fresh demosaic on every edit.
        source = self.xyz_to_camera @ illuminant(self.kelvin)
        desired = self.xyz_to_camera @ illuminant(target)
        gains = np.maximum(source, .03) / np.maximum(desired, .03)
        gains[1] *= 2. ** (-tint / 250.)
        basis = self.xyz_to_camera @ REC2020_TO_XYZ
        transform = np.linalg.solve(basis, gains[:, None] * basis)
        # Avoid changing the exposure of a neutral patch when tuning color.
        neutral_y = LUMA @ transform.sum(axis=1)
        return (transform / max(.1, neutral_y)).astype('f')


def local_stats(values, size):
    mean = uniform_filter(values, size=size)
    var = uniform_filter(values * values, size=size) - mean * mean
    return mean, np.maximum(var, 0.)


def noise_profile(pixels, scale, iso):
    """Estimate luminance and two chroma noise levels from small contiguous tiles."""
    # Camera ISO provides a bounded prior for frames with little flat texture.
    prior = np.array([.0024, .0036, .008], dtype='f') * np.sqrt(
        np.float32(np.clip((iso or 100) / 100., 1., 128.)))
    height, width = pixels.shape[:2]
    if min(width, height) < 48:
        return prior
    ys = np.linspace(0, height-32, 10, dtype=int)
    xs = np.linspace(0, width-32, 14, dtype=int)
    tiles = np.stack([pixels[y:y+32, x:x+32] for y in ys for x in xs]).astype('f')
    tiles *= scale / 65535.
    y = tiles @ LUMA
    root = np.sqrt(y + .0004)
    usable = (y > .003) & (y < .65)
    if usable.sum() < 2000:
        return prior
    signals = (root, (tiles[..., 0] - y) / root, (tiles[..., 2] - y) / root)
    estimates = []
    for signal in signals:
        # No filtering across tile boundaries. The low percentile discounts
        # corners, hair, text and foliage, which otherwise inflate the estimate.
        _, variance = local_stats(signal, (1, 5, 5))
        estimates.append(1.22 * np.sqrt(np.percentile(variance[usable], 20)))
    return np.clip(np.asarray(estimates, dtype='f'), .65 * prior, 1.65 * prior)


def correct_detail(rgb, noise, ratio, denoise, sharpen):
    """Suppress color speckle and sharpen luminance edges before exposing film."""
    y = rgb @ LUMA
    light = np.sqrt(y + .0004)
    # Resizing averages sensor noise. Radius and noise scale track output size.
    sigma_y, sigma_r, sigma_b = noise * min(1., ratio ** .8)
    mean, variance = local_stats(light, 5)
    noise_var = sigma_y**2
    smooth = noise_var / (variance + .65 * noise_var)
    smooth = np.minimum(smooth, 1.)
    if denoise:
        # Red and blue opponents determine the third through the luma constraint.
        # In low-variance areas favor the local mean. At edges preserve chroma.
        red = rgb[..., 0] - y
        blue = rgb[..., 2] - y
        for chroma, sigma in ((red, sigma_r), (blue, sigma_b)):
            local, var = local_stats(chroma, 5 if ratio > .55 else 3)
            predicted = sigma**2 * (y + .0004)
            weight = np.minimum(1., predicted / (var + .45 * predicted))
            chroma += .87 * weight * (local - chroma)
        rgb[..., 0] = y + red
        rgb[..., 1] = y - (LUMA[0] * red + LUMA[2] * blue) / LUMA[1]
        rgb[..., 2] = y + blue
    detail = light
    if denoise:
        # Keep fine luminance texture, with more smoothing at higher noise.
        amount = min(.72, .38 + 15. * float(noise[0]))
        detail = light + amount * smooth * (mean - light)
    if sharpen:
        residual = detail - gaussian_filter(detail, .85, truncate=3.5)
        # A texture gate and bounded overshoot limit ringing at hard edges.
        edge = np.clip((variance - 1.4 * noise_var) / (variance + 2. * noise_var), 0., 1.)
        residual = np.clip(residual, -.036, .036)
        detail = detail + (.32 + .26 * ratio) * edge * residual
    rgb += (detail * detail - light * light)[..., None]
    np.maximum(rgb, 0., out=rgb)


def detail_radii(long_edge):
    """Image-relative radii, independent of band width and 100% viewport."""
    return max(1, round(long_edge / 1600)), max(4, round(long_edge / 280))


def _guided_residual(light, radius, noise=None):
    """Detail rejected by a self-guided filter, with less gain at hard edges."""
    # Fit a straight line in every window, then average the overlapping fits.
    # Flat windows favor the local mean. High variance favors the source,
    # suppressing bright/dark outlines across sharp illumination boundaries.
    size = 2 * radius + 1
    mean, variance = local_stats(light, size)
    if noise is None:
        weight = .065**2 / (variance + .065**2)
    else:
        # Microcontrast favors *quiet but real* transitions. Adapt the noise
        # floor to the derivative of our compressed square-root lightness,
        # then taper the response above 3% local RMS to protect bold edges.
        floor = .0015**2 + noise**2 * (1. - mean**2)**3
        weight = np.maximum(variance - floor, 0.) / (variance + floor)
        weight /= 1. + (variance / .03**2)**2
    return light * uniform_filter(weight, size) - uniform_filter(weight * mean, size)


def detail_signal(rgb, radii, exposure, texture, clarity, microcontrast=0., noise=0.):
    """Measure spatial bands from the source, before generating any grain."""
    y = np.maximum(rgb @ LUMA, 0.)
    compressed = np.sqrt(y / (y + .64 / exposure))
    fine, wide = radii
    signal = 0.
    if texture or clarity:
        light = gaussian_filter(compressed, .6, radius=2)
        detail = _guided_residual(light, fine)
        signal = (texture / 100.) * detail
        if clarity:
            # Subtract the fine band so clarity does not double the texture gain.
            signal += (clarity / 100.) * (_guided_residual(light, wide) - detail)
    if microcontrast:
        # Work between the texture and clarity scales, attenuating very fine
        # noise before measuring subtle differences in local lightness.
        sigma = max(.85, .35 * fine)
        mid = gaussian_filter(compressed, sigma, radius=fine + 1)
        threshold = noise * float(exposure)**.5 / (.8 * 1.8 * sigma)
        micro = (microcontrast / 100.) * _guided_residual(mid, 2 * fine, threshold)
        if microcontrast < 0 and min(texture, clarity) < 0:
            # The negative controls can soften some of the same transitions.
            # Combine overlapping reductions in quadrature to avoid reversal.
            signal = np.where(signal * micro > 0.,
                              np.copysign(np.hypot(signal, micro), signal), signal + micro)
        else:
            signal += micro
    return .065 * np.tanh(signal / .065)


def contrast(rgb, amount, detail=None):
    """Adjust print lightness in linear sRGB, pivoting at 18% gray."""
    if not amount and detail is None:
        return rgb
    r, g, b = np.moveaxis(rgb, -1, 0)
    gray = g + SRGB_LUMA[0] * (r - g) + SRGB_LUMA[2] * (b - g)
    root = np.sqrt(np.clip(gray, 0., 1.))
    scale = 1.
    if detail is not None:
        # Apply local changes first so lowering global contrast compresses
        # the enhanced detail along with the rest of the picture.
        scale = 1. + (1. - root) * 3.6 * detail * (1. - .8 * root * root)
        root *= scale
    # An S-curve on square-root lightness. The cubic fixes black, mid-gray
    # and white, with positive slope across the whole slider range.
    if amount:
        slope = (1.6 * amount / 100.) * (root - np.sqrt(np.float32(.18)))
        scale *= 1. + (1. - root) * slope
    return apply_tone_gain(rgb, gray, scale * scale)


def apply_tone_gain(rgb, gray, gain):
    # Scale all channels together. Ease increases near the brightest channel's
    # limit without clipping extended colors carried through to ProPhoto TIFF.
    r, g, b = np.moveaxis(rgb, -1, 0)
    peak = np.maximum(np.maximum(r, g), b)
    room = np.clip((1. - peak) / np.maximum(1. - gray, 1e-6), 0., 1.)
    gain = np.where(gain > 1., 1. + (gain - 1.) * room, gain)
    return rgb * gain[..., None]


def _limit_gain(gain, gray, low, high):
    """Ease chroma increases into gamut boundaries without clipping HDR values."""
    lower = low / np.maximum(gray - low, 1e-6)
    upper = (1. - high) / np.maximum(high - gray, 1e-6)
    room = np.maximum(0., np.minimum(lower, upper))
    # Vibrance and available room can both be zero for a saturated primary.
    return gain * room / np.maximum(gain + room, 1e-12)


def vibrance(rgb, value):
    """Favor muted colors, scaling linear sRGB chroma about constant luminance."""
    if value == 0:
        return rgb
    r, g, b = np.moveaxis(rgb, -1, 0)
    low = np.minimum(np.minimum(r, g), b)
    high = np.maximum(np.maximum(r, g), b)
    spread = high - low
    # Relative channel spread gives the same weight across exposure changes.
    relative = np.minimum(1., spread / np.maximum(high + low, 1e-6))
    weight = 1. - relative * relative
    # The difference form keeps exactly neutral inputs bit-for-bit neutral.
    rg = r - g
    gb = g - b
    gray = g + SRGB_LUMA[0] * rg - SRGB_LUMA[2] * gb
    if value > 0:
        # Smooth hue protection centered on orange. This is a color heuristic
        # that also affects warm paint and foliage, not a face detector.
        warm = np.minimum(1.5 * rg, 3. * gb) / np.maximum(spread, 1e-6)
        warm = np.clip(warm, 0., 1.)
        weight *= 1. - .45 * warm * warm * (3. - 2. * warm)
        gain = _limit_gain((value / 100.) * weight, gray, low, high)
    else:
        # At -100 the most saturated colors retain half their chroma.
        gain = (value / 200.) * (1. + weight)
    out = rgb - gray[..., None]
    out *= gain[..., None]
    out += rgb
    return out


def saturate(rgb, value):
    """Adjust final color including scanner toning. Zero is a precise bypass."""
    if value == 0:
        return rgb
    gray = rgb @ SRGB_LUMA
    if value == -100:
        return np.repeat(gray[..., None], 3, axis=-1)
    chroma = rgb - gray[..., None]
    gain = value / 100.
    if value > 0:
        gain = _limit_gain(gain, gray, rgb.min(axis=2), rgb.max(axis=2))[..., None]
    return rgb + gain * chroma
