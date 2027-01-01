"""Digital Film stock data. Each profile uses log10 exposure and optical density."""
from dataclasses import dataclass, replace
from functools import cached_property

import numpy as np
from scipy.interpolate import PchipInterpolator


@dataclass(frozen=True)
class PrintLook:
    """Creative (200%) or Bold (300%) print. Rows are lightness anchors, columns RGB."""
    saturation: float
    anchors: tuple

    @cached_property
    def table(self):
        # Work in a square-root encoding for finer control near black. Tabulate
        # in linear light so the renderer can use the same interpolation as film.
        x = (0., .12, .25, .42, .65, .85, 1.)
        values = PchipInterpolator(x, self.anchors)(np.sqrt(np.linspace(0., 1., 16384)))
        return np.square(values).astype('f').T.copy()


@dataclass(frozen=True)
class Stock:
    name: str
    slug: str
    description: str
    box: str
    color: str
    curves: np.ndarray
    reference: float | tuple
    sensitivity: np.ndarray
    gamma: tuple
    scanner: np.ndarray
    rms: float
    cloud: float
    blur: float
    spread: float
    softening: tuple
    acutance: tuple
    print_look: PrintLook
    bold_look: PrintLook
    contrast: float = 1.
    reversal: bool = False
    halo: float = 0.
    capacity: float = 2.85
    experimental: bool = False
    hint: str = ''
    infrared: bool = False

    @cached_property
    def characteristic(self):
        return PchipInterpolator(self.curves[:, 0], self.curves[:, 1:])

    @cached_property
    def density_table(self):
        x = np.linspace(self.curves[0, 0], self.curves[-1, 0], 16384)
        return self.characteristic(x).astype('f').T.copy()

    @cached_property
    def base(self):
        return self.curves[:, 1:].min(axis=0).astype('f')

    @cached_property
    def gray(self):
        response = self.characteristic(self.reference).astype('f')
        return response.diagonal() if response.ndim == 2 else response

    def metadata(self, key):
        return dict(id=key, name=self.name, description=self.description, color=self.color, box=self.box,
                    experimental=self.experimental, monochrome=self.sensitivity.shape[0] == 1,
                    hint=self.hint, infrared=self.infrared, reversal=self.reversal,
                    color_response=key in COLOR_RESPONSE)


# Only these stocks have both color interaction and spectral response profiles.
COLOR_RESPONSE = frozenset(('portra400', 'gold200', 'pro400h', 'ektar100',
                            'ektachrome100', 'velvia50', 'cinestill800t'))


def separation(inverse, amount):
    return np.eye(3, dtype='f') * (1 - amount) + np.array(inverse, dtype='f') * amount


# Approximate readings of the three Status M density curves from E-4050, p. 4.
# First column is log10(lux seconds), then records in red, green, blue order.
PORTRA_CURVES = np.array([
    [-3.397, .220, .646, .867], [-3.194, .226, .651, .874],
    [-3.004, .234, .659, .888], [-2.801, .249, .678, .938],
    [-2.598, .298, .734, 1.037], [-2.394, .389, .829, 1.160],
    [-2.205, .488, .935, 1.278], [-2.001, .591, 1.049, 1.405],
    [-1.798, .696, 1.162, 1.533], [-1.595, .804, 1.276, 1.661],
    [-1.446, .882, 1.357, 1.756], [-1.405, .904, 1.380, 1.781],
    [-1.202, 1.015, 1.493, 1.910], [-.999, 1.125, 1.605, 2.040],
    [-.795, 1.237, 1.717, 2.171], [-.606, 1.344, 1.821, 2.292],
    [-.402, 1.458, 1.933, 2.422], [-.199, 1.573, 2.043, 2.552],
    [.004, 1.689, 2.153, 2.684], [.194, 1.798, 2.257, 2.807],
    [.397, 1.915, 2.367, 2.938], [.546, 2.003, 2.449, 3.037],
])

PORTRA = Stock(
    'Kodak Portra 400', 'Portra400', '120 film · Color negative · C-41', '400', '#f4bf62',
    PORTRA_CURVES, -1.44,
    sensitivity=np.array([[1.403452, -.372909, -.030543],
                          [-.024365, .880772, .143593],
                          [-.000841, -.035201, 1.036042]], dtype='f'),
    gamma=(.533, .555, .635),
    scanner=separation([[1.180457, -.168299, -.012158],
                        [-.067104, 1.250441, -.183337],
                        [-.013618, -.076524, 1.090142]], .68),
    rms=.010, cloud=4.6, blur=5.745, spread=25.083,
    softening=(.894, .809, .780), acutance=(.096, .232, .260),
    # Soft teal blacks, peach midtones and a warm paper white.
    print_look=PrintLook(.88, (
        (.079, .105, .116), (.145, .171, .178), (.281, .286, .264),
        (.511, .459, .402), (.777, .697, .598), (.934, .854, .756), (.995, .955, .869))),
    bold_look=PrintLook(.77, (
        (.124, .165, .183), (.179, .221, .229), (.311, .316, .285),
        (.559, .486, .402), (.842, .724, .573), (.969, .851, .692), (1., .937, .821))),
)

