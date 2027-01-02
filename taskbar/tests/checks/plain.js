// A program without a menu entry: GNOME knows its name and icon only while it has a window.
const bar = T.bar._bars[0];
const script = `imports.gi.versions.Gtk = '3.0'; const {Gtk} = imports.gi; Gtk.init(null);
const w = new Gtk.Window({title: 'Plain window', default_width: 300, default_height: 200});
w.connect('destroy', () => Gtk.main_quit()); w.show_all(); Gtk.main();`;
const plain = () => global.get_window_actors().map(a => a.meta_window).find(w => w.title === 'Plain window');
const buttons = () => [...bar.apps._buttons.values()].filter(b => b.app.is_window_backed());
await T.until(() => !Main.overview.visible);
const open = async () => {
    const launcher = new Gio.SubprocessLauncher();
    if (!GLib.getenv('TEST_X11'))
        launcher.setenv('WAYLAND_DISPLAY', 'wayland-test', true);
    launcher.setenv('GDK_BACKEND', GLib.getenv('TEST_X11') ? 'x11' : 'wayland', true);
    launcher.spawnv(['gjs', '-c', script]);
    await T.until(() => plain() && buttons().length, 8000);
    await T.placed(buttons()[0]);
    await T.wait(500);
};
const close = async () => {
    plain().delete(global.get_current_time());
    await T.until(() => !plain() && !buttons().length, 5000);
    await T.wait(600);
};
return T.checks({
    'it gets a button with its name': async () => {
        await open();
        return buttons().length === 1 && buttons()[0].accessible_name.includes('1 running window') || buttons().map(b => b.accessible_name);
    },
    'its menu opens': async () => {
        await T.clickActor(buttons()[0], 3);
        const items = Main.uiGroup.get_children().filter(a => a.visible && a.style_class?.includes('win11-boxpointer'))
            .flatMap(a => a._delegate._getMenuItems().map(i => i.label?.text));
        await T.key('Escape');
        return items.includes('Close window') || items;
    },
    'closing its last window takes the button away': async () => {
        await close();
        return buttons().length === 0;
    },
    'also with the pointer on the button': async () => {
        await open();
        await T.placed(buttons()[0]);
        const [x, y, w, h] = T.box(buttons()[0]);
        await T.move(x + w / 2, y + h / 2);
        await T.wait(700);
        await close();
        return buttons().length === 0;
    },
});
