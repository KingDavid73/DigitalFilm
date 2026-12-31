"""Sign in with ChatGPT for local apps. Secrets stay in the desktop process.

https://developers.openai.com/siwc/token-sharing-open-source/sign-in
"""
import base64
from contextlib import contextmanager
import hashlib
from html import escape
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import NamedTemporaryFile
import threading
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
import uuid

import jwt

from identity import DISPLAY_NAME


ISSUER = 'https://auth.openai.com'
AUTHORIZE = ISSUER + '/api/accounts/authorize'
TOKEN = ISSUER + '/api/accounts/oauth/token'
RESOURCE = 'https://api.openai.com/v1'
DYNAMIC = 'dynamic_agent_client'
PLAN = 'chatgpt.tokens.use.direct'
SCOPE = 'openid profile email offline_access resource.invoke ' + PLAN
CALLBACK = '/auth/callback'
INVALID = {'invalid_grant', 'invalid_refresh_token', 'token_expired',
           'refresh_token_expired', 'refresh_token_invalidated', 'refresh_token_reused'}
LOGIN = 'Continue with ChatGPT to use your plan for editing.'
CONSENT = 'Plan access was not granted. Continue with the saved account to review permissions.'
RECONNECT = 'Your ChatGPT session expired. Continue with the saved account to reconnect.'
NETWORK = 'Could not reach ChatGPT. Check your connection and try again.'
STORAGE = f'Could not access the protected ChatGPT account file. Close other {DISPLAY_NAME} windows and retry.'


class _Failure(ValueError):
    """Only messages we compose locally can be displayed in the editor."""
    def __init__(self, message, code=''):
        super().__init__(message)
        self.code = code


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _request(url, fields=None, *, revoke=False):
    data = None if fields is None else urlencode(fields).encode('ascii')
    req = Request(url, data=data, headers={'Accept': 'application/json'})
    try:
        with build_opener(_NoRedirect()).open(req, timeout=3 if revoke else 15) as response:
            if response.status != 200:
                raise _Failure('Unexpected ChatGPT response. Try again.')
            if revoke and data is not None:
                return {}
            payload = json.loads(response.read(512 * 1024))
            if isinstance(payload, dict):
                return payload
    except HTTPError as exc:
        code = ''
        with exc:
            try:
                detail = json.loads(exc.read(32 * 1024)).get('error')
                code = detail if isinstance(detail, str) else detail.get('code', '')
            except (ValueError, AttributeError, OSError, HTTPException):
                pass
        if exc.code >= 500 or exc.code == 429:
            raise _Failure('ChatGPT is temporarily unavailable. Try again later.', 'retry') from None
        raise _Failure('ChatGPT could not authorize this request. Try signing in again.',
                       code if isinstance(code, str) else '') from None
    except (OSError, HTTPException):
        raise _Failure(NETWORK, 'retry') from None
    except ValueError:
        pass
    raise _Failure('Unexpected ChatGPT response. Try signing in again.')


def _identity(token, client, nonce):
    """Check the ID token only against OpenAI's keys, never token-supplied URLs."""
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get('kid')
        if header['alg'] != 'RS256' or not isinstance(kid, str) or not kid.strip():
            raise ValueError()
        keys = _request(ISSUER + '/.well-known/jwks.json')['keys']
        key, = (k for k in keys if k.get('kid') == kid)
        if (key.get('kty') != 'RSA' or key.get('use', 'sig') != 'sig'
                or key.get('alg', 'RS256') != 'RS256'):
            raise ValueError()
        claims = jwt.decode(token, jwt.PyJWK.from_dict(key).key, algorithms=['RS256'],
                            issuer=ISSUER, audience=client,
                            options={'require': ['iss', 'aud', 'sub', 'exp', 'iat', 'nonce']})
        if (not claims['sub'].strip() or not secrets.compare_digest(nonce, claims['nonce'])
                or claims.get('azp', client) != client):
            raise ValueError()
        return claims['sub']
    except _Failure:
        raise
    except Exception:
        raise _Failure('ChatGPT could not verify this sign-in. Check your computer clock and retry.') from None


def _revoke(client, token):
    if not token:
        return True
    for attempt in range(2):
        try:
            metadata = _request(ISSUER + '/.well-known/openid-configuration', revoke=True)
            url = metadata['revocation_endpoint']
            if metadata['issuer'] != ISSUER or not url.startswith(ISSUER + '/'):
                return False
            _request(url, dict(token=token, token_type_hint='refresh_token', client_id=client),
                     revoke=True)
            return True
        except _Failure as exc:
            if exc.code != 'retry' or attempt:
                break
            time.sleep(.5)
        except (KeyError, ValueError, AttributeError):
            break
    return False


