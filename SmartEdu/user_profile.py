"""Profile management, password change and e-mail password reset for SmartEdu.

Kept in its own module so the original server code stays untouched; server.py only
calls configure(), install(), public_post() and post().
"""
import hashlib
import os
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage

CODE_SECONDS = 10 * 60          # a reset code is valid for 10 minutes
CODE_ATTEMPTS = 5               # wrong codes allowed before the code is burnt
RESEND_SECONDS = 60             # one new code per minute per account
PUBLIC = ('/api/password/forgot', '/api/password/reset')
PRIVATE = ('/api/profile', '/api/password/change')

H = {}  # helpers injected from server.py (db, password_hash, ...)


def configure(**helpers):
    H.update(helpers)


def install(c):
    c.execute("""CREATE TABLE IF NOT EXISTS password_resets(
        account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
        code_hash TEXT NOT NULL, expires INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        created INTEGER NOT NULL)""")
    columns = {row['name'] for row in c.execute('PRAGMA table_info(accounts)')}
    if 'updated_at' not in columns:
        c.execute('ALTER TABLE accounts ADD COLUMN updated_at TEXT')


def strong_password(value):
    return (isinstance(value, str) and 10 <= len(value) <= 128
            and any(x.isalpha() for x in value) and any(x.isdigit() for x in value))


def _hash_code(account_id, code):
    return hashlib.sha256(f'{account_id}:{code}'.encode()).hexdigest()


# ---------------- e-mail ----------------
def mail_configured():
    return bool(os.environ.get('SMTP_HOST') and os.environ.get('SMTP_USER') and os.environ.get('SMTP_PASSWORD'))


def send_mail(to, subject, text):
    """Send a plain-text e-mail through the SMTP server from .env. Raises ValueError with a readable reason."""
    host = os.environ.get('SMTP_HOST', '')
    port = int(os.environ.get('SMTP_PORT', '587') or 587)
    user = os.environ.get('SMTP_USER', '')
    password = os.environ.get('SMTP_PASSWORD', '')
    sender = os.environ.get('SMTP_FROM') or user
    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = sender
    msg['To'] = to
    msg.set_content(text)
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context()) as smtp:
                smtp.login(user, password); smtp.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=20) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(user, password); smtp.send_message(msg)
    except smtplib.SMTPAuthenticationError as e:
        raise ValueError('Пошта серверіне кіру мүмкін болмады. SMTP_USER мен SMTP_PASSWORD мәндерін тексеріңіз.') from e
    except smtplib.SMTPRecipientsRefused as e:
        raise ValueError('Пошта сервері бұл мекенжайды қабылдамады.') from e
    except (smtplib.SMTPException, OSError) as e:
        raise ValueError('Хатты жіберу мүмкін болмады. Интернетті және SMTP баптауын тексеріңіз.') from e


