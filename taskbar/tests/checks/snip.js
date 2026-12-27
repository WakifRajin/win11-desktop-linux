// The bar for screenshots comes up on the display with the pointer (run with -m 2).
const out = {}, ui = Main.screenshotUI, {monitors, primaryIndex} = Main.layoutManager, check = (name, ok) => (out[name] = ok === true || ok || false);
const where = a => { const [x, y] = a.get_transformed_position(), [w, h] = a.get_transformed_size(); return monitors.findIndex(m => x >= m.x && y >= m.y && x + w <= m.x + m.width && y + h <= m.y + m.height); };
const area = () => { const [x, y, w, h] = ui._areaSelector.getGeometry(); return monitors.findIndex(m => x >= m.x && y >= m.y && x + w <= m.x + m.width && y + h <= m.y + m.height); };
check('two displays', monitors.length === 2);
for (const i of [1, 0, 1]) {
    const m = monitors[i];
    await T.move(m.x + 500, m.y + 400);
    ui.open();
    await T.until(() => ui.visible && ui.opacity === 255, 5000);
    await T.wait(500);
    const got = [where(ui._panel), where(ui._closeButton), area(), ui._screenSelectors.findIndex(s => s.checked)];
    check(`all of it on display ${i}, ${Object.keys(out).length}`, got.every(n => n === i) || got);
    if (i)
        await T.shot('snip', [0, 0, monitors[0].width + monitors[1].width, monitors[0].height]);
    ui.close(true);
    await T.wait(300);
}
T.bar.snip.destroy();
await T.move(monitors[1].x + 500, monitors[1].y + 400);
ui.open();
await T.until(() => ui.visible && ui.opacity === 255, 5000);
await T.wait(400);
check('as GNOME has it when switched off', where(ui._panel) === primaryIndex || where(ui._panel));
ui.close(true);
return out;
