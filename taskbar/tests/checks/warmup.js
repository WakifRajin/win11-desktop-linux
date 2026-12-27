// The calendar is prepared once after login: nobody sees it, and it opens as usual afterwards.
const out = {}, {menu} = Main.panel.statusArea.dateMenu, check = (name, ok) => (out[name] = !!ok), {WarmUp} = await import(`file://${T.ext('win11-taskbar@azwad.local').path}/lib/warmUp.js`);
await T.until(() => T.bar._warmUp?.done, 12000);
const left = () => !menu.actor.visible && menu.actor.opacity === 255 && menu.actor.reactive !== false && !menu.actor.has_style_pseudo_class('focus');
check('nothing is left of it', left() || JSON.stringify([menu.actor.visible, menu.actor.opacity, menu.actor.reactive]));

const again = new WarmUp(() => menu.actor);
await T.until(() => menu.actor.visible, 6000);
check('not to be seen', menu.actor.opacity === 0 && !menu.actor.reactive);
check('the keyboard stays', !global.stage.key_focus || !menu.actor.contains(global.stage.key_focus));
menu.open();        // in just that moment
await T.wait(500);
check('opens in that moment', menu.isOpen && menu.actor.visible && menu.actor.opacity === 255 && menu.actor.reactive !== false);
menu.close();
await T.wait(500);
check('and closes', !menu.actor.visible);

const third = new WarmUp(() => menu.actor);
await T.until(() => menu.actor.visible, 6000);
third.destroy();
check('stopped halfway', left() || JSON.stringify([menu.actor.visible, menu.actor.opacity]));
again.destroy();
return out;
