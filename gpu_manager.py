"""Machine-local, opt-in acceleration for full renders. The server serializes requests."""
import json
import math
import os
from pathlib import Path
import tempfile

from imaging import size_for


MIN_PIXELS = 2_000_000
MAX_ERROR = 1e-5
MAX_TIME_RATIO = .95


def _new_engine():
    # CPU-only sessions must never load a graphics driver.
    from gpu_engine import Engine
    return Engine()


def _valid(cpu, gpu, error):
    return (all(type(v) in (int, float) and math.isfinite(v) for v in (cpu, gpu, error))
            and cpu > 0 and gpu > 0 and error >= 0)


class GpuManager:
    def __init__(self, file: Path | None):
        self.file = file
        self.engine = self.fingerprint = self.used = None
        self.device = ''
        self.timings = (None, None, None)
        self.message = 'Using CPU. Test your GPU to check speed and image accuracy.'
        if file is None:
            return
        try:
            saved = json.loads(file.read_text(encoding='utf-8'))
            cpu, gpu, error = saved['cpu_ms'], saved['gpu_ms'], saved['max_error']
            if (not all(isinstance(saved[k], str) and saved[k] for k in ('device', 'fingerprint'))
                    or not _valid(cpu, gpu, error) or error > MAX_ERROR or gpu > cpu * MAX_TIME_RATIO):
                raise ValueError()
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            self.message = 'Saved GPU test unavailable. Run the test again to enable acceleration.'
            return
        self.device, self.fingerprint = saved['device'], saved['fingerprint']
        self.timings = cpu, gpu, error
        self.message = 'The device and driver will be checked before the next large film render.'

    def _persist(self):
        if self.file is None:
            return
        try:
            if self.fingerprint is None:
                self.file.unlink(missing_ok=True)
                return
            cpu, gpu, error = self.timings
            data = dict(device=self.device, fingerprint=self.fingerprint,
                        cpu_ms=cpu, gpu_ms=gpu, max_error=error)
            self.file.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.file.parent, delete=False) as handle:
                temp = Path(handle.name)
            try:
                temp.write_text(json.dumps(data), encoding='utf-8')
                os.replace(temp, self.file)
            finally:
                temp.unlink(missing_ok=True)
        except OSError:
            self.message += ' Could not save this change for future sessions.'

    def _test(self):
        self.device = ''
        self.timings = (None, None, None)
        try:
            engine = _new_engine()
            self.device = engine.name
            cpu, gpu, error = map(float, engine.benchmark())
        except Exception:
            self.message = ('GPU test unavailable. Check for a compatible OpenCL device and '
                            'an up-to-date graphics driver. Using CPU.')
            return
        if not _valid(cpu, gpu, error):
            self.message = 'GPU test returned invalid measurements. Using CPU.'
            return
        self.timings = cpu, gpu, error
        if error > MAX_ERROR:
            self.message = 'The GPU result failed the image accuracy check. Using CPU.'
        elif gpu > cpu * MAX_TIME_RATIO:
            self.message = 'The GPU did not reduce render time by at least 5%. Using CPU.'
        else:
            self.engine, self.fingerprint = engine, engine.fingerprint
            self.message = 'GPU enabled for large film renders.'

    def handle(self, data):
        if data:
            if data not in ({'action': 'test'}, {'action': 'cpu'}):
                raise ValueError('Choose GPU test or CPU only.')
            self.engine = self.fingerprint = None
            self.message = 'Using CPU only.'
            if data['action'] == 'test':
                self._test()
            self._persist()
        cpu, gpu, error = self.timings
        return dict(mode='auto' if self.fingerprint else 'cpu', active=self.engine is not None,
                    device=self.device, message=self.message, cpu_ms=cpu, gpu_ms=gpu,
                    max_error=error, used=self.used)

    def _restore(self):
        engine = _new_engine()
        if engine.fingerprint != self.fingerprint:
            self.fingerprint = None
            self.message = 'GPU or driver changed. Using CPU until you test again.'
            self._persist()
            return
        self.engine = engine
        self.message = 'GPU enabled for large film renders.'

    def photo(self, frame, settings, edge=0, **kwargs):
        if kwargs.get('preview') or kwargs.get('before') or kwargs.get('detail') is not None:
            return frame.photo(settings, edge, **kwargs)
        render_edge = 0 if settings.master_negative else edge
        if (self.fingerprint and settings.strength > 0
                and math.prod(size_for(frame.pixels.shape, render_edge)) >= MIN_PIXELS):
            try:
                if self.engine is None:
                    self._restore()
                if self.engine is not None:
                    result = frame.photo(settings, edge, accelerator=self.engine, **kwargs)
                    self.used = True
                    return result
            except Exception:
                self.engine = self.fingerprint = None
                self.message = 'GPU unavailable during rendering. Using CPU until you test again.'
                self._persist()
        # Start over from the original frame, after releasing any failed GPU
        # render traceback and buffers. Never combine bands from different paths.
        result = frame.photo(settings, edge, **kwargs)
        self.used = False
        return result
