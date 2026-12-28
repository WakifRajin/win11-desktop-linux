// What fails while the taskbar starts leaves GNOME's own bar, and a menu does not outlive the taskbar.
const id = 'win11-taskbar@azwad.local', {layoutManager} = Main;
await T.until(() => !Main.overview.visible);
const off = () => { Main.extensionManager.disableExtension(id); return T.until(() => T.ext(id).state !== 1); };
const own = () => layoutManager.panelBox.visible && Main.panel.is_mapped() && Main.panel.statusArea.quickSettings.is_mapped();
return await T.checks({
    'a menu goes with it': async () => { await T.clickActor(T.bar._bars[0].startButton, 3); await T.wait(400);
        const menu = [...T.bar.flyouts._menus, ...T.bar.subFlyouts._menus].find(m => m.isOpen); if (!menu) return 'no menu opened';
        await off(); await T.wait(300); return Main.modalCount === 0 && !Main.uiGroup.get_children().some(a => a.style_class === 'win11-boxpointer') || Main.modalCount; },
    'GNOME\'s bar is back': async () => { const good = await T.until(own); await T.wait(2500); return good; },
    'fails halfway': async () => { const all = Clutter.Actor.prototype, real = all.set_height; let tried = 0;     // only the taskbar does this, with its bar gone already
        all.set_height = function (h) { if (h === 0 && this === Main.overview.dash) { tried++; throw new Error('a test: cannot start'); } return real.call(this, h); };
        try { Main.extensionManager.enableExtension(id); await T.until(() => tried, 9000); await T.wait(500); } finally { all.set_height = real; } return tried > 0; },
    'GNOME\'s bar is still there': async () => await T.until(own, 6000),
    'and its dock': () => !T.ext('ubuntu-dock@ubuntu.com') || T.until(() => T.ext('ubuntu-dock@ubuntu.com').state === 1, 8000),
    'and works after that': async () => { await off(); await T.wait(2500); Main.extensionManager.enableExtension(id);
        // Without a dock to wait for, GNOME itself sees the failure and leaves it off until the next login.
        if (T.ext(id).state === 3) { await T.wait(1500); return T.ext(id).state === 3 && own(); }
        return T.until(() => T.ext(id).state === 1 && T.bar._bars?.length > 0 && !layoutManager.panelBox.visible, 9000); },
});