# Kodak E-4046 p. 4. Daylight, C-41, Status M. The granularity is estimated.
EKTAR = Stock(
    'Kodak Ektar 100', 'Ektar100', '120 film · Color negative · C-41', '100', '#ef7764',
    np.array([
        [-2.84,.209,.634,.844], [-2.64,.215,.638,.869], [-2.44,.222,.642,.873],
        [-2.24,.240,.661,.908], [-2.04,.282,.707,.994], [-1.84,.362,.791,1.119],
        [-1.64,.461,.903,1.233], [-1.44,.566,1.021,1.387], [-1.24,.679,1.141,1.516],
        [-1.04,.804,1.256,1.645], [-.84,.930,1.373,1.776], [-.64,1.044,1.491,1.908],
        [-.44,1.153,1.609,2.046], [-.24,1.262,1.722,2.181], [-.04,1.375,1.828,2.313],
        [.16,1.478,1.932,2.436], [.36,1.582,2.033,2.554], [.56,1.682,2.131,2.670],
        [.76,1.773,2.227,2.790], [.96,1.853,2.320,2.919], [1.16,1.933,2.413,3.065],
    ]), -.84,
    sensitivity=np.array([[1.445497, -.414092, -.031405],
                          [-.049202, .900586, .148616],
                          [.002847, -.044876, 1.042029]], dtype='f'),
    gamma=(.592, .585, .662),
    scanner=separation([[1.144439, -.127154, -.017285],
                        [-.043984, 1.228538, -.184554],
                        [-.016919, -.065523, 1.082442]], 1.20),
    rms=.0065, cloud=3.8, blur=6.161, spread=42.071,
    softening=(1.1042, .9521, .7318), acutance=(.2215, .2994, .1372), contrast=1.055,
    # Strong red separation, cool low values and a bright upper midrange.
    print_look=PrintLook(1.22, (
        (.027, .023, .054), (.071, .088, .134), (.196, .239, .289),
        (.463, .424, .404), (.779, .679, .580), (.943, .879, .795), (.999, .979, .936))),
    bold_look=PrintLook(1.47, (
        (.017, .008, .061), (.041, .065, .157), (.139, .213, .321),
        (.490, .406, .366), (.862, .715, .557), (.974, .904, .795), (1., .988, .919))),
)

# Fujifilm AF3-0221E2 sections 17–21. Slide densities fall with exposure.
VELVIA = Stock(
    'Fujichrome Velvia 50', 'Velvia50', '120 film · Color slide · E-6', '50', '#79cd99',
    np.array([
        [-2.85,3.34,3.80,3.70], [-2.4,3.33,3.78,3.68], [-2.,3.29,3.65,3.55],
        [-1.8,3.23,3.45,3.38], [-1.65,3.1,3.12,3.08], [-1.5,2.77,2.69,2.61],
        [-1.3,2.26,2.20,2.14], [-1.15,1.84,1.83,1.80], [-1.,1.57,1.52,1.52],
        [-.8,1.24,1.18,1.18], [-.6,.93,.89,.90], [-.5,.78,.74,.75],
        [-.3,.52,.50,.51], [-.15,.39,.34,.36], [0,.29,.24,.27],
        [.20,.195,.183,.19], [.45,.15,.145,.15], [.95,.14,.14,.15],
    ]), -.57,
    sensitivity=np.array([[1.496509, -.461985, -.034524],
                          [-.046949, 1.026356, .020593],
                          [.000104, -.077924, 1.077820]], dtype='f'),
    gamma=(), reversal=True, capacity=3.85,
    scanner=separation([[1.107175, -.076511, -.030664],
                        [-.049364, 1.079312, -.029948],
                        [-.012989, -.025029, 1.038018]], .78),
    rms=.009, cloud=3.8, blur=5.435, spread=28.93,
    softening=(1.067,)*3, acutance=(.298,)*3,
    # Deep blue-violet shadows, emphatic greens and a cool luminous shoulder.
    print_look=PrintLook(1.24, (
        (.021, .008, .055), (.091, .065, .153), (.188, .237, .336),
        (.369, .478, .535), (.651, .753, .761), (.881, .914, .911), (.991, .998, .983))),
    bold_look=PrintLook(1.48, (
        (.024, .017, .071), (.084, .068, .190), (.149, .207, .395),
        (.320, .496, .636), (.648, .824, .800), (.906, .958, .949), (.994, 1., .998))),
)

# Color negative inspired by 800T. 5219 ECN-2 is a proxy for the unpublished
# response in C-41. The 3200 K reference is partly compensated for camera WB.
CINE = Stock(
    'CineStill 800T', 'CineStill800T', '120 film · Tungsten · Approximation', '800T', '#85b8e9',
    np.array([
        [-4.,.18,.58,.84], [-3.5,.195,.595,.86], [-3.2,.222,.64,.92],
        [-3.,.257,.69,.97], [-2.8,.308,.754,1.045], [-2.6,.373,.845,1.143],
        [-2.4,.455,.94,1.25], [-2.,.632,1.15,1.45], [-1.6,.80,1.36,1.65],
        [-1.2,.97,1.56,1.85], [-.8,1.14,1.77,2.06], [-.4,1.32,1.97,2.26],
        [0,1.49,2.17,2.44], [.40,1.66,2.36,2.61], [.75,1.79,2.49,2.72],
        [1.,1.86,2.56,2.76],
    ]), -1.55,
    sensitivity=np.array([[1.446898, -.416816, -.030082],
                          [-.010592, .972479, .038113],
                          [-.008737, .023047, .985690]], dtype='f') *
                np.array([[.87], [1.], [1.17]], dtype='f'),
    gamma=(.435, .518, .505),
    scanner=separation([[1.146587, -.112005, -.034582],
                        [-.078125, 1.132774, -.054649],
                        [-.006639, -.133286, 1.139925]], .74),
    rms=.0115, cloud=5.2, blur=5.35, spread=20.,
    softening=(.65,.74,.90), acutance=(.10,.11,.025), contrast=.97, halo=55.,
    # Crossed shadow and highlight balances for mixed night lighting.
    print_look=PrintLook(1.13, (
        (.016, .046, .081), (.059, .149, .198), (.123, .304, .357),
        (.302, .463, .514), (.749, .606, .614), (.976, .792, .714), (1., .964, .866))),
    bold_look=PrintLook(1.27, (
        (.023, .061, .099), (.046, .156, .232), (.100, .335, .438),
        (.231, .510, .544), (.829, .587, .586), (.985, .743, .610), (1., .935, .771))),
)

