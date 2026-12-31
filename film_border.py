"""Procedural scan edges. The picture stays untouched, even at the gate."""
import zlib

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from stocks import STOCKS


def frame_size(w, h, format, *, portrait=None):
    """Use the original orientation if a resized preview rounded to square."""
    portrait = h > w if portrait is None else portrait
    long, short = (h, w) if portrait else (w, h)
    if format == '35mm':
        # 36 x 24 mm image, 8 pitches of 4.75 mm per frame, 35 mm strip.
        scale = min(long / 36, short / 24)
        side, rail = scale, 5.5 * scale
    elif format == '120':
        # 56 mm gate on 61.5 mm roll film, with half a frame gap at each end.
        scale = short / 56
        side, rail = 1.5 * scale, 2.75 * scale
    else:
        return w, h
    x, y = max(1, round(side)), max(1, round(rail))
    if portrait:
        x, y = y, x
    return w + 2 * x, h + 2 * y


def _palette(stock, tiff):
    """Density ramp for clear holes, unexposed base and exposed edge print."""
    if stock and stock.sensitivity.shape[0] == 1:
        ramp = [(0, 0, 0), (22, 22, 22), (242, 242, 242), (255, 255, 255)]
    elif stock and stock.reversal:
        ramp = [(0, 0, 0), (17, 17, 21), (239, 220, 183), (255, 255, 249)]
    else:
        accent = bytes.fromhex(stock.color[1:]) if stock else (248, 194, 100)
        ink = .78 * np.array([255, 169, 70]) + .22 * np.array(list(accent))
        ramp = [(0, 0, 0), (27, 20, 17), ink, (255, 213, 138)]
    rgb = np.column_stack([np.interp(np.arange(256), [0, 20, 225, 255], c)
                           for c in zip(*ramp)])
    if not tiff:
        return np.rint(rgb).astype('uint8')
    # Reuse the export transform once on the palette, never on the photograph.
    from imaging import encode
    x = rgb.astype('f') / 255
    return encode(np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4), True)


