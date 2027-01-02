// The Windows 11 lock screen: GNOME's own dialog in other clothes. Its settings.
const uuid = 'win11-lockscreen@azwad.local', S = Main.screenShield, shell = global.settings;
await T.until(() => !Main.overview.visible);
const others = shell.get_strv('enabled-extensions').filter(u => /lock/i.test(u) && u !== uuid);
shell.set_strv('disabled-extensions', [...shell.get_strv('disabled-extensions'), ...others]);
shell.set_strv('enabled-extensions', [...shell.get_strv('enabled-extensions'), uuid]);
await T.wait(600);
const ext = () => T.ext(uuid), D = () => S._dialog, {panelBox} = Main.layoutManager;
const soft = () => ext().stateObj._soft;
const sheets = () => St.ThemeContext.get_for_stage(global.stage).get_theme().get_custom_stylesheets().filter(f => f.get_basename() === 'lock.css').length;
const lock = async (animate = false) => { S.lock(animate); await T.until(() => ext().state === 1, 4000); await T.wait(700); [S._longLightbox, S._shortLightbox].forEach(l => l.lightOff()); await T.wait(400); return ext().state === 1 && !!D() && D().has_style_class_name('win11-lock') && S._lockDialogGroup.translation_y === 0; };
const open = async () => { S.deactivate(false); await T.until(() => !D(), 5000); await T.wait(200); return !D() && !Main.sessionMode.isLocked && panelBox.translation_y === 0 && sheets() === 0 && T.until(() => T.bar?._bars?.length, 8000) || [!!D(), Main.sessionMode.currentMode, panelBox.translation_y, sheets()]; };
// Nobody is asked for a password by the computer itself: there is nobody to do so in here, and GNOME would give up.
const verifier = await import('resource:///org/gnome/shell/gdm/userVerifier.js').catch(() => import('resource:///org/gnome/shell/gdm/util.js'));
verifier.ShellUserVerifier.prototype.begin = () => {};
const ask = () => { const p = D()._authPrompt, answerHandler = (...a) => a; p._onAskQuestion.length === 1 ? p._onAskQuestion({serviceName: 'gdm-password', question: 'Password:', secret: true, answerHandler}) : p._onAskQuestion(null, 'gdm-password', 'Password:', true); };
const settings = () => ext().stateObj.settings;
return await T.checks({
    'with a picture of the user': async () => { const file = GLib.getenv('WIN11_TEST_WALLPAPER') ?? '/usr/share/backgrounds/Fuji_san_by_amaral.png'; await lock(); settings().set_string('picture', file); await open(); const ok = await lock(); await T.wait(800); await T.shot('lock-picture'); D()._showPrompt(); ask(); await T.wait(700); await T.shot('lock-picture-password'); const n = soft().get_first_child().get_n_children(); settings().reset('picture'); return ok && n === 1 && await open() || [ok, n]; },
    'a picture that is gone: that of the desktop': async () => { await lock(); settings().set_string('picture', '/no/such.png'); await open(); const ok = await lock(); settings().reset('picture'); return ok && await open(); },
    'plain behind the password': async () => { await lock(); settings().set_boolean('picture-on-sign-in', false); await open(); await lock(); D()._showPrompt(); ask(); await T.wait(700); await T.shot('lock-plain'); settings().reset('picture-on-sign-in'); return open(); },
});
