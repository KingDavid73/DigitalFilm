"""Exercise the Codex preview endpoint through the editor's loopback server."""
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from PIL import Image

from app import server_context


class CodexRenderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        paths = [self.root / name for name in ('selected.png', 'other.png')]
        for path in paths:
            Image.linear_gradient('L').resize((320, 192)).convert('RGB').save(path)
        context = server_context(paths, preference=self.root / 'prefs.json')
        self.server = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        thread = Thread(target=self.server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.shutdown)
        self.base = dict(id=self.server.photos.current, view='fit', format='jpeg',
                         preset='square', base='clean', auto=False)

    def render(self, status=200, **changes):
        conn = HTTPConnection(self.server.host, timeout=10)
        try:
            conn.request('POST', self.server.prefix + 'codex-render',
                         json.dumps(self.base | changes).encode(),
                         {'Content-Type': 'application/json', 'Origin': self.server.origin})
            response = conn.getresponse()
            data = response.read()
            self.assertEqual(response.status, status)
            if status != 200:
                self.assertTrue(json.loads(data)['error'])
                return
            self.assertEqual(response.getheader('Content-Type'), 'image/jpeg')
            with Image.open(BytesIO(data)) as image:
                return image.copy(), response.headers
        finally:
            conn.close()

    def test_preview_excludes_export_margins_and_reports_clipping(self):
        image, headers = self.render(before=True, check_highs=False, check_lows=False)
        self.assertEqual(headers['X-Output'], '1080 x 1080')
        self.assertEqual(headers['X-Photo-Rect'], '0 0 320 192')
        self.assertEqual(image.size, (320, 192))
        self.assertEqual(json.loads(headers['X-Scene'])['size'], [320, 192])
        for key in ('X-Highs', 'X-Lows'):
            r, g, b, any_channel, total = json.loads(headers[key])
            self.assertEqual(total, 320 * 192)
            self.assertTrue(max(r, g, b) <= any_channel <= total)
        self.assertFalse((self.root / 'Developed').exists())

    def test_difference_is_black_until_light_changes(self):
        same, _ = self.render(comparison=self.base)
        self.assertIsNone(same.getbbox())
        changed, _ = self.render(comparison=self.base, masks=[
            dict(type='radial', x=.5, y=.5, rx=.25, ry=.35, ev=.75)])
        self.assertGreater(min(changed.getpixel((160, 96))), 40)
        self.assertEqual(changed.getpixel((0, 0)), (0, 0, 0))

    def test_scanner_draft_and_difference_leave_original_untouched(self):
        film = dict(self.base, base='film', stock='portra400', grain=0)
        scanner = dict(film, scanner='minilab', scanner_amount=100)
        changed, _ = self.render(**scanner, comparison=film)
        self.assertIsNotNone(changed.getbbox())
        bypass, _ = self.render(**dict(scanner, scanner_amount=0), comparison=film)
        self.assertIsNone(bypass.getbbox())
        clean, _ = self.render(scanner='minilab', comparison=self.base)
        self.assertIsNone(clean.getbbox())
        self.render(400, **dict(scanner, scanner='unknown'))
        self.assertFalse((self.root / 'Developed').exists())

    def test_paper_draft_blends_and_replaces_the_selected_scan(self):
        film = dict(self.base, base='film', stock='portra400', grain=0, scanner='minilab')
        print_job = dict(film, paper='endura', paper_ev=.4, paper_magenta=13, paper_amount=100)
        changed, _ = self.render(**print_job, comparison=film)
        self.assertIsNotNone(changed.getbbox())
        other_scan = dict(print_job, scanner='noritsu')
        same, _ = self.render(**print_job, comparison=other_scan)
        self.assertIsNone(same.getbbox())
        mixed, _ = self.render(**dict(print_job, paper_amount=50), comparison=other_scan)
        self.assertIsNotNone(mixed.getbbox())
        bypass, _ = self.render(**dict(print_job, paper_amount=0), comparison=film)
        self.assertIsNone(bypass.getbbox())
        clean, _ = self.render(paper='rc', comparison=self.base)
        self.assertIsNone(clean.getbbox())
        self.render(400, **dict(print_job, paper_ev=3))
        self.assertFalse((self.root / 'Developed').exists())

    def test_rejects_other_photos_and_incompatible_comparisons(self):
        other = next(key for key in self.server.photos.items if key != self.base['id'])
        self.render(400, id=other)
        self.render(400, comparison=dict(self.base, id=other))
        self.render(400, comparison=dict(self.base, view='detail'))
        self.render(400, comparison=dict(self.base, angle=8))
        self.assertEqual(self.server.photos.current, self.base['id'])