# Kodak F-4017 pp. 7–9. 120 400TX, D-76 eight-minute curve. Net RMS is
# published for HC-110. The monochrome record is sampled once for all channels.
TRIX = Stock(
    'Kodak Tri-X 400', 'TriX400', '120 film · Black & white · D-76', 'TX', '#deddd5',
    np.array([
        [-3.45,.182], [-3.15,.19], [-3.,.20], [-2.8,.222], [-2.6,.263],
        [-2.4,.33], [-2.2,.42], [-2.,.525], [-1.8,.632], [-1.6,.75],
        [-1.4,.87], [-1.2,.982], [-1.,1.105], [-.75,1.255], [-.5,1.40],
        [-.25,1.56], [0,1.70], [.35,1.94],
    ]), -1.48,
    sensitivity=np.array([[.232315, .232606, .535079]], dtype='f'),
    gamma=(.585,), scanner=np.ones((3,1), dtype='f'),
    rms=.017, cloud=4.9, blur=3.58, spread=21.1,
    softening=(1.26,), acutance=(.181,), contrast=1.16,
    print_look=PrintLook(1., tuple((v,)*3 for v in (.016, .046, .144, .386, .758, .935, .998))),
    bold_look=PrintLook(1., tuple((v,)*3 for v in (.017, .030, .082, .332, .852, .977, 1.))),
)

# E-7022 p. 4. The small wiggle at the blue toe is smoothed to keep the
# response monotone. The warm scan balance and spatial response are estimates.
GOLD = Stock(
    'Kodak Gold 200', 'Gold200', '120 film · Color negative · C-41', '200', '#edaa33',
    np.array([
        [-3.,.25,.65,.96], [-2.7,.26,.67,.963], [-2.5,.29,.702,.99],
        [-2.3,.34,.765,1.055], [-2.1,.413,.848,1.15], [-1.9,.51,.948,1.26],
        [-1.7,.61,1.055,1.38], [-1.5,.714,1.17,1.50], [-1.3,.82,1.28,1.64],
        [-1.1,.925,1.39,1.765], [-.9,1.03,1.505,1.87], [-.7,1.14,1.62,1.99],
        [-.5,1.25,1.735,2.11], [-.3,1.36,1.845,2.235], [-.1,1.48,1.96,2.36],
        [.1,1.58,2.055,2.46], [.3,1.66,2.14,2.55], [.55,1.74,2.22,2.64],
        [.85,1.83,2.31,2.74],
    ]), -1.14,
    sensitivity=np.array([[1.447008, -.418569, -.028439],
                          [-.042836, .877485, .165351],
                          [.025983, -.063754, 1.037771]], dtype='f'),
    gamma=(.53, .565, .59),
    scanner=separation([[1.144164, -.125281, -.018883],
                        [-.045186, 1.254326, -.209140],
                        [-.033565, -.051778, 1.085343]], .88)
            * np.array([[1.045], [1.006], [.935]], dtype='f'),
    rms=.0105, cloud=4.8, blur=5.9, spread=28.,
    softening=(.94, .83, .80), acutance=(.105, .155, .19), contrast=1.035,
    # Amber light, warm shadows and a creamy paper white.
    print_look=PrintLook(1.10, (
        (.055, .040, .039), (.134, .106, .098), (.308, .243, .191),
        (.539, .447, .367), (.790, .691, .604), (.955, .883, .804), (1., .986, .919))),
    bold_look=PrintLook(1.18, (
        (.088, .046, .035), (.182, .105, .085), (.389, .246, .164),
        (.636, .466, .326), (.888, .716, .577), (.987, .903, .788), (1., .983, .881))),
)

