// Locks the screen the way GNOME does, at bad moments: with tray icons of apps
// there, and right after icons came or went.
const uuid = 'win11-taskbar@azwad.local', here = GLib.getenv('WIN11_TEST_HERE');
const PanelMenu = await import('resource:///org/gnome/shell/ui/panelMenu.js');
const lock = () => Main.sessionMode.pushMode('unlock-dialog');
const unlock = () => Main.sessionMode.popMode('unlock-dialog');
const locked = () => T.until(() => T.ext(uuid).state !== 1 && Main.layoutManager.panelBox.visible, 5000);
const back = () => T.until(() => T.ext(uuid).state === 1 && T.bar._bars?.length && !Main.layoutManager.panelBox.visible &&
    T.bar.tray._items.has('quickSettings') && T.bar.tray._items.has('dateMenu'), 8000);
const round = async () => { lock(); const a = await locked(); await T.wait(400); unlock(); const b = await back(); await T.wait(300); return a && b || [a, b]; };
let n = 0;
const add = (box = 'right') => {
    const button = new PanelMenu.Button(0.5, `Test ${++n}`);
    Main.panel.addToStatusArea(`lock-test-${n}`, button, 0, box);
    return button;
};
const icons = () => Object.keys(Main.panel.statusArea).filter(r => /appindicator/.test(r)).length;
await T.until(() => !Main.overview.visible);
await T.wait(500);
return T.checks({
    'two apps show tray icons': async () => {
        for (const id of ['win11-test-a', 'win11-test-b'])
            Gio.Subprocess.new(['python3', `${here}/trayicon.py`, id], Gio.SubprocessFlags.NONE);
        return await T.until(() => icons() >= 2, 8000) || Object.keys(Main.panel.statusArea);
    },
    'lock and unlock with them there, three times': async () => {
        for (let i = 0; i < 3; i++) {
            const ok = await round();
            if (ok !== true)
                return ok;
        }
        return await T.until(() => icons() >= 2, 8000) || icons();
    },
    'an icon that comes and goes at once, then lock': async () => {
        add().destroy();
        add('left').destroy();
        await T.wait(300);
        return round();
    },
    'lock in the moment an icon comes': async () => {
        const buttons = [add(), add('center'), add('left')];
        lock();
        buttons.forEach(b => b.destroy());
        const a = await locked();
        await T.wait(400);
        unlock();
        return a && await back();
    },
    'the real lock screen, with its animation': async () => {
        // Missing here only because it wants the GNOME login screen.
        const {ScreenShield} = await import('resource:///org/gnome/shell/ui/screenShield.js');
        const shield = Main.screenShield ?? new ScreenShield();
        for (let i = 0; i < 3; i++) {
            add().destroy();
            shield.activate(true);
            const a = await locked(), mode = Main.sessionMode.currentMode;
            await T.wait(1200);
            await T.shot(`locked-${i}`);
            shield.deactivate(false);
            const b = await back();
            await T.wait(500);
            if (!a || !b || mode !== 'unlock-dialog')
                return [i, a, b, mode];
        }
        return true;
    },
    'an icon that goes while locked': async () => {
        const button = add();
        await T.wait(300);
        lock();
        const a = await locked();
        button.destroy();
        await T.wait(200);
        unlock();
        return a && await back();
    },
    'icons coming, going and moving at random between locks': async () => {
        const live = [];
        for (let i = 0; i < 12; i++) {
            for (let k = 0; k < 8; k++) {
                if (live.length && Math.random() < 0.5)
                    live.splice(Math.floor(Math.random() * live.length), 1)[0].destroy();
                else
                    live.push(add(['left', 'center', 'right'][k % 3]));
                if (Math.random() < 0.3)
                    await T.wait(Math.random() * 60);
            }
            lock();
            const a = await locked();
            if (live.length)
                live.pop().destroy();
            unlock();
            if (!a || !await back())
                return i;
        }
        live.forEach(b => b.destroy());
        return true;
    },
    'lock before the taskbar has finished starting': async () => {
        for (const ms of [0, 20, 60, 150, 400]) {
            lock();
            await locked();
            unlock();
            await T.wait(ms);
            const button = add();
            lock();
            button.destroy();
            await T.wait(500);
            if (!Main.layoutManager.panelBox.visible)
                return ms;
            unlock();
            if (!await back())
                return `not back after ${ms}`;
        }
        return true;
    },
    'nothing is left behind': async () => {
        await T.wait(500);
        const left = Object.keys(Main.panel.statusArea).filter(r => /lock-test/.test(r));
        const {_watched, _order} = T.bar._takeover, listed = [..._order.values()].flat();
        return left.length === 0 && listed.length === _watched.size && T.bar.tray._items.size === T.bar._takeover._adopted.size ||
            [left, listed.length, _watched.size, T.bar.tray._items.size, T.bar._takeover._adopted.size];
    },
});
