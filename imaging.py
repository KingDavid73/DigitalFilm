"""RAW input, preview and color-managed photo export for Digital Film."""
import io
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
import struct
import tempfile
import weakref
import zlib

import numpy as np
from PIL import Image, ImageCms, ImageOps
import rawpy
import tifffile

from portra import CLOUD_RATIOS, FILM_WIDTH_UM, cloud_sigma, meter_negative, render
from film_calibration import calibration_ev, match_scan
from emulsion import clump_sigma, grain_geometry
from film_lab import meter_strip
from repairs import active_sensor, raf_identity
from raw_formats import FORMATS, RAW_FORMATS
from scan_grain import apply_scan_grain
from infrared import IRCalibration
from gradation import grade_tones
from monochrome import MONO_STOCKS, tone_print
from optics import extra_padding
from film_response import LIGHTS, uses_light
from stocks import COLOR_RESPONSE
from optical_print import PAPERS, SILVER, paper_padding, print_fraction, silver_print
from virtual_scanner import SCANNERS, scanner_padding
from print_curve import apply_print
from corrections import (BRADFORD, LUMA, SRGB_TO_2020, WhiteBalance, contrast, correct_detail,
                         detail_radii, detail_signal, noise_profile, saturate, vibrance)
from stocks import STOCKS, PORTRA

SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
# D65 sRGB -> D50 ROMM RGB, Bradford chromatic adaptation included.
SRGB_TO_ROMM = np.array([[.529345, .330072, .140583],
                         [.098374, .873462, .028164],
                         [.016884, .117673, .865443]], dtype='f')


def romm_profile():
    """Small ICC v2 matrix profile, D50 with the ISO 22028-2 piecewise TRC."""
    def xyz(*values):
        return b'XYZ ' + bytes(4) + struct.pack('>3i', *(round(v * 65536) for v in values))

    white = xyz(.9642, 1., .8249)
    desc = b'Digital Film - ROMM RGB (ProPhoto RGB)\0'
    u = np.linspace(0, 1, 4097)
    linear = np.where(u < .03125, u / 16, u**1.8)
    trc = b'curv' + bytes(4) + struct.pack('>I', len(u)) + np.round(linear * 65535).astype('>u2').tobytes()
    tags = {
        b'desc': b'desc' + bytes(4) + struct.pack('>I', len(desc)) + desc + bytes(78),
        b'cprt': b'text' + bytes(4) + b'Public domain. Digital Film.\0',
        b'wtpt': white,
        b'rXYZ': xyz(.797675, .288040, 0),
        b'gXYZ': xyz(.135192, .711874, 0),
        b'bXYZ': xyz(.031333, .000086, .8249),
        b'rTRC': trc, b'gTRC': trc, b'bTRC': trc,
    }
    header = bytearray(128)
    header[8:24] = b'\x02\x40\0\0mntrRGB XYZ '
    header[24:36] = struct.pack('>6H', 2026, 12, 27, 0, 0, 0)
    header[36:40] = b'acsp'
    header[68:80] = white[8:]
    directory = bytearray(struct.pack('>I', len(tags)))
    payload = bytearray()
    start = 132 + 12 * len(tags)
    for tag, value in tags.items():
        directory.extend(tag + struct.pack('>II', start + len(payload), len(value)))
        payload.extend(value + bytes(-len(value) % 4))
    header[:4] = struct.pack('>I', start + len(payload))
    return bytes(header + directory + payload)


ROMM = romm_profile()


@dataclass
class ColorPreview:
    """Optional, temporary data for one displayed preview, excluding margins."""
    sample: bool = False
    check_highs: bool = False
    samples: np.ndarray | None = None
    clipped: np.ndarray | None = None
    check_lows: bool = False
    shadows: np.ndarray | None = None
    mask_index: int | None = None
    mask: np.ndarray | None = None


def encode(rgb, tiff):
    if tiff:
        x = np.clip(rgb @ SRGB_TO_ROMM.T, 0, 1)
        y = np.where(x < 1 / 512, x * 16, x ** (1 / 1.8))
        return np.rint(y * 65535).astype('uint16')
    x = np.clip(rgb, 0, 1)
    y = np.where(x <= .0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - .055)
    return np.rint(y * 255).astype('uint8')


def _usable_wb(values):
    if values is None or len(values) < 3:
        return None
    gains = np.asarray(values[:3], dtype=float)
    if np.all(np.isfinite(gains)) and np.all(gains > 0):
        return gains
    return None