# ---------------- endpoints ----------------
def public_post(handler, path, b):
    """Endpoints that work without a session: request and use a reset code."""
    email = str(b.get('email', '')).strip().lower()
    with H['db']() as c:
        account = c.execute('SELECT id,email,name FROM accounts WHERE email=?', (email,)).fetchone() if H['valid_email'](email) else None
        if path == '/api/password/forgot':
            generic = {'ok': True, 'message': 'Егер бұл Email тіркелген болса, оған 6 таңбалы код жіберілді.'}
            if not H['valid_email'](email):
                raise ValueError('Email дұрыс емес. Мысалы: name@gmail.com')
            if not account:
                return handler.send(200, {**generic, 'delivery': 'email' if mail_configured() else 'console'})
            now = int(time.time())
            old = c.execute('SELECT created FROM password_resets WHERE account_id=?', (account['id'],)).fetchone()
            if old and now - old['created'] < RESEND_SECONDS:
                raise ValueError(f'Жаңа кодты {RESEND_SECONDS - (now - old["created"])} секундтан кейін сұраңыз.')
            code = f'{secrets.randbelow(1_000_000):06d}'
            c.execute('INSERT OR REPLACE INTO password_resets(account_id,code_hash,expires,attempts,created) VALUES(?,?,?,0,?)',
                      (account['id'], _hash_code(account['id'], code), now + CODE_SECONDS, now))
            c.commit()
            text = (f'Сәлеметсіз бе, {account["name"]}!\n\nSmartEdu құпиясөзін қалпына келтіру коды: {code}\n'
                    f'Код 10 минут жарамды. Егер сіз сұрамасаңыз, бұл хатты елемеңіз.\n\n'
                    f'Здравствуйте! Код для восстановления пароля SmartEdu: {code}. Код действует 10 минут.')
            if mail_configured():
                try:
                    send_mail(account['email'], 'SmartEdu: құпиясөзді қалпына келтіру коды', text)
                except ValueError:
                    c.execute('DELETE FROM password_resets WHERE account_id=?', (account['id'],)); c.commit()
                    raise
                return handler.send(200, {**generic, 'delivery': 'email'})
            try:
                print(f'[SmartEdu] Пошта бапталмаған. {account["email"]} үшін қалпына келтіру коды: {code}', flush=True)
            except Exception:
                pass
            return handler.send(200, {**generic, 'delivery': 'console',
                                      'message': 'Пошта әлі бапталмаған, сондықтан код SmartEdu сервер терезесінде көрсетілді.'})
        # /api/password/reset
        code = str(b.get('code', '')).strip()
        password = b.get('password')
        if not account:
            raise ValueError('Код қате немесе мерзімі өтіп кеткен.')
        row = c.execute('SELECT * FROM password_resets WHERE account_id=?', (account['id'],)).fetchone()
        if not row or row['expires'] < time.time() or row['attempts'] >= CODE_ATTEMPTS:
            raise ValueError('Код қате немесе мерзімі өтіп кеткен. Жаңа код сұраңыз.')
        if not (len(code) == 6 and code.isdigit()) or not secrets.compare_digest(row['code_hash'], _hash_code(account['id'], code)):
            c.execute('UPDATE password_resets SET attempts=attempts+1 WHERE account_id=?', (account['id'],)); c.commit()
            left = CODE_ATTEMPTS - row['attempts'] - 1
            raise ValueError(f'Код қате. Тағы {left} мүмкіндік қалды.' if left > 0 else 'Код қате. Жаңа код сұраңыз.')
        if not strong_password(password):
            raise ValueError('Құпиясөз 10–128 таңба болып, әріп пен саннан тұруы керек.')
        if b.get('password2') is not None and b.get('password2') != password:
            raise ValueError('Құпиясөздер сәйкес келмейді.')
        c.execute("UPDATE accounts SET password_hash=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (H['password_hash'](password), account['id']))
        c.execute('DELETE FROM password_resets WHERE account_id=?', (account['id'],))
        c.execute('DELETE FROM sessions WHERE account_id=?', (account['id'],))
        c.commit()
        return handler.send(200, {'ok': True, 'message': 'Құпиясөз жаңартылды. Жаңа құпиясөзбен кіріңіз.'})


def post(handler, path, b, c, user):
    """Endpoints for a signed-in user."""
    if path == '/api/profile':
        if b.get('load'):
            row = c.execute('SELECT id,email,name,role,created_at,updated_at FROM accounts WHERE id=?', (user['id'],)).fetchone()
            return handler.send(200, {'profile': dict(row)})
        name = str(b.get('name', '')).strip()
        email = str(b.get('email', '')).strip().lower()
        if not name or len(name) > 80:
            raise ValueError('Атыңызды енгізіңіз (80 таңбаға дейін).')
        if email != user['email'].lower():
            if user['role'] == 'teacher':
                raise ValueError('Оқытушының Email-і тұрақты, оны өзгертуге болмайды.')
            error = H['signup_email_error'](email)
            if error:
                raise ValueError(error)
            if c.execute('SELECT 1 FROM accounts WHERE email=? AND id<>?', (email, user['id'])).fetchone():
                raise ValueError('Бұл Email бұрын тіркелген.')
        c.execute('UPDATE accounts SET name=?, email=?, updated_at=CURRENT_TIMESTAMP WHERE id=?', (name, email, user['id']))
        c.commit()
        row = c.execute('SELECT id,email,name,role,created_at,updated_at FROM accounts WHERE id=?', (user['id'],)).fetchone()
        return handler.send(200, {'ok': True, 'profile': dict(row), 'message': 'Профиль сақталды.'})
    if path == '/api/password/change':
        old, new, new2 = b.get('old'), b.get('password'), b.get('password2')
        row = c.execute('SELECT password_hash FROM accounts WHERE id=?', (user['id'],)).fetchone()
        if not isinstance(old, str) or not H['password_matches'](old, row['password_hash']):
            raise ValueError('Ескі құпиясөз қате.')
        if not strong_password(new):
            raise ValueError('Құпиясөз 10–128 таңба болып, әріп пен саннан тұруы керек.')
        if new != new2:
            raise ValueError('Құпиясөздер сәйкес келмейді.')
        if new == old:
            raise ValueError('Жаңа құпиясөз ескісінен өзгеше болуы керек.')
        c.execute('UPDATE accounts SET password_hash=?, updated_at=CURRENT_TIMESTAMP WHERE id=?', (H['password_hash'](new), user['id']))
        # keep this browser signed in, sign out every other session
        c.execute('DELETE FROM sessions WHERE account_id=? AND token_hash<>?', (user['id'], handler.token_hash()))
        c.commit()
        return handler.send(200, {'ok': True, 'message': 'Құпиясөз өзгертілді. Басқа құрылғылардағы сессиялар жабылды.'})
    raise ValueError()
