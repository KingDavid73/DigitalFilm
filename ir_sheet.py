"""Develop a local 590 nm RAF through all infrared profiles in one pass."""
from dataclasses import replace
import os
from pathlib import Path
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from imaging import save_photo
from portra import Adjustments
from stocks import STOCKS


AERO = 'ir590aero'


def _font(size, bold=False):
    for name in (('segoeuib.ttf', 'DejaVuSans-Bold.ttf') if bold
                 else ('segoeui.ttf', 'DejaVuSans.ttf')):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _sheet(frame, filename):
    profiles = [key for key, stock in STOCKS.items() if stock.infrared and key != AERO]
    tiles = [None, AERO, *profiles]
    base = Adjustments(stock=AERO)
    before = frame.photo(base, edge=900, before=True)
    height, width = before.shape[:2]
    columns = 4 if height > width else 2
    rows = (len(tiles) + columns - 1) // columns
    gap = 20
    title_height = 105
    caption = 60
    sheet_width = columns * (width + gap) + gap
    sheet_height = title_height + rows * (height + caption + gap) + gap
    page = Image.new('RGB', (sheet_width, sheet_height), '#181918')
    draw = ImageDraw.Draw(page)
    draw.text((gap, 50), '590 nm infrared', anchor='lm', font=_font(46, True), fill='#f4bf62')
    info = f'{frame.camera}   /   {filename}'
    if len(info) > 72:
        info = info[:40] + '…' + info[-30:]
    draw.text((sheet_width - gap, 50), info, anchor='rm', font=_font(26), fill='#cdcec8')
    draw.line((gap, title_height - 6, sheet_width - gap, title_height - 6), fill='#4e504d', width=2)
    for index, key in enumerate(tiles):
        row, column = divmod(index, columns)
        x = gap + column * (width + gap)
        y = title_height + row * (height + caption + gap)
        label = STOCKS[key].name if key else 'IR before'
        if key == AERO and frame.ir.xe1:
            label += ' / Orange 16'
        print(f'{index + 1}/{len(tiles)}  {label}', flush=True)
        font = _font(29, True)
        if font.getlength(label) > width:
            font = _font(max(14, int(29 * width / font.getlength(label))), True)
        draw.text((x, y + caption // 2), label, anchor='lm', font=font, fill='#f3f2ed')
        photo = frame.photo(Adjustments(stock=key), edge=900) if key else before
        page.paste(Image.fromarray(photo), (x, y + caption))
    return np.asarray(page)


def _choose(library, paths):
    if paths:
        path = Path(paths[0]).resolve()
        key = next((k for k, item in library.items.items() if item == path), None)
        if key is None or path.suffix.lower() != '.raf':
            raise ValueError('Drop a 590 nm infrared RAF on Compare 590nm Sample.cmd.')
        return key
    key = library.current
    if key is None:
        raise ValueError('Put your 590 nm X-E1 RAF in the sample images folder, '
                         'or drop the RAF on Compare 590nm Sample.cmd.')
    item = next(f for f in library.state()['files'] if f['id'] == key)
    if library.items[key].suffix.lower() != '.raf' or not item['irDefault']:
        raise ValueError('No X-E1 infrared sample was selected. Drop your 590 nm RAF '
                         'directly on Compare 590nm Sample.cmd.')
    return key


def run(paths, library_type):
    """Use the editor's input selection, IR decoder and collision-safe JPEG writer."""
    try:
        with tempfile.TemporaryDirectory(prefix='DigitalFilm-IR-') as temp:
            library = library_type(paths, Path(temp))
            key = _choose(library, paths)
            print(f'Opening {library.items[key]}', flush=True)
            path, frame = library.get_photo(key, infrared=True)
            folder = path.parent / 'Developed'
            sheet = _sheet(frame, path.name)
            aero = frame.photo(Adjustments(stock=AERO), edge=2000)
            label = replace(STOCKS[AERO], name='590 nm comparison', slug='590nm-Comparison')
            comparison = save_photo(sheet, folder, path.stem, 'jpeg', 96, label)
            print(f'Comparison saved to {comparison}', flush=True)
            single = save_photo(aero, folder, path.stem, 'jpeg', 96, STOCKS[AERO],
                                ir_filter='16' if frame.ir.xe1 else None)
            print(f'Aerochrome saved to {single}', flush=True)
    except Exception as error:
        print(f'Infrared comparison failed. {error or type(error).__name__}')
        return 1
    if sys.platform == 'win32':
        try:
            os.startfile(comparison)
        except OSError:
            print(f'Open the comparison in {folder}.')
    return 0