def decode_raw(path, infrared=False, *, sensor=None):
    raf = path.suffix.lower() == '.raf'
    if infrared and not raf:
        raise ValueError('590 nm processing needs an original infrared RAF.')
    with rawpy.imread(str(path)) as raw:
        camera, iso, body = raf_identity(raw, path)
        sizes = raw.sizes
        common = dict(gamma=(1, 1), output_bps=16, no_auto_bright=True, user_flip=0,
                      demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD)
        if infrared:
            # Keep the three CFA responses independent. A visible-light profile
            # or RGB highlight reconstruction destroys useful IR differences.
            # Parallel X-Trans demosaicing can vary at a few tile boundaries.
            # Anchor grain to the original mosaic, before interpolation.
            seed = zlib.crc32(np.ascontiguousarray(raw.raw_image_visible[::13, ::13]))
            pixels = raw.postprocess(**common, use_camera_wb=False, use_auto_wb=False,
                                     user_wb=[1., 1., 1., 1.], output_color=rawpy.ColorSpace.raw,
                                     highlight_mode=rawpy.HighlightMode.Clip)
            balance = WhiteBalance(6500, BRADFORD)
            scale = 1.
        else:
            if raf:
                # Preserve the GFX and X-Trans baseline, including the gain arithmetic.
                wb = raw.camera_whitebalance[:3]
                if min(wb) <= 0:
                    wb = raw.daylight_whitebalance[:3]
            else:
                wb = _usable_wb(raw.camera_whitebalance)
                if wb is None:
                    wb = _usable_wb(raw.daylight_whitebalance)
                    if wb is None:
                        wb = np.ones(3)
                    common['user_wb'] = [*wb, wb[1]]
            balance = WhiteBalance.from_camera(raw.rgb_xyz_matrix.copy(), wb)
            # Blend normalizes WB to the largest multiplier. Restore green-channel
            # headroom later in float, after decoding, so highlights can exceed 1.
            scale = max(wb) / max(wb[1], 1e-6)
            pixels = raw.postprocess(**common, use_camera_wb='user_wb' not in common,
                                     output_color=rawpy.ColorSpace.Rec2020,
                                     highlight_mode=rawpy.HighlightMode.Blend)
        h, w = pixels.shape[:2]
        if pixels.ndim != 3 or pixels.shape[2] != 3 or not w or not h:
            raise ValueError('This RAW mode did not produce a three-channel image.')
        area = active_sensor(sizes, camera, body, w, h, raf=raf)
        if sensor is not None:
            sensor.update(area)
        left, top = area['left'] - sizes.left_margin, area['top'] - sizes.top_margin
        pixels = pixels[top:top+area['height'], left:left+area['width']]
        pixels = np.rot90(pixels, {3: 2, 5: 1, 6: -1}.get(sizes.flip, 0))
    result = (pixels, scale, camera, iso, balance)
    return (*result, seed) if infrared else result


def decode_rendered(path):
    """Convenience input for rendered files. Preserve uint16 sRGB/ROMM TIFFs."""
    if path.suffix.lower() in {'.tiff', '.tif'}:
        with tifffile.TiffFile(path) as tif:
            page = tif.pages[0]
            if page.bitspersample == 16:
                icc = page.tags.valueof(34675, default=None)
                profile = ImageCms.getProfileName(io.BytesIO(icc)).strip().lower() if icc else 'srgb'
                romm = 'romm rgb' in profile or 'prophoto' in profile
                if not romm and 'srgb' not in profile:
                    raise ValueError('Use an sRGB or ProPhoto RGB TIFF, or open the original RAW file.')
                if page.photometric != 2 or page.planarconfig != 1 or page.tags.valueof(274, default=1) != 1:
                    raise ValueError('Use a flat, upright RGB TIFF with interleaved samples.')
                pixels = page.asarray()[..., :3]
                matrix = SRGB_TO_2020 @ np.linalg.inv(SRGB_TO_ROMM) if romm else SRGB_TO_2020
                result = np.empty_like(pixels, dtype=np.uint16)
                for y in range(0, len(pixels), 256):
                    x = pixels[y:y+256].astype('f') / 65535
                    if romm:
                        x = np.where(x < .03125, x / 16, x**1.8)
                    else:
                        x = np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055)**2.4)
                    result[y:y+256] = np.rint(np.clip(x @ matrix.T, 0, 1) * 65535)
                return result, 1., 'RGB TIFF', 0
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original).convert('RGB')
        if original.info.get('icc_profile'):
            source = ImageCms.ImageCmsProfile(io.BytesIO(original.info['icc_profile']))
            image = ImageCms.profileToProfile(image, source, SRGB, outputMode='RGB')
        values = np.arange(256, dtype='f') / 255
        lut = np.where(values <= .04045, values / 12.92, ((values + .055) / 1.055)**2.4)
        result = np.empty((image.height, image.width, 3), dtype=np.uint16)
        for y in range(0, image.height, 256):
            band = image.crop((0, y, image.width, min(y+256, image.height)))
            result[y:y+256] = np.rint((lut[np.asarray(band)] @ SRGB_TO_2020.T) * 65535)
        return result, 1., 'Rendered RGB', 0


