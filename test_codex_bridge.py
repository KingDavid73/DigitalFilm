"""Protocol, ownership and cancellation checks for the installed stdio server."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from app import server_context
from codex_bridge import Bridge
import film_mcp as mcp


class CodexBridgeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / mcp.DISCOVERY

    def bridge(self):
        b = Bridge('127.0.0.1:55001', '/abcdefghijklmnopqrstuvwx/', self.root)
        self.addCleanup(b.close)
        b.poll_seconds = 1.
        b.timeout = 1.
        return b

    def test_exclusive_pairing_and_revocation(self):
        a, b = self.bridge(), self.bridge()
        self.assertFalse(self.file.exists())
        self.file.write_text('stale', encoding='utf-8')
        owner = a.handle('codex-start', {}, {})
        data = json.loads(self.file.read_text(encoding='utf-8'))
        self.assertNotEqual(owner['key'], data['secret'])
        with self.assertRaises(ValueError):
            b.handle('codex-start', {}, {})
        self.assertEqual(json.loads(self.file.read_text(encoding='utf-8')), data)
        auth = dict(Authorization='Bearer '+data['secret'])
        for key in ('no', data['secret']):
            with self.assertRaises(ValueError):
                a.handle('codex-stop', {'key': key}, {})
        for headers in ({}, dict(Authorization='Bearer '+owner['key']),
                        dict(auth, Origin='http://127.0.0.1:55001'), {**auth, 'Sec-Fetch-Site': 'same-origin'}):
            with self.assertRaises(ValueError):
                a.handle('codex-rpc', dict(name='film_context'), headers)
        a.handle('codex-stop', owner, {})
        self.assertFalse(self.file.exists())
        b.handle('codex-start', {}, {})
        a.close()
        self.assertTrue(self.file.exists())
        with self.assertRaises(ValueError):
            b.handle('codex-rpc', dict(name='film_context'), auth)

    def test_stop_interrupts_pending_call_and_expired_page(self):
        b = self.bridge()
        owner = b.handle('codex-start', {}, {})
        auth = dict(Authorization='Bearer '+b.secret)
        with ThreadPoolExecutor(1) as pool:
            call = pool.submit(b.handle, 'codex-rpc', dict(name='film_controls'), auth)
            job = b.handle('codex-poll', owner, {})
            self.assertEqual(job['name'], 'film_controls')
            with self.assertRaisesRegex(ValueError, 'busy'):
                b.handle('codex-rpc', dict(name='film_context'), auth)
            b.handle('codex-stop', owner, {})
            with self.assertRaisesRegex(ValueError, 'disconnected'):
                call.result(2)
        with self.assertRaisesRegex(ValueError, 'expired'):
            b.handle('codex-poll', owner, {})
        b.heartbeat = .02
        b.handle('codex-start', {}, {})
        with b.cv:
            self.assertTrue(b.cv.wait_for(lambda: b.owner is None, 2.))
        self.assertFalse(self.file.exists())

    def test_late_response_cannot_satisfy_another_call(self):
        b = self.bridge()
        owner = b.handle('codex-start', {}, {})
        auth = dict(Authorization='Bearer '+b.secret)
        b.timeout = .1
        with ThreadPoolExecutor(1) as pool:
            call = pool.submit(b.handle, 'codex-rpc', dict(name='film_controls'), auth)
            first = b.handle('codex-poll', owner, {})
            with self.assertRaisesRegex(ValueError, 'timed out'):
                call.result(2)
            b.timeout = 2.
            call = pool.submit(b.handle, 'codex-rpc', dict(name='film_context'), auth)
            second = b.handle('codex-poll', owner, {})
            b.handle('codex-reply', dict(owner, id=first['id'], error='stale'), {})
            b.handle('codex-reply', dict(owner, id=second['id'], error='fresh'), {})
            self.assertEqual(call.result(2), {'error': 'fresh'})

    def test_loopback_only_and_arguments(self):
        entry = dict(host='127.0.0.1:53302', prefix='/abcdefghijklmnopqrstuvwx/', secret='D'*43)
        with patch.dict(os.environ, DIGITAL_FILM_BRIDGE_DIR=str(self.root)):
            with patch('http.client.HTTPConnection') as connection:
                for bad in [dict(host='example.test:8080'), dict(prefix='/../export/'), dict(secret='x\n')]:
                    self.file.write_text(json.dumps(entry | bad), encoding='utf-8')
                    with self.assertRaises(ValueError):
                        mcp._editor('film_context', {})
                connection.assert_not_called()
        for name, args in [('export', {}), ('film_context', {'id': 'another photo'}),
                           ('film_preview', {}), ('film_refine', dict(settings='bad')),
                           ('film_inspect', dict(revision='a', draft='b', mode='detail', cx=2))]:
            with self.assertRaises(ValueError):
                mcp.check_arguments(name, args)

    @contextmanager
    def server(self):
        with server_context([], preference=self.root/'prefs.json') as server:
            thread = Thread(target=server.serve_forever, args=(.05,), daemon=True)
            thread.start()
            def post(action, data):
                conn = HTTPConnection(server.host, timeout=5)
                try:
                    conn.request('POST', server.prefix+action, json.dumps(data).encode(),
                                 {'Content-Type': 'application/json', 'Origin': server.origin})
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    return json.loads(response.read())
                finally:
                    conn.close()
            try:
                yield post
            finally:
                server.shutdown()
                thread.join(5)

    def test_stdio_to_editor_and_back(self):
        # Works both from the source checkout and against Windows Setup's
        # embedded runtime, with no dependency on the working directory.
        args = [sys.executable, '-I', '-B', str(Path(mcp.__file__).resolve())]
        env = dict(os.environ, DIGITAL_FILM_BRIDGE_DIR=str(self.root))
        with self.server() as post, subprocess.Popen(
                args, env=env, cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            def send(ident, method, **params):
                msg = dict(jsonrpc='2.0', method=method, params=params)
                if ident is not None:
                    msg['id'] = ident
                proc.stdin.write((json.dumps(msg)+'\n').encode())
                proc.stdin.flush()
            def read(ident):
                message = json.loads(proc.stdout.readline())
                self.assertEqual(message['id'], ident)
                return message['result']
            try:
                send(1, 'initialize', protocolVersion='2025-11-25', capabilities={})
                self.assertEqual(read(1)['protocolVersion'], '2025-11-25')
                send(None, 'notifications/initialized')
                send(2, 'tools/list')
                self.assertEqual({t['name'] for t in read(2)['tools']}, set(mcp.SCHEMAS))
                send(3, 'tools/call', name='film_context', arguments={})
                self.assertTrue(read(3)['isError'])
                meta = {mcp.NS+'protocolVersion': mcp.MODERN, mcp.NS+'clientCapabilities': {}}
                send(4, 'server/discover', _meta=meta)
                self.assertIn(mcp.MODERN, read(4)['supportedVersions'])
                owner = post('codex-start', {})
                args = dict(revision='one', title='Softbox', rationale='Subtle fill.', settings={'contrast': 8})
                send(5, 'tools/call', name='film_preview', arguments=args, _meta=meta)
                job = post('codex-poll', owner)
                self.assertEqual(job['arguments'], args)
                self.assertEqual(job['name'], 'film_preview')
                result = dict(text={'draft': 'id1', 'title': 'Δ'}, images=['/9j/2Q=='])
                post('codex-reply', dict(owner, id=job['id'], result=result))
                response = read(5)
                self.assertEqual(response['resultType'], 'complete')
                text, image = response['content']
                self.assertEqual(json.loads(text['text']), result['text'])
                self.assertEqual(image, dict(type='image', mimeType='image/jpeg', data='/9j/2Q=='))
                post('codex-stop', owner)
                self.assertFalse(self.file.exists())
            finally:
                proc.stdin.close()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    raise
            self.assertEqual(proc.returncode, 0)