def _lettering(mask, text, center, height, max_width):
    """Set spaced capitals using Pillow's bundled font, independent of the OS."""
    font = ImageFont.load_default(size=80)
    face = Image.new('L', (len(text) * 100, 100))
    pen = ImageDraw.Draw(face)
    x = 4
    for letter in text:
        pen.text((x, 0), letter, font=font, fill=255, stroke_width=2)
        x += round(font.getlength(letter)) + 10
    face = face.crop(face.getbbox())
    width = min(round(face.width * height / face.height), round(max_width))
    face = face.resize((max(1, width), round(height)), Image.Resampling.LANCZOS)
    mask.paste(face, (round(center - width / 2), (mask.height - face.height) // 2))


def _edge_print(width, scale, perforated, top, name, number):
    """Draw a small monochrome exposure plate in physical units, then sample it."""
    mm = max(18, min(80, round(scale * 2)))
    height = 2 if perforated else 2.75
    w = min(round(mm * width / scale), 12000)
    mask = Image.new('L', (w, round(height * mm)))
    pen = ImageDraw.Draw(mask)

    def arrow(x):
        pen.polygon([(x - mm, .26 * mask.height), (x + .7 * mm, mask.height / 2),
                     (x - mm, .74 * mask.height)], 255)

    if top:
        _lettering(mask, str(number), w * .1875, 1.30 * mm, .107 * w)
        _lettering(mask, name, w * .57, 1.12 * mm, .62 * w)
        if not perforated:
            _lettering(mask, str(number + 1), w * .942, 1.30 * mm, .10 * w)
    elif perforated:
        # Two half-frame IDs and stylized, nonfunctional DX-like clock bars.
        code = zlib.crc32(f'{name}:{number}'.encode())
        for half in (0, 1):
            x = w * (.1875 + .5 * half)
            _lettering(mask, f'{number}{"A" if half else ""}', x,
                       (.93 if half else 1.30) * mm, .114 * w)
            step = w * .36 / 20
            for i in range(20):
                start = (x + .070 * w + i * step) % w
                tall = i in (0, 1, 19) or code & (1 << ((i + half * 13) % 32))
                pen.rectangle((start, mm * .06 if tall else mm,
                               start + step * .53, mask.height), 255)
    else:
        for x in (.065, .455, .89):
            arrow(x * w)
        _lettering(mask, str(number), w * .51, 1.34 * mm, .07 * w)

    # Photographic edge printing spreads slightly in the emulsion.
    mask = Image.blend(mask.filter(ImageFilter.GaussianBlur(.025 * mm)),
                       mask.filter(ImageFilter.GaussianBlur(.0875 * mm)), .16)
    mask = mask.resize((width, max(1, round(height * scale))), Image.Resampling.LANCZOS)
    ink = np.asarray(mask)
    return ink if top else ink[::-1]


def _strip(dst, scale, palette, rng, *, punches=0, positive=False, ink=None):
    """Paint from outside towards the gate. Bound scratch space to a few rows."""
    h, w = dst.shape[:2]
    x = np.arange(w, dtype='f') + .5
    # Slightly wandering cut, uneven density and faint flare along the gate.
    drift = rng.uniform(0, 6)
    weave = np.sin(x / (scale * 1.63) + drift) + .45 * np.sin(x / (scale * .29))
    profile = 20 + 1.9 * weave + .55 * rng.standard_normal(w, dtype='f')
    if punches:
        # KS perforation: 1.98 mm in the advance direction, 2.79 mm across.
        pitch = w / punches
        radius = .51 * scale
        dx = np.abs(x % pitch - pitch / 2) - .99 * scale + radius
    for row in range(0, h, 48):
        end = min(h, row + 48)
        y = np.arange(row, end, dtype='f')[:, None] + .5
        density = profile + .68 * np.sin(y / scale * 5 + drift)
        distance = h - y - (.037 + .026 * weave) * scale
        density += 22 * np.maximum(0, 1 - np.abs(distance) / max(.045 * scale, 1))
        if punches:
            # Signed distance to the rounded punch, plus a thin polished rim.
            dy = np.abs(y - 3.405 * scale) - 1.395 * scale + radius
            d = (np.sqrt(np.maximum(dx, 0)**2 + np.maximum(dy, 0)**2)
                 + np.minimum(np.maximum(dx, dy), 0) - radius)
            inside = np.clip(.5 - d / max(1, .028 * scale), 0, 1)
            density += ((249 if positive else 2) - density) * inside
            glint = np.maximum(0, 1 - np.abs(d) / max(1.05, .055 * scale))
            density += glint * (67 + 23 * np.sin(x / scale * 3 + y / scale))
        if ink is not None and row < len(ink):
            plate = ink[row:end]
            density[:len(plate)] += plate * (.805 + .017 * weave)
        density += rng.standard_normal(density.shape, dtype='f') * 1.9
        dst[row:end] = palette[np.clip(density + .5, 0, 255).astype('uint8')]


def add_border(pixels, format, stock_key, frame_number, labels=True, *, portrait=None):
    """Wrap a finished uint8 sRGB or uint16 ProPhoto RGB photograph."""
    h, w = pixels.shape[:2]
    portrait = h > w if portrait is None else portrait
    width, height = frame_size(w, h, format, portrait=portrait)
    if (w, h) == (width, height):
        return pixels
    out = np.empty((height, width, 3), dtype=pixels.dtype)
    image, gate = (np.rot90(pixels), np.rot90(out)) if portrait else (pixels, out)
    rail = (len(gate) - len(image)) // 2
    side = (gate.shape[1] - image.shape[1]) // 2
    gate[rail:-rail, side:-side] = image

    stock = STOCKS.get(stock_key)
    name = stock.name.split(' ·')[0].upper() if stock else 'DIGITAL FILM'
    palette = _palette(stock, pixels.dtype == np.uint16)
    rng = np.random.default_rng(135120)
    holes = format == '35mm'
    scale = rail / (5.5 if holes else 2.75)
    # Count pitches from picture aspect, before rounding margins to pixels.
    # This keeps the same run in a 16:10 preview and its full-size export.
    advance = 24 * image.shape[1] / image.shape[0] + 2
    punches = max(8, round(advance / 4.75)) if holes else 0
    for top, strip in ((True, gate[:rail]), (False, gate[-rail:][::-1])):
        ink = (_edge_print(strip.shape[1], scale, holes, top, name, frame_number)
               if labels else None)
        _strip(strip, scale, palette, rng, punches=punches,
               positive=bool(stock and stock.reversal), ink=ink)
    sides = gate[rail:-rail].swapaxes(0, 1)
    for strip in (sides[:side], sides[-side:][::-1]):
        _strip(strip, scale, palette, rng)
    return out
