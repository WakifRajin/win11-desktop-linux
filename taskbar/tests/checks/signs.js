// The signs for a recording and a shared screen fit in with the rest of the taskbar.
const look = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'}), out = {};
await T.until(() => !Main.overview.visible);
const bar = T.bar._bars[0], area = Main.panel.statusArea;
const signs = {recording: area.screenRecording, sharing: area.screenSharing};
if (!signs.recording || !signs.sharing)
    return {'no such signs here': true};
const icons = sign => sign._box.get_children().filter(c => c instanceof St.Icon);
signs.recording._label.text = '12:34';
Object.values(signs).forEach(s => s.show());
for (const theme of ['dark', 'light']) {
    look.set_string('color-scheme', theme === 'dark' ? 'prefer-dark' : 'prefer-light');
    await T.move(300, 300);
    await T.wait(700);
    const boxes = Object.values(signs).map(s => T.box(s)), [cx, cy, cw, ch] = T.box(area.quickSettings), {monitor} = bar;
    const left = Math.min(...boxes.map(b => b[0])) - 60;
    await T.shot(`signs-${theme}`, [left, monitor.y + monitor.height - 60, monitor.x + monitor.width - left, 60]);
    for (const [name, sign] of Object.entries(signs)) {
        const [x, y, w, h] = T.box(sign);
        out[`${theme} ${name}: as high and as low as its neighbour`] = Math.abs(y - cy) <= 1 && Math.abs(h - ch) <= 1 || [y, h, cy, ch].join();
        out[`${theme} ${name}: no wider than it needs`] = w < 90 && w > 24 || w;
        out[`${theme} ${name}: small icons in the middle`] = icons(sign).every(i => {
            const [, iy, iw, ih] = T.box(i);
            return iw >= 16 && Math.abs(iy + ih / 2 - y - h / 2) <= 1 && iw <= 17 * St.ThemeContext.get_for_stage(global.stage).scale_factor;
        }) || icons(sign).map(i => T.box(i).join() + ' ' + i.icon_size).join(' / ');
        const at = T.center(sign);
        await T.move(at[0] - 2, at[1]);
        await T.move(...at);
        await T.wait(300);
        out[`${theme} ${name}: lights up under the pointer`] = sign.hover && sign.get_theme_node().get_background_color().alpha > 0;
        await T.shot(`signs-${theme}-${name}`, [left, monitor.y + monitor.height - 60, monitor.x + monitor.width - left, 60]);
    }
}
await T.move(300, 300);
// Still ends what it stands for.
let stopped = 0;
const handle = {stop: () => stopped++};
signs.sharing._handles.add(handle);
await T.clickActor(signs.sharing);
await T.wait(200);
out['a click ends the sharing'] = stopped > 0;
signs.sharing._handles.delete(handle);
const {screenshotUI} = Main, stop = screenshotUI.stopScreencast;
let ended = 0;
screenshotUI.stopScreencast = () => ended++;
await T.clickActor(signs.recording);
await T.wait(200);
out['a click ends the recording'] = ended > 0;
delete screenshotUI.stopScreencast;
if (screenshotUI.stopScreencast !== stop)
    screenshotUI.stopScreencast = stop;
// Back to GNOME as they were.
bar.tray?._undress();
if (bar.tray)
    out["GNOME's own icons come back"] = icons(signs.sharing).map(i => i.icon_name).join() === 'screen-shared-symbolic,screencast-stop-symbolic' || icons(signs.sharing).map(i => i.icon_name).join();
Object.values(signs).forEach(s => s.hide());
return out;