def size_for(shape, edge):
    height, width = shape[:2]
    scale = min(1., edge / max(width, height)) if edge else 1.
    return max(1, round(width * scale)), max(1, round(height * scale))


def resize(pixels, size):
    if pixels.shape[:2] == size[::-1]:
        return pixels
    result = np.empty((size[1], size[0], 3), dtype=np.uint16)
    for channel in range(3):
        layer = Image.fromarray(pixels[..., channel])
        result[..., channel] = np.asarray(layer.resize(size, Image.Resampling.LANCZOS))
    return result


def resize_linear(pixels, size):
    """Resize in linear light with signed and above-white samples intact."""
    if pixels.shape[:2] == size[::-1]:
        return pixels
    result = np.empty((size[1], size[0], 3), dtype=np.float32)
    for c in range(3):
        # Use a single float plane at a time to limit peak memory.
        plane = Image.fromarray(np.ascontiguousarray(pixels[..., c]))
        result[..., c] = np.asarray(plane.resize(size, Image.Resampling.LANCZOS))
    return result


@dataclass
class _MasterCache:
    """One slot shared by a frame and its repaired / straightened variants."""
    source: weakref.ReferenceType | None = None
    recipe: tuple = ()
    pixels: np.ndarray | None = None

    def get(self, frame, recipe):
        if self.source is not None and self.source() is frame and recipe == self.recipe:
            return self.pixels
        self.source, self.recipe, self.pixels = None, (), None
        return None

    def store(self, frame, recipe, pixels):
        # A 50R scan takes ~585 MiB. Larger frames can render without
        # leaving a large idle allocation between exports.
        if pixels.nbytes <= 768 * 1024**2:
            pixels.flags.writeable = False
            self.source, self.recipe, self.pixels = weakref.ref(frame), recipe, pixels


