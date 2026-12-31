"""Exercise the real local browser callback and token verification without an OpenAI account."""
from concurrent.futures import ThreadPoolExecutor
import base64
import hashlib
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import queue
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qsl, urlencode, urlsplit
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt

import chatgpt_auth as auth


class ChatGPTSignInTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.key = dict(jwt.algorithms.RSAAlgorithm.to_jwk(cls.signer.public_key(), as_dict=True),
                       kid='identity', use='sig', alg='RS256')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.client = auth.ChatGPTAuth(self.directory)
        self.addCleanup(self.client.close)
        self.browser = queue.Queue()
        self.enterContext(patch.object(auth, '_browser', self.browser.put))
        self.server = self.enterContext(patch.object(auth, '_request', side_effect=self.exchange))
        self.issue = 'oaiapp_one'
        self.identity = 'subject_1'
        self.scope = auth.SCOPE
        self.claims = {}
        self.form = {}
        self.refreshes = 0

    def exchange(self, url, fields=None, **kwargs):
        if url.endswith('/jwks.json'):
            return dict(keys=[self.key])
        if url.endswith('/openid-configuration'):
            return dict(issuer=auth.ISSUER, revocation_endpoint=auth.ISSUER + '/revoke')
        if url.endswith('/revoke'):
            self.revoked = fields
            return {}
        self.assertEqual(url, auth.TOKEN)
        self.form = fields
        reply = dict(expires_in=3600, token_type='Bearer', scope=self.scope)
        if fields['grant_type'] == 'refresh_token':
            self.refreshes += 1
            return dict(reply, access_token='renewed', refresh_token='rotated')
        now = int(time.time())
        claims = dict(iss=auth.ISSUER, sub=self.identity, aud=self.issue, nonce=self.params['nonce'],
                      exp=now+2400, iat=now)
        claims.update(self.claims)
        self.id_token = jwt.encode(claims, self.signer, algorithm='RS256', headers={'kid': 'identity'})
        return dict(reply, id_token=self.id_token, access_token='secret-original', refresh_token='secret-renewal')

    def start(self, account=None):
        self.client.start(account)
        uri = urlsplit(self.browser.get(timeout=4))
        self.params = dict(parse_qsl(uri.query))
        self.assertEqual(uri.geturl().split('?')[0], auth.AUTHORIZE)
        self.assertEqual(self.client.status()['state'], 'signing_in')
        return self.params

    def callback(self, status=200, **changes):
        redirect = urlsplit(self.params['redirect_uri'])
        self.assertEqual((redirect.scheme, redirect.hostname, redirect.path),
                         ('http', '127.0.0.1', '/auth/callback'))
        fields = dict(state=self.params['state'], code='fresh-code')
        if self.params['client_id'] == auth.DYNAMIC:
            fields['client_id'] = self.issue
        fields.update(changes)
        conn = HTTPConnection(redirect.hostname, redirect.port, timeout=5)
        try:
            conn.request('GET', redirect.path + '?' + urlencode(fields))
            resp = conn.getresponse()
            self.assertEqual(resp.status, status)
            self.assertNotIn(b'fresh-code', resp.read())
        finally:
            conn.close()

    def wait(self, expected='connected'):
        deadline = time.monotonic()+6
        while True:
            status = self.client.status()
            if status['state'] != 'signing_in' or time.monotonic() > deadline:
                break
            time.sleep(.02)
        self.assertEqual(status['state'], expected, status)
        return status

    def login(self):
        self.start()
        self.callback()
        return self.wait()

    def test_dynamic_registration_reauthorization_and_sign_out(self):
        self.assertEqual(self.client.status()['state'], 'signed_out')
        with self.assertRaises(ValueError):
            self.client.access_token()
        params = self.start()
        self.assertEqual(params['client_id'], auth.DYNAMIC)
        self.assertEqual(params['agent_name_hint'], auth.DISPLAY_NAME)
        self.assertEqual(params['resource'], auth.RESOURCE)
        self.assertIn(auth.PLAN, params['scope'].split())
        self.assertEqual(params['code_challenge_method'], 'S256')
        self.assertTrue(params['ext_agent_host_id'].startswith('urn:uuid:'))
        self.callback(status=400, state='unrelated')
        self.server.assert_not_called()
        self.callback()
        status = self.wait()
        self.assertEqual(self.form['client_id'], self.issue)
        self.assertEqual(self.form['redirect_uri'], params['redirect_uri'])
        self.assertEqual(self.form['resource'], auth.RESOURCE)
        self.assertNotIn('client_secret', self.form)
        verifier = self.form['code_verifier']
        pkce = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest())
        self.assertEqual(pkce.decode().rstrip('='), params['code_challenge'])
        self.assertEqual(self.client.access_token(), 'secret-original')
        for sensitive in (self.identity, self.issue, 'secret-original', 'secret-renewal',
                          self.id_token, verifier):
            self.assertNotIn(sensitive, json.dumps(status))
        raw = self.client._store.path.read_bytes()
        for sensitive in (b'secret-original', b'secret-renewal', self.id_token.encode()):
            self.assertNotIn(sensitive, raw)
        other = auth.ChatGPTAuth(self.directory)
        self.addCleanup(other.close)
        if sys.platform == 'win32':
            self.assertEqual(other.access_token(), 'secret-original')
            self.assertNotIn(self.identity.encode(), raw)
        else:
            self.assertEqual(other.status()['state'], 'signed_out')
        self.assertEqual(self.client.sign_out()['state'], 'signed_out')
        self.assertEqual(self.revoked, dict(token='secret-renewal',
                                          token_type_hint='refresh_token', client_id=self.issue))
        again = self.start(status['active'])
        self.assertEqual(again['client_id'], self.issue)
        self.assertEqual(again['ext_agent_host_id'], params['ext_agent_host_id'])
        self.assertNotIn('agent_name_hint', again)
        self.assertNotIn('id_token_hint', again)
        self.assertNotEqual(again['nonce'], params['nonce'])
        self.callback()
        self.assertEqual(self.wait()['active'], status['active'])
        with self.assertRaises(ValueError):
            self.client.forget(status['active'])
        self.client.sign_out()
        self.assertEqual(self.client.forget(status['active'])['accounts'], [])

    def test_decline_invalid_scope_and_renewed_consent(self):
        self.start()
        self.callback(error='access_denied')
        self.wait('error')
        self.server.assert_not_called()
        self.scope = 'openid'
        self.start()
        self.callback()
        status = self.wait('error')
        with self.assertRaisesRegex(ValueError, 'Plan'):
            self.client.access_token()
        self.scope = auth.SCOPE
        params = self.start(status['active'])
        self.assertEqual(params['prompt'], 'consent')
        self.assertEqual(params['id_token_hint'], self.id_token)
        self.callback()
        self.wait()

    def test_expired_code_restarts_only_once_with_the_issued_client(self):
        self.server.side_effect = auth._Failure('Expired', 'invalid_grant')
        first = self.start()
        self.callback()
        self.params = dict(parse_qsl(urlsplit(self.browser.get(timeout=4)).query))
        self.assertEqual(self.params['client_id'], self.issue)
        self.assertNotIn('agent_name_hint', self.params)
        for field in ('nonce', 'state', 'code_challenge'):
            self.assertNotEqual(first[field], self.params[field])
        self.callback()
        self.assertEqual(self.wait('error')['accounts'], [])
        self.assertTrue(self.browser.empty())
        self.assertEqual(self.server.call_count, 2)

    def test_reject_unknown_client_issuer_audience_nonce_and_expiry(self):
        self.start()
        self.callback(client_id='')
        self.wait('error')
        self.start()
        self.callback(iss='https://example.invalid')
        self.wait('error')
        self.server.assert_not_called()
        for claims in [dict(iss='https://example.invalid'), dict(nonce='wrong'),
                       dict(aud='another_client'), dict(exp=1)]:
            self.claims = claims
            self.start()
            self.callback()
            self.assertEqual(self.wait('error')['accounts'], [])

    def test_reject_untrusted_signature_even_if_key_id_matches(self):
        # A synthetic identity signed by the wrong test authority must not be persisted.
        self.signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.start()
        self.callback()
        self.assertEqual(self.wait('error')['accounts'], [])
        with self.assertRaises(ValueError):
            self.client.access_token()

    def test_token_renewal_serialization_rotation_and_terminal_failure(self):
        self.login()
        with patch.object(auth.time, 'time', return_value=time.time()+3550):
            with ThreadPoolExecutor(3) as pool:
                tokens = list(pool.map(lambda _: self.client.access_token(), range(3)))
        self.assertEqual(tokens, ['renewed']*3)
        self.assertEqual(self.refreshes, 1)
        self.assertNotIn('scope', self.form)
        self.assertEqual(self.form['refresh_token'], 'secret-renewal')
        self.client.access_token(force_refresh=True)
        self.assertEqual(self.form['refresh_token'], 'rotated')
        self.server.side_effect = auth._Failure('Try again', 'retry')
        with self.assertRaises(ValueError):
            self.client.access_token(True)
        self.assertEqual(self.client.access_token(), 'renewed')
        self.server.side_effect = auth._Failure('Expired', 'invalid_grant')
        with self.assertRaisesRegex(ValueError, 'expired'):
            self.client.access_token(True)
        self.wait('error')
        with self.assertRaises(ValueError):
            self.client.access_token()

    def test_registration_isolation(self):
        a = self.login()['active']
        self.issue, self.identity = 'oaiapp_two', 'subject_2'
        b = self.login()['active']
        self.assertNotEqual(a, b)
        self.assertEqual(len(self.client.status()['accounts']), 2)
        self.start(a)
        self.callback(client_id=self.issue)
        self.assertEqual(self.wait()['active'], b)
        self.issue = 'oaiapp_one'
        self.start(a)
        self.callback()
        self.assertEqual(self.wait()['active'], b)
        self.identity = 'subject_1'
        self.start(a)
        self.callback()
        self.assertEqual(self.wait()['active'], a)

    def test_cancellation_while_signing_in_and_while_exchanging_tokens(self):
        self.start()
        with self.assertRaises(ValueError):
            self.client.start()
        self.assertEqual(self.client.cancel()['state'], 'signed_out')
        self.client.sign_in_seconds = .02
        self.start()
        self.wait('error')
        self.client.sign_in_seconds = 30
        arrived, resume = threading.Event(), threading.Event()
        def pause(*args, **kwargs):
            if args[0] == auth.TOKEN:
                arrived.set()
                resume.wait(3)
            return self.exchange(*args, **kwargs)
        self.server.side_effect = pause
        self.start()
        self.callback()
        self.assertTrue(arrived.wait(3))
        self.client.cancel()
        resume.set()
        time.sleep(.2)
        self.assertEqual(self.wait('signed_out')['accounts'], [])

    def test_revocation_failure_removes_local_access(self):
        self.login()
        self.server.side_effect = auth._Failure('offline', 'retry')
        status = self.client.sign_out()
        self.assertIn('could not be confirmed', status['message'])
        with self.assertRaises(ValueError):
            self.client.access_token()


class ChatGPTAuthHTTPTests(unittest.TestCase):
    def test_form_encoded_oauth_and_sanitized_errors(self):
        with patch.object(auth, 'build_opener') as opener:
            server = opener.return_value.open
            server.side_effect = auth.HTTPError(
                auth.TOKEN, 400, 'unavailable', {},
                BytesIO(b'{"error":"invalid_grant","error_description":"do not forward"}'))
            with self.assertRaises(auth._Failure) as failure:
                auth._request(auth.TOKEN, dict(client_id='client', code_verifier='test'))
            self.assertEqual(failure.exception.code, 'invalid_grant')
            self.assertNotIn('do not forward', str(failure.exception))
            request = server.call_args.args[0]
            self.assertEqual(request.get_method(), 'POST')
            self.assertEqual(request.full_url, auth.TOKEN)
            self.assertEqual(dict(parse_qsl(request.data.decode())), dict(client_id='client',
                                                                         code_verifier='test'))
            self.assertIsNone(opener.call_args.args[0].redirect_request(
                request, None, 302, '', {}, 'https://example.invalid/'))
