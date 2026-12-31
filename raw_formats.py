"""Shared RAW file discovery. The decoder checks the actual recording mode."""
from pathlib import Path

RAW_FORMATS = frozenset(('.raf', '.cr2', '.cr3', '.nef', '.nrw', '.arw', '.dng', '.orf', '.rw2', '.pef', '.srw'))
RENDERED_FORMATS = frozenset(('.png', '.jpg', '.jpeg', '.tiff', '.tif'))
FORMATS = RAW_FORMATS | RENDERED_FORMATS
PHOTO_FILTER = tuple('*' + ext for ext in sorted(FORMATS))


def is_raw(path):
    return Path(path).suffix.lower() in RAW_FORMATS
