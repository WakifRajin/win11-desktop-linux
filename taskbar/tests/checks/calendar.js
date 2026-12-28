// The calendar flyout with and without notifications: nothing on top of anything else.
const uuid = 'win11-taskbar@azwad.local', {dateMenu} = Main.panel.statusArea, list = dateMenu._messageList, scale = T.bar._bars[0].height / 48;
const St = (await import('gi://St')).default;
const label = GLib.getenv('WIN11_TEST_LIGHT') ? 'light' : 'dark';
const {interfaceSettings} = T.bar.theme;
if (label === 'light')
    interfaceSettings.set_string('color-scheme', 'default');
await T.until(() => !Main.overview.visible);
await T.wait(1500);
const clear = async () => { Main.messageTray.getSources().forEach(s => s.destroy()); await T.wait(400); };
const open = async () => { await T.clickActor(dateMenu); await T.until(() => dateMenu.menu.isOpen); await T.wait(600); };
const close = async () => { await T.key('Escape'); await T.until(() => !dateMenu.menu.isOpen); await T.wait(300); };
const middle = actor => { const [x, , w] = T.box(actor); return x + w / 2; };
// Every text and switch in the flyout that is on screen, and which of them overlap.
// Since GNOME 48 the notifications of one program are a pile, so that counts as one. Since 49 Do Not Disturb is elsewhere.
const pieces = (actor, found = []) => {
    if (!actor.mapped)
        return found;
    if (list._messageView && actor.get_parent() === list._messageView || (actor instanceof St.Label ? actor.text : list._dndButton && actor === list._dndButton || actor === list._clearButton || actor === list._placeholder._icon))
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
    'its text and bell are centred': () => {
        const {_label, _icon} = list._placeholder, at = middle(dateMenu.menu.box);
        return Math.abs(middle(_label) - at) <= 2 * scale && Math.abs(middle(_icon) - at) <= 2 * scale || [middle(_label), middle(_icon), at];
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
        const [, y, , h] = T.box(list._scrollView), [, dy] = T.box(list._dndButton ?? list._clearButton);
        const result = inside() && y + h <= dy + 1 || [T.box(dateMenu.menu.box), y + h, dy];
        await T.shot(`calendar-many-${label}`);
        await close();
        return result;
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
