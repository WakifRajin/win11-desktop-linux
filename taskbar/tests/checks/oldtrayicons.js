// Apps whose tray icon is an X11 window, some closing and reopening it all the time, while the screen locks and
// unlocks. GNOME itself aborts when one is closed just as the tray goes away, so it must not go away.
const uuid = 'win11-taskbar@azwad.local', here = GLib.getenv('WIN11_TEST_HERE');
const {panel, sessionMode} = Main;
const old = () => Object.entries(panel.statusArea).filter(([r, i]) => /legacy/.test(r) && i).map(([, i]) => i);
const lock = () => sessionMode.pushMode('unlock-dialog'), unlock = () => sessionMode.popMode('unlock-dialog');
const app = (...args) => Gio.Subprocess.new(['python3', `${here}/x11icon.py`, ...args], Gio.SubprocessFlags.NONE);
const back = () => T.until(() => T.ext(uuid).state === 1 && T.bar._bars?.length, 8000);
let still, blinking;
await T.until(() => !Main.overview.visible);
return T.checks({
    'the icon of an old app is in the tray': async () => {
        still = app();
        return await T.until(() => old().length === 1 && T.bar.tray._items.size && old()[0].icon.get_parent(), 8000) || old().length;
    },
    'it is the same one after the lock screen': async () => {
        const {icon} = old()[0];
        for (let i = 0; i < 3; i++) {
            lock();
            await T.wait(500);
            if (old().length)
                return 'shown on the lock screen';
            unlock();
            if (!await back() || !await T.until(() => old().length === 1, 3000))
                return [i, old().length];
        }
        await T.wait(300);
        return old()[0].icon === icon && icon.mapped !== undefined && icon.width > 0 || [old()[0].icon === icon, icon.width];
    },
    'one that comes while locked is there afterwards, one that goes is not': async () => {
        lock();
        await T.wait(300);
        const late = app();
        await T.wait(2500);
        still.force_exit();
        await T.wait(300);
        unlock();
        await back();
        const one = await T.until(() => old().length === 1, 3000) && old().length;
        late.force_exit();
        return one === 1 && await T.until(() => old().length === 0, 3000) || [one, old().length];
    },
    'locking while icons come and go': async () => {
        blinking = ['37', '53', '71'].map(ms => app(ms));
        await T.wait(2500);
        // Twice a second for long, and GJS gets stuck collecting garbage. Nobody locks that fast.
        for (let i = 0; i < 12; i++) {
            lock();
            await T.wait(200 + Math.random() * 600);
            unlock();
            await T.wait(300 + Math.random() * 900);
        }
        return await back() || 'the taskbar is not back';
    },
    'switching the tray off and on while icons come and go': async () => {
        const tray = new Gio.Settings({schema_id: 'org.gnome.shell.extensions.appindicator'});
        for (let i = 0; i < 25; i++) {
            tray.set_boolean('legacy-tray-enabled', false);
            await T.wait(Math.random() * 100);
            tray.set_boolean('legacy-tray-enabled', true);
            await T.wait(60);
        }
        tray.reset('legacy-tray-enabled');
        blinking.forEach(p => p.force_exit());
        return await T.until(() => old().length === 0, 3000) || old().length;
    },
    'the tray extension switched off and on in the Extensions app': async () => {
        const manager = Main.extensionManager;
        const tray = ['ubuntu-appindicators@ubuntu.com', 'appindicatorsupport@rgcjonas.gmail.com'].find(u => T.ext(u)?.state === 1);
        const guard = () => T.ext(uuid).stateObj.oldIcons;
        const mine = guard();
        const p = app();
        await T.until(() => old().length === 1, 5000);
        manager.disableExtension(tray);
        await T.wait(3000);
        const kept = guard() === mine;          // or the icon was dropped the way that can end GNOME
        manager.enableExtension(tray);
        const ok = await back() && await T.until(() => old().length === 1, 8000);
        p.force_exit();
        await T.until(() => old().length === 0, 3000);
        return ok && kept || [tray, ok, kept, old().length];
    },
    'switched off for good, the app keeps working and the icon returns': async () => {
        const tray = new Gio.Settings({schema_id: 'org.gnome.shell.extensions.appindicator'});
        const p = app();
        await T.until(() => old().length === 1, 5000);
        tray.set_boolean('legacy-tray-enabled', false);
        await T.wait(12000);
        tray.set_boolean('legacy-tray-enabled', true);
        const ok = await T.until(() => old().length === 1, 5000);
        await T.wait(10000);
        const later = old().length === 1 && old()[0].icon?.width > 0;
        p.force_exit();
        return ok && later || [ok, later];
    },
});
