// Pictures of everything that opens, for looking at; WIN11_TEST_LIGHT picks the light theme.
const bar = T.bar._bars[0], {start, tray} = T.bar, {statusArea} = Main.panel;
const files = 'org.gnome.Nautilus.desktop', mode = GLib.getenv('WIN11_TEST_LIGHT') ? 'light' : 'dark';
await T.until(() => !Main.overview.visible);
T.bar.theme.interfaceSettings.set_string('color-scheme', mode === 'dark' ? 'prefer-dark' : 'default');
Gio.Subprocess.new(['notify-send', '-a', 'Downloads', 'Download finished', 'ubuntu.iso was saved to Downloads.'], Gio.SubprocessFlags.NONE);
await T.openApp(files, 2);
await T.openApp('org.gnome.Calculator.desktop');
const {width: W, height: H} = global.stage;
const shot = (name, x, y, w, h) => T.shot(`${mode}-${name}`, [x, y, w, h].map(Math.round));
const away = async () => {
    await T.key('Escape');
    await T.key('Escape');
    await T.move(W * 0.3, H * 0.1);
    await T.wait(400);
};
await away();
await T.clickActor(bar.startButton); await T.wait(500);
await T.shot(`${mode}-start`);
await away();
await T.clickActor(T.button(files)); await T.wait(400);
await shot('preview', W * 0.15, H * 0.7, W * 0.5, H * 0.3);
await away();
await T.clickActor(T.button(files), 3); await T.wait(400);
await shot('jumplist', W * 0.2, H * 0.4, W * 0.35, H * 0.6);
await away();
await T.clickActor(bar.startButton, 3); await T.wait(400);
await shot('winx', W * 0.1, H * 0.2, W * 0.35, H * 0.8);
await away();
await T.clickActor(tray._chevron); await T.wait(400);
await shot('overflow', W * 0.65, H * 0.5, W * 0.35, H * 0.5);
await away();
await T.clickActor(statusArea.quickSettings); await T.wait(500);
await shot('quick', W * 0.65, H * 0.2, W * 0.35, H * 0.8);
await away();
await T.clickActor(statusArea.dateMenu); await T.wait(500);
await shot('calendar', W * 0.65, 0, W * 0.35, H);
await away();
if (statusArea.vitalsMenu) {
    await T.clickActor(statusArea.vitalsMenu); await T.wait(500);
    await shot('vitals', 0, H * 0.3, W * 0.35, H * 0.7);
}
await away();
await T.move(...T.center(bar.apps.buttons.at(-1))); await T.wait(900);
await shot('bar', 0, H - 110, W, 110);
return 'done';
