const bar = T.bar._bars[0], {tray} = T.bar, {statusArea} = Main.panel, monitor = Main.layoutManager.primaryMonitor;
const {quickSettings, dateMenu} = statusArea;
const onScreen = menu => {
    const [x, y, w, h] = T.box(menu._boxPointer.bin);
    const limit = menu.sourceActor && tray.isHidden(menu.sourceActor) ? T.box(tray._overflow.box)[1] : T.box(bar)[1] + 2;
    return x >= monitor.x && x + w <= monitor.x + monitor.width && y >= monitor.y && y + h <= limit || [x, y, w, h, limit];
};
const opens = async indicator => {
    await T.clickActor(indicator);
    if (!await T.until(() => indicator.menu.isOpen, 1500))
        return 'did not open';
    await T.wait(350);
    const where = onScreen(indicator.menu);
    await T.key('Escape');
    return await T.until(() => !indicator.menu.isOpen, 1500) ? where : 'did not close';
};
await T.until(() => !Main.overview.visible);
await T.wait(500);
const list = {
    'only Activities stays behind': async () => {
        const left = () => Object.keys(statusArea).filter(r => statusArea[r].container && !tray._items.has(r) && r !== 'activities' && r !== 'appMenu');
        return await T.until(() => left().length === 0) || left();
    },
    'quick settings open above the bar': () => opens(quickSettings),
    'calendar opens above the bar': () => opens(dateMenu),
    'clock shows time and date': () => /\d+:\d\d/.test(tray._clock._time.text) && /\d+\/\d+\/\d+/.test(tray._clock._date.text) || [tray._clock._time.text, tray._clock._date.text],
    'chevron opens the hidden icons': async () => {
        if (!tray._hidden().length)     // nothing to open, as on a new system
            return !tray._chevron.visible || 'an arrow for nothing';
        await T.clickActor(tray._chevron);
        const open = await T.until(() => tray._overflow.isOpen);
        const [x, y, w, h] = T.box(tray._overflow.box);
        return open && x >= 0 && x + w <= monitor.x + monitor.width && y + h <= T.box(bar)[1] && tray._hidden().length > 0 || [open, x, y, w, h];
    },
};
for (const role of Object.keys(statusArea)) {
    const indicator = statusArea[role];
    if (['quickSettings', 'dateMenu', 'activities', 'appMenu'].includes(role) || !indicator.container || !indicator.visible || !tray._items.has(role))
        continue;
    list[`${role}: its menu opens`] = async () => {
        if (!indicator.menu || indicator.menu.isEmpty?.() && !indicator.menu.box?.get_children().length)
            return 'has no menu';
        if (!indicator.mapped && !tray._overflow.isOpen)
            await T.clickActor(tray._chevron);
        await T.until(() => indicator.mapped, 1000);
        return opens(indicator);
    };
}
Object.assign(list, {
    'hidden icons close again': async () => {
        await T.click(monitor.x + 300, monitor.y + 300);
        return T.until(() => !tray._overflow.isOpen);
    },
    'calendar to quick settings in one click': async () => {
        await T.clickActor(dateMenu);
        await T.until(() => dateMenu.menu.isOpen);
        await T.clickActor(quickSettings);
        const ok = await T.until(() => quickSettings.menu.isOpen && !dateMenu.menu.isOpen);
        await T.clickActor(quickSettings);
        return ok && await T.until(() => !quickSettings.menu.isOpen) || [ok, quickSettings.menu.isOpen];
    },
    'a notification pops up bottom right': async () => {
        Gio.Subprocess.new(['notify-send', 'Build finished', 'The taskbar test sent this.'], Gio.SubprocessFlags.NONE);
        await T.until(() => Main.messageTray._banner, 3000);
        await T.wait(500);
        const [x, y, w, h] = T.box(Main.messageTray._bannerBin.get_first_child());
        return x + w > monitor.x + monitor.width * 0.9 && y + h <= T.box(bar)[1] && y > monitor.y + monitor.height / 2 || [x, y, w, h];
    },
    'the bell shows it is unread': async () => {
        await T.until(() => !Main.messageTray._banner, 9000);
        return await T.until(() => tray._clock._bell.has_style_class_name('unread')) || dateMenu._indicator.visible;
    },
    'it is listed above the calendar': async () => {
        await T.clickActor(dateMenu);
        await T.wait(400);
        const list = T.box(dateMenu._messageList), cal = T.box(dateMenu._calendar);
        const ok = list[1] < cal[1] && !dateMenu._messageList._placeholder.visible;
        await T.key('Escape');
        return ok || [list, cal];
    },
    'keyboard shortcuts still open the menus': async () => {
        await T.key('Super_L', 'v');
        const a = await T.until(() => dateMenu.menu.isOpen, 1500);
        await T.key('Super_L', 'v');
        await T.until(() => !dateMenu.menu.isOpen, 1500);
        await T.key('Super_L', 'a');
        const b = await T.until(() => quickSettings.menu.isOpen, 1500);
        await T.key('Super_L', 'a');
        return a && b && await T.until(() => !quickSettings.menu.isOpen, 1500) || [a, b];
    },
    'everything is closed again': async () => {
        await T.wait(500);
        return Main.modalCount === 0 || Main.modalCount;
    },
});
return T.checks(list);
