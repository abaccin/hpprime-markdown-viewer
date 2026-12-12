"""Reusable file picker for HP Prime (320x240).

Column-based file browser resembling a desktop file explorer.
Displays sortable columns for favorites (star), filename, and size.
Tap column headers to sort. Tap a star to toggle favorite.

The caller can customize the title, subtitle, file extension filter,
menu labels, menu-tap handler, and color palette.
"""

from micropython import const
from hpprime import dimgrob, fillrect, strblit2
from graphics import TextBatch, allocate_grob, draw_text, draw_rectangle, get_colors, text_width
from prime import (GR_AFF, GR_BACK, FONT_10, FONT_14, LONG_PRESS_MS,
    KEY_UP, KEY_DOWN, KEY_ENTER, KEY_ESC, cat, get_key, get_touch, get_menu_tap, get_ticks, list_files)
from ui import draw_menu, show_context_menu
import storage


# Column layout (pixel positions)
_COL_FAV_X = const(7)
_COL_DIV1 = const(27)
_COL_NAME_X = const(30)
_COL_DIV2 = const(255)
_COL_SIZE_X = const(258)
_COL_RIGHT = const(313)

# Rows
_HDR_Y = const(38)
_HDR_H = const(14)
_SEP_Y = const(52)
_ITEM_Y0 = const(54)
_ITEM_H = const(20)
_MAX_VISIBLE = const(8)

_sort = ('fav', True)


def _cycle_sort(col):
    """Cycle sort on the given column. Returns (column, ascending).

    If already sorting by this column, toggles direction.
    Otherwise switches to this column ascending.
    """
    global _sort
    current, ascending = _sort
    _sort = (col, col != current or not ascending)
    return _sort


def _first_visible(selected):
    return max(0, selected - _MAX_VISIBLE + 1)


def _format_size(size):
    """Format file size for display (always in KB, 2 decimals)."""
    kb100 = (size * 100 + 512) // 1024
    whole = kb100 // 100
    frac = kb100 % 100
    if frac < 10:
        return cat(whole, '.0', frac, ' KB')
    return cat(whole, '.', frac, ' KB')


