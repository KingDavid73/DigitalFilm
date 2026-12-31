"""One opt-in Digital Film window per account. The browser owns all edit state."""
import hmac
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import NamedTemporaryFile
from threading import Condition, Thread
from time import monotonic

from film_mcp import check_arguments, DISCOVERY


def _claim(folder):
    """Hold the OS lock for exactly one pairing. A crash releases the lock."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    f = (folder / 'codex.lock').open('a+b')
    try:
        f.seek(0)
        if sys.platform == 'win32':
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_NB | fcntl.LOCK_EX)
    except OSError:
        f.close()
        raise ValueError('Disconnect Codex from the other Digital Film window first.') from None
    return f


def _equal(a, b):
    return isinstance(a, str) and a.isascii() and b and hmac.compare_digest(a, b)


class Bridge:
    """Exchange one tool call at a time without holding Library's render lock.

    The owner page has a private polling key. The local MCP process has a
    different credential and can only enqueue a named preview operation.
    Neither key survives disconnect, window expiry or app shutdown.
    """
    timeout = 45.
    heartbeat = 90.
    poll_seconds = 10.

    def __init__(self, host, prefix, folder):
        self.host = host
        self.prefix = prefix
        self.path = Path(folder) / DISCOVERY
        self.cv = Condition()
        self.owner = self.secret = self.lock = self.pending = self.response = None
        self.closed = False

    def _start(self):
        if self.closed or self.owner:
            raise ValueError('Codex is already connected or the editor closed.')
        lock = _claim(self.path.parent)
        secret = secrets.token_urlsafe(32)
        temp = None
        try:
            # No session URLs in config.toml. Only a live window publishes
            # this file. A fresh start replaces abandoned discovery data.
            with NamedTemporaryFile(dir=self.path.parent, mode='w', encoding='utf-8',
                                    delete=False) as f:
                temp = Path(f.name)
                json.dump(dict(host=self.host, prefix=self.prefix, secret=secret), f)
            os.replace(temp, self.path)
        except Exception:
            lock.close()
            raise
        finally:
            if temp:
                temp.unlink(missing_ok=True)
        self.lock = lock
        self.owner = secrets.token_urlsafe(32)
        self.secret = secret
        self.seen = monotonic()
        Thread(target=self._expire, args=(self.owner,), daemon=True).start()
        return {'key': self.owner}

    def _expire(self, key):
        with self.cv:
            while self.owner == key:
                seconds = self.seen + self.heartbeat - monotonic()
                if seconds <= 0:
                    self._stop()
                    return
                self.cv.wait(seconds)

    def _stop(self):
        self.owner = self.secret = self.pending = self.response = None
        self.cv.notify_all()
        if self.lock:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                # Even if a stale record cannot be deleted, the credential
                # is already invalid and will never be reissued.
                pass
            finally:
                self.lock.close()
                self.lock = None

    def close(self):
        with self.cv:
            self.closed = True
            self._stop()

    def _rpc(self, data, headers):
        if ('Origin' in headers or 'Sec-Fetch-Site' in headers or not self.secret or
                not _equal(headers.get('Authorization'), 'Bearer ' + self.secret)):
            raise ValueError('Reconnect Digital Film in the Codex panel.')
        if self.pending:
            raise ValueError('The editor is busy with another request. Retry when it finishes.')
        name = data.get('name')
        args = data.get('arguments', {})
        check_arguments(name, args)
        job = dict(id=secrets.token_hex(16), name=name, arguments=args)
        self.pending = job
        self.delivered = False
        self.cv.notify_all()
        try:
            ready = self.cv.wait_for(lambda: self.pending is not job or self.response is not None,
                                     timeout=self.timeout)
            if self.pending is not job:
                raise ValueError('Digital Film disconnected.')
            if not ready:
                raise ValueError('Editor timed out. Check the current Digital Film window.')
            return self.response
        finally:
            if self.pending is job:
                self.pending = self.response = None

    def handle(self, action, data, headers):
        with self.cv:
            if action == 'codex-start':
                return self._start()
            if action == 'codex-rpc':
                return self._rpc(data, headers)
            key = data.get('key')
            if not _equal(key, self.owner):
                raise ValueError('Digital Film connection expired. Reconnect Codex.')
            if action == 'codex-stop':
                self._stop()
                return {}
            if action == 'codex-poll':
                self.seen = monotonic()
                ready = self.cv.wait_for(
                    lambda: self.owner != key or (self.pending and not self.delivered),
                    timeout=self.poll_seconds)
                if not ready or self.owner != key:
                    return {}
                self.delivered = True
                return self.pending
            if action == 'codex-reply':
                self.seen = monotonic()
                if (not self.pending or not self.delivered or self.response is not None or
                        self.pending['id'] != data.get('id')):
                    return {}  # Already timed out. Never deliver to a newer call.
                result, error = data.get('result'), data.get('error')
                if isinstance(error, str) and error:
                    self.response = {'error': error[:2000]}
                elif isinstance(result, dict) and isinstance(result.get('text'), dict):
                    self.response = {'result': result}
                else:
                    self.response = {'error': 'Invalid editor reply.'}
                self.cv.notify_all()
                return {}
            raise ValueError('Unknown Codex action.')
