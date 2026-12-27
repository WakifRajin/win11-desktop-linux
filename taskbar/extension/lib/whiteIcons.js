// Other extensions draw some icons in plain white, for GNOME's black top bar.
// On a light taskbar those would vanish, so they are shown dark there.
import Clutter from 'gi://Clutter';
import GdkPixbuf from 'gi://GdkPixbuf';
import Gio from 'gi://Gio';
import St from 'gi://St';

const NAME = 'win11-darken';
const known = new Map();

export class WhiteIcons {
    constructor(theme) {
        this._theme = theme;
        this._icons = new Set();
        theme.interfaceSettings.connectObject('changed::color-scheme', () => this._icons.forEach(i => this._sync(i)), this);
    }

    // Looks after every icon inside a tray item.
    watch(actor) {
        if (actor instanceof St.Icon) {
            if (!this._icons.has(actor)) {
                this._icons.add(actor);
                actor.connectObject('notify::gicon', () => this._sync(actor),
                    'destroy', () => this._icons.delete(actor), this);
            }
            this._sync(actor);
        }
        actor.get_children().forEach(child => this.watch(child));
    }

    _sync(icon) {
        const wanted = !this._theme.dark && icon.gicon instanceof Gio.FileIcon && isWhite(icon.gicon.get_file().get_path());
        if (wanted === !!icon.get_effect(NAME))
            return;
        if (wanted) {
            const effect = new Clutter.BrightnessContrastEffect();
            effect.set_brightness(-0.9);
            icon.add_effect_with_name(NAME, effect);
        } else {
            icon.remove_effect_by_name(NAME);
        }
    }

    destroy() {
        this._theme.interfaceSettings.disconnectObject(this);
        this._icons.forEach(icon => {
            icon.disconnectObject(this);
            icon.remove_effect_by_name(NAME);
        });
        this._icons.clear();
    }
}

function isWhite(path) {
    if (!path)
        return false;
    if (!known.has(path)) {
        let white = false;
        try {
            const pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_size(path, 16, 16);
            const bytes = pixbuf.get_pixels(), stride = pixbuf.get_rowstride(), channels = pixbuf.get_n_channels();
            let seen = 0, bright = 0;
            for (let y = 0; y < pixbuf.get_height(); y++) {
                for (let x = 0; x < pixbuf.get_width(); x++) {
                    const at = y * stride + x * channels;
                    if (channels === 4 && bytes[at + 3] < 100)
                        continue;
                    seen++;
                    if (Math.min(bytes[at], bytes[at + 1], bytes[at + 2]) > 190)
                        bright++;
                }
            }
            white = channels === 4 && seen > 0 && bright / seen > 0.9;
        } catch {
            // Not a picture that can be read: leave it as it is.
        }
        if (known.size > 200)       // some programs write a new file for every change
            known.clear();
        known.set(path, white);
    }
    return known.get(path);
}