# AF3-176E §§16–20. Three effective records approximate the stock. The cyan
# correction layer is not available independently in the published density plot.
PRO400H = Stock(
    'Fujicolor Pro 400H', 'Pro400H', '120 film · Color negative · C-41', '400H', '#7dc5ad',
    np.array([
        [-3.58,.17,.68,.95], [-3.,.175,.685,.952], [-2.75,.19,.695,.97],
        [-2.5,.217,.73,1.00], [-2.3,.268,.795,1.067], [-2.1,.352,.886,1.16],
        [-1.9,.45,.98,1.26], [-1.7,.565,1.09,1.379], [-1.5,.68,1.205,1.495],
        [-1.25,.835,1.349,1.625], [-1.,.99,1.493,1.755], [-.75,1.145,1.64,1.884],
        [-.5,1.296,1.78,2.008], [-.25,1.44,1.912,2.14], [0.,1.58,2.045,2.269],
        [.25,1.714,2.17,2.39], [.50,1.85,2.29,2.51], [.67,1.94,2.37,2.61],
    ]), -1.44,
    sensitivity=np.array([[1.400214, -.348082, -.052132],
                          [-.070992, 1.015969, .055023],
                          [.024122, -.060285, 1.036163]], dtype='f'),
    gamma=(.61, .576, .535),
    scanner=separation([[1.177028, -.175247, -.001781],
                        [-.032002, 1.100088, -.068086],
                        [-.033934, -.046514, 1.080448]], .60)
            * np.array([[.975], [1.02], [1.008]], dtype='f'),
    rms=.004, cloud=4.25, blur=6.179, spread=55.,
    softening=(.703,)*3, acutance=(.094,)*3, contrast=.945,
    # Airy mint shadows, pastel midtones and a softly pink upper register.
    print_look=PrintLook(.81, (
        (.081, .116, .114), (.139, .199, .188), (.251, .346, .317),
        (.431, .552, .497), (.713, .786, .729), (.945, .921, .897), (.998, .982, .971))),
    bold_look=PrintLook(.70, (
        (.132, .192, .181), (.198, .293, .265), (.308, .451, .387),
        (.505, .676, .579), (.818, .873, .802), (.972, .954, .941), (1., .985, .976))),
)

# E-4000 pp. 3–4. Closely overlapping Status A records through the midscale.
# The chosen exposure reference places a middle gray near 0.9 gross density.
E100 = Stock(
    'Kodak Ektachrome E100', 'EktachromeE100', '120 film · Color slide · E-6', 'E100', '#70b7ea',
    np.array([
        [-2.82,3.24,3.60,3.76], [-2.6,3.22,3.57,3.72], [-2.4,3.15,3.49,3.64],
        [-2.2,3.00,3.32,3.40], [-2.,2.78,3.00,3.03], [-1.8,2.45,2.57,2.62],
        [-1.6,2.05,2.12,2.17], [-1.4,1.62,1.67,1.70], [-1.2,1.24,1.27,1.29],
        [-1.,.985,1.01,1.02], [-.8,.717,.74,.76], [-.6,.51,.53,.55],
        [-.4,.343,.36,.37], [-.2,.216,.23,.24], [0.,.145,.152,.16],
    ]), -.92,
    sensitivity=np.array([[1.561965, -.503985, -.057980],
                          [.031200, .942476, .026324],
                          [.032766, -.080027, 1.047261]], dtype='f'),
    gamma=(), reversal=True, capacity=3.68,
    scanner=separation([[1.064373, -.055123, -.009250],
                        [-.101703, 1.144064, -.042361],
                        [-.033331, -.033920, 1.067251]], .56),
    rms=.008, cloud=3.65, blur=7.137, spread=12.,
    softening=(.870, .780, .711), acutance=(0., .060, .104),
    # Cobalt shadows, berry reds and clear daylight whites.
    print_look=PrintLook(1.10, (
        (.015, .020, .054), (.080, .091, .159), (.212, .211, .309),
        (.435, .387, .481), (.733, .669, .708), (.925, .879, .909), (.998, .995, 1.))),
    bold_look=PrintLook(1.26, (
        (.019, .024, .079), (.051, .082, .190), (.163, .181, .352),
        (.437, .353, .526), (.812, .711, .755), (.961, .922, .936), (1., .997, .989))),
)

# Visible-light color negative. The manufacturer's comparison chart guides
# the record routing. These density curves and the grain scale are estimates.
PURPLE = Stock(
    'LomoChrome Purple', 'LomoChromePurple', '120 film · False color · C-41', 'LCP', '#bc90ed',
    np.array([
        [-3.30,.196,.612,.814], [-3.05,.202,.616,.819], [-2.85,.218,.622,.839],
        [-2.60,.253,.648,.898], [-2.35,.312,.721,1.021], [-2.10,.410,.833,1.157],
        [-1.85,.539,.964,1.302], [-1.60,.672,1.106,1.448], [-1.35,.815,1.256,1.603],
        [-1.10,.965,1.406,1.760], [-.85,1.119,1.561,1.928], [-.60,1.278,1.715,2.105],
        [-.35,1.421,1.862,2.284], [-.10,1.557,1.989,2.456], [.15,1.685,2.118,2.612],
        [.40,1.804,2.230,2.751], [.65,1.902,2.328,2.865], [.95,1.993,2.417,2.955],
    ]), -1.15,
    # Red stays red. Route green into blue and red, and blue mostly into
    # green. Express the mapping in the renderer's Rec.2020 input space.
    sensitivity=np.array([[.69, .30, .01], [.052, .186, .762], [.04, .69, .27]], dtype='f') @
                np.array([[1.660491, -.587641, -.072850],
                          [-.124551, 1.132900, -.008349],
                          [-.018151, -.100579, 1.118730]], dtype='f'),
    gamma=(.595, .605, .635),
    scanner=np.array([[1.056, -.044, -.012],
                      [-.020,  .965,  .018],
                      [-.020,  .146,  .918]], dtype='f'),
    rms=.0105, cloud=4.65, blur=6.9, spread=25.4,
    softening=(.92,.88,.87), acutance=(.115,.12,.12), contrast=1.045,
    print_look=PrintLook(1.21, (
        (.072, .037, .105), (.169, .104, .218), (.284, .227, .347),
        (.449, .408, .493), (.740, .659, .708), (.930, .835, .858), (.998, .952, .942))),
    bold_look=PrintLook(1.49, (
        (.100, .013, .132), (.205, .052, .269), (.301, .165, .431),
        (.511, .385, .587), (.824, .703, .809), (.969, .847, .895), (1., .941, .930))),
    experimental=True, hint='Purple foliage and mint skies',
)