def _draw_progress_bar(gr, x, y, w, h, pct, fg_color, bg_color, border_color):
    """Draw the reading progress of a file with a positive percentage."""
    fillrect(gr, x, y, w, h, border_color, bg_color)
    fw = max(1, (w - 2) * min(pct, 100) // 100)
    fillrect(gr, x + 1, y + 1, fw, h - 2, fg_color, fg_color)


def _file_label(fname):
    """Build display label for a filename.

    Files named ``prefix_rest.md`` display as ``prefix/rest.md``
    to provide a visual folder-like grouping convention.
    """
    idx = fname.find('_')
    if idx > 0 and idx < len(fname) - 1:
        return fname[:idx] + '/' + fname[idx + 1:]
    return fname


def _build_file_list(raw_files):
    """Sort (filename, size, is_fav) rows using the current settings."""
    favs = set(storage.get_favorites())
    col, asc = _sort

    items = [(name, size, name in favs) for name, size in raw_files]

    if col == 'fav':
        if asc:
            items.sort(key=lambda x: (not x[2], x[0].lower()))
        else:
            items.sort(key=lambda x: (x[2], x[0].lower()))
    elif col == 'size':
        items.sort(key=lambda x: x[1], reverse=not asc)
    else:
        items.sort(key=lambda x: x[0].lower(), reverse=not asc)

    return items


def file_picker(title="Files", subtitle="Select a file", ext=None,
                menu_labels=None, on_menu_tap=None, highlight=None,
                menu_y=220, colors=None):
    """Show a column-based file picker and return the selected filename.

    Args:
        title:       heading text centred at top.
        subtitle:    smaller text below the heading.
        ext:         file extension filter (e.g. '.md'). None = all files.
        menu_labels: list of up to 6 menu-bar labels.
        on_menu_tap: callback(slot, selected_file) for menu actions.
        highlight:   filename to mark with a triangle in the list.
        menu_y:      Y coordinate of the menu bar.
        colors:      color dict. Falls back to the active theme.

    Returns:
        Selected filename (str), or None if cancelled (ESC / ON).
    """
    raw = list_files(ext)
    items = _build_file_list(raw)
    selected = 0

    if highlight:
        for i in range(len(items)):
            if items[i][0] == highlight:
                selected = i
                break

    if menu_labels is None:
        menu_labels = ["", "", "", "", "", ""]

    touch_down = False
    tap_x = -1
    tap_y = -1
    touch_start_time = 0
    long_press_fired = False
    rows_bottom = min(menu_y, _ITEM_Y0 + _MAX_VISIBLE * _ITEM_H)

    gr = GR_BACK
    labels = TextBatch()
    draw_label = labels.draw_text
    title_x = (320 - text_width(title, FONT_14)) // 2

    def present(top=0, bottom=240):
        height = bottom - top
        strblit2(GR_AFF, 0, top, 320, height, gr, 0, top, 320, height)

    def draw_rows(start, indices, c, repaint=False):
        bg = c.get('browser_bg', 0xF8F8F8)
        alt_bg = c.get('table_alt_bg', bg)
        sel_bg = c.get('browser_sel', 0x000080)
        sel_text = c.get('browser_sel_text', 0xF8F8F8)
        normal_text = c.get('browser_text', 0x000000)
        hint_c = c.get('browser_hint', c.get('browser_subtitle', 0x000080))
        fav_c = c.get('fav_star', 0xCCA000)
        tbl_bdr = c.get('table_border', 0xAAAAAA)
        prog_fg = c.get('progress_bar', c.get('header', 0x000080))
        progress = storage.get_progress()
        row_h = _ITEM_H - 2

        for i in indices:
            row = i - start
            y = _ITEM_Y0 + row * _ITEM_H
            text_y = y + 4
            fname, size, is_fav = items[i]
            is_selected = i == selected
            if is_selected:
                row_bg = sel_bg
                text_c = sel_text
            else:
                row_bg = alt_bg if row % 2 else bg
                text_c = normal_text
            if repaint or row_bg != bg:
                fillrect(gr, 6, y, 308, row_h, row_bg, row_bg)

            if is_fav:
                draw_label(gr, _COL_FAV_X + 4, text_y, '\u2605', FONT_10, fav_c)
            elif fname == highlight and not is_selected:
                draw_label(gr, _COL_FAV_X + 4, text_y, '\u25B6', FONT_10, hint_c)

            name_x = _COL_NAME_X + 2
            tag_id = storage.get_tag(fname)
            if 0 < tag_id < len(storage.TAG_COLORS):
                tc = storage.TAG_COLORS[tag_id]
                fillrect(gr, name_x, text_y + 3, 6, 6, tc, tc)
                name_x += 9
            draw_label(gr, name_x, text_y, _file_label(fname),
                       FONT_10, text_c, _COL_DIV2 - name_x - 2)
            draw_label(gr, _COL_SIZE_X + 2, text_y, _format_size(size),
                       FONT_10, text_c)
            labels.flush()

            pct = progress.get(fname, 0)
            if pct > 0:
                _draw_progress_bar(gr, _COL_RIGHT - 16, y + _ITEM_H // 2 - 2,
                                   14, 4, pct, prog_fg, row_bg, hint_c)

            div_c = sel_bg if is_selected else tbl_bdr
            fillrect(gr, _COL_DIV1, y, 1, row_h, div_c, div_c)
            fillrect(gr, _COL_DIV2, y, 1, row_h, div_c, div_c)

    def draw_screen():
        c = get_colors(colors)
        bg = c.get('browser_bg', 0xF8F8F8)
        subtitle_c = c.get('browser_subtitle', 0x000080)
        hint_c = c.get('browser_hint', subtitle_c)
        hdr_bg = c.get('table_header_bg', 0xE8E8E8)
        tbl_bdr = c.get('table_border', 0xAAAAAA)
        br_bdr = c.get('browser_border', 0x000080)
        fillrect(gr, 0, 0, 320, 240, bg, bg)

        draw_label(gr, title_x, 5, title, FONT_14, subtitle_c)
        draw_label(gr, 10, 23, subtitle, FONT_10, hint_c)

        # Column header background
        draw_rectangle(gr, 5, _HDR_Y, 315, _HDR_Y + _HDR_H,
                       hdr_bg, 255, hdr_bg, 255)

        col, asc = _sort
        arrow = ' \u25B2' if asc else ' \u25BC'
        header_text_y = _HDR_Y + 3

        # Fav column header
        fav_hdr = '\u2605'
        if col == 'fav':
            fav_hdr += arrow
        draw_label(gr, _COL_FAV_X + 2, header_text_y, fav_hdr, FONT_10,
                   c.get('fav_star', 0xCCA000))

        # Name column header
        name_hdr = 'Name'
        if col == 'name':
            name_hdr += arrow
        draw_label(gr, _COL_NAME_X + 2, header_text_y, name_hdr, FONT_10, subtitle_c)

        # Size column header
        size_hdr = 'Size'
        if col == 'size':
            size_hdr += arrow
        draw_label(gr, _COL_SIZE_X + 2, header_text_y, size_hdr, FONT_10, subtitle_c)
        labels.flush()

        # Column dividers in header
        draw_rectangle(gr, _COL_DIV1, _HDR_Y,
                       _COL_DIV1 + 1, _HDR_Y + _HDR_H,
                       tbl_bdr, 255, tbl_bdr, 255)
        draw_rectangle(gr, _COL_DIV2, _HDR_Y,
                       _COL_DIV2 + 1, _HDR_Y + _HDR_H,
                       tbl_bdr, 255, tbl_bdr, 255)

        # Separator below header
        draw_rectangle(gr, 5, _SEP_Y, 315, _SEP_Y + 1,
                       tbl_bdr, 255, tbl_bdr, 255)

        # Left / right borders
        bdr_bottom = menu_y - 3
        draw_rectangle(gr, 5, _HDR_Y, 6, bdr_bottom,
                       br_bdr, 255, br_bdr, 255)
        draw_rectangle(gr, 314, _HDR_Y, 315, bdr_bottom,
                       br_bdr, 255, br_bdr, 255)

        if items:
            start = _first_visible(selected)
            draw_rows(start, range(start, min(start + _MAX_VISIBLE, len(items))), c)
        else:
            draw_text(gr, 15, _ITEM_Y0 + 7, "No files found", FONT_10,
                      c.get('browser_error', 0xF80000))

        # Bottom border
        draw_rectangle(gr, 5, bdr_bottom, 315, bdr_bottom + 1,
                       br_bdr, 255, br_bdr, 255)
        draw_menu(menu_labels, menu_y=menu_y, colors=c, gr=gr)
        present()

    def select(index):
        nonlocal selected
        previous = selected
        selected = index
        start = _first_visible(index)
        if (start != _first_visible(previous)
                or menu_y < _ITEM_Y0 + _MAX_VISIBLE * _ITEM_H - 2):
            draw_screen()
            return

        draw_rows(start, (previous, index), get_colors(colors), repaint=True)
        top = _ITEM_Y0 + (min(previous, index) - start) * _ITEM_H
        bottom = _ITEM_Y0 + (max(previous, index) - start + 1) * _ITEM_H - 2
        present(top, bottom)

    def _header_tap(tx):
        """Handle a tap on a column header."""
        nonlocal items, selected
        sel_fname = items[selected][0] if items else None
        if tx < _COL_DIV1:
            _cycle_sort('fav')
        elif tx < _COL_DIV2:
            _cycle_sort('name')
        else:
            _cycle_sort('size')
        items = _build_file_list(raw)
        selected = 0
        if sel_fname:
            for i in range(len(items)):
                if items[i][0] == sel_fname:
                    selected = i
                    break
        return True

    def _star_tap(row_idx):
        """Toggle favorite for the tapped row."""
        nonlocal items, selected
        if row_idx < 0 or row_idx >= len(items):
            return False
        fname = items[row_idx][0]
        storage.toggle_favorite(fname)
        sel_fname = items[selected][0] if items else None
        items = _build_file_list(raw)
        selected = 0
        if sel_fname:
            for i in range(len(items)):
                if items[i][0] == sel_fname:
                    selected = i
                    break
        return True

    def _do_menu(slot):
        """Process a menu action. Returns a filename or None."""
        nonlocal items, selected, raw
        if not on_menu_tap:
            return None
        sel_file = items[selected][0] if items else None
        result = on_menu_tap(slot, sel_file)
        if result == 'reload':
            raw = list_files(ext)
            items = _build_file_list(raw)
            if selected >= len(items):
                selected = max(0, len(items) - 1)
            if sel_file:
                for i in range(len(items)):
                    if items[i][0] == sel_file:
                        selected = i
                        break
            draw_screen()
        elif result == 'restore':
            present()
        elif result:
            if result is not True and result.startswith('open:'):
                return result[5:]
            draw_screen()
        return None

    try:
        allocate_grob(gr, 320, 240, 0)
        draw_screen()
        read_key = get_key
        read_touch = get_touch
        clock = get_ticks
        while True:
            key = read_key()
            if key >= 0:
                if key == KEY_UP:
                    if selected > 0:
                        select(selected - 1)
                elif key == KEY_DOWN:
                    if items and selected < len(items) - 1:
                        select(selected + 1)
                elif key == KEY_ENTER:
                    if items:
                        return items[selected][0]
                elif key == KEY_ESC:
                    return None

            tx, ty = read_touch()
            if tx >= 0 and ty >= 0:
                if not touch_down:
                    touch_down = True
                    tap_x = tx
                    tap_y = ty
                    touch_start_time = clock()
                    long_press_fired = False
                else:
                    # Long press detection for tag assignment
                    if (not long_press_fired and items
                            and _ITEM_Y0 <= tap_y < rows_bottom
                            and abs(tx - tap_x) + abs(ty - tap_y) < 10):
                        elapsed = clock() - touch_start_time
                        if elapsed >= LONG_PRESS_MS:
                            long_press_fired = True
                            start = _first_visible(selected)
                            row = (tap_y - _ITEM_Y0) // _ITEM_H
                            tapped = start + row
                            if tapped < len(items):
                                fname = items[tapped][0]
                                cur_tag = storage.get_tag(fname)
                                tag_labels = []
                                for ti in range(len(storage.TAG_NAMES)):
                                    lbl = storage.TAG_NAMES[ti]
                                    if ti == cur_tag:
                                        lbl = '\u2713 ' + lbl
                                    tag_labels.append(lbl)
                                choice = show_context_menu(
                                    tap_x, tap_y, tag_labels,
                                    content_bottom=menu_y)
                                if choice >= 0 and choice != cur_tag:
                                    storage.set_tag(fname, choice)
                                    if _ITEM_Y0 + (row + 1) * _ITEM_H - 2 <= menu_y:
                                        draw_rows(start, (tapped,), get_colors(colors),
                                                  repaint=True)
                                    else:
                                        draw_screen()
                                        continue
                                present()
            elif touch_down:
                touch_down = False
                if long_press_fired:
                    continue
                # Column header tap
                if _HDR_Y <= tap_y < _SEP_Y and 5 < tap_x < 315:
                    if _header_tap(tap_x):
                        draw_screen()
                # Menu tap
                elif tap_y >= menu_y:
                    slot = get_menu_tap(tap_x, tap_y, menu_y)
                    if slot >= 0:
                        result = _do_menu(slot)
                        if result is not None:
                            return result
                # File row tap
                elif items and _ITEM_Y0 <= tap_y < rows_bottom:
                    row = (tap_y - _ITEM_Y0) // _ITEM_H
                    tapped = _first_visible(selected) + row
                    if tapped < len(items):
                        if tap_x < _COL_DIV1:
                            if _star_tap(tapped):
                                draw_screen()
                        elif tapped == selected:
                            return items[selected][0]
                        else:
                            select(tapped)

    except KeyboardInterrupt:
        return None
    finally:
        dimgrob(gr, 0, 0, 0)
