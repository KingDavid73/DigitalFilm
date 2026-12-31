"""Circular retouching on oriented, linear source pixels, before lens or crop transforms."""
from dataclasses import asdict, dataclass
import hashlib
import io
import math
from pathlib import Path
import struct

import numpy as np
from PIL import Image
import rawpy

from raw_formats import is_raw


@dataclass(frozen=True)
class Repair:
    kind: str
    x: float
    y: float
    r: float
    sx: float | None = None
    sy: float | None = None
    opacity: float = 100.
    feather: float = 50.
    enabled: bool = True


def _number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f'Expected a number between {low} and {high}.')
    return float(value)


def parse_repairs(spots):
    if not isinstance(spots, (list, tuple)) or len(spots) > 256:
        raise ValueError('Use a list of up to 256 repairs.')
    result = []
    for spot in spots:
        if not isinstance(spot, dict) or spot.keys() - Repair.__dataclass_fields__.keys():
            raise ValueError('Invalid repair.')
        kind = spot.get('kind')
        enabled = spot.get('enabled', True)
        if kind not in ('clone', 'heal', 'dust') or type(enabled) is not bool:
            raise ValueError('Invalid repair mode or switch.')
        sx, sy = spot.get('sx'), spot.get('sy')
        if sx is not None or sy is not None:
            sx, sy = _number(sx, 0, 1), _number(sy, 0, 1)
        result.append(Repair(kind, _number(spot.get('x'), 0, 1), _number(spot.get('y'), 0, 1),
                             _number(spot.get('r'), .0001, .15), sx, sy,
                             _number(spot.get('opacity', 100), 0, 100),
                             _number(spot.get('feather', 50), 0, 100), enabled))
    return tuple(result)


def _body_id(exif):
    serial = str(exif.get(42033, '')).strip('\0 ').encode()
    if not serial:
        # Older Fuji models store InternalSerialNumber only in the MakerNote.
        note = exif.get(37500)
        if isinstance(note, bytes) and note.startswith(b'FUJIFILM'):
            offset = int.from_bytes(note[8:12], 'little')
            count = int.from_bytes(note[offset:offset + 2], 'little')
            for i in range(offset + 2, min(offset + 2 + count * 12, len(note) - 11), 12):
                tag, fmt, size, start = struct.unpack_from('<HHII', note, i)
                if tag == 16 and fmt == 2 and 4 < size <= 128 and start + size <= len(note):
                    serial = note[start:start + size].strip(b'\0 ')
                    break
    return hashlib.sha256(serial).hexdigest() if serial else None


_BAD_METADATA = (rawpy.LibRawError, OSError, ValueError, TypeError, AttributeError, SyntaxError,
                 IndexError, KeyError, OverflowError, struct.error, Image.DecompressionBombError)


def _identity_tags(exif):
    model = str(exif.get(272) or exif.get(50708) or '').strip('\0 ')
    # Some Sony files use MODEL-NAME in the outer IFD but have the real
    # identifier in their embedded JPEG.
    if model.upper() in ('MODEL-NAME', 'UNKNOWN', 'N/A'):
        model = ''
    make = str(exif.get(271) or '').strip('\0 ').split()
    if model and make and not model.upper().startswith(make[0].upper()):
        model = make[0] + ' ' + model
    detail = exif.get_ifd(34665) if 34665 in exif else exif
    serial = str(detail.get(42033) or '').strip('\0 ')
    body = None
    if model and serial.strip('0 -') and serial.lower() not in ('unknown', 'none', 'n/a'):
        body = _body_id(detail)
    # Use the extended ISO tag when the older 16-bit field has overflowed.
    for tag in (34855, 34867, 34866):
        value = detail.get(tag, 0)
        if isinstance(value, (tuple, list)) and value:
            value = value[0]
        if isinstance(value, int) and 0 < value <= 10000000 and value != 65535:
            return model, value, body
    return model, 0, body


def _raw_identity(raw, path):
    # TIFF-based RAWs often have a richer EXIF directory than the camera JPEG.
    # Read only tags. Neither missing EXIF nor a bitmap preview should block RAW.
    model, iso, body = '', 0, None
    try:
        with path.open('rb') as file:
            if file.read(4) in (b'II*\0', b'MM\0*'):
                file.seek(0)
                exif = Image.Exif()
                exif.load_from_fp(file)
                model, iso, body = _identity_tags(exif)
    except _BAD_METADATA:
        pass
    if not model or not iso:
        try:
            thumb = raw.extract_thumb()
            if thumb.format == rawpy.ThumbFormat.JPEG:
                with Image.open(io.BytesIO(thumb.data), formats=['JPEG']) as preview:
                    name, sensitivity, serial = _identity_tags(preview.getexif())
                if not model:
                    model, body = name, serial
                iso = iso or sensitivity
        except _BAD_METADATA:
            pass
    return model or path.suffix[1:].upper() + ' RAW', iso, body


