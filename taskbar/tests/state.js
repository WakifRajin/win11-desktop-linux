// What is on screen now. When the taskbar is on, waits for it to have drawn itself.
const start = GLib.get_monotonic_time(), id = 'win11-taskbar@azwad.local', s = u => T.ext(u)?.state ?? '-';
const drawn = () => Main.uiGroup.get_children().some(c => c.name === 'win11Taskbar');
await T.until(() => !Main.overview.visible);
if (s(id) === 1 && !drawn())
    await T.until(drawn, 20000);
const waited = (GLib.get_monotonic_time() - start) / 1e6;
await T.wait(1500);
return `top bar ${Main.layoutManager.panelBox.visible ? 'shown' : 'hidden'}, taskbar ${drawn() ? 'shown' : 'none'}, ` +
    `dock ${s('dash-to-dock@micxgx.gmail.com')}, hide top bar ${s('hidetopbar@mathieu.bidon.ca')}, kiwi ${s('kiwi@kemma')}, ` +
    `taskbar state ${s(id)}, waited ${waited.toFixed(1)} s`;
