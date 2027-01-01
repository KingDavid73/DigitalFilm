"""Enlarger transmission, paper exposure, development and reflected print light."""
from dataclasses import dataclass
from functools import lru_cache
import math

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter


PAPERS = {'off': 'Off', 'endura': 'Kodak Endura Premier', 'crystal': 'Fuji Crystal Archive',
          'pearl': 'Fuji Pearl', 'fiber': 'Fiber', 'rc': 'RC'}
SILVER = ('fiber', 'rc')


def paper_settings(data):
    name = data.get('paper', 'off')
    if not isinstance(name, str) or name not in PAPERS:
        raise ValueError('Choose an available photographic paper.')
    result = dict(paper=name)
    for key, default, lo, hi in (('paper_amount', 100, 0, 100), ('paper_ev', 0., -2, 2),
                                 ('paper_yellow', 0, -50, 50), ('paper_magenta', 0, -50, 50),
                                 ('paper_contrast', 0, -100, 100), ('paper_enlargement', 6, 1, 16)):
        v = data.get(key, default)
        if (type(v) not in (float, int) or not lo <= v <= hi
                or (key != 'paper_ev' and int(v) != v)):
            raise ValueError(f'{key} must be between {lo} and {hi}.')
        result[key] = float(v) if key == 'paper_ev' else int(v)
    return result


def print_fraction(s):
    return s.paper_amount * .01 if s.paper != 'off' and s.strength else 0.


def silver_print(s):
    return s.paper in SILVER and print_fraction(s) == 1.


@dataclass(frozen=True)
class _Paper:
    # Reflection density vs log10 paper exposure relative to a gray test strip.
    density: tuple
    spread: float              # effective emulsion / base scatter, paper µm
    veil: float                # fraction of light in the wide component
    sensitivity: tuple = ()    # approximate broad-band exposure weights
    dyes: tuple = ()           # overlap between reflection-density records


# Rounded, relative sensitometric models. Middle gray is balanced separately for
# each material. ENDURA follows the shape / limiting densities of E-4070 p. 4.
# Fuji uses estimated curves with response overlap informed by the Crystal Archive
# and Pearl spectral plots. The 'pearl' rendering models diffuse light only.
# Silver response spans are guided by ILFORD FB Classic / RC Deluxe grade 2.
# These are working approximations, not measured spectral device transforms.
_LOG_H = (-1.4, -.8, -.6, -.45, -.3, -.2, -.1, 0., .1, .2, .3, .4, .55, .75, 1.2)
_PROFILES = {
    'endura': _Paper((
        (.066,.067,.078,.108,.189,.300,.478,.735,1.094,1.510,1.928,2.318,2.620,2.742,2.755),
        (.070,.071,.081,.113,.196,.314,.490,.735,1.075,1.489,1.911,2.237,2.449,2.504,2.520),
        (.080,.081,.090,.126,.209,.324,.496,.735,1.060,1.463,1.893,2.223,2.390,2.434,2.445)),
        8.0, .030, ((.979,.019,.002),(.013,.961,.026),(.002,.017,.981)),
        ((.956,.039,.005),(.042,.922,.036),(.008,.064,.928))),
    'crystal': _Paper((
        (.062,.063,.070,.093,.171,.279,.461,.735,1.120,1.571,2.003,2.315,2.499,2.535,2.540),
        (.050,.051,.059,.081,.159,.271,.456,.735,1.121,1.558,1.997,2.318,2.508,2.540,2.545),
        (.046,.048,.055,.074,.151,.267,.450,.735,1.144,1.594,2.013,2.284,2.407,2.443,2.450)),
        6.5, .021, ((.988,.011,.001),(.012,.971,.017),(.001,.012,.987)),
        ((.973,.025,.002),(.035,.940,.025),(.005,.043,.952))),
    'pearl': _Paper((
        (.030,.031,.046,.091,.207,.336,.510,.735,1.041,1.448,1.946,2.211,2.375,2.392,2.400),
        (.037,.038,.055,.109,.221,.354,.521,.735,1.055,1.470,1.924,2.158,2.302,2.332,2.350),
        (.047,.049,.064,.126,.243,.370,.534,.735,1.031,1.409,1.831,2.066,2.228,2.263,2.280)),
        12., .064, ((.972,.025,.003),(.015,.953,.032),(.002,.020,.978)),
        ((.947,.047,.006),(.048,.909,.043),(.008,.073,.919))),
    'fiber': _Paper((
        (.049,.051,.065,.113,.222,.337,.507,.735,1.004,1.292,1.549,1.749,1.943,2.025,2.080),),
        10., .045),
    'rc': _Paper((
        (.032,.034,.046,.080,.179,.302,.481,.735,1.042,1.369,1.670,1.922,2.113,2.188,2.200),),
        6., .020),
}


