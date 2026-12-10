"""Tests for the profile page, password change, password confirmation and e-mail reset codes."""
import http.cookiejar
import json
import os
import smtplib
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault('SMARTEDU_DATA', tempfile.mkdtemp(prefix='smartedu-profile-'))
import server
import user_profile

SENT = []


class FakeSMTP:
    """Stands in for smtplib.SMTP: records messages instead of sending them."""
    fail_login = False

    def __init__(self, host, port, timeout=None): self.host, self.port = host, port
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def starttls(self, context=None): pass
    def login(self, user, password):
        if FakeSMTP.fail_login: raise smtplib.SMTPAuthenticationError(535, b'bad credentials')
    def send_message(self, msg): SENT.append(msg)


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='smartedu-profile-case-')
        server.DATA = Path(self.temp.name)
        server.init()
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.base = f'http://127.0.0.1:{self.http.server_port}'
        self.clients = {}
        self.saved_env = {k: os.environ.get(k) for k in ('SMTP_HOST', 'SMTP_USER', 'SMTP_PASSWORD', 'SMTP_FROM', 'SMTP_PORT')}
        for k in self.saved_env: os.environ.pop(k, None)
        self.saved = (user_profile.smtplib.SMTP, user_profile.secrets.randbelow)
        SENT.clear(); FakeSMTP.fail_login = False

    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.temp.cleanup()
        user_profile.smtplib.SMTP, user_profile.secrets.randbelow = self.saved
        for k, v in self.saved_env.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v

    def call(self, client, path, body=None):
        opener = self.clients.setdefault(client, urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())))
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, headers={'Content-Type': 'application/json'} if data else {})
        try:
            with opener.open(req, timeout=5) as r: return r.status, json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:
            with e: return e.code, json.loads(e.read() or b'{}')

    def signup(self, client='s', email='nurailym@gmail.com', password='Student2026x', password2=None):
        body = {'role': 'student', 'email': email, 'name': 'Нұрайлым', 'password': password}
        if password2 is not None: body['password2'] = password2
        return self.call(client, '/api/register', body)

    def mail_on(self):
        os.environ.update(SMTP_HOST='smtp.example.com', SMTP_USER='bot@example.com', SMTP_PASSWORD='app-password', SMTP_PORT='587')
        user_profile.smtplib.SMTP = FakeSMTP

    # ---------- registration ----------
    def test_registration_checks_repeated_password(self):
        status, body = self.signup(password2='Student2026y')
        self.assertEqual(status, 400); self.assertIn('сәйкес келмейді', body['error'])
        self.assertEqual(self.signup(password2='Student2026x')[0], 201)
        self.assertEqual(self.signup('old-client', 'old.client@gmail.com')[0], 201)  # clients without password2 still work

    def test_registration_survives_broken_console(self):
        """The windowed .exe may have a console that cannot print; signup must still finish."""
        class Broken:
            encoding = 'cp1251'
            def write(self, text): raise UnicodeEncodeError('cp1251', text, 0, 1, 'no Kazakh letters')
            def flush(self): raise OSError(22, 'Invalid argument')
        import sys as _sys
        saved = _sys.stdout; _sys.stdout = Broken()
        try:
            self.assertEqual(self.signup(password2='Student2026x')[0], 201)
            self.assertEqual(self.call('s', '/api/state')[0], 200)
            self.mail_on(); os.environ.pop('SMTP_HOST')
            self.assertEqual(self.call('anon', '/api/password/forgot', {'email': 'nurailym@gmail.com'})[0], 200)
        finally:
            _sys.stdout = saved

    # ---------- profile ----------
    def test_profile_load_edit_and_validation(self):
        self.signup()
        self.assertEqual(self.call('anon', '/api/profile', {'load': True})[0], 401)
        status, body = self.call('s', '/api/profile', {'load': True})
        self.assertEqual(status, 200); self.assertEqual(body['profile']['email'], 'nurailym@gmail.com')
        self.assertNotIn('password_hash', body['profile'])
        status, body = self.call('s', '/api/profile', {'name': 'Ораз Нұрайлым', 'email': 'nurailym.oraz@mail.ru'})
        self.assertEqual(status, 200); self.assertEqual(body['profile']['name'], 'Ораз Нұрайлым')
        self.assertEqual(self.call('s', '/api/state')[1]['user']['email'], 'nurailym.oraz@mail.ru')
        self.assertIn('nura@gmail.com', self.call('s', '/api/profile', {'name': 'X', 'email': 'nura@gmail.con'})[1]['error'])
        self.signup('other', 'other@gmail.com')
        self.assertIn('бұрын тіркелген', self.call('s', '/api/profile', {'name': 'X', 'email': 'other@gmail.com'})[1]['error'])
        self.assertEqual(self.call('s', '/api/profile', {'name': '', 'email': 'nurailym.oraz@mail.ru'})[0], 400)
        self.call('t', '/api/login', {'role': 'teacher', 'email': server.TEACHER_EMAIL, 'password': server.TEACHER_PASSWORD})
        self.assertIn('тұрақты', self.call('t', '/api/profile', {'name': 'Teacher', 'email': 'new@gmail.com'})[1]['error'])
        self.assertEqual(self.call('t', '/api/profile', {'name': 'Мусайф М.', 'email': server.TEACHER_EMAIL})[0], 200)

    # ---------- password change ----------
    def test_password_change_checks_old_password_and_closes_other_sessions(self):
        self.signup()
        self.call('phone', '/api/login', {'role': 'student', 'email': 'nurailym@gmail.com', 'password': 'Student2026x'})
        self.assertIn('Ескі', self.call('s', '/api/password/change', {'old': 'wrong', 'password': 'Newpass2026x', 'password2': 'Newpass2026x'})[1]['error'])
        self.assertIn('сәйкес', self.call('s', '/api/password/change', {'old': 'Student2026x', 'password': 'Newpass2026x', 'password2': 'Newpass2026y'})[1]['error'])
        self.assertEqual(self.call('s', '/api/password/change', {'old': 'Student2026x', 'password': 'short1', 'password2': 'short1'})[0], 400)
        self.assertEqual(self.call('s', '/api/password/change', {'old': 'Student2026x', 'password': 'Newpass2026x', 'password2': 'Newpass2026x'})[0], 200)
        self.assertEqual(self.call('s', '/api/state')[0], 200)        # this browser stays signed in
        self.assertEqual(self.call('phone', '/api/state')[0], 401)    # the other device is signed out
        self.assertEqual(self.call('x', '/api/login', {'role': 'student', 'email': 'nurailym@gmail.com', 'password': 'Student2026x'})[0], 401)
        self.assertEqual(self.call('x', '/api/login', {'role': 'student', 'email': 'nurailym@gmail.com', 'password': 'Newpass2026x'})[0], 200)

    # ---------- forgot password ----------
    def test_reset_code_by_email_then_new_password(self):
        self.signup(); self.mail_on()
        user_profile.secrets.randbelow = lambda n: 123456
        status, body = self.call('anon', '/api/password/forgot', {'email': 'nurailym@gmail.com'})
        self.assertEqual((status, body['delivery']), (200, 'email'))
        self.assertEqual(len(SENT), 1); self.assertEqual(SENT[0]['To'], 'nurailym@gmail.com'); self.assertIn('123456', SENT[0].get_content())
        self.assertIn('секундтан', self.call('anon', '/api/password/forgot', {'email': 'nurailym@gmail.com'})[1]['error'])  # resend limit
        self.assertIn('Тағы 4', self.call('anon', '/api/password/reset', {'email': 'nurailym@gmail.com', 'code': '000000', 'password': 'Fresh2026xx'})[1]['error'])
        self.assertEqual(self.call('anon', '/api/password/reset', {'email': 'nurailym@gmail.com', 'code': '123456', 'password': 'Fresh2026xx', 'password2': 'Fresh2026xx'})[0], 200)
        self.assertEqual(self.call('s', '/api/state')[0], 401)  # old sessions are closed
        self.assertEqual(self.call('anon', '/api/password/reset', {'email': 'nurailym@gmail.com', 'code': '123456', 'password': 'Again2026xx'})[0], 400)  # code is single-use
        self.assertEqual(self.call('n', '/api/login', {'role': 'student', 'email': 'nurailym@gmail.com', 'password': 'Fresh2026xx'})[0], 200)

    def test_reset_unknown_email_gives_same_answer_and_sends_nothing(self):
        self.mail_on()
        status, body = self.call('anon', '/api/password/forgot', {'email': 'nobody@gmail.com'})
        self.assertEqual(status, 200); self.assertIn('Егер бұл Email тіркелген', body['message']); self.assertEqual(SENT, [])

    def test_reset_code_expires_and_locks_after_five_attempts(self):
        self.signup(); self.mail_on(); user_profile.secrets.randbelow = lambda n: 654321
        self.call('anon', '/api/password/forgot', {'email': 'nurailym@gmail.com'})
        for _ in range(5): self.call('anon', '/api/password/reset', {'email': 'nurailym@gmail.com', 'code': '111111', 'password': 'Fresh2026xx'})
        self.assertIn('мерзімі', self.call('anon', '/api/password/reset', {'email': 'nurailym@gmail.com', 'code': '654321', 'password': 'Fresh2026xx'})[1]['error'])
        with server.db() as c: c.execute('UPDATE password_resets SET attempts=0, expires=?', (int(time.time()) - 1,))
        self.assertIn('мерзімі', self.call('anon', '/api/password/reset', {'email': 'nurailym@gmail.com', 'code': '654321', 'password': 'Fresh2026xx'})[1]['error'])

    def test_mail_errors_are_reported_and_console_fallback_works(self):
        self.signup(); self.mail_on(); FakeSMTP.fail_login = True
        status, body = self.call('anon', '/api/password/forgot', {'email': 'nurailym@gmail.com'})
        self.assertEqual(status, 400); self.assertIn('SMTP_USER', body['error'])
        with server.db() as c: self.assertIsNone(c.execute('SELECT 1 FROM password_resets').fetchone())  # failed code is not kept
        for k in ('SMTP_HOST', 'SMTP_USER', 'SMTP_PASSWORD'): os.environ.pop(k, None)
        status, body = self.call('anon', '/api/password/forgot', {'email': 'nurailym@gmail.com'})
        self.assertEqual((status, body['delivery']), (200, 'console'))

    def test_reset_codes_are_stored_hashed_and_removed_with_account(self):
        self.signup(); self.mail_on(); user_profile.secrets.randbelow = lambda n: 777777
        self.call('anon', '/api/password/forgot', {'email': 'nurailym@gmail.com'})
        with server.db() as c:
            row = c.execute('SELECT code_hash FROM password_resets').fetchone()
            self.assertNotIn('777777', row['code_hash']); self.assertEqual(len(row['code_hash']), 64)
            c.execute("DELETE FROM accounts WHERE email='nurailym@gmail.com'")
            self.assertIsNone(c.execute('SELECT 1 FROM password_resets').fetchone())


if __name__ == '__main__':
    unittest.main()
