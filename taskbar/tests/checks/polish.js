// Small things that make it feel finished.
const {start} = T.bar, bar = T.bar._bars[0], date = Main.panel.statusArea.dateMenu, tip = T.bar.tooltips._label;
await T.until(() => !Main.overview.visible); await T.wait(2500);
const above = (a, b) => { const all = Main.uiGroup.get_children(); return all.indexOf(a) > all.indexOf(b); };
return await T.checks({
    'Start is ready before it is opened': async () => { const ok = await T.until(() => !start._prepareId && !start._pinnedStale && start._apps._stale === false); start.open(); return ok; },
    'Start rises from behind the taskbar': async () => { const ok = above(bar, start.actor); start.close(); await T.wait(300); return ok; },
    'so does the calendar': async () => { date.menu.open(); const ok = above(bar, date.menu.actor); await T.wait(400); return ok; },
    '"No Notifications" only without any': () => { const m = date._messageList, any = m._sectionList ? m._sectionList.get_children().some(s => !s.empty && s.visible) : !m._messageView.empty; date.menu.close(); return m._placeholder.visible !== any; },
    'no tooltip when a menu closes over a resting pointer': async () => { await T.clickActor(bar.startButton); await T.until(() => start.isOpen); await T.key('Escape'); await T.wait(900); return !start.isOpen && !tip.visible; },
    'but one after moving': async () => { await T.move(300, 200); const [x, y] = T.center(bar.startButton); await T.move(x, y); await T.wait(900); return tip.visible; },
    'it goes when the pointer leaves': async () => { await T.move(300, 200); await T.wait(200); return !tip.visible; },
    'a window preview is in the middle over its button': async () => { await T.openApp('org.gnome.TextEditor.desktop'); await T.wait(600); const b = T.button('org.gnome.TextEditor.desktop'); await T.move(...T.center(b)); await T.until(() => bar.preview.visible); await T.wait(400);
        const [x, , w] = T.box(bar.preview.actor), [bx, , bw] = T.box(b); return Math.abs(x + w / 2 - bx - bw / 2) <= 2 || [x, w, bx, bw]; },
    'its edges and the gap below keep it open': async () => { const [x, y, w] = T.box(bar.preview.actor); for (const [px, py] of [[x + w / 2, y + 3], [x + 4, y + 30], [x + w / 2, bar.y - 5]]) { await T.move(px, py); await T.wait(500); if (!bar.preview.visible) return [px, py]; } await T.click(x + 2, y + 3); await T.wait(500); return bar.preview.visible; },
    'and it goes when the pointer leaves': async () => { const [x, y] = T.box(bar.preview.actor); await T.move(x, y - 120); return T.until(() => !bar.preview.visible); },
});
