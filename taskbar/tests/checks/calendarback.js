// The calendar has its days, whatever switched the taskbar off and on again: the lock screen does so every time.
await T.until(() => !Main.overview.visible); await T.wait(500);      // faster than in a few seconds GNOME itself loses count
const menu = Main.panel.statusArea.dateMenu, c = menu._calendar, manager = Main.extensionManager, uuid = 'win11-taskbar@azwad.local';
const days = () => c.get_children().filter(x => x.has_style_class_name?.('calendar-day')).map(b => b.label);
const heads = () => c.get_children().filter(x => x.has_style_class_name?.('calendar-day-heading')).map(x => x.text);
const look = async name => { menu.menu.open(); await T.wait(600); await T.shot(name); const r = [days(), heads(), c._buttons.every(b => b.get_parent() === c)]; menu.menu.close(); await T.wait(300); return r; };
const whole = ([d, h, own]) => d.length === 42 && h.length === 7 && own;
return T.checks({
    'as in Windows': async () => { const r = await look('calendar-on'); return whole(r) && r[0].includes('1') && !r[0].includes('01') && r[1].every(x => x.length === 2) || r; },
    'off for a moment and on: still there': async () => { manager.disableExtension(uuid); await T.wait(4000); manager.enableExtension(uuid); await T.until(() => T.bar?.settings && heads()[0]?.length === 2, 15000); await T.wait(500); const r = await look('calendar-again'); return whole(r) && r[0].includes('1') && !r[0].includes('01') || r; },
    'off: GNOME’s own again': async () => { manager.disableExtension(uuid); await T.wait(800); const r = await look('calendar-off'); return whole(r) && r[0].includes('01') && r[1].every(x => x.length === 1) || r; },
});