# Ilford HP5 Plus, Nov 2018, pp. 1 and 5. The x-axis is relative log H.
# ILFOTEC HC 1+31 at 20 °C for 6.5 minutes. Grain and MTF are estimates.
HP5 = Stock(
    'Ilford HP5 Plus', 'HP5Plus', '120 film · Black & white · HC 1+31', 'HP5', '#a8caa5',
    np.array([
        [0.,.18], [.50,.184], [.75,.210], [.87,.230], [1.04,.275],
        [1.25,.348], [1.38,.407], [1.62,.544], [1.75,.630], [2.04,.826],
        [2.25,.964], [2.53,1.148], [2.75,1.285], [3.04,1.462],
        [3.25,1.600], [3.54,1.790], [3.75,1.921], [4.04,2.105], [4.1,2.14],
    ]), 2.25,
    sensitivity=np.array([[.305477, .321554, .372969]], dtype='f'),
    gamma=(.65,), scanner=np.ones((3,1), dtype='f'),
    rms=.015, cloud=4.8, blur=4.2, spread=23.,
    softening=(1.03,), acutance=(.125,), contrast=.98,
    # Soft paper black, open lower midtones, restrained paper white.
    print_look=PrintLook(1., tuple((v,)*3 for v in (.087, .158, .301, .473, .699, .845, .949))),
    bold_look=PrintLook(1., tuple((v,)*3 for v in (.110, .192, .355, .552, .762, .888, .942))),
)

# Ilford Delta 3200 Professional, June 2025, pp. 1, 3 and 5. Relative log H.
# DD-X 1+4 at EI 3200, estimated at 9.5 minutes between the 9 and 12 min traces.
DELTA3200 = Stock(
    'Ilford Delta 3200', 'Delta3200', '120 film · Black & white · DD-X', '3200', '#b7addc',
    np.array([
        [0.,.305], [.25,.315], [.54,.353], [.69,.396], [.79,.449],
        [.88,.500], [1.04,.599], [1.25,.750], [1.54,.951], [1.75,1.088],
        [2.04,1.268], [2.25,1.382], [2.53,1.524], [2.75,1.619],
        [3.03,1.732], [3.25,1.808], [3.53,1.906], [3.75,1.969],
        [4.05,2.030], [4.21,2.055],
    ]), 1.70,
    sensitivity=np.array([[.481340, .191855, .326805]], dtype='f'),
    gamma=(.665,), scanner=np.ones((3,1), dtype='f'),
    rms=.028, cloud=6.4, blur=6.1, spread=27.,
    softening=(1.03,), acutance=(.089,), contrast=1.17,
    # Darker lower midtones, bright practical lights, short paper shoulder.
    print_look=PrintLook(1., tuple((v,)*3 for v in (.025, .050, .118, .321, .701, .928, .980))),
    bold_look=PrintLook(1., tuple((v,)*3 for v in (.021, .034, .079, .231, .770, .966, .994))),
)

# EXPERIMENTAL FILMS

# AS-77, Figure 1 and p. 10. Approximate AR-5 Status A density readings
# in IR/red/green input order. Set the three gray exposures separately
# to bring each record near 1.1 D. RGB-derived IR is a visual proxy only.
AEROCHROME = Stock(
    'Aerochrome · RGB', 'AerochromeRGB', 'Simulated IR · Color slide', 'IR', '#fb5d86',
    np.array([
        [-1.90,3.49,3.66,3.31], [-1.65,3.44,3.50,3.27], [-1.45,3.43,3.29,3.22],
        [-1.20,3.31,2.80,3.03], [-1.00,3.15,2.23,2.39], [-.90,2.90,1.94,1.92],
        [-.80,2.54,1.60,1.40], [-.70,2.17,1.33,1.05], [-.60,1.78,1.07,.77],
        [-.50,1.40,.79,.57], [-.40,1.09,.59,.39], [-.30,.82,.43,.30],
        [-.20,.60,.31,.24], [-.10,.46,.26,.21], [0.,.36,.22,.19],
        [.20,.25,.19,.17], [.50,.18,.16,.15], [.94,.14,.13,.12],
    ]), (-.40, -.61, -.715),
    sensitivity=np.eye(3, dtype='f'), gamma=(), reversal=True, capacity=3.8,
    scanner=np.array([[.912, .047, .041], [.048, .883, .059],
                      [.086, .084, .874]], dtype='f'),
    rms=.023, cloud=5.3, blur=6.1, spread=27., softening=(.93,.84,.88),
    acutance=(.16,.15,.13),
    print_look=PrintLook(1.12, (
        (.047, .025, .071), (.119, .113, .172), (.288, .253, .332),
        (.558, .417, .518), (.796, .668, .739), (.945, .850, .904), (1., .967, .990))),
    bold_look=PrintLook(1.28, (
        (.055, .015, .079), (.136, .080, .171), (.313, .228, .372),
        (.630, .395, .592), (.891, .665, .819), (.978, .830, .947), (1., .949, .997))),
    experimental=True, hint='Crimson leaves and blue skies from RGB',
)

