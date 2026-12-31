"""Invariants for light leaks and partial frames at either end of a roll."""
from itertools import product
from types import SimpleNamespace
import unittest

import numpy as np

from film_fog import apply_fog


def settings(**kwargs):
    defaults = dict(leak_style='off', leak_amount=55, leak_width=38,
                    leak_side='left', leak_seed=0, roll_side='off', roll_cut=25,
                    roll_finish='burn')
    return SimpleNamespace(**(defaults | kwargs))


def render(s, value=0., size=(250, 167), seed=2426709802, mono=False):
    w, h = size
    rgb = np.full((h, w, 3), value, dtype='f')
    apply_fog(rgb, s, 0, 0, w, h, seed, mono)
    return rgb


class FilmFogTests(unittest.TestCase):
    def test_bypass_and_extent(self):
        rgb = np.random.default_rng(0).uniform(-.2, 1.4, (113, 233, 3)).astype('f')
        original = rgb.copy()
        for s in (settings(), settings(leak_style='ruby', leak_amount=0)):
            apply_fog(rgb, s, 0, 0, 233, 113, 0)
            np.testing.assert_array_equal(rgb, original)
        s = settings(leak_style='amber', leak_width=20)
        apply_fog(rgb, s, 0, 0, 233, 113, 0)
        np.testing.assert_array_equal(rgb[:, 47:], original[:, 47:])
        np.testing.assert_array_equal(rgb[original >= 1], original[original >= 1])
        self.assertTrue(np.all(rgb >= original))
        self.assertGreater(np.max(rgb - original), .3)

    def test_palettes_exposure_and_pattern(self):
        s = settings(leak_style='amber')
        amber = render(s)
        np.testing.assert_array_equal(amber, render(s))
        np.testing.assert_array_equal(render(s, value=1.), 1.)
        self.assertTrue(np.all(render(settings(leak_style='amber', leak_amount=100)) >= amber))
        self.assertFalse(np.array_equal(amber, render(s, seed=5)))
        self.assertFalse(np.array_equal(amber, render(settings(leak_style='amber', leak_seed=1))))
        ruby = render(settings(leak_style='ruby'))
        prism = render(settings(leak_style='prism'))
        self.assertGreater(amber[..., 0].mean(), amber[..., 1].mean())
        self.assertGreater(amber[..., 1].mean(), ruby[..., 1].mean())
        self.assertGreater(ruby[..., 0].mean(), ruby[..., 2].mean())
        self.assertGreater(prism[..., 2].mean(), prism[..., 0].mean())

    def test_leader_hides_scene_and_leak_but_leaves_warm_fringe(self):
        s = settings(roll_side='left', roll_cut=35)
        black = render(s, size=(1000, 180))
        both = render(settings(roll_side='left', roll_cut=35, leak_style='prism'),
                      value=.5, size=(1000, 180))
        self.assertGreater(black[:, :340].min(), .89)
        np.testing.assert_array_equal(black[:, :340], both[:, :340])
        np.testing.assert_array_equal(black[:, 431:], 0.)
        self.assertGreater(black[:, 365, 0].mean(), black[:, 365, 1].mean() + .2)
        self.assertGreater(black[:, 365, 0].std(), .02)
        np.testing.assert_array_equal(black, render(settings(roll_side='left', roll_cut=35,
                                                             leak_seed=999), size=(1000, 180)))

    def test_blank_masks_underlying_light_and_shares_the_burn_boundary(self):
        s = settings(roll_side='left', roll_cut=25, roll_finish='blank')
        size = (1600, 110)
        blank = render(s, value=1., size=size)
        base = blank[:, :380]
        self.assertTrue(np.all((base > 0.) & (base < .006)))
        self.assertTrue(np.all(base[..., 0] > base[..., 2]))
        np.testing.assert_array_equal(blank[:, 426:], 1.)
        self.assertTrue(np.all(np.any((blank[..., 0] > .05) & (blank[..., 0] < .95), axis=1)))
        self.assertLess(render(s, size=size).max(), .006)
        s.leak_style = 'ruby'
        np.testing.assert_array_equal(base, render(s, size=size)[:, :380])
        s.roll_finish = 'burn'
        burn = render(s, size=size)
        dark_edge = np.argmax(np.any(blank != blank[:, :1], axis=2), axis=1)
        pale_edge = np.argmax(np.any(burn != burn[:, :1], axis=2), axis=1)
        np.testing.assert_allclose(dark_edge, pale_edge, atol=1)
        del s.roll_finish
        np.testing.assert_array_equal(render(s, size=size), burn)

    def test_reflections_and_monochrome(self):
        for style, finish in product(('amber', 'ruby', 'prism'), ('burn', 'blank')):
            s = settings(leak_style=style, roll_side='left', roll_cut=8, roll_finish=finish)
            a = render(s, mono=True)
            np.testing.assert_array_equal(a[..., 0], a[..., 1])
            np.testing.assert_array_equal(a[..., 1], a[..., 2])
            for side in ('right', 'top', 'bottom'):
                s.roll_side = s.leak_side = side
                reference = a if side == 'right' else a.swapaxes(0, 1)
                if side == 'right':
                    reference = reference[:, ::-1]
                if side == 'bottom':
                    reference = reference[::-1]
                b = render(s, mono=True, size=reference.shape[1::-1])
                np.testing.assert_allclose(b, reference, atol=1e-6)

    def test_crops_bands_and_preview_use_full_image_coordinates(self):
        w, h = 291, 163
        original = np.random.default_rng(7).random((h, w, 3), dtype='f')
        for side, finish in product(('left', 'right', 'top', 'bottom'), ('burn', 'blank')):
            s = settings(leak_style='prism', leak_width=85, leak_side=side,
                         roll_side=side, roll_cut=20, roll_finish=finish)
            full = original.copy()
            apply_fog(full, s, 0, 0, w, h, 724)
            pieces = original.copy()
            for y in range(0, h, 38):
                for x in range(0, w, 53):
                    apply_fog(pieces[y:y+38, x:x+53], s, x, y, w, h, 724)
            np.testing.assert_allclose(full, pieces, atol=1e-6)
            # An odd scale factor makes the center samples coincide.
            large = render(s, size=(w*3, h*3))
            np.testing.assert_allclose(render(s, size=(w, h)), large[1::3, 1::3], atol=1e-6)