@dataclass
class Frame:
    pixels: np.ndarray
    scale: float
    camera: str
    iso: int
    seed: int
    meter: float
    cache: np.ndarray | None = None
    previews: dict = field(default_factory=dict)
    is_raw: bool = False
    balance: WhiteBalance = field(default_factory=lambda: WhiteBalance(6500, BRADFORD))
    noise: np.ndarray | None = None
    ir: IRCalibration | None = None
    sensor: dict | None = None
    _master: _MasterCache = field(default_factory=_MasterCache, repr=False, compare=False)
    _lab: tuple = field(default=(), init=False, repr=False, compare=False)

    @classmethod
    def open(cls, path, infrared=False):
        is_raw = path.suffix.lower() in RAW_FORMATS
        sensor = {} if is_raw else None
        if path.suffix.lower() not in FORMATS:
            raise ValueError('Open a RAW, TIFF, JPEG or PNG photograph.')
        if infrared and path.suffix.lower() != '.raf':
            raise ValueError('590 nm processing needs an original infrared RAF.')
        if is_raw:
            try:
                decoded = decode_raw(path, infrared, sensor=sensor)
            except (rawpy.LibRawError, rawpy.NotSupportedError) as exc:
                ext = path.suffix[1:].upper()
                hint = (' Try lossless compressed NEF instead of HE or HE*.' if ext == 'NEF'
                        else ' Try a standard full-size RAW or a 16-bit RGB TIFF.')
                raise ValueError(f'Cannot decode this {ext}. The file may be damaged or this camera or RAW mode is unsupported.' + hint) from exc
            pixels, scale, camera, iso, balance = decoded[:5]
            if infrared:
                seed = decoded[5]
        else:
            pixels, scale, camera, iso = decode_rendered(path)
            balance = WhiteBalance(6500, BRADFORD)
        samples = np.ascontiguousarray(pixels[::13, ::13])
        if not infrared:
            seed = zlib.crc32(samples)
        meter = 0.
        ir = IRCalibration.estimate(samples, camera) if infrared else None
        if ir:
            meter = ir.meter
        elif is_raw:
            y = (samples.astype('f') * (scale / 65535)) @ LUMA
            # Key off diffuse highlights. Constrain the correction to preserve
            # the intent of dark scenes and to ignore tiny clipped light sources.
            white = max(float(np.percentile(y, 99)), 1e-5)
            meter = float(np.clip(np.log2(.83 / white), -.55, 1.45))
        return cls(pixels, scale, camera, iso, seed, meter, is_raw=is_raw, balance=balance, ir=ir, sensor=sensor)

    def at_size(self, size, preview_limit=None):
        if self.pixels.shape[:2] == size[::-1]:
            return self.pixels
        if preview_limit and max(size) == preview_limit:
            # Keep the three fixed preview buffers across stock and zoom
            # changes. Arbitrary export sizes share just one scratch buffer.
            if size not in self.previews:
                source = self.pixels
                if preview_limit == 320:
                    source = self.at_size(size_for(self.pixels.shape, 800), 800)
                self.previews[size] = resize(source, size)
            return self.previews[size]
        if self.cache is None or self.cache.shape[:2] != size[::-1]:
            self.cache = None
            self.cache = resize(self.pixels, size)
        return self.cache

    def lab_meter(self, settings):
        """Measure the complete crop once, independent of zoom and export size."""
        if STOCKS[settings.stock].infrared != (self.ir is not None):
            raise ValueError('Reopen the RAW file in the matching processing mode.')
        cached = self._lab
        if cached and cached[0] == settings:
            return cached[1]
        strip = cached[2] if cached else meter_strip(self.pixels)
        sample = strip * np.float32(self.scale / 65535)
        if self.ir:
            gains, _ = self.ir.balance(self.pixels, settings.ir_point)
            sample *= gains
        else:
            wb = self.balance.transform(settings.temperature, settings.tint)
            if wb is not None:
                sample = sample @ wb.T
        result = meter_negative(sample, settings, self.meter, FILM_WIDTH_UM['645'] / max(sample.shape[:2]),
                                self.seed, xe1_ir=self.ir is not None and self.ir.xe1)
        self._lab = (settings, result, strip)
        return result

    def photo(self, settings, edge=0, tiff=False, preview=False, detail=None, before=False,
              preview_limit=1600, camera_look=None, lighting=None, *,
              proof_tiff=False, color_preview=None, lens=None, accelerator=None):
        if settings.lab_mode == 'auto' and settings.strength and not before:
            settings = replace(settings, lab_mode='locked', lab_lock=self.lab_meter(settings))
        if (settings.master_negative and settings.strength > 0 and not preview
                and detail is None and not before and camera_look is None):
            # Dimensions, encoding, margins and output sharpening can vary
            # without developing a second negative or reseeding the grain.
            recipe = (settings, lighting, lens, getattr(accelerator, 'fingerprint', None))
            master = self._master.get(self, recipe)
            if master is None:
                master = self._render(settings, lighting=lighting, lens=lens,
                                      accelerator=accelerator, linear_master=True)
                self._master.store(self, recipe, master)
            size = size_for(master.shape, edge)
            scaled = resize_linear(master, size)
            width, height = size
            out = np.empty((height, width, 3), dtype=np.uint16 if tiff else np.uint8)
            rows = max(128, min(1024, 1_600_000 // width))
            for y in range(0, height, rows):
                # Finishing may edit its input in place.
                visible = scaled[y:y+rows]
                if scaled is master:
                    visible = visible.copy()
                visible = self._finish(visible, settings, tiff, False, 0, y, size, max(size))
                out[y:y+rows] = encode(visible, tiff)
            return out
        return self._render(settings, edge, tiff, preview, detail, before, preview_limit,
                            camera_look, lighting, proof_tiff=proof_tiff, color_preview=color_preview,
                            lens=lens, accelerator=accelerator)

    def _finish(self, visible, settings, tiff, before, x0, y, size, export_edge):
        """Apply output-space adjustments after the last resize."""
        if settings.highlight_color:
            from highlight_color import retain_highlights
            visible = retain_highlights(visible, settings, SRGB_TO_ROMM if tiff else None)
        if before:
            return visible
        mono = (settings.saturation <= -100 or
                (settings.strength >= 1. and
                 (STOCKS[settings.stock].sensitivity.shape[0] == 1 or silver_print(settings))))
        if settings.roll_side != 'off' or (settings.leak_style != 'off' and settings.leak_amount):
            from film_fog import apply_fog
            apply_fog(visible, settings, x0, y, *size, self.seed, mono)
        if settings.scan_enabled and settings.scan_amount:
            apply_scan_grain(visible, (x0, y), self.seed, settings, export_edge,
                             export_edge / max(size), mono)
        return visible

    def _render(self, settings, edge=0, tiff=False, preview=False, detail=None, before=False,
                preview_limit=1600, camera_look=None, lighting=None, *,
                proof_tiff=False, color_preview=None, lens=None, accelerator=None, linear_master=False):
        """Render with overlap so filters see real neighbors at band and crop edges."""
        size = size_for(self.pixels.shape, edge)
        export_edge = max(size)
        limit = preview_limit if preview and detail is None else None
        if limit:
            size = size_for(self.pixels.shape, min(limit, max(size)))
        pixels = self.at_size(size, limit)
        width, height = size
        x0 = y0 = 0
        w, h = width, height
        if detail is not None:
            x, y, dw, dh = detail
            w, h = min(dw, width), min(dh, height)
            x0 = int(np.clip(round(x * width - w / 2), 0, width - w))
            y0 = int(np.clip(round(y * height - h / 2), 0, height - h))
        pitch = FILM_WIDTH_UM['645'] / max(width, height)
        stock = STOCKS[settings.stock]
        if stock.infrared != (self.ir is not None):
            raise ValueError('Reopen the RAW file in the matching processing mode.')
        cloud = stock.cloud
        if settings.emulsion != 'classic' and settings.grain:
            cloud *= max(CLOUD_RATIOS)
        film_pitch = settings.film_pitch(pitch) if settings.strength and not before else pitch
        pad = int(np.ceil(3.5 * (stock.halo + max(stock.spread, stock.blur) + cloud) / film_pitch)) + 3
        if settings.strength and not before:
            if settings.grain and (settings.grain_size != 100 or settings.grain_clump or settings.dye_spread):
                spacing, radius = grain_geometry(stock, settings, film_pitch)
                if settings.emulsion != 'classic':
                    radius *= max(CLOUD_RATIOS)
                # The cluster field and density develop in parallel. Both
                # contribute to the same subsequent cloud convolution.
                support = int(3.5 * cloud_sigma(spacing, radius) + .5)
                source = int(np.ceil(3.5 * (stock.halo + max(stock.blur, stock.spread)) / film_pitch))
                if settings.grain_clump:
                    source = max(source, int(3.5 * clump_sigma(stock, spacing) + .5))
                pad = max(pad, source + support + 3)
            pad += extra_padding(settings, stock, film_pitch)
            # A blend draws two parallel enlargements of the same developed band.
            scan_pad = scanner_padding(settings, film_pitch) if print_fraction(settings) < 1. else 0
            pad += max(scan_pad, paper_padding(settings, film_pitch))
        wb = self.balance.transform(settings.temperature, settings.tint)
        if self.ir:
            gains, _ = self.ir.balance(self.pixels, settings.ir_point)
            if wb is not None:
                wb = np.linalg.solve(SRGB_TO_2020, wb @ SRGB_TO_2020)
            pad += 12 if self.ir.xe1 else 4
            if self.ir.xe1 and settings.stock == 'ir590aero' and settings.ir_filter in ('river', 'garden'):
                # Additional low-signal ratio smoothing in the two reference looks.
                pad += int(np.ceil(3.5 * min(6., 64. / pitch)))
        denoise = self.is_raw if settings.denoise is None else settings.denoise
        sharpen = self.is_raw if settings.sharpen is None else settings.sharpen
        ratio = max(size) / max(self.pixels.shape[:2])
        spatial = settings.texture or settings.clarity or settings.microcontrast
        if (denoise or sharpen or settings.microcontrast) and self.noise is None:
            self.noise = noise_profile(self.pixels, self.scale, self.iso)
        noise = self.noise[0] * ratio**.8 if settings.microcontrast else 0.
        if lighting:
            pad += lighting.padding(width, height)
        source_pad = pad
        if spatial:
            radii = detail_radii(max(size))
            exposure = 2. ** (settings.exposure + (self.meter if settings.auto else 0.))
            # A prefilter and two windows for each guided filter. Film
            # and detail read the same clean source, so their supports overlap.
            source_pad = max(pad, 2 + 2 * (radii[1] if settings.clarity else radii[0]))
            if settings.microcontrast:
                source_pad = max(source_pad, (radii[0] + 1) + 4 * radii[0])
        if lens:
            source_pad += lens.padding(width, height)
        if denoise or sharpen:
            pad += 5  # 2 px local statistics followed by a 3 px blur
            source_pad += 5
        left = max(0, x0 - source_pad)
        right = min(width, x0 + w + source_pad)
        if self.ir:
            # Match vectorized row boundaries in the full and cropped renders.
            # Tiny rounding changes can otherwise flip a grain count at an edge.
            left -= left % 16
            right += (width - right) % 16
        out = np.empty((h, w, 3), np.float32 if linear_master else np.uint16 if tiff else np.uint8)
        # A temporary pre-grade buffer serves only the HSL eyedropper and
        # range mask. Use the same preview coordinates before padding.
        samples = clipped = shadows = None
        if preview and color_preview:
            if color_preview.sample:
                samples = color_preview.samples = np.empty((h, w, 3), dtype='f')
            if color_preview.check_highs:
                clipped = color_preview.clipped = np.empty((h, w, 3), dtype=bool)
            if color_preview.check_lows:
                shadows = color_preview.shadows = np.empty((h, w, 3), dtype=bool)
            if color_preview.mask_index is not None:
                color_preview.mask = np.zeros((h, w), dtype='f')
        grading = ((settings.grade_strength and any(settings.grade_amounts))
                   or any(any(row) for row in settings.hsl))
        if grading:
            from color_grade import apply_color
        rows = max(128, min(1024, 1_600_000 // w))

        def draw_band(y):
            end = min(y + rows, y0+h)
            top, bottom = max(0, y-source_pad), min(height, end+source_pad)
            band = pixels[top:bottom, left:right].astype('f', order='C')
            band *= self.scale / 65535
            if self.ir:
                band *= gains
            if denoise or sharpen:
                correct_detail(band, self.noise, ratio, denoise, sharpen)
            if wb is not None and not self.ir:
                band = band @ wb.T
            if lens:
                lens.apply(band, left, top, width, height, infrared=bool(self.ir))
            signal = None
            if spatial:
                field = detail_signal(band, radii, exposure, settings.texture, settings.clarity,
                                      settings.microcontrast, noise)
                signal = field[y-top:end-top, x0-left:x0-left+w]
                # Avoid developing extra rows of emulsion for the wider filter.
                film_top = max(0, y-pad)
                band = band[film_top-top:end+pad-top]
                top = film_top
            mask_proof = None
            if preview and color_preview and color_preview.mask_index is not None:
                # Copy only the non-overlapping interior of this worker's band.
                def write_mask(mx, my, weights):
                    color_preview.mask[y-y0:end-y0] = weights[y-my:end-my, x0-mx:x0-mx+w]
                mask_proof = color_preview.mask_index, write_mask
            scan = render(band, settings, self.meter, pitch, (left, top), self.seed, before, size,
                          xe1_ir=self.ir is not None and self.ir.xe1, lighting=lighting,
                          preview_proxy=bool(limit), lens=lens, mask_proof=mask_proof,
                          accelerator=accelerator)
            visible = scan[y-top:end-top, x0-left:x0-left+w]
            if self.ir and wb is not None:
                visible = visible @ wb.T
            if camera_look is not None and not before:
                visible = camera_look.apply(visible)
            if settings.gradation:
                visible = grade_tones(visible, settings.gradation)
            visible = contrast(visible, settings.contrast, signal)
            visible = apply_print(visible, settings)
            if samples is not None:
                samples[y-y0:end-y0] = visible
            if grading:
                visible = apply_color(visible, settings)
            if settings.vibrance and settings.saturation > -100:
                visible = vibrance(visible, settings.vibrance)
            visible = saturate(visible, settings.saturation)
            if not before:
                visible = tone_print(visible, settings)
            if lens:
                lens.finish(visible, x0, y, width, height)
            if settings.strength and not before and settings.calibration_amount and settings.calibration_curve:
                mono = (settings.saturation <= -100 or
                        (settings.strength >= 1. and (len(stock.gray) == 1 or silver_print(settings))))
                visible = match_scan(visible, settings, mono)
            if linear_master:
                out[y-y0:end-y0] = visible
                return
            visible = self._finish(visible, settings, tiff or proof_tiff, before,
                                   x0, y, size, export_edge)
            if clipped is not None or shadows is not None:
                destination = visible @ SRGB_TO_ROMM.T if proof_tiff or tiff else visible
                if clipped is not None:
                    clipped[y-y0:end-y0] = destination > 1.
                if shadows is not None:
                    shadows[y-y0:end-y0] = destination <= 0.
            out[y-y0:end-y0] = encode(visible, tiff)

        # NumPy and SciPy release the GIL in these kernels. Render the first
        # band once to populate the count table before starting other workers.
        draw_band(y0)
        if h > rows:
            with ThreadPoolExecutor(max_workers=3) as workers:
                list(workers.map(draw_band, range(y0 + rows, y0 + h, rows)))
        return out


def display_rgb(pixels):
    """Convert a finished 16-bit ROMM print to an sRGB proof in bounded strips."""
    inverse = np.linalg.inv(SRGB_TO_ROMM.T)
    code = np.arange(65536, dtype='f') / 65535.
    linear = np.where(code <= 1/32, code / 16., code ** 1.8)
    out = np.empty(pixels.shape, dtype=np.uint8)
    for row in range(0, len(out), 128):
        band = pixels[row:row+128]
        out[row:row+128] = encode(linear[band] @ inverse, False)
    return out


def jpeg(pixels, file, quality, ppi=300):
    Image.fromarray(pixels).save(file, format='JPEG', quality=quality,
                                 subsampling=0, icc_profile=SRGB.tobytes(), dpi=(ppi, ppi))


def save_photo(pixels, directory, stem, fmt, quality, stock=PORTRA, strength=1., variation=1,
               ir_filter=None, scan=None, layered=False, film_scale='645', interlayer=False,
               color=None, camera=False, preset='', create_directory=True,
               intent='master', ppi=300):
    """Publish complete files only. Reserve a new name even across app instances."""
    if create_directory:
        directory.mkdir(parents=True, exist_ok=True)
    ext = '.tif' if fmt == 'tiff' else '.jpg'
    slug = stock.slug
    description = f'{stock.name.replace("·", "-")} / {film_scale}'
    if ir_filter is not None:
        look = {'15':'Yellow15', '16':'Orange16', '21':'Orange21', 'classic':'Classic',
                'river':'River', 'garden':'Garden'}[ir_filter]
        slug += '-' + look
        description += ' / ' + look
    if stock.slug == 'RevologKolor':
        slug += f'-V{variation:02d}'
        description += f' / variation {variation}'
    if strength == 0:
        slug = description = 'IR590-Clean' if stock.infrared else 'Clean'
        if camera:
            slug, description = 'Camera', 'Camera look estimated from RAW preview'
    elif strength != 1:
        slug += f'-{strength * 100:.0f}pct'
        description += f' / {strength:.0%}'
    if strength and film_scale == '35mm':
        slug += '-35mm'
    if strength and interlayer and stock.sensitivity.shape[0] == 3:
        slug += '-Interlayer'
        description += ' / interlayer effect'
    if strength and layered:
        slug += '-ThreeSpeed'
        description += ' / three-speed stock grain'
    if color is not None:
        if strength and color.scatter_amount:
            slug += '-Scatter'
            description += (f' / scatter {color.scatter_amount}% radius {color.scatter_radius}%'
                            f' backing {color.scatter_backing}% color {color.scatter_color}%'
                            f' threshold {color.scatter_threshold:+g} EV')
        lights = (color.lab_red, color.lab_green, color.lab_blue)
        if strength and (color.lab_ei or color.lab_process or color.lab_mode != 'off' or any(lights)):
            slug += '-Lab'
            description += (f' / lab {color.lab_mode} exposure {color.lab_ei:+g} EV'
                            f' development {color.lab_process:+g} lights {lights}')
            if color.lab_mode != 'off':
                description += f' correction {color.lab_compensation}% balance {color.lab_balance}%'
            if color.lab_mode == 'locked':
                description += ' lock ' + ','.join(f'{v:+.4f}' for v in color.lab_lock)
        if strength and calibration_ev(color):
            slug += '-Card'
            description += f' / gray card {color.calibration_stock}% {calibration_ev(color):+.3f} EV'
        if strength and color.calibration_curve and color.calibration_amount:
            slug += '-Match'
            description += f' / scan match {color.calibration_amount}% {color.calibration_curve}'
        density_color = color.density_color if stock.sensitivity.shape[0] == 3 else 0
        if strength and (color.film_toe or color.film_midtones or color.film_shoulder
                         or density_color or color.density_detail):
            slug += '-Density'
            description += (f' / film density toe {color.film_toe:+g} midtones {color.film_midtones:+g}'
                            f' shoulder {color.film_shoulder:+g} color {density_color:+g}'
                            f' microcontrast {color.density_detail:+g}')
        if strength and color.grain and (color.grain_size != 100 or color.grain_clump or color.grain_tone):
            slug += '-Grain'
            description += (f' / grain size {color.grain_size:g}% clump {color.grain_clump:g}%'
                            f' tone {color.grain_tone:+g}%')
        if strength and (color.dye_spread or color.film_detail):
            slug += '-Detail'
            description += f' / dye spread {color.dye_spread:g}% edge contrast {color.film_detail:+g}%'
        printed = print_fraction(color) if strength else 0.
        if printed:
            slug += '-' + color.paper.capitalize()
            description += (f' / {PAPERS[color.paper]} {color.paper_amount}%'
                            f' {color.paper_ev:+g} EV contrast {color.paper_contrast:+d}'
                            f' {color.paper_enlargement}x')
            if color.paper not in SILVER:
                description += f' Y{color.paper_yellow:+d} M{color.paper_magenta:+d}'
            if stock.reversal:
                description += ' / virtual internegative'
        if strength and printed < 1. and color.scanner != 'original' and color.scanner_amount:
            slug += '-' + SCANNERS[color.scanner]
            description += f' / {SCANNERS[color.scanner]} scanner {color.scanner_amount}%'
        if strength and color.master_negative:
            slug += '-Master'
            description += ' / master negative'
        if strength and stock is PORTRA:
            if color.development != 'normal':
                mode = {'push': 'EI800-Push1', 'pull': 'EI200-Pull1',
                        'under': 'EI800-Normal', 'over': 'EI200-Normal'}[color.development]
                slug += '-' + mode
                description += ' / ' + mode
            if color.spectral and not (uses_light(color) and color.spectral_amount == 100):
                slug += '-D65'
                description += ' / daylight spectral model'
        if strength and color.stock in COLOR_RESPONSE:
            if color.chemistry:
                slug += f'-Chem{color.chemistry:g}'
                description += f' / color interaction {color.chemistry:g}%'
            if uses_light(color):
                slug += f'-{color.spectral_light.title()}{color.spectral_amount:g}'
                description += f' / spectral light {LIGHTS[color.spectral_light]} {color.spectral_amount:g}%'
        if strength and color.crossover and stock.sensitivity.shape[0] == 3:
            slug += f'-Cross{color.crossover:g}'
            description += f' / color crossover {color.crossover:g}%'
        if color.vibrance and color.saturation > -100:
            description += f' / vibrance {color.vibrance:+g}%'
        if color.highlight_color:
            description += f' / highlight color {color.highlight_color}%'
        if color.film_border != 'off':
            description += ' / film border ' + color.film_border
            description += f' frame {color.frame_number}' if color.border_labels else ' unmarked'
        if color.leak_style != 'off' and color.leak_amount:
            description += (f' / {color.leak_style} leak {color.leak_side} {color.leak_amount}%'
                            f' width {color.leak_width}% pattern {color.leak_seed}')
        if color.roll_side != 'off':
            description += f' / roll {color.roll_finish} {color.roll_side} {color.roll_cut}%'
        if color.tone_curve:
            description += f' / luminance points {color.tone_curve}'
        if color.grade_strength and any(color.grade_amounts):
            description += (f' / grade {color.grade_hues} {color.grade_amounts}'
                            f' balance {color.grade_balance} overlap {color.grade_overlap}'
                            f' strength {color.grade_strength}%')
        if any(any(row) for row in color.hsl):
            description += f' / HSL {color.hsl}'
        if strength and color.halation != 'stock':
            description += ' / halation ' + color.halation
            if color.halation == 'custom':
                description += (f' {color.halo_amount}% {color.halo_radius}um'
                                f' +{color.halo_threshold:g}EV tint {color.halo_tint}%')
        if strength and color.stock in MONO_STOCKS:
            if color.mono_filter != 'none' and color.filter_strength:
                description += f' / {color.mono_filter} filter {color.filter_strength}%'
                if color.filter_compensate:
                    description += ' compensated'
            if color.print_tone != 'neutral' and color.tone_amount:
                description += f' / {color.print_tone} tone {color.tone_amount}%'
        controls = ('contrast', 'texture', 'clarity', 'microcontrast', 'gradation',
                    'black_point', 'white_point', 'print_toe', 'print_contrast',
                    'print_shoulder', 'print_fade')
        if strength:
            controls += ('bloom', 'diffusion')
        for control in controls:
            value = getattr(color, control)
            if value:
                description += f' / {control} {value:+g}'
    if scan is not None:
        slug += f'-Scan{scan.scan_amount}'
        description += (f' / scan grain {scan.scan_amount}% size {scan.scan_size}%'
                        f' roughness {scan.scan_roughness}% color {scan.scan_color}%'
                        f' pattern {scan.scan_seed}')
    if preset:
        slug += '-' + preset
    if intent != 'master':
        slug += '-' + intent
        description += f' / {intent} output'
    temp = tempfile.NamedTemporaryFile(dir=directory, suffix=ext, delete=False)
    try:
        temp.close()
        if fmt == 'tiff':
            tifffile.imwrite(temp.name, pixels, photometric='rgb', iccprofile=ROMM,
                             metadata=None, resolution=(ppi, ppi), resolutionunit='INCH',
                             software='Digital Film', description=f'{description} / D50 ROMM RGB')
        else:
            jpeg(pixels, temp.name, quality, ppi)
        count = 1
        while True:
            suffix = '' if count == 1 else f'-{count}'
            dest = directory / f'{stem}-{slug}{suffix}{ext}'
            try:
                with dest.open('xb'):
                    pass
                break
            except FileExistsError:
                count += 1
        try:
            os.replace(temp.name, dest)
        except OSError:
            dest.unlink(missing_ok=True)
            raise
        return dest
    finally:
        Path(temp.name).unlink(missing_ok=True)
