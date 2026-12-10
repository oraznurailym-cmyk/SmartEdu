/* SmartEdu · profile, password change, "forgot password" and password confirmation.
   Added on top of app.js without changing it: the original functions are wrapped. */
'use strict';

(function () {
  const PASS_RULE = 'Кемінде 10 таңба, әріп пен сан болуы керек.';
  const strong = v => v.length >= 10 && v.length <= 128 && /\p{L}/u.test(v) && /\d/.test(v);
  const fmtDate = v => { if (!v) return '—'; const d = new Date(v.replace(' ', 'T') + 'Z'); return isNaN(d) ? v : d.toLocaleString(lang() === 'ru' ? 'ru-RU' : 'kk-KZ', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }); };
  const field = (label, name, type = 'password', extra = '') => '<label>' + label + '<input name="' + name + '" type="' + type + '" required maxlength="128" ' + extra + '></label>';

  /* ---------- 1. Registration: repeat password ---------- */
  let pendingPassword2 = null;
  const originalApi = api;
  window.api = function (path, data) {
    if (path === 'register' && data && pendingPassword2 !== null) data = { ...data, password2: pendingPassword2 };
    return originalApi(path, data);
  };

  function matchHint(form) {
    const p1 = form.elements.namedItem('pass'), p2 = form.elements.namedItem('pass2'), hint = form.querySelector('.pass-hint');
    if (!p1 || !p2 || !hint) return;
    const bad = p2.value && p1.value !== p2.value;
    p2.setCustomValidity(bad ? tr('Құпиясөздер сәйкес келмейді.') : '');
    hint.textContent = !p2.value ? '' : bad ? 'Құпиясөздер сәйкес келмейді.' : 'Құпиясөздер сәйкес келеді.';
    hint.className = 'pass-hint small ' + (bad ? 'bad' : 'good');
  }
  window.passMatch = el => matchHint(el.form);

  const originalLoginBox = loginBox;
  window.loginBox = function (r = 'student', mode = 'login') {
    originalLoginBox(r, mode);
    const form = document.querySelector('#modal form');
    if (!form) return;
    const passLabel = form.elements.namedItem('pass').closest('label');
    if (mode === 'register') {
      passLabel.insertAdjacentHTML('afterend', '<label>Құпиясөзді қайталаңыз<input name="pass2" type="password" autocomplete="new-password" minlength="10" maxlength="128" required oninput="passMatch(this)"></label><p class="pass-hint small" aria-live="polite"></p>');
      form.elements.namedItem('pass').addEventListener('input', () => matchHint(form));
    } else {
      const toggle = form.querySelector('button.link');
      toggle.insertAdjacentHTML('afterend', '<button type="button" class="link forgot-link" onclick="forgotBox()">Құпиясөзді ұмыттыңыз ба?</button>');
    }
  };

  const originalSignIn = signIn;
  window.signIn = function (e) {
    const f = e.currentTarget;
    pendingPassword2 = null;
    if (authMode === 'register') {
      const p1 = f.elements.namedItem('pass').value, p2 = f.elements.namedItem('pass2')?.value ?? '';
      if (p1 !== p2) { e.preventDefault(); const err = f.querySelector('.error'); if (err) err.textContent = 'Құпиясөздер сәйкес келмейді.'; return; }
      pendingPassword2 = p2;
    }
    return originalSignIn(e);
  };

  /* ---------- 2. Forgot password: e-mail → code → new password ---------- */
  let resetEmail = '';
  window.forgotBox = function (email = '') {
    modal(langSwitch() + '<h2>Құпиясөзді қалпына келтіру</h2><p class="small">Тіркелген Email-іңізді жазыңыз. Оған 6 таңбалы растау коды жіберіледі. Код 10 минут жарамды.</p>' +
      '<form onsubmit="forgotSend(event)"><label>Email<input name="email" type="email" required maxlength="254" autocomplete="email" placeholder="name@gmail.com"></label>' +
      submit('Код жіберу →') + '</form><p class="small"><button type="button" class="link" onclick="loginBox(loginRole,\'login\')">← Кіруге оралу</button></p>');
    const input = document.querySelector('#modal [name=email]'); input.value = email || resetEmail;
  };
  window.forgotSend = function (e) {
    return runForm(e, async f => {
      resetEmail = f.email.value.trim().toLowerCase();
      const out = await api('password/forgot', { email: resetEmail });
      resetBox(out.message, out.delivery);
    });
  };
  function resetBox(message, delivery) {
    modal(langSwitch() + '<h2>Растау кодын енгізу</h2><p class="notice-box ' + (delivery === 'console' ? 'warn' : '') + '">' + esc(message) + '</p>' +
      '<form onsubmit="resetSend(event)"><label>Email<input name="email" type="email" required readonly></label>' +
      '<label>6 таңбалы код<input name="code" required inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" placeholder="000000" class="code-input"></label>' +
      field('Жаңа құпиясөз', 'pass', 'password', 'minlength="10" autocomplete="new-password"') +
      '<label>Жаңа құпиясөзді қайталаңыз<input name="pass2" type="password" required minlength="10" maxlength="128" autocomplete="new-password" oninput="passMatch(this)"></label><p class="pass-hint small" aria-live="polite"></p>' +
      '<p class="small">' + PASS_RULE + '</p>' + submit('Құпиясөзді жаңарту') + '</form>' +
      '<p class="small"><button type="button" class="link" onclick="forgotBox()">Кодты қайта жіберу</button> · <button type="button" class="link" onclick="loginBox(loginRole,\'login\')">Кіруге оралу</button></p>');
    const f = document.querySelector('#modal form');
    f.email.value = resetEmail;
    f.pass.addEventListener('input', () => matchHint(f));
  }
  window.resetSend = function (e) {
    return runForm(e, async f => {
      if (f.pass.value !== f.pass2.value) throw Error('Құпиясөздер сәйкес келмейді.');
      if (!strong(f.pass.value)) throw Error('Құпиясөз 10–128 таңба болып, әріп пен саннан тұруы керек.');
      const out = await api('password/reset', { email: resetEmail, code: f.code.value.trim(), password: f.pass.value, password2: f.pass2.value });
      loginBox(loginRole, 'login');
      const form = document.querySelector('#modal form');
      if (form) { form.email.value = resetEmail; const ok = document.createElement('p'); ok.className = 'notice-box'; ok.textContent = out.message; form.prepend(ok); }
    });
  };

  /* ---------- 3. Profile page ---------- */
  let profile = null, editing = false;
  async function loadProfile() { profile = (await api('profile', { load: true })).profile; }

  window.profileView = async function () {
    const view = document.getElementById('view');
    view.innerHTML = '<h1>Профиль</h1><p role="status">…</p>';
    try { await loadProfile(); } catch (e) { view.innerHTML = '<h1>Профиль</h1><p class="error">' + esc(e.message) + '</p>'; return; }
    renderProfile();
  };

  function renderProfile() {
    const view = document.getElementById('view'); if (!view || !profile) return;
    const isTeacher = profile.role === 'teacher';
    const initial = (profile.name || '?').trim().charAt(0).toUpperCase();
    const info = '<div class="profile-head"><span class="avatar big">' + esc(initial) + '</span><div><h2>' + esc(profile.name) + '</h2><span class="badge">' + (isTeacher ? 'Оқытушы' : 'Студент') + '</span></div></div>';
    const rows = [['Аты-жөні', esc(profile.name)], ['Email', esc(profile.email)], ['Рөлі', isTeacher ? 'Оқытушы' : 'Студент'], ['Тіркелген күні', fmtDate(profile.created_at)], ['Соңғы өзгеріс', fmtDate(profile.updated_at)]];
    const card = editing
      ? '<form class="panel" onsubmit="saveProfile(event)"><h3>Профильді өзгерту</h3><label>Аты-жөні<input name="name" required maxlength="80" autocomplete="name"></label>' +
        '<label>Email<input name="email" type="email" required maxlength="254" autocomplete="email"' + (isTeacher ? ' readonly' : ' oninput="checkEmail(this)" onblur="checkEmail(this,true)"') + '></label><p class="email-hint small" aria-live="polite"></p>' +
        (isTeacher ? '<p class="small">Оқытушының Email-і тұрақты.</p>' : '') +
        '<p class="error" role="alert"></p><div class="actions"><button type="submit" class="btn">Сақтау</button><button type="button" class="btn secondary" onclick="cancelProfile()">Болдырмау</button></div></form>'
      : '<div class="panel"><dl class="profile-list">' + rows.map(([k, v]) => '<dt>' + k + '</dt><dd>' + v + '</dd>').join('') + '</dl><div class="actions"><button type="button" class="btn" onclick="editProfile()">Профильді өзгерту</button></div></div>';
    view.innerHTML = '<h1>Профиль</h1>' + info + '<div class="profile-grid">' + card +
      '<div class="panel"><h3>Құпиясөз</h3><p class="small">Құпиясөзді өзгерткенде ескі құпиясөз тексеріледі. Басқа құрылғылардағы кірулер жабылады.</p>' +
      '<div class="actions"><button type="button" class="btn secondary" onclick="passwordBox()">Құпиясөзді өзгерту</button></div></div></div>';
    if (editing) { const f = view.querySelector('form'); f.name.value = profile.name; f.email.value = profile.email; }
  }
  window.editProfile = () => { editing = true; renderProfile(); };
  window.cancelProfile = () => { editing = false; renderProfile(); };
  window.saveProfile = function (e) {
    return runForm(e, async f => {
      const email = f.email.value.trim().toLowerCase();
      if (profile.role !== 'teacher' && email !== profile.email) { const err = emailError(email); if (err) throw Error(err); }
      const out = await api('profile', { name: f.name.value.trim(), email });
      profile = out.profile; editing = false;
      state.user = { ...(state.user || {}), name: profile.name, email: profile.email };
      draw(); notify(out.message);
    });
  };

  window.passwordBox = function () {
    modal('<h2>Құпиясөзді өзгерту</h2><form onsubmit="changePassword(event)">' +
      field('Ескі құпиясөз', 'old', 'password', 'autocomplete="current-password"') +
      field('Жаңа құпиясөз', 'pass', 'password', 'minlength="10" autocomplete="new-password"') +
      '<label>Жаңа құпиясөзді қайталаңыз<input name="pass2" type="password" required minlength="10" maxlength="128" autocomplete="new-password" oninput="passMatch(this)"></label><p class="pass-hint small" aria-live="polite"></p>' +
      '<p class="small">' + PASS_RULE + '</p>' + submit('Сақтау') + '</form>');
    const f = document.querySelector('#modal form'); f.pass.addEventListener('input', () => matchHint(f));
  };
  window.changePassword = function (e) {
    return runForm(e, async f => {
      if (f.pass.value !== f.pass2.value) throw Error('Құпиясөздер сәйкес келмейді.');
      if (!strong(f.pass.value)) throw Error('Құпиясөз 10–128 таңба болып, әріп пен саннан тұруы керек.');
      const out = await api('password/change', { old: f.old.value, password: f.pass.value, password2: f.pass2.value });
      closeModal(); notify(out.message);
    });
  };

  /* ---------- page routing: add "Профиль" to the sidebar ---------- */
  const originalDraw = draw;
  window.draw = function () {
    if (!role) return originalDraw();
    const extra = page === 'profile';
    if (extra) { page = 'home'; originalDraw(); page = 'profile'; } else originalDraw();
    const aside = document.querySelector('aside'); if (!aside) return;
    const bottom = aside.querySelector('.bottom');
    bottom.insertAdjacentHTML('beforebegin', '<button class="nav ' + (extra ? 'active' : '') + '" onclick="go(\'profile\')"><span class="icon">◐</span>Профиль</button>');
    if (extra) {
      aside.querySelectorAll('.nav.active').forEach(n => { if (!n.textContent.includes('Профиль') && !n.textContent.includes('Profile')) n.classList.remove('active'); });
      editing = false; profileView();
    }
    const who = aside.querySelector('.identity'); if (who) { who.style.cursor = 'pointer'; who.title = 'Профиль'; who.onclick = () => go('profile'); }
  };

  /* ---------- Russian translations for the new texts ---------- */
  if (window.i18nAdd) window.i18nAdd({
    'Құпиясөзді қайталаңыз': 'Повторите пароль', 'Құпиясөздер сәйкес келмейді.': 'Пароли не совпадают.', 'Құпиясөздер сәйкес келеді.': 'Пароли совпадают.',
    'Құпиясөзді ұмыттыңыз ба?': 'Забыли пароль?', 'Құпиясөзді қалпына келтіру': 'Восстановление пароля',
    'Тіркелген Email-іңізді жазыңыз. Оған 6 таңбалы растау коды жіберіледі. Код 10 минут жарамды.': 'Укажите Email, с которым вы зарегистрировались. На него придёт 6-значный код. Код действует 10 минут.',
    'Код жіберу →': 'Отправить код →', '← Кіруге оралу': '← Вернуться ко входу', 'Кіруге оралу': 'Вернуться ко входу', 'Кодты қайта жіберу': 'Отправить код ещё раз',
    'Растау кодын енгізу': 'Ввод кода подтверждения', '6 таңбалы код': '6-значный код', 'Жаңа құпиясөз': 'Новый пароль', 'Жаңа құпиясөзді қайталаңыз': 'Повторите новый пароль',
    'Құпиясөзді жаңарту': 'Обновить пароль', 'Егер бұл Email тіркелген болса, оған 6 таңбалы код жіберілді.': 'Если этот Email зарегистрирован, на него отправлен 6-значный код.',
    'Пошта әлі бапталмаған, сондықтан код SmartEdu сервер терезесінде көрсетілді.': 'Почта ещё не настроена, поэтому код показан в окне сервера SmartEdu.',
    'Код қате немесе мерзімі өтіп кеткен.': 'Код неверный или истёк.', 'Код қате немесе мерзімі өтіп кеткен. Жаңа код сұраңыз.': 'Код неверный или истёк. Запросите новый код.',
    'Код қате. Жаңа код сұраңыз.': 'Неверный код. Запросите новый.', 'Құпиясөз жаңартылды. Жаңа құпиясөзбен кіріңіз.': 'Пароль обновлён. Войдите с новым паролем.',
    'Профиль': 'Профиль', 'Аты-жөні': 'ФИО', 'Рөлі': 'Роль', 'Тіркелген күні': 'Дата регистрации', 'Соңғы өзгеріс': 'Последнее изменение',
    'Профильді өзгерту': 'Изменить профиль', 'Сақтау': 'Сохранить', 'Болдырмау': 'Отмена', 'Профиль сақталды.': 'Профиль сохранён.',
    'Оқытушының Email-і тұрақты.': 'Email преподавателя изменить нельзя.', 'Оқытушының Email-і тұрақты, оны өзгертуге болмайды.': 'Email преподавателя изменить нельзя.',
    'Құпиясөз': 'Пароль', 'Құпиясөзді өзгерту': 'Изменить пароль', 'Ескі құпиясөз': 'Старый пароль', 'Ескі құпиясөз қате.': 'Старый пароль неверный.',
    'Құпиясөзді өзгерткенде ескі құпиясөз тексеріледі. Басқа құрылғылардағы кірулер жабылады.': 'При смене пароля проверяется старый пароль. Входы на других устройствах будут закрыты.',
    'Жаңа құпиясөз ескісінен өзгеше болуы керек.': 'Новый пароль должен отличаться от старого.',
    'Құпиясөз өзгертілді. Басқа құрылғылардағы сессиялар жабылды.': 'Пароль изменён. Сеансы на других устройствах закрыты.',
    'Пошта серверіне кіру мүмкін болмады. SMTP_USER мен SMTP_PASSWORD мәндерін тексеріңіз.': 'Не удалось войти на почтовый сервер. Проверьте SMTP_USER и SMTP_PASSWORD.',
    'Пошта сервері бұл мекенжайды қабылдамады.': 'Почтовый сервер не принял этот адрес.', 'Хатты жіберу мүмкін болмады. Интернетті және SMTP баптауын тексеріңіз.': 'Не удалось отправить письмо. Проверьте интернет и настройки SMTP.',
  }, [[/^Код қате\. Тағы (\d+) мүмкіндік қалды\.$/, 'Неверный код. Осталось попыток: $1.'], [/^Жаңа кодты (\d+) секундтан кейін сұраңыз\.$/, 'Новый код можно запросить через $1 с.']]);
})();
