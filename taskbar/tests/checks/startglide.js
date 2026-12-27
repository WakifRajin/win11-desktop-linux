// Start scrolls as our programs do: the wheel glides, two fingers roll on, and nothing ever goes back.
const x11 = !!GLib.getenv('TEST_X11');      // there nobody can tell fingers from a wheel
const {start} = T.bar, rep = (n, d) => Array(n).fill(d);
await T.until(() => !Main.overview.visible);
start.open(); await T.wait(900);
if (start._homeScroll.vadjustment.upper - start._homeScroll.vadjustment.page_size < 250) {     // a new account has little to show
    start._homeScroll.child.add_child(new St.Widget({height: 600})); await T.wait(300);
}
const bar = start._homeScroll.vadjustment, at = T.center(start._pinnedGrid), seen = [];
bar.connectObject('notify::value', () => seen.push(bar.value), start._homeScroll);
const down = () => seen.every((v, i) => !i || v >= seen[i - 1]);
const fresh = v => { bar.value = v; seen.length = 0; };
return await T.checks({
    'there is something to scroll': () => bar.upper - bar.page_size > 250 || bar.upper - bar.page_size,
    'a notch glides 100 pixels': async () => { await T.move(...at); fresh(0); await T.scroll(...at, 1); await T.wait(300); return bar.value === 100 && seen.length > 5 && down() || [bar.value, seen.length].join(); },
    'and back up': async () => { await T.scroll(...at, -1); await T.wait(300); return bar.value === 0 || bar.value; },
    'a careful swipe stays where it is left': async () => { if (x11) return true; fresh(0); await T.swipe(rep(40, [0, .8])); const v = bar.value; await T.wait(400); return v > 30 && Math.abs(bar.value - v) < 3 && down() || [v, bar.value].join(); },
    'a flick rolls on': async () => { if (x11) return true; fresh(0); await T.swipe(rep(8, [0, 5])); const v = bar.value; await T.wait(1500); return bar.value > v + 40 && down() || [v, bar.value].join(); },
    'opening it again starts at the top': async () => { start.close(); await T.wait(500); start.open(); await T.wait(700); const v = bar.value; start.close(); return v === 0 || v; },
});
