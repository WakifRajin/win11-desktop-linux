// The new Start in the light theme, for looking at.
const {start, settings} = T.bar, st = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
await T.until(() => !Main.overview.visible);
st.set_string('color-scheme', 'prefer-light'); await T.wait(500);
start.open(); await T.wait(600);
const find = (root, test) => { for (const c of root.get_children()) { if (test(c)) return c; const f = find(c, test); if (f) return f; } return null; };
await T.shot('light-start');
const name = find(start._apps.content, c => c.accessible_name === 'Productivity'); name.grab_key_focus(); await T.wait(200); await T.clickActor(name); await T.wait(400); await T.shot('light-start-open'); await T.key('Escape');
const [x, y, w, h] = T.box(start.box);
return x >= 0 && y >= 0 && x + w <= global.stage.width && y + h <= T.box(T.bar._bars[0])[1] || [x, y, w, h];
