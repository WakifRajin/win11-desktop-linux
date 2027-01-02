// The Windows 11 lock screen: GNOME's own dialog in other clothes. Locked, asked, refused, let in, and all gone again.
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
let sent = null;
const ask = () => { const p = D()._authPrompt, answerHandler = (...a) => (sent = a.at(-1)); p._onAskQuestion.length === 1 ? p._onAskQuestion({serviceName: 'gdm-password', question: 'Password:', secret: true, answerHandler}) : p._onAskQuestion(null, 'gdm-password', 'Password:', true); };
const settings = () => ext().stateObj.settings;
return await T.checks({
    'locks, with the clock of Windows': async () => { const ok = await lock(); await T.shot('lock-clock'); const boxes = [T.box(D()._clock._time), T.box(D()._clock._date)]; const {_time: t, _date: d} = D()._clock; return ok && /^\d+\W+\d\d$/.test(t.text.trim()) && !!d.text && boxes[1][1] > boxes[0][1] || [ok, t.text, d.text, boxes]; },
    'a click brings the password': async () => { await T.click(500, 500); await T.wait(300); ask(); await T.wait(500); await T.shot('lock-password'); return D()._activePage === D()._promptBox && D()._authPrompt._entry.has_key_focus() || global.stage.get_key_focus() === D()._authPrompt._entry.clutter_text || [`${D()._activePage}`, `${global.stage.get_key_focus()}`]; },
    'typing goes into it, the arrow sends it': async () => { await T.type('secret'); const p = D()._authPrompt; p._userVerifier.answerQuery = (_s, a) => (sent = a); const b = p._mainBox.get_children().find(c => c.has_style_class_name?.('win11-lock-send')); await T.shot('lock-typed'); const [ex, ey, ew, eh] = T.box(p._entry), [bx, by, , bh] = T.box(b); if (ex + ew !== bx || ey !== by || eh !== bh) return ['beside each other', T.box(p._entry), T.box(b)]; await T.clickActor(b); await T.wait(300); return sent === 'secret' || sent; },
    'refused: it says so and asks again': async () => { const p = D()._authPrompt; p.setMessage('Sorry, that didn’t work. Please try again.', 3); p.stopSpinning?.(); ask(); await T.wait(500); await T.shot('lock-refused'); return p._entry.text === '' && p._entry.reactive || [p._entry.text, p._entry.reactive]; },
    'Escape goes back to the clock': async () => { D()._showClock(); await T.wait(600); return D()._clock.opacity === 255 && !soft().visible || [D()._clock.opacity, soft().visible]; },
    'halfway': async () => { D()._ensureAuthPrompt(); D()._setTransitionProgress(0.5); await T.wait(100); await T.shot('lock-half'); D()._setTransitionProgress(0); return true; },
    'quick settings open upwards': async () => { const q = Main.panel.statusArea.quickSettings; q.menu.open(); await T.wait(500); await T.shot('lock-quick'); const [, y, , h] = T.box(q.menu.actor); q.menu.close(); await T.wait(300); return y >= 0 && y + h <= global.stage.height || [y, h]; },
    'a notification': async () => { const M = await import('resource:///org/gnome/shell/ui/messageTray.js'); const source = new M.Source({title: 'Mail', iconName: 'mail-unread-symbolic'}); Main.messageTray.add(source); source.addNotification(new M.Notification({source, title: 'Hello', body: 'There is a new message for you'})); await T.wait(700); await T.shot('lock-note'); source.destroy(); return true; },
    'lets in, and all is as before': async () => open(),
});