def _optics(profile, enlargement, pitch):
    # Lens spot referred back to the film. A contact print has no projection
    # lens; the physical paper scatter then spans more of the original frame.
    lens = 0. if enlargement == 1 else 2.7 * (1. + 1./enlargement)
    core = math.hypot(lens, profile.spread / enlargement) / pitch
    veil = profile.veil + (0. if enlargement == 1 else .012)
    return core, 3. * core, veil


def paper_padding(settings, pitch):
    if not print_fraction(settings):
        return 0
    _, wide, _ = _optics(_PROFILES[settings.paper], settings.paper_enlargement, pitch)
    return int(3.5 * wide + .5)


@lru_cache(maxsize=5)
def _curves(paper):
    density = _PROFILES[paper].density
    grid = np.linspace(_LOG_H[0], _LOG_H[-1], 16385)
    return PchipInterpolator(_LOG_H, density, axis=1)(grid).astype('f')


def _response(h, curve):
    x = np.clip((h - _LOG_H[0]) * ((len(curve)-1) / (_LOG_H[-1]-_LOG_H[0])), 0., len(curve)-1)
    i = np.minimum(x.astype('i'), len(curve)-2)
    return curve[i] + (x - i.astype('f')) * (curve[i+1] - curve[i])


def _project(relative, optics):
    # Project transmitted LIGHT. Blurring a log-density record itself would
    # underestimate the light contributed by a narrow, relatively clear line.
    core, wide, veil = optics
    flux = np.power(10., np.clip(-relative, -5., 5.))
    if wide < .5/3.5:
        return flux
    spread = gaussian_filter(flux, wide, truncate=3.5)
    focused = gaussian_filter(flux, core, truncate=3.5) if core >= .5/3.5 else flux
    return focused + veil * (spread - focused)


def expose_paper(layers, stock, slopes, settings, pitch):
    """Print the developed film density records, before any scanner conversion.

    Calibrate the lamp and base mask to each stock's 18% patch. Compensation
    for negative contrast is fixed per stock, never estimated per image band.
    """
    key = settings.paper
    profile = _PROFILES[key]
    silver = key in SILVER
    mono = len(layers) == 1
    optics = _optics(profile, settings.paper_enlargement, pitch)
    # Normalized effective printing gradient after matching the negative to
    # the paper's range. For a positive, copy onto a virtual internegative:
    # the slide's density excursion has opposite sign; log10(.18) anchors it.
    gradient = (.54 if silver else .445) * stock.contrast
    if stock.reversal:
        gradient *= math.log10(.18)
    flux = []
    for i, layer in enumerate(layers):
        relative = (layer - stock.gray[i]) * np.float32(gradient / slopes[i])
        flux.append(_project(relative, optics))
    # Switch Azure exchanges red and blue dye couplers. The stock scanner
    # accounts for that in its matrix, while paper sees the dyes directly.
    if settings.stock == 'switchazure':
        flux[0], flux[2] = flux[2], flux[0]
    tables = _curves(key)
    # ±100 changes the effective exposure range around middle gray. The
    # silver endpoints approximate a soft and a hard multigrade filter.
    grade = 2.**(settings.paper_contrast * (.0084 if silver else .005))
    exposure = math.log10(2.) * settings.paper_ev
    if silver or mono:
        # The silver paper is predominantly blue / green sensitive. A
        # color negative's orange mask has already been neutralized above.
        beam = flux[0] if mono else .05*flux[0] + .64*flux[1] + .31*flux[2]
        log_h = np.log10(beam) * grade + exposure
        if silver or not (settings.paper_yellow or settings.paper_magenta):
            d = _response(log_h, tables[0 if silver else 1])
            return np.repeat(np.power(10., -d)[..., None], 3, axis=2)
        flux = [beam, beam, beam]

    # Relative yellow / magenta filtration subtracts blue / green lamp
    # exposure. One control unit represents .003 optical density here.
    filters = (0., -.003*settings.paper_magenta, -.003*settings.paper_yellow)
    densities = []
    for channel, weights in enumerate(profile.sensitivity):
        beam = weights[0]*flux[0] + weights[1]*flux[1] + weights[2]*flux[2]
        h = np.log10(beam) * grade + (exposure + filters[channel])
        # Keep the same neutral reference curve on either side of zero
        # filtration when printing a single silver record on color paper.
        densities.append(_response(h, tables[1 if mono else channel]))
    # Overlapping dye absorption adds in density space. Convert the
    # reflected-light approximation back to linear display primaries.
    reflection = np.stack(densities, axis=2) @ np.asarray(profile.dyes, dtype='f').T
    return np.power(10., -reflection)
