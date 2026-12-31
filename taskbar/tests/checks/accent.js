// Another accent colour: the taskbar takes it on at once, the apps are told, and it all goes back.
await T.until(() => !Main.overview.visible);
const s = T.bar.settings, st = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'}), {accent} = T.bar;
const {shades, contrast, parse, colourOf} = await import(T.bar.dir.get_child('lib/accent.js').get_uri());
const pill = new St.Widget({style_class: 'win11-drop-marker'}); T.bar.theme.track(pill); Main.uiGroup.add_child(pill);
const seen = () => pill.get_theme_node().get_background_color().to_string().slice(0, 7);
const sheet = () => Main.extensionManager.lookup(T.bar.uuid).stylesheet?.get_basename();
st.set_string('color-scheme', 'prefer-dark');
const all = ['#ffb900', '#ff8c00', '#f7630c', '#ca5010', '#da3b01', '#ef6950', '#d13438', '#ff4343', '#e74856', '#e81123', '#ea005e', '#c30052', '#e3008c', '#bf0077', '#c239b3', '#9a0089',
    '#0078d4', '#0063b1', '#8e8cd8', '#6b69d6', '#8764b8', '#744da9', '#b146c2', '#881798', '#0099bc', '#2d7d9a', '#00b7c3', '#038387', '#00b294', '#018574', '#00cc6a', '#10893e',
    '#7a7574', '#5d5a58', '#68768a', '#515c6b', '#567c73', '#486860', '#498205', '#107c10', '#767676', '#4c4a48', '#69797e', '#4a5459', '#647c64', '#525e54', '#847545', '#7e735f', '#000000', '#ffffff', '#ffff00', '#0000ff'];
return await T.checks({
    'off: the blue of Windows': () => seen() === '#4cc2ff' && sheet() === 'stylesheet.css' || [seen(), sheet()],
    'texts stay readable on every colour': () => { const bad = all.filter(c => { const [, d, l] = shades(c); return contrast(parse(d), [0, 0, 0]) < 7 || contrast(parse(l), [255, 255, 255]) < 4.9; }); return !bad.length || bad; },
    'on: red': async () => { s.set_string('accent-color', '#e81123'); s.set_boolean('accent-everywhere', true); await T.wait(300); return seen() === accent.dark && accent.dark !== '#4cc2ff' && `${s.get_strv('accent-now')}` === `${shades('#e81123')}` || [seen(), accent.now]; },
    'quick settings': async () => { await T.key('Super_L', 'a'); await T.wait(700); await T.shot('accent-quick'); await T.key('Escape'); await T.wait(300); return true; },
    'calendar': async () => { await T.key('Super_L', 'n'); await T.wait(700); await T.shot('accent-calendar'); await T.key('Escape'); await T.wait(300); return true; },
    'on Start and the taskbar': async () => { s.set_boolean('accent-on-bar', true); await T.key('Super_L'); await T.wait(900); await T.shot('accent-start'); await T.key('Escape'); await T.wait(300); return !!T.bar.theme.barColour; },
    'without transparency': async () => { s.set_boolean('transparency', false); await T.key('Super_L'); await T.wait(900); await T.shot('accent-plain'); const box = T.bar.start.box.get_theme_node().get_background_color().to_string(); await T.key('Escape'); s.set_boolean('transparency', true); await T.wait(300); return box.startsWith(accent.light) || [box, accent.light]; },
    'light': async () => { st.set_string('color-scheme', 'prefer-light'); await T.wait(300); await T.key('Super_L', 'a'); await T.wait(700); await T.shot('accent-light'); await T.key('Escape'); return T.bar.theme.dark === false; },
    'an app follows': async () => { GLib.spawn_command_line_async(`${GLib.shell_quote(GLib.getenv('WIN11_SETTINGS'))} colors`); const find = () => global.get_window_actors().find(a => a.meta_window.get_wm_class() === 'win11-settings'); const w = await T.until(find, 15000); await T.wait(1800); await T.shot('accent-app-red'); s.set_string('accent-color', '#107c10'); await T.wait(700); await T.shot('accent-app-green'); find()?.meta_window.delete(global.get_current_time()); return !!w; },
    'from the wallpaper': async () => { s.set_boolean('accent-auto', true); const ok = await T.until(() => accent.base !== '#107c10', 4000); return !!ok || accent.base; },
    'no such colour': async () => { s.set_boolean('accent-auto', false); s.set_string('accent-color', 'nonsense'); await T.wait(200); return accent.base === '#0078d4' || accent.base; },
    'off again': async () => { s.set_string('accent-color', '#e81123'); await T.wait(200); s.set_boolean('accent-everywhere', false); await T.wait(300); st.set_string('color-scheme', 'prefer-dark'); await T.wait(200); return seen() === '#4cc2ff' && sheet() === 'stylesheet.css' || [seen(), sheet()]; },
    'switched off while on: the own sheet is back': async () => { s.set_boolean('accent-everywhere', true); await T.wait(300); const {extensionManager: m} = Main; m.disableExtension(T.bar.uuid); await T.wait(1200); const theme = St.ThemeContext.get_for_stage(global.stage).get_theme(); const left = theme.get_custom_stylesheets().filter(f => /accent-|win11-taskbar/.test(f.get_path())); m.enableExtension(T.bar.uuid); await T.until(() => T.bar?._bars?.length, 8000); await T.until(() => sheet()?.startsWith('accent-'), 6000); return !left.length && sheet().startsWith('accent-') || [left.map(f => f.get_path()), sheet()]; },
});
