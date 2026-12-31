// The Windows 11 lock screen: GNOME's own dialog in other clothes. Again and again, too soon, switched off meanwhile, displays that change.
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
const ask = () => { D()._authPrompt._onAskQuestion(null, 'gdm-password', 'Password:', true); };
const settings = () => ext().stateObj.settings;
return await T.checks({
    'ten times in a row, with the slide': async () => { for (let i = 0; i < 10; i++) { const a = await lock(true); const b = await open(); if (a !== true || b !== true) return [i, a, b]; } return true; },
    'locked again before it is gone, eight times': async () => { for (let i = 0; i < 8; i++) { S.lock(false); await T.wait(120 + 60 * i); S.deactivate(false); await T.wait(40 * i); } const a = await lock(), n = sheets(), y = panelBox.translation_y; return a && n === 1 && y > 300 && await open() || [a, n, y]; },
    'plain is in front': async () => { await lock(); settings().set_boolean('picture-on-sign-in', false); await open(); await lock(); const ok = soft().get_first_child().has_style_class_name?.('win11-lock-plain'); settings().reset('picture-on-sign-in'); return await open() && ok; },
    'switched off while locked: GNOME’s own look, still locked': async () => { await lock(); shell.set_strv('enabled-extensions', shell.get_strv('enabled-extensions').filter(u => u !== uuid)); await T.wait(900); await T.shot('lock-off'); const ok = !D().has_style_class_name('win11-lock') && Main.sessionMode.currentMode === 'unlock-dialog' && !Object.hasOwn(D(), '_setTransitionProgress') && D()._backgroundGroup.visible && D().get_n_children() === 2; shell.set_strv('enabled-extensions', [...shell.get_strv('enabled-extensions'), uuid]); await T.wait(700); const again = D().has_style_class_name('win11-lock'); return ok && again && await open() || [ok, again]; },
    'an unknown dialog is left alone': async () => { const P = Object.getPrototypeOf(D() ?? {}); await lock(); await open(); S.lock(false); await T.wait(200); return !!D() && await open(); },
    'monitors change while locked': async () => { await lock(); Main.layoutManager.emit('monitors-changed'); await T.wait(500); const ok = panelBox.translation_y > 300 && D().get_child_at_index(1).get_n_children() === Main.layoutManager.monitors.length && D().get_child_at_index(1).get_first_child().get_n_children() > 0; return await open() && ok || [panelBox.translation_y]; },
});
