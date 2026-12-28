// Only ever loaded by tests/shell.sh inside its private, off-screen GNOME Shell.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const wait = ms => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
    resolve();
    return GLib.SOURCE_REMOVE;
}));

export default class TestDriver {
    enable() {
        if (!GLib.getenv('WIN11_TASKBAR_TEST'))
            return;
        global.context.unsafe_mode = true;
        if (globalThis.T)
            return;
        const seat = (Clutter.get_default_backend?.() ?? global.stage.get_context().get_backend()).get_default_seat();
        const pointer = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        const keyboard = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        const now = () => GLib.get_monotonic_time();
        const T = {
            Main, wait, seat, lastError: null,
            // Since GNOME 49 without saying in which direction.
            maximized: w => (w.maximized_horizontally ? 1 : 0) | (w.maximized_vertically ? 2 : 0),
            maximize: w => (w.get_maximized ? w.maximize(3) : w.maximize()),
            unmaximize: w => (w.get_maximized ? w.unmaximize(3) : w.unmaximize()),
            async move(x, y) {
                // An actor that was just made has no place yet. A pointer sent there is on no
                // monitor, and then Mutter crashes when it places the next window.
                if (!Number.isFinite(x) || !Number.isFinite(y))
                    throw new Error('The pointer was sent nowhere: wait for T.placed(actor) first');
                pointer.notify_absolute_motion(now(), x, y);
                await wait(60);
            },
            async click(x, y, button = 1) {
                await T.move(x - 3, y - 3);
                await T.move(x, y);
                pointer.notify_button(now(), button, Clutter.ButtonState.PRESSED);
                await wait(40);
                pointer.notify_button(now(), button, Clutter.ButtonState.RELEASED);
                await wait(350);
            },
            async double(x, y) {
                await T.move(x, y);
                for (let i = 0; i < 2; i++) {
                    pointer.notify_button(now(), 1, Clutter.ButtonState.PRESSED);
                    await wait(40);
                    pointer.notify_button(now(), 1, Clutter.ButtonState.RELEASED);
                    await wait(60);
                }
                await wait(400);
            },
            async drag(x1, y1, x2, y2) {
                await T.move(x1, y1);
                pointer.notify_button(now(), 1, Clutter.ButtonState.PRESSED);
                await wait(60);
                for (let i = 1; i <= 12; i++)
                    await T.move(x1 + (x2 - x1) * i / 12, y1 + (y2 - y1) * i / 12);
                await wait(200);
                pointer.notify_button(now(), 1, Clutter.ButtonState.RELEASED);
                await wait(500);
            },
            async scroll(x, y, steps) {
                await T.move(x, y);
                for (let i = 0; i < Math.abs(steps); i++) {
                    pointer.notify_discrete_scroll(now(), steps > 0 ? Clutter.ScrollDirection.DOWN : Clutter.ScrollDirection.UP,
                        Clutter.ScrollSource.WHEEL);
                    await wait(20);
                }
                await wait(400);
            },
            // Two fingers on a touchpad: one movement for each [dx, dy], and then they are lifted.
            async swipe(moves, gap = 8) {
                for (const [dx, dy] of moves) {
                    pointer.notify_scroll_continuous(now(), dx, dy, Clutter.ScrollSource.FINGER, Clutter.ScrollFinishFlags.NONE);
                    await wait(gap);
                }
                pointer.notify_scroll_continuous(now(), 0, 0, Clutter.ScrollSource.FINGER,
                    Clutter.ScrollFinishFlags.HORIZONTAL | Clutter.ScrollFinishFlags.VERTICAL);
            },
            async key(...syms) {
                for (const s of syms)
                    keyboard.notify_keyval(now(), Clutter[`KEY_${s}`], Clutter.KeyState.PRESSED);
                await wait(40);
                for (const s of syms.reverse())
                    keyboard.notify_keyval(now(), Clutter[`KEY_${s}`], Clutter.KeyState.RELEASED);
                await wait(250);
            },
            async type(text) {
                for (const c of text) {
                    const k = Clutter.unicode_to_keysym(c.codePointAt(0));
                    keyboard.notify_keyval(now(), k, Clutter.KeyState.PRESSED);
                    keyboard.notify_keyval(now(), k, Clutter.KeyState.RELEASED);
                    await wait(25);
                }
                await wait(300);
            },
            placed(actor) {
                return T.until(() => T.center(actor).every(Number.isFinite));
            },
            center(actor) {
                const [x, y] = actor.get_transformed_position();
                const [w, h] = actor.get_transformed_size();
                return [x + w / 2, y + h / 2];
            },
            async clickActor(actor, button = 1) {
                await T.placed(actor);
                await T.click(...T.center(actor), button);
            },
            box(actor) {
                const [x, y] = actor.get_transformed_position();
                const [w, h] = actor.get_transformed_size();
                return [x, y, w, h].map(v => Math.round(v));
            },
            // Runs named checks one after another; each returns true or what it saw.
            async checks(list) {
                const out = {};
                for (const [name, fn] of Object.entries(list)) {
                    try {
                        const got = await fn();
                        out[name] = got === true ? 'ok' : `FAIL ${JSON.stringify(got)}`;
                    } catch (e) {
                        out[name] = `ERROR ${e.message} ${e.stack?.split('\n')[0]}`;
                    }
                }
                return out;
            },
            app(id) {
                return Shell.AppSystem.get_default().lookup_app(id);
            },
            // The taskbar button of an app.
            button(id) {
                return T.bar._bars[0].apps.buttons.find(b => b.app.get_id() === id);
            },
            async openApp(id, windows = 1) {
                // Files is started through D-Bus, which this private session bus cannot do.
                const command = {'org.gnome.Nautilus.desktop': ['nautilus', '--new-window'], 'org.gnome.TextEditor.desktop': ['gnome-text-editor', '--standalone']}[id];
                for (let i = 0; i < 40 && T.app(id).get_windows().length < windows; i++) {
                    if (i % 20 === 0 && command)
                        Gio.Subprocess.new(command, Gio.SubprocessFlags.NONE);
                    else if (i % 20 === 0)
                        T.app(id).get_windows().length ? T.app(id).open_new_window(-1) : T.app(id).activate();
                    await wait(200);
                }
                await wait(300);
                return T.app(id).get_windows().length;
            },
            async until(fn, ms = 3000) {
                for (let t = 0; t < ms; t += 50) {
                    if (fn())
                        return true;
                    await wait(50);
                }
                return false;
            },
            // Saves the screen, or part of it, as a PNG.
            async shot(name, box = null) {
                const file = Gio.File.new_for_path(`${GLib.getenv('WIN11_TEST_SHOTS') ?? '/tmp'}/${name}.png`);
                const stream = file.replace(null, false, Gio.FileCreateFlags.NONE, null);
                const shooter = new Shell.Screenshot();
                await new Promise(resolve => box
                    ? shooter.screenshot_area(...box, stream, (o, r) => resolve(o.screenshot_area_finish(r)))
                    : shooter.screenshot(true, stream, (o, r) => resolve(o.screenshot_finish(r))));
                stream.close(null);
            },
            get bar() {
                return Main.extensionManager.lookup('win11-taskbar@azwad.local')?.stateObj;
            },
            ext(uuid) {
                return Main.extensionManager.lookup(uuid);
            },
        };
        // TEST_REPAINT=1, on X11: after every step, compares what is on the screen with a full redraw.
        if (GLib.getenv('TEST_REPAINT') && GLib.getenv('TEST_X11')) {
            const helper = Gio.Subprocess.new(['python3', `${GLib.getenv('WIN11_TEST_HERE')}/repaint.py`, GLib.getenv('TEST_X11')],
                Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE);
            const output = new Gio.DataInputStream({base_stream: helper.get_stdout_pipe()});
            const look = async line => {
                helper.get_stdin_pipe().write_all(`${line}\n`, null);
                return JSON.parse(await new Promise(r => output.read_line_async(0, null, (o, res) => r(o.read_line_finish_utf8(res)[0]))));
            };
            T.stale = [];
            let busy = false;
            const compare = async name => {
                if (busy)
                    return;
                busy = true;
                await wait(350);
                await look('0');
                await wait(250);
                await look('1');
                for (const step of ['2', `3 ${name}`]) {
                    global.stage.queue_redraw();
                    await wait(90);
                    const got = await look(step);
                    if (got.pixels) {
                        T.stale.push(got);
                        log(`STALE ${JSON.stringify(got)}`);
                    }
                }
                busy = false;
            };
            let step = '';
            for (const action of ['click', 'drag', 'scroll', 'key', 'type']) {
                const plain = T[action];
                T[action] = async (...a) => {
                    await plain(...a);
                    await compare(`${step}: ${action} ${a.map(v => typeof v === 'number' ? Math.round(v) : v).join(' ')}`);
                };
            }
            const checks = T.checks;
            T.checks = list => checks(Object.fromEntries(Object.entries(list).map(([name, fn]) => [name, async () => {
                step = name;
                const got = await fn();
                await compare(`${name}: end`);
                return got;
            }])));
        }
        globalThis.T = T;
        globalThis.Main = Main;
        globalThis.Gio = Gio;
        globalThis.GLib = GLib;
        globalThis.Clutter = Clutter;
        globalThis.Shell = Shell;
        globalThis.St = St;
    }

    disable() {}
}
