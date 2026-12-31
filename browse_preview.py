"""Read a display JPEG on demand, without opening an editor frame or writing a cache."""
from contextlib import contextmanager
import io
from pathlib import Path
import struct
import threading

import numpy as np
from PIL import ExifTags, Image, ImageCms, ImageOps
import rawpy

from imaging import SRGB
from raw_formats import FORMATS, RAW_FORMATS

_SCREEN = 5120
_THUMB = 208
_MAX_JPEG = 32 * 1024**2
_HEAVY_DECODE = threading.Lock()
_BAD_PREVIEW = (OSError, ValueError, SyntaxError, TypeError, KeyError, IndexError,
                struct.error, Image.DecompressionBombError, ImageCms.PyCMSError,
                rawpy.LibRawError, OverflowError)


def _adobe_to_srgb(image):
    # Fuji's R03 JPEGs can have no ICC profile. Both spaces use D65 and
    # share the red and blue primaries, so a pair of 256² tables suffices.
    linear = (np.arange(256) / 255.) ** (563 / 256)

    def encode(x):
        x = np.clip(x, 0., 1.)
        return np.rint(255 * np.where(x <= .0031308, x * 12.92,
                                      1.055 * x ** (1 / 2.4) - .055)).astype('uint8')

    delta = linear[:, None] - linear
    red = encode(linear[:, None] + .398356 * delta)
    blue = encode(linear[:, None] + .042929 * delta)
    green = encode(linear)
    data = np.array(image)
    r, g, b = np.moveaxis(data, -1, 0)
    r[:] = red[r, g]
    b[:] = blue[b, g]
    g[:] = green[g]
    return Image.fromarray(data)


def _display(image, thumb, original=None, metadata=None):
    metadata = metadata or image
    icc = metadata.info.get('icc_profile')
    exif = metadata.getexif()
    adobe = (not icc and metadata.format == 'JPEG'
             and ExifTags.IFD.Interop in exif.get_ifd(ExifTags.IFD.Exif)
             and exif.get_ifd(ExifTags.IFD.Interop).get(1) == 'R03')
    # The browser honors EXIF orientation and embedded color profiles.
    # Reuse the original bytes without a lossy JPEG round-trip.
    if original and not thumb and not adobe and max(image.size) <= _SCREEN:
        return original
    edge = _THUMB if thumb else _SCREEN
    image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
    ImageOps.exif_transpose(image, in_place=True)
    if image.mode != 'RGB' and not (icc and image.mode in ('L', 'CMYK')):
        image = image.convert('RGB')
    if icc:
        source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        image = ImageCms.profileToProfile(image, source, SRGB, outputMode='RGB')
    elif adobe:
        image = _adobe_to_srgb(image)
    out = io.BytesIO()
    image.save(out, format='JPEG', quality=86 if thumb else 95, subsampling=2 if thumb else 0)
    return out.getvalue()


def _exif_thumb(data):
    # Fuji stores the small thumbnail in the first APP1 segment. Its offsets
    # are relative to the TIFF header following the six-byte Exif prefix.
    with Image.open(io.BytesIO(data), formats=['JPEG']) as photo:
        exif = photo.getexif()
        info = exif.get_ifd(ExifTags.IFD.IFD1)
        start, count = info[513], info[514]
        tiff = photo.info['exif'][6:]
        if start < 0 or count <= 0 or start + count > len(tiff):
            return None
        with Image.open(io.BytesIO(tiff[start:start+count]), formats=['JPEG']) as small:
            if max(small.size) > 1024:
                return None
            small.getexif()[274] = info.get(274, exif.get(274, 1))
            return _display(small, True, metadata=photo)


@contextmanager
def _camera_image(raw):
    """Read the camera rendering only. LibRaw can supply a JPEG or RGB bitmap."""
    preview = raw.extract_thumb()
    if preview.format == rawpy.ThumbFormat.JPEG:
        if not 4 <= len(preview.data) <= _MAX_JPEG:
            raise ValueError('Invalid camera JPEG size.')
        image = Image.open(io.BytesIO(preview.data), formats=['JPEG'])
    elif preview.format == rawpy.ThumbFormat.BITMAP:
        image = Image.fromarray(preview.data)
    else:
        raise ValueError('Unsupported camera preview.')
    with image:
        if image.width * image.height > 100_000_000:
            raise ValueError('Unsupported camera preview dimensions.')
        # Many embedded JPEGs omit orientation or say 1. Use the RAW rotation
        # once, unless the camera already stored a portrait-oriented preview.
        exif = image.getexif()
        sizes = raw.sizes
        orientation = {3: 3, 5: 8, 6: 6}.get(sizes.flip)
        rotated = (image.width - image.height) * (sizes.width - sizes.height) < 0
        if orientation and exif.get(274, 1) == 1 and not (rotated and orientation in (6, 8)):
            exif[274] = orientation
        yield image


def _embedded(path, thumb):
    if path.suffix.lower() != '.raf':
        # Opening the header and extracting the preview avoids unpacking the mosaic.
        with rawpy.imread(str(path)) as raw, _camera_image(raw) as photo:
            return _display(photo, thumb)
    with path.open('rb') as f:
        header = f.read(92)
        if len(header) != 92 or not header.startswith(b'FUJIFILMCCD-RAW'):
            raise ValueError('Missing RAF header.')
        start, count = struct.unpack_from('>II', header, 84)
        if start < len(header) or not 4 <= count <= _MAX_JPEG or start + count > f.seek(0, 2):
            raise ValueError('Missing camera preview.')
        f.seek(start)
        if thumb:
            try:
                tiny = _exif_thumb(f.read(min(count, 128 * 1024)))
                if tiny:
                    return tiny
            except _BAD_PREVIEW:
                pass  # Still try the main camera JPEG.
            f.seek(start)
        data = f.read(count)
    if len(data) != count or b'\xff\xd9' not in data[-64:]:
        raise ValueError('Truncated camera preview.')
    with Image.open(io.BytesIO(data), formats=['JPEG']) as photo:
        return _display(photo, thumb, data)


def preview(path: Path, thumb: bool) -> tuple[bytes, str]:
    """Return one browser-ready JPEG and its source label."""
    suffix = path.suffix.lower()
    if suffix not in FORMATS:
        raise ValueError('Select a supported RAW, TIFF, JPEG or PNG.')
    if suffix in RAW_FORMATS:
        try:
            return _embedded(path, thumb), 'Camera preview'
        except _BAD_PREVIEW:
            with _HEAVY_DECODE, rawpy.imread(str(path)) as raw:
                rgb = raw.postprocess(use_camera_wb=True, half_size=True)
                return _display(Image.fromarray(rgb), thumb), 'RAW conversion'
    # Limit concurrent full-sized TIFF, PNG and fallback RAW buffers.
    with _HEAVY_DECODE, path.open('rb') as stream:
        with Image.open(stream, formats=['JPEG', 'PNG', 'TIFF']) as image:
            data = None
            if (not thumb and image.format == 'JPEG' and max(image.size) <= _SCREEN
                    and stream.seek(0, 2) <= _MAX_JPEG):
                stream.seek(0)
                data = stream.read(_MAX_JPEG)
            return _display(image, thumb, data), 'Original'
