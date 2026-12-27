"""Linear sensor separation for X-Trans RAFs behind a 590 nm long-pass filter.

These are overlapping sensor responses, not three isolated spectral bands.
No daylight camera matrix, visible-light foliage detection or sky masks here.
"""
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter


def ratios(data):
    """Log2 green/red and blue/red, excluding deep noise and clipped channels."""
    good = data[(data.min(axis=-1) > 110) & (data.max(axis=-1) < 64000)].astype('f')
    return np.log2(good[:, 1:] / good[:, :1])


def gains_for(neutral):
    # Keep sensor green fixed so a spot correction cannot re-meter the photo.
    g, b = neutral
    return np.exp2(np.clip([g, 0., g - b], -4., 4.)).astype('f')


def xe1_daylight(samples):
    """590 nm X-E1 daylight reference, with a bounded per-scene correction."""
    # The cloud highlights in three RAFs from one conversion gave consistent
    # G/R and B/R ratios. Leave a little headroom for cooler diffuse light.
    prior = np.array([-1.255, -2.705], 'f')
    valid = samples[(samples.min(axis=-1) > 110) & (samples.max(axis=-1) < 64000)]
    if len(valid) < 800:
        return gains_for(prior)
    # Only trust coherent diffuse highlights near this camera's reference.
    # In a frame filled with foliage, do not balance against the leaves.
    bright = valid[valid[:, 0] >= np.percentile(valid[:, 0], 98)]
    colors = ratios(bright)
    center = np.median(colors, axis=0)
    spread = np.median(np.abs(colors - center), axis=0)
    distance = np.max(np.abs(center - prior) / [.14, .28])
    scatter = np.max(spread / [.065, .14])
    trust = .50 * max(0., 1. - distance**2) * max(0., 1. - scatter**2)
    return gains_for(prior + (center - prior) * float(trust))


@dataclass
class IRCalibration:
    gains: np.ndarray
    meter: float
    limited: bool
    xe1: bool = False

    @classmethod
    def estimate(cls, samples, camera=''):
        """One robust neutral and exposure for all previews, crops and stocks."""
        values = ratios(samples)
        gains = np.ones(3, 'f')
        limited = True
        xe1 = camera.strip().upper() == 'X-E1'
        if len(values) >= 32:
            lo, hi = np.percentile(values[:, 1], [5, 95])
            limited = bool(hi - lo < .32)
        if xe1:
            gains = xe1_daylight(samples)
        elif len(values) >= 32:
            # Bracket the two ends of the spectrum in log space. Place the
            # neutral nearer the visible end so dominant foliage retains color.
            mid = lo + .33 * (hi - lo)
            band = np.abs(values[:, 1] - mid) <= max(.06, .055 * (hi - lo))
            # A bimodal scene might have no useful samples at the pivot.
            g = (np.median(values[band, 0]) if band.sum() >= 16 else
                 np.median(values[:, 0] - .42 * (values[:, 1] - mid)))
            gains = gains_for((g, mid))
        elif samples.size:
            # Fallback permits a readable preview of single-color dark frames.
            means = samples.reshape(-1, 3).mean(axis=0)
            if means.min() > 8:
                gains = gains_for(np.log2(means[1:] / means[0]))
        y = (samples.astype('f') * (gains / 65535.)) @ np.array([.38,.32,.30], 'f')
        white = max(float(np.percentile(y, 99)), 1e-5)
        meter = float(np.clip(np.log2(.78 / white), -1.5, 3.5))
        return cls(gains, meter, limited, xe1)

    def balance(self, pixels, point):
        warning = ' / Low color separation' if self.limited else ''
        if point is None:
            return self.gains, ('X-E1 daylight' if self.xe1 else 'Auto balance') + warning
        h, w = pixels.shape[:2]
        x, y = round(point[0] * (w-1)), round(point[1] * (h-1))
        radius = max(2, round(min(w,h) * .004))
        patch = pixels[max(0,y-radius):y+radius+1, max(0,x-radius):x+radius+1]
        values = ratios(patch)
        if len(values) < .5 * patch.shape[0] * patch.shape[1]:
            return self.gains, 'Auto / Pick a lighter, unclipped patch'
        return gains_for(np.median(values, axis=0)), 'Sampled neutral' + warning


