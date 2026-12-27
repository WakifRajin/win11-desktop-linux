// Scrolling as in our programs, see glide.py there: a notch of the wheel glides to its place, and a list follows
// two fingers on the touchpad and rolls on when they let go of it moving. GNOME's own jumps, and stops dead.
import Clutter from 'gi://Clutter';

import {scaleFactor} from './flyout.js';

const NOTCH = 100;              // pixels for a notch of the wheel
const EASE = 35, ROLL = 200;    // ms in which two thirds of the way left, or of the speed, are gone
const SLOWEST = 0.35, FASTEST = 7;      // pixels per ms: below it stops with the fingers

export function glide(scroll) {
    const bar = scroll.vadjustment;
    let pos = 0, goal = null, speed = 0, moves = [], then = 0;
    const end = () => bar.upper - bar.page_size;
    const move = d => {
        pos = Math.max(0, Math.min(end(), pos + d));
        bar.value = Math.round(pos);
    };
    const clock = new Clutter.Timeline({actor: scroll, duration: 1000, repeat_count: -1});
    const stop = () => {
        clock.stop();
        goal = null;
        speed = 0;
    };
    // The keys, or what is shown, may have moved it meanwhile.
    const take = () => {
        if (Math.round(pos) !== bar.value)
            pos = bar.value;
    };
    const start = () => {
        if (!clock.is_playing()) {
            then = 0;
            clock.start();
        }
    };
    clock.connect('new-frame', () => {
        if (Math.round(pos) !== bar.value || !scroll.mapped) {
            stop();
            return;
        }
        const now = clock.get_elapsed_time(), dt = Math.min(50, (now - then + 1000) % 1000);
        then = now;
        if (goal !== null) {
            const left = Math.max(0, Math.min(end(), goal)) - pos;
            move(Math.abs(left) < 0.5 ? left : left * (1 - Math.exp(-dt / EASE)));
            if (Math.abs(left) < 0.5)
                stop();
            return;
        }
        const k = Math.exp(-dt / ROLL);
        move(speed * ROLL * (1 - k));
        speed *= k;
        if (Math.abs(speed) < 0.06 || pos <= 0 || pos >= end())
            stop();
    });
    scroll.connect('destroy', () => clock.stop());

    const wheel = notches => {
        if (goal === null || (goal - pos) * notches < 0) {
            stop();
            take();
            goal = pos;
        }
        goal = Math.max(0, Math.min(end(), goal + notches * NOTCH * scaleFactor()));
        start();
    };
    const fingers = (event, d, over) => {
        stop();
        take();
        const at = event.get_time(), last = moves.at(-1);
        if (last && !(at - last[0] >= 0 && at - last[0] < 150))
            moves = [];
        if (d) {
            moves = moves.filter(([t]) => at - t < 60);
            const pace = moves.length ? Math.abs(d) / Math.max(4, at - moves.at(-1)[0]) : 0;
            d *= 1.5 + Math.min(1, pace / 1.5);
            moves.push([at, d]);
            move(d);
        }
        if (!over && event.get_scroll_finish_flags() === Clutter.ScrollFinishFlags.NONE)
            return;
        const [first, latest] = [moves[0], moves.at(-1)], rolls = moves.length > 2 && latest[0] > first[0] && at - latest[0] < 40;
        const sum = moves.slice(1).reduce((n, m) => n + m[1], 0);
        speed = rolls ? sum / (latest[0] - first[0]) : 0;
        const late = rolls ? (latest[1] + moves.at(-2)[1]) / Math.max(4, latest[0] - moves.at(-3)[0]) : 0;
        moves = [];
        speed = speed * late > 0 ? Math.sign(speed) * Math.min(Math.abs(speed), Math.abs(late) * 1.3, FASTEST) : 0;
        if (Math.abs(speed) > SLOWEST)
            start();
        else
            speed = 0;
    };
    scroll.connect('scroll-event', (_a, event) => {
        if (event.get_flags() & Clutter.EventFlags.FLAG_POINTER_EMULATED)
            return Clutter.EVENT_STOP;          // the same notch once more
        const direction = event.get_scroll_direction();
        if (direction === Clutter.ScrollDirection.SMOOTH) {
            const [dx, dy] = event.get_scroll_delta();
            if (event.get_scroll_source() === Clutter.ScrollSource.FINGER)
                fingers(event, dy * 10 * scaleFactor(), !dx && !dy);     // no way at all: they let go
            else if (dy)
                wheel(dy);
        } else if (direction === Clutter.ScrollDirection.UP || direction === Clutter.ScrollDirection.DOWN) {
            wheel(direction === Clutter.ScrollDirection.UP ? -1 : 1);
        }
        return Clutter.EVENT_STOP;
    });
    return scroll;
}
