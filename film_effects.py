"""Keep optional scan presentation separate from the photo's edit coordinates."""
from dataclasses import dataclass

import numpy as np

from export_sizes import plan
from film_border import add_border, frame_size
from imaging import size_for
from portra import Adjustments


SIDES = ('left', 'right', 'top', 'bottom')
EFFECT_CHOICES = {
    'film_border': ('off', '35mm', '120'),
    'leak_style': ('off', 'amber', 'ruby', 'prism'),
    'leak_side': SIDES, 'roll_side': ('off', *SIDES), 'roll_finish': ('burn', 'blank'),
}
EFFECT_RANGES = {
    'frame_number': (1, 99), 'leak_amount': (0, 100), 'leak_width': (5, 100),
    'leak_seed': (0, 9999), 'roll_cut': (1, 90),
}


def effect_settings(data):
    """Use the same defaults and validation for previews, exports and saved edits."""
    values = {'border_labels': data.get('border_labels', Adjustments.border_labels)}
    if type(values['border_labels']) is not bool:
        raise ValueError('Choose whether to show film markings.')
    for key, choices in EFFECT_CHOICES.items():
        value = data.get(key, getattr(Adjustments, key))
        if not isinstance(value, str) or value not in choices:
            raise ValueError(f'Choose an available {key.replace("_", " ")}.')
        values[key] = value
    for key, (low, high) in EFFECT_RANGES.items():
        value = data.get(key, getattr(Adjustments, key))
        if type(value) not in (int, float) or not low <= value <= high or int(value) != value:
            raise ValueError(f'Choose a whole number from {low} to {high} for {key.replace("_", " ")}.')
        values[key] = int(value)
    return values


@dataclass(frozen=True)
class FilmLayout:
    """Render at the chosen *inner* edge, add film, then any platform margins."""
    edge: int
    width: int
    height: int
    portrait: bool
    settings: Adjustments
    stock_key: str | None

    def _compose(self, pixels, scale):
        s = self.settings
        film = add_border(pixels, s.film_border, self.stock_key, s.frame_number,
                          s.border_labels, portrait=self.portrait)
        h, w = film.shape[:2]
        width, height = max(w, round(self.width * scale)), max(h, round(self.height * scale))
        if (width, height) == (w, h):
            return film
        # Most often just a one-pixel rounding remainder at a fixed size.
        # Give an odd extra pixel to the right or bottom, as in export_sizes.
        x, y = (width - w) // 2, (height - h) // 2
        margin = 32 if film.dtype == np.uint8 else 0
        canvas = np.full((height, width, 3), margin, dtype=film.dtype)
        canvas[y:y+h, x:x+w] = film
        return canvas

    def apply(self, pixels):
        return self._compose(pixels, 1.)

    def preview(self, pixels):
        return self._compose(pixels, max(pixels.shape[:2]) / self.edge)


def film_layout(width, height, settings, stock_key, edge=0, preset=''):
    """Preserve every pixel at Full. At a fixed size fit the *whole* strip."""
    portrait = height > width

    def framed(w, h):
        return frame_size(w, h, settings.film_border, portrait=portrait)

    fw, fh = framed(width, height)
    if preset:
        outer = plan(preset, fw, fh)
        fw, fh = outer.width, outer.height
        bound_w, bound_h = outer.image_width, outer.image_height
    else:
        fw, fh = size_for((fh, fw), edge)
        bound_w, bound_h = fw, fh
    # At extreme aspect ratios even one image pixel needs two rails.
    min_w, min_h = framed(1, 1)
    fw, fh = max(min_w, fw), max(min_h, fh)
    bound_w, bound_h = max(min_w, bound_w), max(min_h, bound_h)
    # Both image dimensions and film margins are integer-rounded. Find the
    # largest native-aspect render that fits without resampling the grain.
    low, high = 1, max(width, height)
    while low < high:
        mid = (low + high + 1) // 2
        w, h = framed(*size_for((height, width), mid))
        if w <= bound_w and h <= bound_h:
            low = mid
        else:
            high = mid - 1
    return FilmLayout(low, fw, fh, portrait, settings, stock_key)