def raf_identity(raw, path):
    path = Path(path)
    if path.suffix.lower() != '.raf':
        return _raw_identity(raw, path)
    camera, iso, body = 'Fujifilm RAF', 0, None
    try:
        thumb = raw.extract_thumb()
        with Image.open(io.BytesIO(thumb.data)) as preview:
            exif = preview.getexif()
            camera = str(exif.get(272, camera)).strip('\0 ')
            detail = exif.get_ifd(34665)
            body = _body_id(detail)
            iso = int(detail.get(34855, 0))
    except (rawpy.LibRawError, OSError, ValueError, TypeError, AttributeError):
        pass
    if camera == 'Fujifilm RAF':
        with path.open('rb') as f:
            header = f.read(48)
        if header.startswith(b'FUJIFILMCCD-RAW'):
            camera = header[28:48].split(b'\0')[0].decode('ascii', 'ignore').strip() or camera
    return camera, iso, body


def active_sensor(sizes, camera, body, w, h, *, raf=True):
    """Keep the decoded active area and the lightweight sync check identical."""
    left, top = sizes.crop_left_margin, sizes.crop_top_margin
    cw, ch = sizes.crop_width, sizes.crop_height
    # LibRaw inset crops are in sensor coordinates. Its developed pixels
    # already exclude the outer margins. Keep the established RAF framing.
    if not raf:
        left -= sizes.left_margin
        top -= sizes.top_margin
    # Some X-E1 RAFs report a 4894-pixel active crop in LibRaw.
    # Include an extra photosite on either side for Fuji's 3:2 frame.
    if (raf and camera.upper() == 'X-E1' and (cw, ch) == (4894, 3264)
            and left >= 1 and left + cw < w):
        left -= 1
        cw += 2
    if raf and 'GFX 50R' in camera.upper() and w >= 8256 and h >= 6192:
        if (cw, ch) != (8256, 6192):
            cw, ch = 8256, 6192
            left, top = (w - cw) // 2, (h - ch) // 2
    if not (cw > 0 and ch > 0 and 0 <= left <= w-cw and 0 <= top <= h-ch):
        left, top, cw, ch = 0, 0, w, h
    return dict(camera=camera, body=body, raw_width=sizes.raw_width, raw_height=sizes.raw_height,
                left=left + sizes.left_margin, top=top + sizes.top_margin,
                width=cw, height=ch, flip=sizes.flip)


def sensor_info(path):
    path = Path(path)
    if not is_raw(path):
        raise ValueError('Sensor dust transfer needs original RAW files.')
    raf = path.suffix.lower() == '.raf'
    try:
        with rawpy.RawPy() as raw:
            raw.open_file(str(path))  # Header and embedded JPEG only. Do not unpack the mosaic.
            camera, _, body = raf_identity(raw, path)
            if not raf and not body:
                raise ValueError('Cannot verify the camera body for sensor dust transfer.')
            sizes = raw.sizes
            return active_sensor(sizes, camera, body, sizes.width, sizes.height, raf=raf)
    except rawpy.LibRawError as exc:
        raise ValueError('Could not read the RAW sensor information.') from exc


def map_dust(spots, source, target):
    turns = {0: 0, 3: 2, 5: 1, 6: -1}
    keys = ('camera', 'raw_width', 'raw_height', 'left', 'top', 'width', 'height')
    if (not source or not target or source.get('camera') in ('', 'Fujifilm RAF')
            or any(source.get(k) is None or source[k] != target.get(k) for k in keys)
            or source.get('body') != target.get('body')
            or source.get('flip') not in turns or target.get('flip') not in turns):
        raise ValueError('Transfer dust only between RAW files from the same camera and sensor area.')
    # Identical absolute active areas. Undo the source rotation and apply the
    # target rotation. Fractional radius on the short edge is invariant.
    rotation = (turns[target['flip']] - turns[source['flip']]) % 4
    mapped = []
    for spot in parse_repairs(spots):
        if spot.kind == 'dust':
            x, y = spot.x, spot.y
            for _ in range(rotation):
                x, y = y, 1. - x
            mapped.append(dict(asdict(spot), x=x, y=y, sx=None, sy=None))
    return mapped


def _center(x, y, w, h):
    return min(w-1, int(x*w)), min(h-1, int(y*h))


def _circle(radius, n):
    a = np.arange(n) * (2 * np.pi / n)
    return np.rint(radius * np.cos(a)).astype(int), np.rint(radius * np.sin(a)).astype(int)


def _ring(x, y, r, w, h):
    # Two concentric rings strictly outside the damaged area.
    n = min(160, max(16, round(5*r)))
    dx, dy = np.hstack([_circle(max(r+1, r*scale), n) for scale in (1.04, 1.20)])
    keep = (x+dx >= 0) & (x+dx < w) & (y+dy >= 0) & (y+dy < h)
    return dx[keep], dy[keep]


def _sample(pixels, x, y, dx, dy):
    h, w = pixels.shape[:2]
    return pixels[(y+dy).clip(0, h-1), (x+dx).clip(0, w-1)].astype('f')


