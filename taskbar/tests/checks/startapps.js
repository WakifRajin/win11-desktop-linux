// The lower part of Start: groups, grid and list; and the pinned apps folded in.
const {start, settings} = T.bar, bar = T.bar._bars[0], calc = 'org.gnome.Calculator.desktop';
await T.until(() => !Main.overview.visible);
const apps = start._apps, find = (root, test) => { for (const c of root.get_children()) { if (test(c)) return c; const f = find(c, test); if (f) return f; } return null; };
const named = (root, name) => find(root, c => c.accessible_name === name && c.reactive);
const show = async a => { a.grab_key_focus(); await T.wait(300); };
const t0 = GLib.get_monotonic_time(); start.open(); const ms = (GLib.get_monotonic_time() - t0) / 1000;
return await T.checks({
    'opens at once': () => ms < 400 || ms,
    'is all on screen': async () => { await T.wait(500); await T.shot('start-top'); const [x, y, w, h] = T.box(start.box); return x >= 0 && y >= 0 && x + w <= global.stage.width && y + h <= T.box(bar)[1] || [x, y, w, h]; },
    'at most two rows of pinned apps': () => { const n = start._pinnedGrid.get_children().filter(c => c.visible).length; return n <= start.columns * 2 || n; },
    'show all, show less': async () => { const all = start._pinnedGrid.get_children().length; if (all <= start.columns * 2) return !start._showAll.visible; await T.clickActor(start._showAll); const n = start._pinnedGrid.get_children().filter(c => c.visible).length; await T.clickActor(start._showAll); return n === all; },
    'groups hold every app once': () => { const g = apps.groups(), n = g.flatMap(([, a]) => a.map(x => x.get_id())); log(JSON.stringify(g.map(([k, a]) => [k, a.map(x => x.get_name())]))); return n.length === new Set(n).size && n.length === apps.apps().length; },
    'the wheel scrolls to them': async () => { if (start._homeScroll.vadjustment.upper <= start._homeScroll.vadjustment.page_size) return true; await T.move(...T.center(start._pinnedGrid)); await T.scroll(...T.center(start._pinnedGrid), 30); await T.wait(400); await T.shot('start-groups'); return start._homeScroll.vadjustment.value > 0; },
    'a big group opens': async () => { const more = find(apps.content, c => /^All \d+ apps of (Utilities|Games|System)/.test(c.accessible_name ?? '')); await show(more); await T.clickActor(more); await T.wait(400); await T.shot('start-group-open'); return apps.overlay.isOpen; },
    'Escape closes only the group': async () => { await T.key('Escape'); await T.wait(100); return !apps.overlay.isOpen && start.isOpen; },
    'its name opens it too, a click beside closes it': async () => { const name = find(apps.content, c => c.has_style_class_name?.('win11-group-name')); await show(name); await T.clickActor(name); await T.wait(300); const o = apps.overlay.isOpen; const [x, y] = T.box(apps.overlay.actor); await T.click(x + 8, y + 8); await T.wait(200); return o && !apps.overlay.isOpen && start.isOpen; },
    'typing in an open group searches': async () => { const name = find(apps.content, c => c.has_style_class_name?.('win11-group-name')); await show(name); await T.clickActor(name); await T.wait(200); await T.type('calc'); await T.wait(700); const ok = !apps.overlay.isOpen && start._page === start._search.actor; await T.shot('start-search'); await T.key('Escape'); start._showPage(start._home); return ok; },
    'the View menu changes to list': async () => { await show(apps._viewButton); await T.clickActor(apps._viewButton); await T.wait(300); await T.shot('start-view-menu'); const item = T.bar.subFlyouts; const menu = Main.uiGroup.get_children().filter(a => a.visible && a.style_class?.includes('win11-boxpointer') && a !== start.actor).map(a => a._delegate).at(-1); await T.clickActor(menu._getMenuItems()[2]); await T.wait(400); await T.shot('start-list'); return settings.get_string('start-view') === 'list' && start.isOpen; },
    'and to grid': async () => { settings.set_string('start-view', 'grid'); await T.wait(300); await show(named(apps.content, 'Calculator')); await T.shot('start-grid'); return !!named(apps.content, 'Calculator'); },
    'an app starts from there': async () => { await T.clickActor(named(apps.content, 'Calculator')); return T.until(() => T.app(calc).get_windows().length === 1, 6000); },
    'and it opens at the top again': async () => { settings.reset('start-view'); await T.clickActor(bar.startButton); await T.until(() => start.isOpen); await T.wait(200); const v = start._homeScroll.vadjustment.value; await T.key('Escape'); return v === 0 || v; },
});
