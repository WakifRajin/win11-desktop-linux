// Recommended lists recent files, and the groups begin in the lower part of Start.
const dir = GLib.get_user_data_dir(), {start} = T.bar;
if (dir.startsWith('/home/')) return `not a test home: ${dir}`;
await T.until(() => !Main.overview.visible);
const path = `${dir}/recently-used.xbel`; GLib.unlink(path);
const list = new GLib.BookmarkFile();
for (const n of ['Report.pdf', 'Budget.ods', 'Notes.txt', 'Holiday.png', 'Song.ogg']) {
    const f = `${dir}/${n}`; GLib.file_set_contents(f, 'x');
    const uri = `file://${f}`; if (n !== 'Report.pdf') list.set_mime_type(uri, Gio.content_type_guess(n, null)[0]);        // some leave it out
    list.add_application(uri, 'x', 'x %u'); list.set_modified_date_time(uri, GLib.DateTime.new_now_local());
}
list.to_file(path);
start.open(); await T.wait(900); await T.shot('recent');
const [, y, w, h] = T.box(start.box), [, ay] = T.box(start._apps.actor), s = St.ThemeContext.get_for_stage(global.stage).scale_factor;
const got = {size: [w / s, h / s], share: w / global.stage.width, groupsFrom: (ay - y) / h, recent: start._recentGrid.get_n_children()};
log(`START ${JSON.stringify(got)}`);
await T.key('Escape');
return got.recent === (start.wide ? 5 : 4) && got.share < 0.45 && got.groupsFrom > 0.5 && got.groupsFrom < 0.72 || got;