def _donor(pixels, x, y, r, damaged, used, kind):
    """Compare the perimeter and texture of nearby patches, never the blemish itself."""
    h, w = pixels.shape[:2]
    pad = math.ceil(r)
    dx, dy = _ring(x, y, r, w, h)
    if not len(dx):
        return x, y
    cx, cy = np.hstack([_circle(r*d + 1, 24) for d in (2.35, 3.6, 5.)])
    cx = (x + cx).clip(pad, max(pad, w-1-pad)).clip(0, w-1)
    cy = (y + cy).clip(pad, max(pad, h-1-pad)).clip(0, h-1)
    target = _sample(pixels, x, y, dx, dy)
    ring = _sample(pixels, cx[:, None], cy[:, None], dx, dy)
    delta = ring - target
    offset = delta.mean(axis=1, keepdims=True)
    # A cloned source must also match in absolute color. A healed source
    # can tolerate an offset, but its structure must match at the seam.
    cost = np.abs(delta - offset).mean(axis=(1, 2))
    cost += (1 if kind == 'clone' else .22) * np.abs(offset).mean(axis=(1, 2))
    ix, iy = np.hstack([_circle(d*r, n) for d, n in ((0, 1), (.4, 12), (.77, 20))])
    inner = _sample(pixels, cx[:, None], cy[:, None], ix, iy)
    # Reject textureless patches on textured subjects and noisy or spotted
    # patches in smooth skies. Include a center check for another dust spot.
    texture = target.std(axis=0)
    cost += np.abs(inner.std(axis=1) - texture).mean(axis=1)
    if kind == 'dust':
        cost += np.abs(inner - ring.mean(axis=1, keepdims=True)).max(axis=1).mean(axis=1)
    cost += np.hypot(cx-x, cy-y) * (8 / r)
    for regions, penalty in ((damaged, 1e6), (used, 250.)):
        if regions:
            tx, ty, tr = np.asarray(regions).T
            distance = (cx[:, None] - tx)**2 + (cy[:, None] - ty)**2
            cost += penalty * (distance < (r+tr)**2).any(axis=1)
    cost += 2e6 * ((cx-x)**2 + (cy-y)**2 < (2*r)**2)
    i = cost.argmin()
    return int(cx[i]), int(cy[i])


def _match(pixels, x, y, sx, sy, r):
    """Robust affine RGB difference across the rim, preserving source detail."""
    dx, dy = _ring(x, y, r, pixels.shape[1], pixels.shape[0])
    if len(dx) < 3:
        return np.zeros((3, 3), dtype='f')
    delta = _sample(pixels, x, y, dx, dy) - _sample(pixels, sx, sy, dx, dy)
    basis = np.column_stack((np.ones(len(dx)), dx/r, dy/r))
    weights = np.ones(len(dx))
    for _ in range(3):
        wt = basis.T * weights
        fit = np.linalg.solve(wt @ basis + np.diag([0, .01, .01]), wt @ delta)
        residual = np.abs(delta - basis @ fit).mean(axis=1)
        weights = 1 / (1 + (residual / (20. + 2*np.median(residual)))**2)
    return fit.astype('f')


def repair_pixels(pixels, repairs):
    """Return a fresh linear frame and source handles. All donors read the original."""
    h, w = pixels.shape[:2]
    spots = [(*_center(s.x, s.y, w, h), max(1., s.r * min(w, h))) for s in repairs]
    damaged = [p for s, p in zip(repairs, spots) if s.enabled and s.opacity]
    result = pixels.copy()
    resolved, used = [], []
    for s, (x, y, r) in zip(repairs, spots):
        if not s.enabled or not s.opacity:
            resolved.append([s.x, s.y] if s.sx is None else [s.sx, s.sy])
            continue
        if s.sx is None:
            sx, sy = _donor(pixels, x, y, r, damaged, used, s.kind)
        else:
            sx, sy = _center(s.sx, s.sy, w, h)
        resolved.append([(sx+.5)/w, (sy+.5)/h])
        used.append((sx, sy, r))
        if s.kind != 'clone':
            base, slope_x, slope_y = _match(pixels, x, y, sx, sy, r)
        pad = math.ceil(r)
        dx = np.arange(max(-x, -pad), min(w-x, pad+1))
        nx = dx.astype('f') / r
        # Process even very large manual brushes in short strips.
        end = min(h-y, pad+1)
        for start in range(max(-y, -pad), end, 128):
            dy = np.arange(start, min(end, start+128))[:, None]
            ny = dy.astype('f') / r
            distance = np.sqrt(nx**2 + ny**2)
            if s.feather:
                t = np.clip((1-distance) * (100/s.feather), 0., 1.)
                alpha = t*t*(3 - 2*t)
            else:
                alpha = (distance <= 1.).astype('f')
            donor = _sample(pixels, sx, sy, dx, dy)
            if s.kind != 'clone':
                donor += base + nx[:, None]*slope_x + ny[..., None]*slope_y
                np.clip(donor, 0., 65535., out=donor)
            region = result[y+start:y+start+len(dy), x+dx[0]:x+dx[-1]+1]
            region[:] = np.rint(region + (donor-region) * (alpha[..., None] * (s.opacity/100)))
    return result, resolved
