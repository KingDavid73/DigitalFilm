"""Optional OpenCL film stage. Only imported on an explicit GPU test or opt-in."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from statistics import median
import threading
from time import perf_counter

import numpy as np
import pyopencl as cl

from emulsion import grain_geometry, tone_scale
from film_density import density_scales, density_table
from portra import (Adjustments, SCAN_LUT, cloud_sigma, count_table, grain_count, grain_clusters,
                    latent_field, population_tables, render)

F = np.float32
I = np.int32


def _device():
    # Never promote a CPU OpenCL implementation to a graphics accelerator.
    devices = []
    for platform in cl.get_platforms():
        try:
            for d in platform.get_devices(device_type=cl.device_type.GPU):
                if (d.available and d.compiler_available and d.endian_little
                        and 'cl_khr_fp64' in d.extensions.split()
                        and d.global_mem_size >= 1024**3 and d.max_mem_alloc_size >= 64 * 1024**2):
                    devices.append(d)
        except cl.Error:
            continue
    if not devices:
        raise RuntimeError('No compatible OpenCL GPU.')
    return max(devices, key=lambda d: (not d.host_unified_memory, d.global_mem_size,
                                      d.max_compute_units))


def _weights(sigma):
    radius = int(3.5 * sigma + .5)
    x = np.arange(-radius, radius+1)
    weights = np.exp(-.5 / (sigma * sigma) * x**2)
    return (weights / weights.sum())[radius:]


class Engine:
    """Share a context and program. Every worker owns its queue and kernel arguments."""
    def __init__(self, device=None):
        # Tests can inject a software device directly. The UI always uses _device().
        device = _device() if device is None else device
        self.name = device.name.strip()
        source = Path(__file__).with_name('film_kernels.cl').read_bytes()
        key = (device.platform.name, device.vendor, self.name, device.driver_version,
               device.version, cl.VERSION_TEXT, 'film-1')
        self.fingerprint = sha256(repr(key).encode() + source).hexdigest()
        self.context = cl.Context([device])
        self.program = cl.Program(self.context, source.decode('utf-8')).build(
            options=['-cl-std=CL1.2'])
        self.workers = threading.local()
        self.scan_lut = self._upload(SCAN_LUT)
        self.table_lock = threading.Lock()
        self.table_key = self.table = None

    def _upload(self, host):
        flags = cl.mem_flags.READ_ONLY | cl.mem_flags.COPY_HOST_PTR
        return cl.Buffer(self.context, flags, hostbuf=np.ascontiguousarray(host))

    def _counts(self, n, capacity):
        # Reuse the large discrete quantile table across bands and workers.
        with self.table_lock:
            if self.table_key != (n, capacity):
                self.table = self._upload(count_table(n, capacity))
                self.table_key = (n, capacity)
            return self.table

    def simulate(self, exposure, pitch, stock, settings, slopes, xy, seed, amount, *, return_density=False):
        """Develop a padded band. Preserve the CPU seeds, grain tables and scan matrix."""
        h, w, channels = exposure.shape
        pixels = I(w*h)
        size = w*h*channels
        if not hasattr(self.workers, 'queue'):
            self.workers.queue = cl.CommandQueue(self.context)
            self.workers.kernels = {}
        queue, kernels = self.workers.queue, self.workers.kernels

        def run(name, *args):
            if name not in kernels:
                kernels[name] = cl.Kernel(self.program, name)
            kernel = kernels[name]
            kernel.set_args(*args)
            cl.enqueue_nd_range_kernel(queue, kernel, (size,), None)

        def plane():
            return cl.Buffer(self.context, cl.mem_flags.READ_WRITE, size * 4)

        scratch = plane()

        def blur(src, out, sigma):
            weights = _weights(sigma)
            mask, radius = self._upload(weights), I(len(weights)-1)
            run('gaussian', src, scratch, mask, radius, I(h), I(w))
            run('gaussian', scratch, out, mask, radius, I(w), I(1))

        scales = stock.gray - stock.base if stock.reversal else np.asarray(stock.gamma, 'f')
        interaction = [.18 * a * s for a, s in zip(stock.acutance, scales)]
        params = self._upload(np.column_stack((stock.base, stock.softening, stock.acutance,
                                               scales, interaction, stock.gray, slopes,
                                               tone_scale(stock, settings.grain_tone),
                                               *density_scales(stock))).astype('f'))
        layers, fine, wide = plane(), plane(), plane()
        lo, hi = float(stock.curves[0, 0]), float(stock.curves[-1, 0])
        table = density_table(stock, settings)
        last = table.shape[1] - 1
        run('density', self._upload(exposure.astype('f', copy=False)), self._upload(table),
            layers, pixels, I(last), F(lo), F(last / (hi-lo)))
        blur(layers, fine, stock.blur / pitch)
        blur(layers, wide, stock.spread / pitch)
        contrast = settings.film_detail * (.0038 if settings.film_detail > 0 else .005)
        run('shape_layers', layers, fine, wide, params, pixels, F(1. / stock.capacity),
            F(.0065 * settings.dye_spread), F(contrast), F(.006 * settings.density_detail))
        if settings.interlayer and channels == 3:
            run('couple', layers, wide, params, pixels, F(stock.capacity))

        # Keep the starting density for all three populations. Reuse the two
        # blur buffers for fluctuations. No full-image device allocation.
        result = layers
        if amount:
            spacing, radius = grain_geometry(stock, settings, pitch)
            field = grain_clusters((h, w), stock, settings, spacing, xy, seed)
            # No extra allocation for tone alone. The device reads the field
            # argument only when the flag is set.
            envelope = self._upload(field) if field is not None else self.scan_lut

            def integrate(sigma):
                if field is not None or settings.grain_tone:
                    run('modulate_grain', layers, fine, envelope, params, pixels, I(field is not None))
                blur(fine, wide, sigma)

            if settings.emulsion == 'classic':
                n = grain_count(stock, spacing)
                normal = n > 1100
                noise = self._upload(latent_field((h, w), xy, seed, normal))
                table = self.scan_lut if normal else self._counts(n, stock.capacity)
                run('classic', layers, noise, table, fine, params, pixels, F(stock.capacity), I(n))
                integrate(cloud_sigma(spacing, radius))
                run('accumulate', layers, wide, layers, F(amount))
            else:
                groups = population_tables(stock.capacity, stock.rms, radius, spacing, stock.reversal)
                accumulated = plane()
                for j, (table, sigma) in enumerate(groups):
                    key = seed ^ (0x3141592 * (j+1))
                    noise = self._upload(latent_field((h, w), xy, key, True))
                    run('speeds', layers, noise, self._upload(table), fine, params, pixels,
                        F(8192 / stock.capacity))
                    integrate(sigma)
                    run('accumulate', result, wide, accumulated, F(amount))
                    result = accumulated
        # Optical printing needs the developed records before scan inversion.
        if not return_density:
            mode = 0 if not stock.reversal else (2 if settings.crossover and channels == 3 else 1)
            run('scan', result, self.scan_lut, fine, params, pixels, I(mode), F(stock.contrast),
                F((len(SCAN_LUT)-1) / 5))
        # Development kernels keep contiguous planes. Only the scan kernel
        # interleaves those channels into RGB pixels.
        output = np.empty((channels, h, w) if return_density else (h, w, channels), dtype='f')
        cl.enqueue_copy(queue, output, result if return_density else fine, is_blocking=True)
        if not np.isfinite(output).all():
            raise RuntimeError('Non-finite film output on GPU.')
        if return_density:
            return list(output)
        return output @ stock.scanner.T

    def benchmark(self):
        """Compare the production paths on fixed, local data, including host transfers.

        Time three bands in parallel like a large export. Exclude driver compilation
        and the initial grain table build. Alternate order to reduce warm-cache bias.
        """
        rng = np.random.default_rng(50)
        source = rng.uniform(.02, 1.3, (256, 2048, 3)).astype('f')
        source *= np.geomspace(.001, 2., source.shape[1], dtype='f')[None, :, None]
        film = Adjustments(stock='portra400', film_scale='35mm', emulsion='auto', interlayer=True)

        def band(engine, index, settings=film, image=source, edge=8256):
            return render(image.copy(), settings, 0., 56000 / edge, (0, 256*index), 400,
                          full_size=(edge, edge*3//4), accelerator=engine)

        def difference(a, b):
            if not (np.isfinite(a).all() and np.isfinite(b).all()):
                raise RuntimeError('Invalid film test image.')
            return float(np.max(np.abs(a-b)))

        # Exercise the discrete and normal grain paths, reversal scan, monochrome
        # and unaligned dimensions independently of the speed measurement.
        peak = 0.
        for stock, edge in [('portra400', 8256), ('velvia50', 2048), ('trix400', 2048)]:
            args = (0, Adjustments(stock=stock, film_scale='35mm', crossover=67),
                    source[:111, :317], edge)
            peak = max(peak, difference(band(None, *args), band(self, *args)))

        structure = Adjustments(film_scale='35mm', emulsion='full', grain_tone=-25,
                                grain_size=130, grain_clump=50, dye_spread=35, film_detail=-20,
                                film_toe=20, film_midtones=45, film_shoulder=40,
                                density_color=55, density_detail=60)
        args = (0, structure, source[:111, :317], 8256)
        peak = max(peak, difference(band(None, *args), band(self, *args)))

        times = ([], [])
        with ThreadPoolExecutor(max_workers=3) as workers:
            for trial in range(4):
                results = {}
                for gpu in ((False, True) if trial % 2 else (True, False)):
                    start = perf_counter()
                    engine = self if gpu else None
                    futures = [workers.submit(band, engine, i) for i in range(3)]
                    results[gpu] = [f.result() for f in futures]
                    if trial:
                        times[gpu].append(1000 * (perf_counter() - start) / 3)
                for a, b in zip(results[False], results[True]):
                    peak = max(peak, difference(a, b))
        return median(times[0]), median(times[1]), peak
