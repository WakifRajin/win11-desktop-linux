// Pinning and dropping apps as the taskbar does it: without GNOME's note about a "dash", which Windows has no
// word like and no message for.
import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';

export function pin(id, position = -1) {
    const favorites = AppFavorites.getAppFavorites();
    if (favorites._addFavorite)
        favorites._addFavorite(id, position);
    else
        favorites.addFavoriteAtPos(id, position);
}

export function unpin(id) {
    const favorites = AppFavorites.getAppFavorites();
    if (favorites._removeFavorite)
        favorites._removeFavorite(id);
    else
        favorites.removeFavorite(id);
}

// The rows of pinned apps, each of which may be showing where a dragged app would land.
export const dropRows = new Set();

// A drag that was cancelled drops nowhere, so nothing else tells the rows that it is over.
export function endDrops() {
    dropRows.forEach(row => row._endDrag());
}