# Kodak F-13 p. 6, HIE small-tank D-76 curve, log ergs per square cm.
# Grain follows the 48 µm reading. The halo and its extent are stylistic.
HIE = Stock(
    'High Speed IR · RGB', 'HighSpeedIR-RGB', 'Simulated IR · Black & white', 'HIE', '#d4dae4',
    np.array([
        [-2.2,.12], [-2.,.15], [-1.8,.19], [-1.6,.235], [-1.4,.295],
        [-1.2,.392], [-1.,.52], [-.8,.67], [-.6,.835], [-.4,1.01],
        [-.2,1.18], [0.,1.34], [.2,1.48], [.4,1.59], [.6,1.69],
    ]), -.54,
    sensitivity=np.ones((1,3), dtype='f')/3, gamma=(.805,),
    scanner=np.ones((3,1), dtype='f'), rms=.018, cloud=5.65, blur=6.6, spread=31.,
    softening=(.985,), acutance=(.114,), contrast=1.13, halo=60.,
    print_look=PrintLook(1., tuple((v,)*3 for v in (.032, .072, .207, .453, .773, .942, .992))),
    bold_look=PrintLook(1., tuple((v,)*3 for v in (.022, .042, .141, .500, .879, .979, 1.))),
    experimental=True, hint='Pale foliage, dark skies and soft glow',
)

# KOLOR has a varying color effect. Model it as additional light reaching
# a C-41 negative, using Gold as a proxy for the undisclosed base stock.
KOLOR = replace(
    GOLD, name='Revolog Kolor', slug='RevologKolor', color='#ff84b5', box='KLR',
    description='Color washes · 12 variations', rms=.014, cloud=4.75, contrast=1.10,
    scanner=np.array([[1.14, -.11, -.03], [-.057, 1.20, -.143],
                      [-.023, -.067, 1.09]], dtype='f'),
    print_look=PrintLook(1.27, (
        (.042, .016, .065), (.093, .073, .152), (.205, .191, .331),
        (.454, .396, .528), (.748, .639, .749), (.922, .868, .901), (.998, .972, .961))),
    bold_look=PrintLook(1.59, (
        (.068, .016, .103), (.085, .032, .167), (.162, .106, .340),
        (.440, .291, .590), (.839, .585, .836), (.983, .870, .939), (1., .963, .993))),
    experimental=True, hint='Shifting washes of colored light',
)

# Experimental Lomo profiles. The film-guide comparisons inform hue and
# contrast. Curves, grain, light spread and scanner settings are estimates.
TURQUOISE = Stock(
    'LomoChrome Turquoise', 'LomoChromeTurquoise', '120 film · False color · C-41', 'LCT', '#35cfca',
    np.array([
        [-3.35,.20,.58,.83], [-3.00,.21,.59,.84], [-2.72,.23,.62,.87],
        [-2.48,.27,.68,.94], [-2.20,.38,.81,1.06], [-1.90,.53,.96,1.22],
        [-1.60,.70,1.13,1.40], [-1.30,.90,1.31,1.59], [-1.,1.11,1.49,1.78],
        [-.70,1.33,1.66,1.96], [-.40,1.55,1.81,2.13], [-.10,1.76,1.97,2.28],
        [.20,1.94,2.12,2.42], [.50,2.09,2.26,2.55], [.85,2.21,2.37,2.65],
    ]), -1.14,
    # Sky blue exposes red and part of green. Foliage also reaches the blue
    # record. Warm yellows build cyan, while red alone drives a deeper blue.
    sensitivity=np.array([[.005458, -.071013, 1.005555],
                          [.070734, .629453, .373813],
                          [1.452108, -.249914, -.231194]], dtype='f'),
    gamma=(.655, .59, .627),
    scanner=np.array([[1.135, -.133, -.092],
                      [-.142, 1.240, -.036],
                      [-.063, .080, 1.057]], dtype='f'),
    rms=.011, cloud=4.8, blur=6.45, spread=27.,
    softening=(.91, .86, .84), acutance=(.10, .15, .13), contrast=1.075,
    print_look=PrintLook(1.18, (
        (.029, .075, .077), (.061, .159, .156), (.141, .324, .324),
        (.344, .521, .497), (.731, .704, .672), (.938, .833, .774), (.998, .971, .896))),
    bold_look=PrintLook(1.36, (
        (.019, .093, .107), (.035, .205, .213), (.075, .386, .422),
        (.240, .592, .574), (.774, .735, .648), (.984, .811, .690), (1., .939, .808))),
    experimental=True, hint='Gold skies and turquoise skin',
)

