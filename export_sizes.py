"""Plan the photo size before rendering and add any margins after sRGB encoding."""
from dataclasses import dataclass
from math import ceil

import numpy as np

from imaging import size_for


PRESETS = {
    'instagram': dict(label='Instagram feed · 1080 wide',
                      note='Keeps the frame. Adds margins outside 3:4 to 1.91:1 or below 320 px wide.'),
    'instagram45': dict(label='Instagram 4:5 · 1080 × 1350',
                        note='Fits the whole photo inside a portrait post with charcoal margins as needed.'),
    'square': dict(label='Instagram square · 1080 × 1080',
                   note='Fits the whole photo inside a square with charcoal margins as needed.'),
    'story': dict(label='Stories 9:16 · 1080 × 1920',
                  note='Fits the whole photo inside a vertical story with charcoal margins as needed.'),
    'facebook': dict(label='Facebook · 2048 long edge',
                     note='A sharing size that keeps the original proportions.'),
    'flickr': dict(label='Flickr Free · 2048 long edge',
                   note='Fits the free account display size. Larger originals can still be uploaded.'),
    'flickrpro': dict(label='Flickr Pro · 6144 long edge',
                      note='Fits the Pro display size. Larger originals can still be uploaded.'),
    '500px': dict(label='500px · 2048 short edge',
                  note='Targets 2048 px on the shorter side, up to 12000 px on the longer side.'),
    'pinterest': dict(label='Pinterest 2:3 · 1000 × 1500',
                      note='Fits the whole photo inside a vertical Pin with charcoal margins as needed.'),
    'tv4k': dict(label='4K TV · 3840 × 2160',
                 note='Fits inside a 4K screen at the original proportions, without margins.'),
}

_FRAMES = {'instagram45': (1080, 1350), 'square': (1080, 1080),
           'story': (1080, 1920), 'pinterest': (1000, 1500), 'tv4k': (3840, 2160)}
_LONG_EDGES = {'facebook': 2048, 'flickr': 2048, 'flickrpro': 6144}


def _center(pixels, width, height):
    h, w = pixels.shape[:2]
    if (w, h) == (width, height):
        return pixels
    x, y = (width - w) // 2, (height - h) // 2
    # Keep the margins free of grain. An odd extra pixel goes right or below.
    canvas = np.full((height, width, 3), 32, dtype=np.uint8)
    canvas[y:y+h, x:x+w] = pixels
    return canvas


@dataclass(frozen=True)
class ExportPlan:
    image_width: int
    image_height: int
    width: int
    height: int

    @property
    def edge(self):
        return max(self.image_width, self.image_height)

    @property
    def padded(self):
        return (self.width, self.height) != (self.image_width, self.image_height)

    def apply(self, pixels):
        """Center a finished Frame.photo(edge=self.edge) without resampling."""
        if pixels.dtype != np.uint8 or pixels.shape != (self.image_height, self.image_width, 3):
            raise ValueError('Render the planned photo size in 8-bit RGB before framing.')
        return _center(pixels, self.width, self.height)

    def preview(self, pixels):
        """Use proportional margins for Fit, Fast and comparison thumbnails."""
        if not self.padded:
            return pixels
        h, w = pixels.shape[:2]
        scale = max(w, h) / self.edge
        return _center(pixels, max(w, round(self.width * scale)),
                       max(h, round(self.height * scale)))


def plan(code, width, height):
    """Choose one native-aspect render and an optional outer canvas."""
    if not isinstance(code, str) or code not in PRESETS:
        raise ValueError('Choose an available export size.')
    if min(width, height) < 1:
        raise ValueError('Photo dimensions must be positive.')
    longest = max(width, height)
    if code in _LONG_EDGES:
        edge = _LONG_EDGES[code]
    elif code == '500px':
        edge = min(12000, round(2048 * longest / min(width, height)))
    elif code == 'instagram':
        # Fit to feed limits before rounding the canvas height. Using the
        # rounded height as a constraint can shave one pixel off the width.
        edge = min(1440, round(1080 * longest / width))
        box_w = min(1080, max(320, width, ceil(3 * height / 4)))
        box_h = min(4 * box_w // 3, max(ceil(100 * box_w / 191),
                                       round(height * box_w / width)))
    else:
        box_w, box_h = _FRAMES[code]
        edge = round(min(box_w * longest / width, box_h * longest / height))

    w, h = size_for((height, width), edge)
    if code in _LONG_EDGES or code in ('500px', 'tv4k'):
        return ExportPlan(w, h, w, h)
    return ExportPlan(w, h, box_w, box_h)