def _dpapi(data, protect):
    """Use Windows current-user DPAPI, with no interactive prompts."""
    import ctypes as c
    from ctypes.wintypes import BOOL, DWORD

    class Blob(c.Structure):
        _fields_ = [('size', DWORD), ('buffer', c.c_void_p)]
    raw = c.create_string_buffer(data)
    src, dst = Blob(len(data), c.addressof(raw)), Blob()
    api = c.WinDLL('crypt32', use_last_error=True)
    call = api.CryptProtectData if protect else api.CryptUnprotectData
    call.argtypes = [c.POINTER(Blob), c.c_void_p, c.c_void_p, c.c_void_p, c.c_void_p,
                     DWORD, c.POINTER(Blob)]
    call.restype = BOOL
    if not call(c.byref(src), None, None, None, None, 1, c.byref(dst)):
        raise c.WinError(c.get_last_error())
    try:
        return c.string_at(dst.buffer, dst.size)
    finally:
        free = c.WinDLL('kernel32').LocalFree
        free.argtypes = [c.c_void_p]
        free.restype = c.c_void_p
        free(dst.buffer)


class _Store:
    """Serialize rotating refresh grants across processes and replace atomically."""
    def __init__(self, directory):
        self.path = Path(directory) / 'chatgpt-accounts.dat'
        self.sessions = {}  # Source launches outside Windows do not persist tokens.

    def read(self):
        try:
            raw = self.path.read_bytes()
            if sys.platform == 'win32':
                raw = _dpapi(raw, False)
            record = json.loads(raw)
            if not isinstance(record.get('accounts'), dict) or not record['host']:
                raise ValueError()
            if sys.platform != 'win32':
                for key, row in record['accounts'].items():
                    if key in self.sessions:
                        row['grant'] = self.sessions[key]
            return record
        except FileNotFoundError:
            return dict(host=uuid.uuid4().urn, accounts={}, active=None)
        except Exception:
            raise _Failure(STORAGE) from None

    def write(self, record):
        temp = None
        try:
            if sys.platform == 'win32':
                raw = _dpapi(json.dumps(record).encode(), True)
            else:
                safe = {key: {k: v for k, v in row.items() if k != 'grant'}
                        for key, row in record['accounts'].items()}
                raw = json.dumps(dict(record, accounts=safe)).encode()
            with NamedTemporaryFile(dir=self.path.parent, delete=False) as f:
                temp = Path(f.name)
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            temp.replace(self.path)
            if sys.platform != 'win32':
                self.sessions = {k: r['grant'] for k, r in record['accounts'].items() if 'grant' in r}
        except OSError:
            raise _Failure(STORAGE) from None
        finally:
            if temp:
                temp.unlink(missing_ok=True)

    @contextmanager
    def locked(self):
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with self.path.with_suffix('.lock').open('a+b') as lock:
                lock.seek(0)
                if sys.platform == 'win32':
                    import msvcrt
                    msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock, fcntl.LOCK_EX)
                yield self.read()
        except OSError:
            raise _Failure(STORAGE) from None


class _Callback(BaseHTTPRequestHandler):
    timeout = 2

    def log_message(self, *args):
        pass  # Authorization codes must never reach diagnostics.

    def do_GET(self):
        url = urlsplit(self.path)
        if (url.path != CALLBACK or url.scheme or url.netloc or
                self.headers.get('Host') != self.server.authority):
            self.send_error(404)
            return
        query = parse_qs(url.query, keep_blank_values=True)
        if (any(len(items) != 1 for items in query.values()) or
                not secrets.compare_digest(query.get('state', [''])[0].encode(), self.server.state)):
            self.send_error(400)
            return
        self.server.result = {key: vals[0] for key, vals in query.items()}
        title = escape(DISPLAY_NAME)
        page = (f'<!doctype html><meta charset=utf-8><title>{title}</title>'
                f'<h1>Return to {title}</h1><p>Check your sign-in status in the editor. '
                'You can close this tab.</p>').encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(page)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(page)


class _Listener(HTTPServer):
    allow_reuse_address = False
    timeout = .2
    result = None

    def handle_error(self, request, client_address):
        pass


def _browser(url):
    if sys.platform == 'win32':
        os.startfile(url)
    else:
        import webbrowser
        if not webbrowser.open(url):
            raise _Failure('Unable to open your default browser. Set one up and try again.')