# The virtual scan retains stronger reds against a muted, high-contrast base.
METROPOLIS = Stock(
    'LomoChrome Metropolis', 'LomoChromeMetropolis', '120 film · Color negative · C-41', 'LCM', '#bbbf86',
    np.array([
        [-3.25,.18,.59,.86], [-2.95,.19,.60,.87], [-2.70,.20,.62,.90],
        [-2.45,.24,.68,.97], [-2.20,.33,.79,1.08], [-1.95,.46,.93,1.22],
        [-1.70,.61,1.08,1.38], [-1.45,.78,1.24,1.55], [-1.20,.97,1.41,1.73],
        [-.95,1.16,1.58,1.90], [-.70,1.34,1.75,2.06], [-.45,1.51,1.91,2.20],
        [-.20,1.66,2.05,2.32], [.10,1.82,2.18,2.44], [.40,1.94,2.29,2.54],
        [.80,2.06,2.40,2.65],
    ]), -1.14,
    sensitivity=np.array([[1.467435, -.436619, -.030816],
                          [.008252, .940433, .051315],
                          [.033614, .020296, .946090]], dtype='f'),
    gamma=(.725, .694, .685),
    scanner=np.array([[1.116, -.093, -.023],
                      [-.042, 1.125, -.033],
                      [-.016, -.104, 1.036]], dtype='f'),
    rms=.010, cloud=4.25, blur=5.43, spread=24.,
    softening=(.90, .83, .77), acutance=(.17, .18, .16), contrast=1.195,
    print_look=PrintLook(.91, (
        (.033, .040, .043), (.073, .093, .102), (.195, .235, .226),
        (.401, .445, .367), (.695, .712, .601), (.925, .886, .793), (.996, .975, .929))),
    bold_look=PrintLook(.82, (
        (.049, .059, .066), (.063, .084, .103), (.127, .179, .184),
        (.361, .449, .310), (.762, .771, .587), (.976, .918, .750), (1., .971, .902))),
    experimental=True, hint='Muted city tones with scarlet accents',
)

# Simulate exposure through the film base. The red record builds first and
# flattens earlier. A stronger exposure brings green and finally blue into play.
REDSCALE = Stock(
    'Lomo Redscale XR', 'LomoRedscaleXR', '120 film · Redscale · C-41', 'XR', '#f26c46',
    np.array([
        [-3.,.19,.58,.85], [-2.65,.20,.59,.86], [-2.40,.23,.60,.865],
        [-2.15,.30,.62,.874], [-1.90,.42,.68,.901], [-1.65,.57,.79,.96],
        [-1.40,.735,.93,1.06], [-1.15,.90,1.09,1.20], [-.90,1.06,1.26,1.37],
        [-.65,1.20,1.44,1.57], [-.40,1.33,1.63,1.78], [-.15,1.45,1.82,2.00],
        [.10,1.56,2.,2.23], [.35,1.65,2.15,2.45], [.60,1.73,2.28,2.66],
        [.95,1.815,2.42,2.86], [1.25,1.87,2.50,2.99],
    ]), -.84,
    sensitivity=np.array([[1.695228, -.228289, .133061],
                          [-.016352, .572162, .105190],
                          [.017405, -.018246, .386841]], dtype='f'),
    gamma=(.658, .555, .516),
    scanner=np.array([[1.105, .038, -.072],
                      [-.024, 1.013, .071],
                      [.020, .014, .931]], dtype='f'),
    rms=.012, cloud=5.2, blur=7.15, spread=27.,
    softening=(.83, .90, .96), acutance=(.086, .074, .061), contrast=1.06,
    print_look=PrintLook(1.06, (
        (.085, .018, .047), (.177, .063, .092), (.345, .162, .142),
        (.550, .357, .235), (.787, .644, .452), (.940, .854, .725), (1., .978, .937))),
    bold_look=PrintLook(1.13, (
        (.106, .011, .056), (.213, .040, .091), (.411, .095, .115),
        (.661, .242, .139), (.887, .554, .277), (.988, .844, .554), (1., .984, .849))),
    experimental=True, hint='Crimson shadows and amber highlights',
)

# Original Phoenix, HARMAN technical sheet (Nov 2023), pp. 2–3. Relative log
# exposure followed by R, G, B density. Wedge response fitted under daylight.
_PHOENIX_CURVES = np.array([
    [0., .498, .910, .485], [.40, .510, .917, .520], [.60, .520, .931, .530],
    [.80, .570, .975, .580], [.90, .598, .996, .617], [1.01, .643, 1.054, .700],
    [1.20, .758, 1.177, .874], [1.40, .989, 1.394, 1.155], [1.51, 1.119, 1.523, 1.321],
    [1.60, 1.249, 1.653, 1.458], [1.80, 1.538, 1.942, 1.783], [1.90, 1.668, 2.072, 1.928],
    [2.10, 1.921, 2.332, 2.209], [2.30, 2.043, 2.505, 2.361], [2.40, 2.116, 2.592, 2.433],
    [2.60, 2.173, 2.679, 2.505], [2.80, 2.217, 2.765, 2.563], [3., 2.240, 2.830, 2.600],
])
_PHOENIX_SENSITIVITY = np.array([[1.288220, -.277109, -.011111],
                                 [-.077619, .829591, .248028],
                                 [-.008519, -.049197, 1.057716]], dtype='f')

PHOENIX = Stock(
    'Harman Phoenix 200', 'Phoenix200', '120 film · Color negative · C-41', '200', '#fa6e32',
    _PHOENIX_CURVES, 1.93,
    sensitivity=_PHOENIX_SENSITIVITY * np.array([[1.035], [1.], [.97]], dtype='f'),
    gamma=(1.29, 1.34, 1.48),
    scanner=separation([[1.272012, -.282819, .010807],
                        [-.018050, 1.340464, -.322414],
                        [-.010692, -.061242, 1.071934]], .91),
    rms=.021, cloud=5.6, blur=5.8, spread=23., halo=49.,
    softening=(.97, .84, .79), acutance=(.095, .128, .137), contrast=1.39,
    print_look=PrintLook(1.17, (
        (.053, .026, .067), (.092, .067, .124), (.228, .189, .221),
        (.484, .381, .340), (.820, .657, .492), (.971, .866, .667), (1., .981, .886))),
    bold_look=PrintLook(1.43, (
        (.043, .008, .096), (.094, .034, .149), (.233, .117, .226),
        (.576, .313, .263), (.920, .633, .346), (.995, .871, .523), (1., .994, .816))),
    experimental=True, hint='Punchy warm color, strong grain and red halos',
)

