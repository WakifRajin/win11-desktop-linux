// The calendar flyout with and without notifications: nothing on top of anything else.
const uuid = 'win11-taskbar@azwad.local', {dateMenu} = Main.panel.statusArea, list = dateMenu._messageList, scale = T.bar._bars[0].height / 48;
const St = (await import('gi://St')).default;
const label = GLib.getenv('WIN11_TEST_LIGHT') ? 'light' : 'dark';
const {interfaceSettings} = T.bar.theme, {menu} = dateMenu;
interfaceSettings.set_string('color-scheme', label === 'light' ? 'default' : 'prefer-dark');
await T.until(() => !Main.overview.visible);
await T.wait(1500);
const clear = async () => { Main.messageTray.getSources().forEach(s => s.destroy()); await T.wait(400); };
const open = async () => { await T.clickActor(dateMenu); await T.until(() => dateMenu.menu.isOpen); await T.wait(600); };
const close = async () => { await T.key('Escape'); await T.until(() => !dateMenu.menu.isOpen); await T.wait(300); };
const column = dateMenu._calendar.get_parent(), todayButton = () => dateMenu._calendar._buttons.find(b => b.has_style_class_name('calendar-today'));
const find = (actor, name) => actor.has_style_class_name?.(name) ? actor : actor.get_children().map(c => find(c, name)).find(Boolean);
const middle = actor => { const [x, , w] = T.box(actor); return x + w / 2; };
// Every text and switch in the flyout that is on screen, and which of them overlap.
// Since GNOME 48 the notifications of one program are a pile, so that counts as one. Since 49 Do Not Disturb is elsewhere.
const pieces = (actor, found = []) => {
    if (!actor.mapped)
        return found;
    if (list._messageView && actor.get_parent() === list._messageView || (actor instanceof St.Label ? actor.text : list._dndButton && actor === list._dndButton || actor === list._clearButton))
        found.push(actor);
    else
        actor.get_children().forEach(c => pieces(c, found));
    return found;
};
const overlaps = () => {
    const all = pieces(dateMenu.menu.box).map(a => [a.text ?? `${a.style_class ?? a}`, T.box(a)]), bad = [];
    all.forEach(([n, [x, y, w, h]], i) => all.slice(i + 1).forEach(([m, [x2, y2, w2, h2]]) => {
        if (x < x2 + w2 - 1 && x2 < x + w - 1 && y < y2 + h2 - 1 && y2 < y + h - 1)
            bad.push(`${n} / ${m}`);
    }));
    return bad;
};
const inside = () => {
    const [x, y, w, h] = T.box(dateMenu.menu.box), [, by] = T.box(T.bar._bars[0]);
    return y >= 0 && y + h <= by && x + w <= global.stage.width;
};
const good = () => overlaps().length === 0 && inside() || [overlaps(), T.box(dateMenu.menu.box)];
return T.checks({
    'without notifications nothing overlaps': async () => {
        await clear();
        await open();
        await T.shot(`calendar-empty-${label}`);
        return list._placeholder.mapped && good();
    },
    'its text is centred': () => {
        const {_label} = list._placeholder, at = middle(dateMenu.menu.box);
        return Math.abs(middle(_label) - at) <= 2 * scale || [middle(_label), at];
    },
    'neither kept as a picture by GNOME, nor blurred by Blur my Shell': () => {
        const blur = Main.extensionManager.lookup('blur-my-shell@aunetx')?.stateObj?._popup;
        return [dateMenu, Main.panel.statusArea.quickSettings].every(({menu}) => menu._boxPointer.offscreen_redirect === 1 && !blur?.surfaces?.has(menu.box));
    },
    'two panels of one width, notifications above': () => {
        const [x, y, w, h] = T.box(list), [x2, y2, w2] = T.box(column), gap = (y2 - y - h) / scale;
        return Math.abs(x - x2) < 2 && Math.abs(w - w2) < 2 && gap > 8 && gap < 16 || [T.box(list), T.box(column)];
    },
    'the date, the month and its arrows are where Windows has them': () => {
        const {_monthLabel: month, _backButton: up, _forwardButton: down} = dateMenu._calendar, day = dateMenu._date._dayLabel;
        const now = GLib.DateTime.new_now_local();
        return day.text === now.format('%A, %B %-d') && Math.abs(T.box(month)[0] + 6 * scale - T.box(day)[0]) < 3 * scale && T.box(month)[0] < T.box(up)[0] && T.box(up)[0] < T.box(down)[0] ||
            [day.text, T.box(day), T.box(month), T.box(up), T.box(down)];
    },
    'today has the accent colour, also after a change': async () => {
        const s = T.bar.settings, seen = () => todayButton().get_theme_node().get_background_color().to_string().slice(0, 7), was = [seen(), T.bar.accent[label]];
        s.set_string('accent-color', '#b146c2');
        s.set_boolean('accent-everywhere', true);
        await T.wait(600);
        const now = [seen(), T.bar.accent[label]];
        await T.shot(`calendar-accent-${label}`);
        s.reset('accent-everywhere');
        s.reset('accent-color');
        await T.wait(400);
        return was[0] === was[1] && now[0] === now[1] && was[0] !== now[0] || [was, now];
    },
    'the arrow folds it, and back': async () => {
        const fold = find(column, 'win11-fold'), [, , , high] = T.box(column);
        await T.clickActor(fold);
        await T.wait(400);
        const [, , , low] = T.box(column), hidden = !dateMenu._calendar.visible;
        await T.clickActor(fold);
        await T.wait(400);
        return hidden && low < 70 * scale && T.box(column)[3] === high || [hidden, high, low, T.box(column)[3]];
    },
    'the bell is do not disturb': async () => {
        if (!list._dndButton)
            return true;
        const s = new Gio.Settings({schema_id: 'org.gnome.desktop.notifications'});
        await T.clickActor(list._dndButton);
        const off = await T.until(() => !s.get_boolean('show-banners'), 2000);
        await T.clickActor(list._dndButton);
        return off && await T.until(() => s.get_boolean('show-banners'), 2000);
    },
    'Focus starts and ends a session': async () => {
        const go = find(column, 'win11-focus-go'), s = new Gio.Settings({schema_id: 'org.gnome.desktop.notifications'});
        const length = find(column, 'win11-focus-length');
        if (!go)
            return 'no Focus';
        await T.clickActor(go);
        const on = await T.until(() => !s.get_boolean('show-banners') && /left/.test(length.text), 6000) || length.text;
        await T.shot(`calendar-focus-${label}`);
        await T.clickActor(go);
        const off = await T.until(() => s.get_boolean('show-banners') && /30 mins/.test(length.text), 6000) || length.text;
        return on === true && off === true || [on, off];
    },
    'the days are centred': () => {
        const at = dateMenu._calendar.get_children().filter(c => c.has_style_class_name('calendar-day-heading')).map(c => T.box(c));
        const left = Math.min(...at.map(b => b[0])), right = Math.max(...at.map(b => b[0] + b[2]));
        return Math.abs((left + right) / 2 - middle(dateMenu.menu.box)) <= 2 * scale || [left, right, T.box(dateMenu.menu.box)];
    },
    'with larger text neither': async () => {
        const labels = [list._placeholder._label, ...list._dndButton ? [list._dndButton.get_parent().get_first_child()] : []];
        const small = labels.map(l => T.box(l)[3]);
        labels.forEach(l => (l.style = 'font-size: 24px;'));
        await T.wait(600);
        const larger = labels.every((l, i) => T.box(l)[3] > small[i] * 1.4), result = larger ? good() : 'the text did not grow';
        await T.shot(`calendar-large-${label}`);
        labels.forEach(l => (l.style = null));
        await close();
        return result;
    },
    'with one notification neither': async () => {
        Main.notify('Hello', 'One notification');
        await T.wait(400);
        await open();
        const result = !list._placeholder.mapped && good();
        await T.shot(`calendar-one-${label}`);
        await close();
        return result;
    },
    'with many neither': async () => {
        for (let i = 0; i < 9; i++)
            Main.notify(`Number ${i}`, 'One of many');
        await T.wait(400);
        await open();
        const [, y, , h] = T.box(list._scrollView), [, dy, , dh] = T.box(list._clearButton);
        const result = inside() && dy + dh <= y + 1 && y + h <= T.box(column)[1] || [T.box(dateMenu.menu.box), y, h, dy, T.box(column)];
        await T.shot(`calendar-many-${label}`);
        await close();
        return result;
    },
    'one that goes away just as it opens does no harm': async () => {
        for (let i = 0; i < 6; i++) {
            Main.messageTray.getSources().forEach(s => s.destroy());
            for (let n = 0; n < 8; n++)
                Main.notify(`Number ${n}`, 'One of many');
            await T.wait(150);
            menu.open();
            Main.messageTray.getSources()[0].notifications[0].destroy();
            await T.wait(500);
            menu.close();
            await T.wait(350);
        }
        for (let n = 0; n < 4; n++)
            Main.notify(`Number ${n}`, 'One of many');
        return !menu.isOpen;
    },
    'cleared while open, the empty text comes back': async () => {
        await open();
        await T.clickActor(list._clearButton);
        const ok = await T.until(() => list._placeholder.mapped);
        await T.wait(600);
        const result = ok && good();
        await close();
        return result;
    },
    'locking puts it back where GNOME has it': async () => {
        Main.sessionMode.pushMode('unlock-dialog');
        await T.until(() => T.ext(uuid).state !== 1);
        await T.wait(300);
        const {_placeholder} = list, at = _placeholder.get_parent() === list && list.get_first_child() === _placeholder;
        Main.sessionMode.popMode('unlock-dialog');
        await T.until(() => T.ext(uuid).state === 1 && T.bar._bars?.length, 8000);
        await T.wait(800);
        await open();
        const result = at && good();
        await close();
        return result;
    },
});
