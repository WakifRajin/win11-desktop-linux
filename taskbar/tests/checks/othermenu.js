// ArcMenu also opens with the Windows key, so it is paused while the taskbar is on, and is back afterwards. Where it is not
// installed, a stand-in takes the key in the same way.
const id = 'win11-taskbar@azwad.local', arc = 'arcmenu@arcmenu.com', {extensionManager: manager, panel} = Main;
if (GLib.getenv('HOME') === `/home/${GLib.get_user_name()}`)
    return 'not a test home';
await T.until(() => !Main.overview.visible);
const real = !!T.ext(arc), state = u => T.ext(u)?.state, open = () => real ? !!panel.statusArea.ArcMenu?.arcMenu?.isOpen : !!globalThis.otherMenu;
const disabled = () => global.settings.get_strv('disabled-extensions').includes(arc);
const ready = () => T.until(() => T.bar?._bars?.length && T.bar.start, 15000);
if (!real) {
    const dir = Gio.File.new_for_path(`${GLib.get_user_data_dir()}/gnome-shell/extensions/${arc}`);
    dir.make_directory_with_parents(null);
    const write = (name, text) => GLib.file_set_contents(dir.get_child(name).get_path(), text);
    write('metadata.json', JSON.stringify({uuid: arc, name: 'Stand-in', description: 'Takes the Windows key', url: 'x', 'shell-version': ['46', '47', '48', '49', '50', '51']}));
    write('extension.js', `import GObject from 'gi://GObject';
export default class {
    enable() {
        this._theirs = GObject.signal_handler_find(global.display, {signalId: 'overlay-key'});
        GObject.signal_handler_block(global.display, this._theirs);
        this._id = global.display.connect('overlay-key', () => (globalThis.otherMenu = !globalThis.otherMenu));
    }
    disable() {
        global.display.disconnect(this._id);
        GObject.signal_handler_unblock(global.display, this._theirs);
        globalThis.otherMenu = false;
    }
}`);
    const found = manager.createExtensionObject(arc, dir, 2);
    await manager.loadExtension(found);
}
manager.enableExtension(arc);
return await T.checks({
    'the other menu runs': () => T.until(() => state(arc) === 1, 8000),
    'the taskbar comes, and it is paused': async () => {
        manager.disableExtension(id); await T.until(() => state(id) !== 1, 5000); await T.wait(1500);
        manager.enableExtension(id); await ready();
        return await T.until(() => state(arc) !== 1 && disabled(), 8000) && T.bar.settings.get_strv('parked').includes(arc) || [state(arc), disabled()];
    },
    'the Windows key opens Start alone': async () => {
        await T.wait(1000); await T.key('Super_L'); await T.wait(700);
        const r = [T.bar.start.isOpen, open(), Main.overview.visible];
        await T.key('Super_L'); await T.wait(600);
        return r.join() === 'true,false,false' && !T.bar.start.isOpen || r;
    },
    'switched off, it is back': async () => {
        manager.disableExtension(id);
        return await T.until(() => state(arc) === 1 && !disabled(), 10000) || [state(arc), disabled()];
    },
    'and has the key again': async () => {
        await T.wait(1500); await T.key('Super_L'); await T.wait(900);
        const r = [open(), Main.overview.visible];
        await T.key('Super_L'); await T.wait(600);
        return r.join() === 'true,false' && !open() || [...r, open()];
    },
});
