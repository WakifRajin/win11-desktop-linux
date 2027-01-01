// A program with two windows has the edge of a second one at its button, but only while the button itself has a face.
await T.until(() => T.bar?._bars[0]?.width > 0 && !Main.overview.visible, 15000);
await T.wait(1500);
const St = (await import('gi://St')).default, light = !!GLib.getenv('WIN11_TEST_LIGHT'), label = light ? 'light' : 'dark';
T.bar.theme.interfaceSettings.set_string('color-scheme', light ? 'default' : 'prefer-dark');
const id = 'org.gnome.Calculator.desktop', app = Shell.AppSystem.get_default().lookup_app(id);
const button = () => T.bar._bars[0].apps.buttons.find(b => b.app === app), wins = () => app.get_windows();
const away = async () => { await T.move(300, 200); await T.wait(300); };
const line = () => button()._second.get_theme_node().get_border_color(St.Side.RIGHT).alpha;
app.activate();
await T.until(() => wins().length === 1 && button(), 15000);
await away();
const before = button()._second.visible;
app.open_new_window(-1);
await T.until(() => wins().length === 2, 15000);
await T.wait(600);
return T.checks({
    'one window has no edge': () => !before,
    'active, it has one': async () => { await away(); await T.shot(`edge-active-${label}`); return button()._second.visible && line() > 0 || [button()._second.visible, line()]; },
    'without a face there is no loose line': async () => {
        wins().forEach(w => w.minimize());
        await T.until(() => !button().has_style_class_name('active'), 4000);
        await T.wait(300);
        await T.shot(`edge-rest-${label}`);
        return wins().length === 2 && line() === 0 || [wins().length, line()];
    },
    'under the pointer it is there again': async () => {
        const [x, y, w, h] = T.box(button());
        await T.move(x + w / 2, y + h / 2);
        await T.wait(250);
        await T.shot(`edge-hover-${label}`);
        return line() > 0 || line();
    },
    'and gone after it': async () => { await away(); await T.wait(300); return line() === 0 || line(); },
    'its windows close again': async () => { wins().forEach(w => w.delete(global.get_current_time())); return await T.until(() => !wins().length, 5000); },
});