# Exposure changes in stops relative to a balanced neutral. Positive IR
# contrast and negative IR contrast have separate dye trajectories.
_PRINTS = {
    #                 IR-rich           visible-rich       record gain
    'ir590gold':   ((1.17, .12,-2.75), (-2.45,-.16,1.73), (1., .33, .0)),
    'ir590snow':   (( .91, .92,  .95), (-2.30,-.06,1.86), (1., 1., 1.)),
    'ir590violet': (( .24,-1.65,1.37), ( 1.89, .02,-1.23), (.56, .0, 1.)),
    'ir590mint':   ((-2.2,  .83, .34), ( 1.85,-.47,-1.70), (.0, 1., .7)),
}


def sensor_records(rgb, settings, pitch, exposure_scale=1., xe1=False):
    """Map balanced, linear camera channels to nonnegative film exposures."""
    r, g, b = np.moveaxis(rgb, -1, 0)
    y = .38 * r + .32 * g + .30 * b
    # Under the long-pass, nominal blue sites are strongly NIR weighted.
    # Ratios preserve texture in common illumination. The small floor fades
    # unstable chroma in deep shadows, and tanh bounds extreme ratios.
    # Express the floor in sensor units so exposure edits preserve the ratio.
    floor = .0025 * exposure_scale
    d = np.log2((b + floor) / (r + floor))
    residual = np.log2((g + floor) / (r + floor)) - .42 * d
    if settings.denoise is not False and pitch < 40.:
        sigma = min(1.1, 11. / pitch)
        d = gaussian_filter(d, sigma, truncate=3.5)
        residual = gaussian_filter(residual, sigma, truncate=3.5)
        if xe1:
            # The blue samples can be only a few dozen raw code values above
            # black in clear sky. Average ratios further on smooth areas.
            # A large local change protects fine branches and skyline edges.
            radius = min(2.4, 26. / pitch)
            average = gaussian_filter(d, radius, truncate=3.5)
            weight = .90 / (1. + ((d - average) / .17)**2)
            d += weight * (average - d)
            residual += weight * (gaussian_filter(residual, radius, truncate=3.5) - residual)
    if (xe1 and settings.stock == 'ir590aero' and settings.ir_filter in ('river', 'garden')
            and settings.denoise is not False and pitch < 85.):
        # The brighter blues in the two reference looks amplify low-frequency
        # sensor noise. Smooth only negative ratios close to their local mean.
        # This stage follows the source scale even as output size changes.
        average = gaussian_filter(d, min(6., 64. / pitch), truncate=3.5)
        consistent = np.clip(-4. * d, 0., 1.) / (1. + ((d - average) / .14)**2)
        d += .95 * consistent * (average - d)
        del average, consistent
    separation = settings.ir_separation / 100.
    if xe1:
        # X-E1 cloud shadow extends further above neutral than on the sky
        # side. Give that shoulder a gentler onset than the visible-rich side.
        mix = d + .55 * residual
        t = np.clip((mix - .34) / .76, 0., 1.)
        warm = separation * np.tanh(1.39 * mix) * t*t*(3. - 2.*t)
        sky = np.maximum(-d, 0.)
        cool = separation * np.tanh(2.65 * sky * (sky*sky / (sky*sky + .082)))
        chroma = warm - cool
    else:
        # Suppress weak color differences on pavement, rock and other neutrals.
        chroma = separation * np.tanh(1.64 * d * (d*d / (d*d + .092)))
        warm = np.maximum(chroma, 0.)
        cool = np.maximum(-chroma, 0.)
    yellow = separation * np.tanh(3.0 * residual)
    gain = settings.ir_gain
    balance = settings.ir_balance / 100.
    key = settings.stock
    if key == 'ir590mono':
        return (y * np.exp2(.98 * warm - 1.60 * cool + gain * (.5 + .5 * np.tanh(1.+chroma))))[..., None]
    if key in _PRINTS:
        pos, neg, weight = _PRINTS[key]
        records = np.empty_like(rgb)
        for i in range(3):
            shift = pos[i]*warm + neg[i]*cool + gain*weight[i]
            if i == 0 and key == 'ir590violet':
                shift += .72 * max(0., balance) * warm
            if i == 1:
                shift += (.07 if key == 'ir590snow' else .56) * yellow + .90 * balance * warm
            if i == 2:
                shift -= (.04 if key == 'ir590snow' else .28) * yellow + .40 * balance * warm
            records[..., i] = y * np.exp2(shift)
        return records
    # Kodak 1443 order: NIR -> R, visible red -> G, visible green -> B.
    # 590 nm loses most true green. Estimate its record from the surviving
    # short-wavelength tail, reducing the common IR signal in both proxies.
    # Log slopes compensate for different steepness of the three slide curves.
    ir = 1.36 * warm - 2.27 * cool + gain
    red = -1.97 * warm + .57 * cool - .32 * yellow + (1.30 * balance + 1.54 * max(0., balance)) * warm
    green = -2.21 * warm + 1.74 * cool + .43 * yellow - .64 * abs(balance) * warm
    if xe1 and key == 'ir590aero' and settings.ir_filter == 'classic':
        # Preserve the previous X-E1 render for existing edits.
        shadow = .18 / (.18 + y)
        muted = shadow * shadow * np.maximum(0., separation - warm - cool)
        ir += (.41 - .60 * shadow) * warm - .26 * cool - .82 * muted
        red += (.60 * shadow - .43) * warm - .13 * cool + .22 * muted
        green += (.79 - .66 * shadow) * warm + .31 * cool + 1.25 * muted
    elif xe1 and key == 'ir590aero':
        # The scans move from deep crimson into pink as exposure rises.
        # Retain variation where the common NIR response is nearly saturated.
        shadow = .18 / (.18 + y)
        lit = np.clip((.72 - shadow) * 2.8, 0., 1.)
        lit = lit * lit * (3. - 2. * lit)
        excess = np.tanh(2.4 * (mix - 1.16))
        ir += (-.58 + .87 * lit + .38 * excess) * warm
        red += (-1.08 + 1.23 * lit - .31 * excess) * warm
        green += (1.08 + .36 * lit - .17 * excess) * warm
        # The visible-rich side goes from navy to a paler blue instead of
        # keeping the same saturation through the highlights.
        ir += (.57 + 1.42 * lit) * cool
        red += (-.90 + .82 * lit) * cool
        green += (-1.13 + 1.22 * lit) * cool
        # Weak, low-luminance signals pick up a deeper blue. Bright gray
        # tones need a separate balance close to the shoulder of each layer.
        muted = np.maximum(0., separation - warm - cool) / max(1., separation)
        depth = shadow * shadow * muted
        light = np.maximum(0., .56 - shadow) * muted
        ir += 4.18 * light - 2.98 * depth
        red += 2.39 * light - 1.58 * depth
        green += 2.49 * light + 1.36 * depth
        # The base fit is the orange #16 look. These are color interpretations
        # of different taking filters, applied before the reversal curves.
        # Only the light transmitted at capture is available.
        if settings.ir_filter == '15':
            ir += -.13 * warm + .28 * cool - .28 * depth
            red -= .22 * warm + .31 * cool
            green += .55 * warm + .35 * cool + .44 * muted
        elif settings.ir_filter == '21':
            ir += .12 * warm - .66 * cool
            red += .04 * warm + .72 * cool + .66 * depth
            green -= .77 * warm + .24 * cool + .38 * depth
        elif settings.ir_filter == 'river':
            # Match the orange-filter scan's blue daylight and luminous whites.
            pale = np.clip((.51 - shadow) * 5., 0., 1.)
            pale = pale * pale * (3. - 2. * pale)
            ir += (-.11 + .73 * lit + .33 * excess) * warm + (-3.12 + 3.08 * lit) * cool
            red += -.14 * warm + (1.82 - .78 * lit) * cool
            green += .20 * warm + 2.60 * cool
            ir += (1.96 * pale - 1.03) * muted
            red += 1.09 * pale * muted
            green += 1.09 * pale * muted
        elif settings.ir_filter == 'garden':
            # The garden edit is brighter and cleaner, with turquoise
            # highlights against pink foliage. Keep the sky response separate.
            ir += 1.49 * warm + .08 * cool + .06 * muted
            red += .51 * warm + 2.65 * cool + .62 * muted
            green += .74 * warm + 1.64 * cool + .38 * muted
    if key == 'ir590rose':
        red += (1.04 - 1.25 * max(0., balance)) * warm + .53 * cool
        green += 2.10 * warm + .20 * cool
    value = np.log2(np.maximum(y, 1e-7) / .18)
    softness = .87 if key == 'ir590rose' else 1.
    records = np.empty_like(rgb)
    for i, (factor, shift) in enumerate(((.54, ir), (.58, red), (.51, green))):
        records[..., i] = .18 * np.exp2((value + shift) * (factor * softness))
    return records



