"""Shape the spacing of tones in the developed image."""
import numpy as np

from corrections import SRGB_LUMA, apply_tone_gain


def grade_tones(rgb, amount):
    """Redistribute lightness within each side of 18% gray without moving gray."""
    if not amount:
        return rgb
    r, g, b = np.moveaxis(rgb, -1, 0)
    gray = g + SRGB_LUMA[0] * (r - g) + SRGB_LUMA[2] * (b - g)
    root = np.sqrt(np.clip(gray, 0., 1.))
    pivot = np.sqrt(np.float32(.18))
    # Each half is a smooth curve whose local slope in sqrt(Y) is
    # 1 - k*cos(2*pi*t). Both meet with the same slope, always >= 0.55.
    # Positive values trade contrast near gray and the endpoints for
    # separation in the lower and upper midtones.
    span = np.where(root < pivot, pivot, np.float32(1.) - pivot)
    phase = (root - pivot) / span
    delta = (-.0045 * amount / (2 * np.pi)) * span * np.sin(2 * np.pi * phase)
    gain = (1. + delta / np.maximum(root, 1e-12))**2
    gain = np.where((gray > 0.) & (gray < 1.), gain, 1.)
    return apply_tone_gain(rgb, gray, gain)
