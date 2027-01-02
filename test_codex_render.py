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

    def test_film_color_changes_uniform_patches_and_isolates_each_difference(self):
        # Broad color swatches reveal interactions far from any edges.
        chart = Image.new('RGB', (320, 192), (213, 62, 38))
        chart.paste((41, 121, 203), (160, 0, 320, 192))
        chart.save(self.root / 'selected.png')
        film = dict(self.base, base='film', stock='portra400', grain=0)
        chemistry = dict(film, chemistry=100)
        spectrum = dict(film, spectral_light='daylight', spectral_amount=100)
        combined = dict(spectrum, chemistry=100)
        for group, reference in [('chemistry', spectrum), ('spectrum', chemistry), ('response', film)]:
            with self.subTest(group=group):
                isolated, _ = self.render(**combined, difference=group)
                expected, _ = self.render(**combined, comparison=reference)
                self.assertEqual(isolated.tobytes(), expected.tobytes())
                self.assertTrue(any(max(isolated.getpixel((x, 96))) > 0 for x in (80, 240)))

        legacy = dict(film, spectral=True)
        for variant, baseline in [(dict(combined, response_on=False), film),
                                  (dict(spectrum, spectral=True, spectral_amount=0), legacy),
                                  (dict(combined, spectral=True, response_on=False), legacy),
                                  (dict(combined, stock='trix400'), dict(film, stock='trix400')),
                                  (dict(combined, strength=0), dict(film, strength=0)),
                                  (dict(combined, base='clean'), self.base)]:
            with self.subTest(variant=variant):
                bypass, _ = self.render(**variant, comparison=baseline)
                self.assertIsNone(bypass.getbbox())
        self.assertFalse((self.root / 'Developed').exists())

    def test_rejects_invalid_film_color_on_both_sides_of_comparison(self):
        film = dict(self.base, base='film', stock='portra400')
        for fields in (dict(chemistry=201), dict(chemistry=-1), dict(chemistry=3.5),
                       dict(spectral_light='unknown'), dict(spectral_light=['led']),
                       dict(spectral_amount=True), dict(spectral_amount=101),
                       dict(spectral_amount=-1), dict(response_on=0)):
            with self.subTest(fields=fields):
                self.render(400, **film, **fields)
                self.render(400, **film, comparison=film | fields)

    def texture_chart(self):
        # A long strip keeps edges resolved while keeping Fit previews small.
        chart = Image.linear_gradient('L').resize((1536, 96)).convert('RGB')
        for x in range(0, chart.width, 8):
            chart.paste((187, 104, 63), (x, 0, x+3, chart.height))
        chart.save(self.root / 'selected.png')

    def test_emulsion_structure_isolates_grain_and_detail(self):
        self.texture_chart()
        film = dict(self.base, preset='', base='film', stock='portra400', grain=1,
                    emulsion='auto', film_scale='35mm')
        texture = dict(grain_size=160, grain_clump=70, grain_tone=-50)
        detail = dict(dye_spread=65, film_detail=-80)
        combined = film | texture | detail
        for group, reference in [('morphology', film | detail), ('film_detail', film | texture),
                                 ('structure', film)]:
            with self.subTest(group=group):
                isolated, _ = self.render(**combined, difference=group)
                expected, _ = self.render(**combined, comparison=reference)
                self.assertEqual(isolated.tobytes(), expected.tobytes())
                self.assertIsNotNone(isolated.getbbox())

        # Film detail remains available with stock grain disabled.
        grainless = dict(combined, grain=0)
        detail_only, _ = self.render(**grainless, comparison=dict(film, grain=0))
        self.assertIsNotNone(detail_only.getbbox())
        for variant, baseline in [(dict(combined, structure_on=False), film),
                                  (grainless, dict(film, grain=0) | detail),
                                  (dict(combined, strength=0), dict(film, strength=0)),
                                  (dict(combined, base='clean'), dict(film, base='clean'))]:
            with self.subTest(variant=variant):
                bypass, _ = self.render(**variant, comparison=baseline)
                self.assertIsNone(bypass.getbbox())
        self.assertFalse((self.root / 'Developed').exists())

    def test_rejects_invalid_structure_on_both_sides_of_comparison(self):
        film = dict(self.base, base='film', stock='portra400')
        for fields in (dict(grain_size=True), dict(grain_size=201), dict(grain_clump=7.5),
                       dict(grain_tone='50'), dict(dye_spread=-1), dict(film_detail=-101),
                       dict(structure_on=1)):
            with self.subTest(fields=fields):
                self.render(400, **film, **fields)
                self.render(400, **film, comparison=film | fields)

    def test_density_draft_isolates_curve_color_and_microcontrast(self):
        self.texture_chart()
        film = dict(self.base, preset='', base='film', stock='portra400', film_scale='35mm',
                    grain=0, film_detail=-15, print_toe=12, print_shoulder=25)
        curve = dict(film_toe=20, film_midtones=45, film_shoulder=40)
        color = dict(density_color=55)
        detail = dict(density_detail=60)
        combined = film | curve | color | detail
        for group, reference in [('density', film), ('film_curve', film | color | detail),
                                 ('density_color', film | curve | detail),
                                 ('density_detail', film | curve | color)]:
            with self.subTest(group=group):
                isolated, _ = self.render(**combined, difference=group)
                expected, _ = self.render(**combined, comparison=reference)
                self.assertEqual(isolated.tobytes(), expected.tobytes())
                self.assertIsNotNone(isolated.getbbox())

        mono = dict(combined, stock='trix400')
        for variant, baseline in [(dict(combined, density_on=False), film),
                                  (mono, dict(mono, density_color=0)),
                                  (dict(combined, strength=0), dict(film, strength=0)),
                                  (dict(combined, base='clean'), dict(film, base='clean'))]:
            with self.subTest(variant=variant):
                bypass, _ = self.render(**variant, comparison=baseline)
                self.assertIsNone(bypass.getbbox())
        self.assertFalse((self.root / 'Developed').exists())

    def test_rejects_invalid_density_on_both_sides_of_comparison(self):
        film = dict(self.base, base='film', stock='portra400')
        for fields in (dict(film_toe=101), dict(film_midtones=-101), dict(film_shoulder=65.5),
                       dict(density_color=False), dict(density_detail='20'), dict(density_on=0)):
            with self.subTest(fields=fields):
                self.render(400, **film, **fields)
                self.render(400, **film, comparison=film | fields)

    def test_rejects_other_photos_and_incompatible_comparisons(self):
        other = next(key for key in self.server.photos.items if key != self.base['id'])
        self.render(400, id=other)
        self.render(400, comparison=dict(self.base, id=other))
        self.render(400, comparison=dict(self.base, view='detail'))
        self.render(400, comparison=dict(self.base, angle=8))
        self.assertEqual(self.server.photos.current, self.base['id'])