# Switch Azure B26, pp. 1–2. Keep records in light-sensitive order so reflected
# red exposes the correct layer. Read the switched couplers in the scan. The
# C-41 density curves are a proxy since Azure supplies a wedge alone.
AZURE = Stock(
    'Harman Switch Azure', 'SwitchAzure', '120 film · False color · C-41', '125', '#44bfd5',
    _PHOENIX_CURVES, 1.91,
    sensitivity=_PHOENIX_SENSITIVITY * np.array([[1.015], [.946], [1.044]], dtype='f'),
    gamma=(1.32, 1.33, 1.46),
    scanner=np.array([[.066, -.071, 1.055],
                      [-.024, 1.187, -.276],
                      [1.128, -.147, .102]], dtype='f'),
    rms=.0195, cloud=5.3, blur=5.9, spread=22., halo=31.,
    softening=(.98, .86, .80), acutance=(.095, .124, .132), contrast=1.25,
    print_look=PrintLook(1.18, (
        (.075, .044, .115), (.170, .116, .206), (.310, .229, .335),
        (.517, .388, .456), (.826, .611, .572), (.965, .808, .738), (.997, .961, .898))),
    bold_look=PrintLook(1.49, (
        (.085, .017, .164), (.190, .057, .288), (.350, .159, .410),
        (.619, .315, .525), (.929, .545, .559), (.993, .780, .693), (1., .946, .859))),
    experimental=True, hint='Peach skies, blue brick and cyan yellows',
)

STOCKS = {
    'portra400': PORTRA, 'gold200': GOLD, 'pro400h': PRO400H, 'ektar100': EKTAR,
    'ektachrome100': E100, 'velvia50': VELVIA, 'cinestill800t': CINE,
    'aerochrome': AEROCHROME, 'hie': HIE, 'lomochromepurple': PURPLE,
    'turquoise': TURQUOISE, 'switchazure': AZURE, 'redscale': REDSCALE,
    'metropolis': METROPOLIS, 'phoenix200': PHOENIX, 'revologkolor': KOLOR,
    'trix400': TRIX, 'hp5plus': HP5, 'delta3200': DELTA3200,
}

# Converted cameras only. Record separation happens in infrared.sensor_records
# on balanced camera channels, bypassing the ordinary daylight matrices.
IR_AERO = replace(
    AEROCHROME, name='Aerochrome 1443', slug='IR590-Aerochrome1443', box='1443',
    color='#ed5368', experimental=False, infrared=True,
    description='590 nm · Color slide', hint='Crimson foliage, pink highlights and blue water',
    blur=12.41, spread=55., softening=(.879,)*3, acutance=(.039,)*3,
    scanner=np.array([[.966, .021, .013], [.018, .955, .027],
                      [.030, .036, .934]], dtype='f'),
)
IR_ROSE = replace(
    IR_AERO, name='Rose Chrome', slug='IR590-Rose', box='RSE', color='#f7a9c1',
    description='590 nm · Soft slide', hint='Pink leaves and pale cyan skies',
    scanner=np.array([[.958, .028, .024], [.115, .810, .075],
                      [.198, .09, .721]], dtype='f'),
    rms=.017, cloud=4.8,
)
# The other color prints use the Portra negative's smooth shoulder. Print
# strength is separate from the sensor separation and IR exposure controls.
def ir_print(name, slug, box, color, hint, cast):
    def grade(amount):
        levels = (.025, .089, .213, .447, .743, .918, .987) if amount == 1 else (
                  .019, .057, .168, .472, .823, .958, .995)
        return PrintLook(1.12 if amount == 1 else 1.28, tuple(
            tuple(v + amount * n * v * (1.-v) for n in cast) for v in levels))
    return replace(PORTRA, name=name, slug='IR590-'+slug, box=box, color=color,
                   description='590 nm · False-color print', hint=hint, infrared=True,
                   sensitivity=np.eye(3, dtype='f'), scanner=np.eye(3, dtype='f'),
                   print_look=grade(1), bold_look=grade(2), contrast=1.10)


STOCKS.update({
    'ir590aero': IR_AERO,
    'ir590rose': IR_ROSE,
    'ir590gold': ir_print('Goldie', 'Goldie', 'GLD', '#f5b74a',
                          'Amber foliage and cobalt skies', (.17,.034,-.09)),
    'ir590snow': ir_print('White Woods', 'WhiteWoods', 'WHT', '#d2e9ff',
                          'Silver-white foliage and blue skies', (-.12,.025,.15)),
    'ir590violet': ir_print('Violet Shift', 'Violet', 'VLT', '#c39bff',
                            'Violet leaves and apricot skies', (.07,-.14,.19)),
    'ir590mint': ir_print('Sea Glass', 'SeaGlass', 'SEA', '#65d9c4',
                          'Mint leaves against copper skies', (-.12,.14,.04)),
    'ir590mono': replace(HIE, name='High Speed IR', slug='IR590-HIE', infrared=True,
                         experimental=False, description='590 nm · Silver negative',
                         hint='Glowing foliage and dark skies'),
})