def _grant(reply, previous=None):
    try:
        ttl = int(reply['expires_in'])
        if (ttl <= 0 or reply['token_type'].lower() != 'bearer' or
                not isinstance(reply['access_token'], str) or not reply['access_token'] or
                not isinstance(reply.get('refresh_token', ''), str)):
            raise ValueError()
        if previous and not reply.get('refresh_token'):
            raise ValueError()
        scopes = reply['scope'].split() if 'scope' in reply else (previous or {}).get('scopes', [])
        return dict(access=reply['access_token'], refresh=reply.get('refresh_token'),
                    expires=time.time()+ttl, scopes=scopes,
                    identity=(previous or {}).get('identity', reply.get('id_token')))
    except (AttributeError, KeyError, TypeError, ValueError):
        raise _Failure('ChatGPT did not return usable credentials. Reconnect to continue.') from None


class ChatGPTAuth:
    """The editor sees opaque selection IDs and state, never credential fields."""
    sign_in_seconds = 600

    def __init__(self, directory):
        self._store = _Store(directory)
        self._lock = threading.RLock()
        self._attempt = None
        self._closed = False
        self._message = ''
        self._active = None
        try:
            self._active = self._store.read().get('active')
        except _Failure as exc:
            self._message = str(exc)

    def status(self):
        with self._lock:
            try:
                rows = self._store.read()['accounts']
                accounts = [dict(id=k, label=v['label']) for k, v in rows.items()]
                row = rows.get(self._active, {})
                grant = row.get('grant')
                if self._attempt:
                    state, message = 'signing_in', 'Finish signing in through your browser.'
                elif grant and PLAN in grant['scopes']:
                    state, message = 'connected', 'Connected to ' + row['label'] + '.'
                elif grant or self._message:
                    state, message = 'error', CONSENT if grant else self._message
                else:
                    state, message = 'signed_out', LOGIN
                return dict(state=state, message=self._message or message,
                            accounts=accounts, active=self._active if row else None)
            except (KeyError, ValueError, TypeError):
                return dict(state='error', message=STORAGE, accounts=[], active=None)

    def start(self, account=None):
        with self._lock:
            if self._closed or self._attempt:
                raise _Failure('Sign-in is already open or the editor has closed.')
            with self._store.locked() as data:
                if account is not None and (not isinstance(account, str) or account not in data['accounts']):
                    raise _Failure('Choose an available account.')
                if not self._store.path.exists():
                    self._store.write(data)  # Host identity precedes the first authorization.
                saved = data['accounts'].get(account, {})
            self._message = ''
            cancel = self._attempt = threading.Event()
            threading.Thread(target=self._login, args=(account, saved, data['host'], cancel),
                             daemon=True).start()
        return self.status()

    def _login(self, account, saved, host, cancel, retry_client=None):
        try:
            client = retry_client or saved.get('client', DYNAMIC)
            previous = saved.get('grant', {})
            state, nonce, verifier = (secrets.token_urlsafe(n) for n in (32, 32, 64))
            digest = hashlib.sha256(verifier.encode('ascii')).digest()
            with _Listener(('127.0.0.1', 0), _Callback) as listener:
                listener.state = state.encode()
                listener.authority = '127.0.0.1:' + str(listener.server_port)
                redirect = 'http://' + listener.authority + CALLBACK
                params = dict(client_id=client, ext_agent_host_id=host, response_type='code',
                              redirect_uri=redirect, scope=SCOPE, resource=RESOURCE, state=state,
                              nonce=nonce, code_challenge_method='S256',
                              code_challenge=base64.urlsafe_b64encode(digest).decode().rstrip('='))
                if client == DYNAMIC:
                    params['agent_name_hint'] = DISPLAY_NAME
                elif previous.get('identity'):
                    params['id_token_hint'] = previous['identity']
                if saved.get('needs_consent'):
                    params['prompt'] = 'consent'
                if cancel.is_set():
                    return
                _browser(AUTHORIZE + '?' + urlencode(params))
                deadline = time.monotonic() + self.sign_in_seconds
                while listener.result is None and not cancel.is_set():
                    if time.monotonic() >= deadline:
                        raise _Failure('ChatGPT sign-in timed out. Try again.')
                    listener.handle_request()
                reply = listener.result
            if cancel.is_set():
                return
            if 'error' in reply:
                raise _Failure('ChatGPT sign-in was not completed. You can try again anytime.')
            issued = reply.get('client_id', client)
            if (not issued or issued == DYNAMIC or not issued.isascii() or not issued.isprintable()
                    or len(issued) > 512 or not reply.get('code') or reply.get('iss', ISSUER) != ISSUER
                    or client != DYNAMIC and issued != client):
                raise _Failure('ChatGPT returned an incomplete or unexpected sign-in. Try again.')
            try:
                token = _request(TOKEN, dict(grant_type='authorization_code', client_id=issued,
                                             code=reply['code'], code_verifier=verifier,
                                             redirect_uri=redirect, resource=RESOURCE))
            except _Failure as exc:
                # One new authorization with fresh state/nonce/PKCE. Never replay a code.
                if exc.code == 'invalid_grant' and not retry_client and not cancel.is_set():
                    return self._login(account, saved, host, cancel, retry_client=issued)
                raise
            if cancel.is_set():
                return
            subject = _identity(token.get('id_token'), issued, nonce)
            grant = _grant(token)
            if saved and subject != saved['subject']:
                raise _Failure('This sign-in belongs to another account. Choose the matching account.')
            with self._lock:
                if self._attempt is not cancel or cancel.is_set():
                    return
                with self._store.locked() as data:
                    rows = data['accounts']
                    if saved:
                        row = rows.get(account)
                        if not row or (row['client'], row['subject']) != (issued, subject):
                            raise _Failure('This saved account has changed. Please sign in again.')
                    else:
                        if any(r['client'] == issued for r in rows.values()):
                            raise _Failure('Choose the existing account to reconnect.')
                        account = uuid.uuid4().hex
                        data['count'] = data.get('count', 0) + 1
                        row = rows[account] = dict(client=issued, subject=subject,
                                                   label='ChatGPT account ' + str(data['count']))
                    row.update(grant=grant, needs_consent=PLAN not in grant['scopes'])
                    data['active'] = account
                    self._store.write(data)
                self._active = account
                self._attempt = None
        except Exception as exc:
            with self._lock:
                if self._attempt is cancel:
                    self._attempt = None
                    self._message = (str(exc) if isinstance(exc, _Failure)
                                     else 'Unable to complete ChatGPT sign-in. Please try again.')

    def cancel(self):
        with self._lock:
            if self._attempt:
                self._attempt.set()
                self._attempt = None
                self._message = ''
        return self.status()

    def close(self):
        with self._lock:
            self._closed = True
            if self._attempt:
                self._attempt.set()
                self._attempt = None
            self._store.sessions.clear()

    def sign_out(self):
        with self._lock:
            self.cancel()
            self._message = ''
            with self._store.locked() as data:
                row = data['accounts'].get(self._active, {})
                grant = row.pop('grant', {})
                if grant and not _revoke(row['client'], grant.get('refresh')):
                    self._message = ('Signed out here. Remote sign-out could not be confirmed. '
                                     f'Disconnect {DISPLAY_NAME} in ChatGPT settings if needed.')
                if self._active == data.get('active'):
                    data['active'] = None
                self._store.write(data)
            self._active = None
        return self.status()

    def forget(self, account):
        with self._lock, self._store.locked() as data:
            rows = data['accounts']
            if not isinstance(account, str) or account not in rows:
                raise _Failure('Choose an available account.')
            if 'grant' in rows[account]:
                raise _Failure('Sign out of this account before removing it.')
            del rows[account]
            if data.get('active') == account:
                data['active'] = None
            self._store.write(data)
            if self._active == account:
                self._active = None
        return self.status()

    def access_token(self, force_refresh=False):
        """For the desktop Responses transport only. Never include this value in UI responses."""
        with self._lock:
            if self._closed or self._attempt or not self._active:
                raise _Failure(LOGIN)
            with self._store.locked() as data:
                row = data['accounts'].get(self._active, {})
                grant = row.get('grant')
                if not grant:
                    raise _Failure(LOGIN)
                if PLAN not in grant['scopes']:
                    raise _Failure(CONSENT)
                if not force_refresh and time.time()+90 < grant['expires']:
                    return grant['access']
                try:
                    if not grant.get('refresh'):
                        raise _Failure(RECONNECT, 'invalid_refresh_token')
                    reply = _request(TOKEN, dict(grant_type='refresh_token', resource=RESOURCE,
                                                 client_id=row['client'], refresh_token=grant['refresh']))
                    fresh = _grant(reply, grant)
                except _Failure as exc:
                    if exc.code not in INVALID:
                        raise
                    row.pop('grant')
                    self._store.write(data)
                    self._message = RECONNECT
                    raise _Failure(RECONNECT) from None
                row.update(grant=fresh, needs_consent=PLAN not in fresh['scopes'])
                self._store.write(data)
                if row['needs_consent']:
                    raise _Failure(CONSENT)
                return fresh['access']
