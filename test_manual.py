"""Check the in-app Help links and the offline document served on loopback."""
import base64
from html.parser import HTMLParser
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import app


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids = []
        self.links = []
        self.resources = []
        self.words = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'a' and 'href' in attrs:
            self.links.append(attrs['href'])
        if 'src' in attrs:
            self.resources.append(attrs['src'])
        if tag == 'link' and attrs.get('rel') == 'stylesheet':
            self.resources.append(attrs['href'])

    def handle_data(self, data):
        self.words.append(data)


class ManualTests(unittest.TestCase):
    def test_help_and_chapter_links(self):
        editor = Page((app.ROOT / 'index.html').read_text(encoding='utf-8'))
        manual = Page((app.ROOT / 'manual.html').read_text(encoding='utf-8'))
        self.assertIn('manual.html', editor.links)
        self.assertEqual(len(manual.ids), len(set(manual.ids)), 'Duplicate manual anchor')
        targets = {url.split('#', 1)[1] for url in editor.links if url.startswith('manual.html#')}
        self.assertFalse({'browse', 'shortcuts', 'cameras', 'trouble'} - targets)
        # F1 opens these chapters directly, outside the menu.
        targets.update('start workspace crop film masks brush repair studio color infrared '
                       'grain darkroom effects gpu export proof sets sessions chat recipes'.split())
        targets.update(url[1:] for url in manual.links if url.startswith('#'))
        self.assertEqual(targets.difference(manual.ids), set())
        text = ' '.join(manual.words)
        for stock in app.STOCKS.values():
            with self.subTest(stock=stock.name):
                self.assertTrue(stock.name in text, f'Missing stock {stock.name}')

    def test_offline_help(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch('app.sample_folders', return_value=()))
        server = self.enterContext(app.server_context([], preference=root / 'prefs.json'))
        thread = Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

        def get(path, status=200, **headers):
            conn = HTTPConnection('127.0.0.1', server.server_port, timeout=10)
            try:
                conn.request('GET', path, headers=headers)
                response = conn.getresponse()
                body = response.read()
                self.assertEqual(response.status, status)
                if status == 200:
                    self.assertEqual(response.headers.get_content_type(), 'text/html')
                    self.assertEqual(response.getheader('Referrer-Policy'), 'no-referrer')
                return body
            finally:
                conn.close()

        url = server.prefix + 'manual.html'
        get('/manual.html', 404)
        get(url, 404, Origin='https://example.invalid')
        body = get(url)
        self.assertIn(b'User manual', body)
        self.assertNotIn(server.prefix.encode(), body)
        page = Page(body.decode('utf-8'))
        images = {p.name: p.read_bytes() for p in (app.ROOT / 'manual-images').glob('*.jpg')}
        self.assertTrue(images)
        get(server.prefix + 'manual-images/' + next(iter(images)), 404)
        embedded = set()
        for src in page.resources:
            self.assertTrue(src.startswith('data:'), 'Help depends on another request')
            if src.startswith('data:image/jpeg;base64,'):
                embedded.add(base64.b64decode(src.split(',', 1)[1], validate=True))
        for name, image in images.items():
            self.assertTrue(image in embedded, f'Missing embedded illustration {name}')
