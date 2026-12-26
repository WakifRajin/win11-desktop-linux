// Alt+Tab, Task View and the desktops.
const files = 'org.gnome.Nautilus.desktop', calc = 'org.gnome.Calculator.desktop', manager = global.workspace_manager;
await T.until(() => !Main.overview.visible);
await T.openApp(files, 1); await T.openApp(files, 2); await T.openApp(calc); await T.openApp('org.gnome.TextEditor.desktop');
const {taskView} = T.bar.switching, focus = () => global.display.focus_window;
const seat = Clutter.get_default_backend().get_default_seat(), k = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE), t = () => GLib.get_monotonic_time();
const hold = (key, down) => k.notify_keyval(t(), Clutter[`KEY_${key}`], down ? Clutter.KeyState.PRESSED : Clutter.KeyState.RELEASED);
const popup = () => Main.uiGroup.get_children().find(c => c._switcherList);
const click = async (a, b = 1) => { await T.clickActor(a, b); await T.wait(250); };
return await T.checks({
    'a quick Alt+Tab goes to the last window': async () => { const was = focus(); hold('Alt_L', true); await T.key('Tab'); hold('Alt_L', false); await T.wait(300); const now = focus(); hold('Alt_L', true); await T.key('Tab'); hold('Alt_L', false); await T.wait(300); return now !== was && focus() === was; },
    'held: a picture of every window': async () => { hold('Alt_L', true); await T.key('Tab'); await T.wait(300); await T.shot('alttab'); return popup()?._switcherList.cards.length === 4 || popup()?._switcherList.cards.length; },
    'arrows and Shift': async () => { const p = popup(), i = p._selectedIndex; await T.key('Right'); const r = p._selectedIndex; await T.key('Shift_L', 'Tab'); return r === i + 1 && p._selectedIndex === i || [i, r, p._selectedIndex]; },
    'Delete closes a window': async () => { const p = popup(); const gone = p._items[p._selectedIndex].window; await T.key('Delete'); await T.until(() => p._items.length === 3, 2000); return p._items.length === 3 && !p._items.some(x => x.window === gone); },
    'Escape changes nothing': async () => { const was = focus(); await T.key('Escape'); hold('Alt_L', false); await T.wait(300); return !popup() && (focus() === was || !was); },
    'Super+Tab opens Task View': async () => { await T.key('Super_L', 'Tab'); await T.wait(100); await T.shot('taskview-flying'); await T.wait(400); await T.shot('taskview'); return taskView.isOpen && taskView.views[0].cards.length === 3 || taskView.views[0]?.cards.length; },
    'one desktop so far': () => manager.n_workspaces === 1 || manager.n_workspaces,
    'New desktop': async () => { await click(taskView.views[0].tiles.at(-1)); return manager.n_workspaces === 2 && taskView.isOpen; },
    'dragging a window to it': async () => { const v = taskView.views[0], card = v.cards[0], w = card.item.window, [x, y] = T.center(card.picture), [p, q] = T.center(v.tiles[1]); await T.drag(x, y, p, q); await T.wait(400); await T.shot('taskview-dropped'); return w.get_workspace().index() === 1 || w.get_workspace().index(); },
    'resting on it shows its windows': async () => { const v = taskView.views[0]; await T.move(...T.center(v.tiles[1])); await T.wait(700); await T.shot('taskview-peek'); return v.cards.length === 1 && manager.get_active_workspace_index() === 0 || v.cards.length; },
    'renaming it': async () => { const v = taskView.views[0]; v.tiles[1].rename(); await T.wait(200); await T.type('Work'); await T.key('Return'); await T.wait(300); await T.shot('taskview-named'); return v.tiles[1].accessible_name === 'Work' || v.tiles[1]._label.text; },
    'a window menu': async () => { await T.move(300, 30); await T.wait(300); taskView.refresh(); await T.wait(300); await click(taskView.views[0].cards[0], 3); await T.wait(300); await T.shot('taskview-menu'); await T.key('Escape'); await T.wait(200); return taskView.isOpen; },
    'clicking a window opens it': async () => { const c = taskView.views[0].cards.at(-1), w = c.item.window; await click(c); await T.wait(200); return !taskView.isOpen && focus() === w; },
    'Ctrl+Super+Right and Left': async () => { await T.key('Control_L', 'Super_L', 'Right'); await T.wait(400); const i = manager.get_active_workspace_index(); await T.key('Control_L', 'Super_L', 'Left'); await T.wait(400); return i === 1 && manager.get_active_workspace_index() === 0 || i; },
    'Ctrl+Super+D and F4': async () => { await T.key('Control_L', 'Super_L', 'd'); await T.wait(400); const n = manager.n_workspaces, i = manager.get_active_workspace_index(); await T.key('Control_L', 'Super_L', 'F4'); await T.wait(400); return n === 3 && i === 2 && manager.n_workspaces === 2 || [n, i, manager.n_workspaces]; },
    'the button opens, keys choose': async () => { await click(T.bar._bars[0].taskViewButton); await T.key('Right'); await T.wait(150); await T.shot('taskview-keys'); await T.key('Return'); await T.wait(300); return !taskView.isOpen; },
    'the button closes it again': async () => { await click(T.bar._bars[0].taskViewButton); const o = taskView.isOpen; await click(T.bar._bars[0].taskViewButton); return o && !taskView.isOpen; },
    'closing a desktop keeps its windows': async () => { await click(T.bar._bars[0].taskViewButton); taskView.removeDesktop(manager.get_workspace_by_index(1)); await T.wait(400); const n = taskView.views[0].cards.length; await T.key('Escape'); return manager.n_workspaces === 1 && n === 3 || [manager.n_workspaces, n]; },
    'Start opens over it': async () => { await click(T.bar._bars[0].taskViewButton); await T.key('Super_L'); await T.wait(400); const r = T.bar.start.isOpen; await T.key('Escape'); taskView.close(); return r; },
});
