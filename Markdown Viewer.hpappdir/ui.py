"""Reusable UI components for HP Prime (320x240).

All functions accept an optional ``colors`` dict for theming.
When omitted, the current theme supplies the palette.

Required color keys per component:

draw_menu:        menu_bg, menu_text, menu_divider
show_input_bar:   table_header_bg, table_border, header, bg, normal
show_context_menu: ctx_bg, ctx_border, ctx_text
show_list_manager: bg, header, italic, normal, table_border,
                   browser_sel, browser_sel_text, bookmark_mark (optional)
"""


from hpprime import fillrect, strblit2, dimgrob
from graphics import TextBatch, allocate_grob, draw_text, draw_rectangle, get_colors, text_width
from prime import (GR_AFF, GR_UI_BACK, GR_PROGRESS, FONT_10, FONT_12, FONT_14,
    NOTCH_X, NOTCH_Y, NOTCH_W, NOTCH_H, NOTCH_TAP_PADDING, MENU_HEIGHT,
    KEY_ENTER, KEY_ESC, KEY_BACKSPACE, KEY_UP, KEY_DOWN, KEY_DIGITS,
    cat, drain_keys, escape_ppl_text, get_key, get_touch, heval, mouse_clear, sync_keyboard)
import storage


# ---------------------------------------------------------------------------
# Menu bar
# ---------------------------------------------------------------------------

def draw_menu(labels, menu_y=220, menu_h=20, colors=None, gr=GR_AFF):
    """Draw a 6-slot soft-key menu bar.

    Args:
        labels: list of up to 6 strings (empty string = blank slot).
        menu_y: top Y coordinate of the menu bar.
        menu_h: height of the menu bar.
        colors: dict with keys menu_bg, menu_text, menu_divider.
        gr: target graphics buffer.
    """
    c = get_colors(colors)
    fillrect(gr, 0, menu_y, 320, menu_h, c['menu_bg'], c['menu_bg'])

    slot_w = 53  # 320 / 6 ≈ 53
    for i in range(6):
        x1 = i * slot_w
        x2 = (i + 1) * slot_w if i < 5 else 320

        if i > 0:
            draw_rectangle(gr, x1, menu_y + 2,
                           x1 + 1, menu_y + menu_h - 2,
                           c['menu_divider'], 255, c['menu_divider'], 255)

        label = labels[i] if i < len(labels) else ""
        if label:
            tw = text_width(label, FONT_10)
            tx = x1 + (x2 - x1 - tw) // 2
            draw_text(gr, tx, menu_y + 6, label, FONT_10, c['menu_text'])


# ---------------------------------------------------------------------------
# Menu notch (bottom-right trigger tab) & overlay helpers
# ---------------------------------------------------------------------------

SPLIT_TOP = 85
SPLIT_ROWS = 5
_SPLIT_ROW_HEIGHT = 15
_SPLIT_FIRST_ROW_Y = 4


def _outline_first(selected):
    return max(0, selected - SPLIT_ROWS // 2)


def outline_target(y, headers, selected):
    row = (y - _SPLIT_FIRST_ROW_Y) // _SPLIT_ROW_HEIGHT
    index = _outline_first(selected) + row
    if 0 <= row < SPLIT_ROWS and index < len(headers):
        return headers[index][2]
    return None


def draw_split_outline(gr, y, headers, selected):
    c = get_colors()
    divider = c['table_border']
    fillrect(gr, 0, y + 80, 320, 2, divider, divider)
    if not headers:
        draw_text(gr, 10, y + 5, "No headers", FONT_10, c['italic'])
        return
    first = _outline_first(selected)
    for i in range(first, min(first + SPLIT_ROWS, len(headers))):
        row_y = y + _SPLIT_FIRST_ROW_Y + (i - first) * _SPLIT_ROW_HEIGHT
        level, title, _ = headers[i]
        color = c['normal']
        if i == selected:
            bg = c['browser_sel']
            fillrect(gr, 5, row_y - 1, 310, 15, bg, bg)
            color = c['browser_sel_text']
        draw_text(gr, 10, row_y + 1, '  ' * (level - 1) + title, FONT_10, color, 300)


class ProgressPill:
    """Cache the reader's footer labels and menu button off-screen."""

    def __init__(self):
        self._width = 0
        self._allocated = False
        self._label_key = None
        self._notch_key = None
        self._match_key = None
        self._match_x = NOTCH_X
        self._busy_label = None

    @property
    def width(self):
        if not self._width:
            digit_w = max(text_width(digit, FONT_10) for digit in '0123456789')
            two_digit_w = 2 * digit_w + text_width('%', FONT_10)
            self._width = max(two_digit_w, text_width('100%', FONT_10)) + 8
        return self._width

    def _allocate(self, bg):
        if not self._allocated:
            allocate_grob(GR_PROGRESS, 320, NOTCH_H, bg)
            self._allocated = True

    def _draw_label(self, left, width, label, bg, fg):
        inset = max(0, (width - text_width(label, FONT_10)) // 2)
        fillrect(GR_PROGRESS, left, 0, width, NOTCH_H, bg, bg)
        draw_text(GR_PROGRESS, left + inset, 2, label, FONT_10, fg, width - inset)

    def show_loading(self, gr=GR_AFF, y=NOTCH_Y, label='Loading...'):
        if self._busy_label == label and gr == GR_AFF:
            return
        colors = get_colors(None)
        bg, fg = colors['menu_bg'], colors['menu_text']
        self._allocate(bg)
        width = min(NOTCH_X, max(self.width, text_width(label, FONT_10) + 16))
        self._draw_label(0, width, label, bg, fg)
        strblit2(gr, 0, y, width, NOTCH_H,
                 GR_PROGRESS, 0, 0, width, NOTCH_H)
        self._busy_label = label
        self._label_key = None
        self._match_key = None  # The status label may cover a cached badge.
        self._match_x = NOTCH_X

    def draw(self, gr, top, percent, search_info):
        """Paint the progress line, footer and search badge into a reader frame."""
        width = self.width
        colors = get_colors(None)
        bg, fg = colors['menu_bg'], colors['menu_text']
        self._allocate(bg)

        line_w = 320 * percent // 100
        if line_w:
            line_color = colors['progress_bar']
            fillrect(gr, 0, top, line_w, 2, line_color, line_color)
        if line_w < 320:
            page_bg = colors['bg']
            fillrect(gr, line_w, top, 320 - line_w, 2, page_bg, page_bg)

        key = (percent, bg, fg)
        if key != self._label_key:
            self._draw_label(0, width, cat(percent, '%'), bg, fg)
            self._label_key = key
        y = top + NOTCH_Y
        strblit2(gr, 0, y, width, NOTCH_H,
                 GR_PROGRESS, 0, 0, width, NOTCH_H)

        notch_key = (bg, fg)
        if notch_key != self._notch_key:
            fillrect(GR_PROGRESS, NOTCH_X, 0, NOTCH_W, NOTCH_H, bg, bg)
            for i in range(3):
                fillrect(GR_PROGRESS, NOTCH_X + 12, 3 + i * 3, 14, 1, fg, fg)
            self._notch_key = notch_key

        match_key = (search_info, bg, fg) if search_info else None
        if match_key != self._match_key:
            self._match_x = NOTCH_X
            if search_info:
                label = cat(search_info[0], ' of ', search_info[1], ' matches')
                badge_w = min(NOTCH_X - width, text_width(label, FONT_10) + 8)
                self._match_x = NOTCH_X - badge_w
                self._draw_label(self._match_x, badge_w, label, bg, fg)
            self._match_key = match_key
        right_w = 320 - self._match_x
        strblit2(gr, self._match_x, y, right_w, NOTCH_H,
                 GR_PROGRESS, self._match_x, 0, right_w, NOTCH_H)
        self._busy_label = None

    def is_match_tap(self, x, y):
        return self._match_x <= x < NOTCH_X and NOTCH_Y <= y < NOTCH_Y + NOTCH_H

    def release(self):
        if self._allocated:
            dimgrob(GR_PROGRESS, 0, 0, 0)
        self._allocated = False
        self._label_key = None
        self._notch_key = None
        self._match_key = None
        self._match_x = NOTCH_X
        self._busy_label = None


def is_notch_tap(tx, ty):
    """Return True if (tx, ty) is within the notch hit area.

    The hit area is slightly larger than the visual notch for easier tapping.
    """
    return (NOTCH_X - NOTCH_TAP_PADDING <= tx < NOTCH_X + NOTCH_W + NOTCH_TAP_PADDING
            and NOTCH_Y - NOTCH_TAP_PADDING <= ty < NOTCH_Y + NOTCH_H + NOTCH_TAP_PADDING)


class Overlay:
    """Draw a panel in the shared UI buffer, then copy its finished pixels."""

    def __init__(self, x, y, width, height, bg):
        self._area = x, y, width, height
        allocate_grob(GR_UI_BACK, width, height, bg)

    def present(self):
        x, y, width, height = self._area
        strblit2(GR_AFF, x, y, width, height, GR_UI_BACK, 0, 0, width, height)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        dimgrob(GR_UI_BACK, 0, 0, 0)


def show_reader_menu(labels, menu_y):
    height = 240 - menu_y
    with Overlay(0, menu_y, 320, height, get_colors()['menu_bg']) as overlay:
        draw_menu(labels, menu_y=0, menu_h=height, gr=GR_UI_BACK)
        overlay.present()


def _ppl_string(text):
    return '"' + escape_ppl_text(text) + '"'


def show_search_input(initial_text='', case_sensitive=False, on_close=None):
    """Call on_close when INPUT returns, then return the accepted term and case option."""
    history = storage.load_search_history()
    fields = ['{findText,[2]}', '{matchCase,1}']
    labels = ['"Text:"', '"Match case"']
    helps = ['"Leave empty to clear the search."', '"Distinguish uppercase and lowercase."']
    resets = ['""', '0']
    if history:
        choices = ['"Use typed text"']
        choices.extend(_ppl_string(term if len(term) <= 24 else term[:23] + '\u2026')
                       for term in history)
        fields.append('{recentChoice,{' + ','.join(choices) + '}}')
        labels.append('"Recent:"')
        helps.append('"Choose a saved search term."')
        resets.append('1')

    result_name = 'MDVFindResult'
    result_var = cat('AVars("', result_name, '")')
    # Prefix the returned text in PPL so even an empty field travels as a nonempty string.
    command = cat('LOCAL findText:=', _ppl_string(initial_text), ';',
                  'LOCAL matchCase:=', int(case_sensitive), ';LOCAL recentChoice:=1;',
                  'LOCAL accepted:=INPUT({', ','.join(fields), '},"Find",{', ','.join(labels),
                  '},{', ','.join(helps), '},{', ','.join(resets), '});',
                  'IF accepted==1 THEN ', result_var,
                  ':={"."+findText,matchCase,recentChoice}; END;accepted')
    accepted = None
    try:
        drain_keys()
        accepted = heval(command)
        heval('RECT()')
        if on_close is not None:
            on_close()
        if accepted == 0:
            return None, case_sensitive
        if accepted != 1:
            raise RuntimeError('PPL INPUT did not return OK or Cancel')
        term, match_case, choice = heval(result_var)
        term = history[int(choice) - 2] if choice > 1 else term[1:]
    finally:
        sync_keyboard()
        if accepted == 1:
            heval(cat('DelAVars("', result_name, '");1'))

    term = term.replace('\r', ' ').replace('\n', ' ').strip()
    if term:
        storage.add_to_search_history(term)
    return term, bool(match_case)


# ---------------------------------------------------------------------------
# Context menu (popup)
# ---------------------------------------------------------------------------

def show_context_menu(x, y, items, content_bottom=220, colors=None, bottom_trim=4):
    """Show a popup context menu near (x, y).

    Args:
        x, y: touch coordinates where the menu should appear.
        items: list of label strings.
        content_bottom: lower bound of the content area (popup won't overlap).
        colors: dict with keys ctx_bg, ctx_border, ctx_text.
        bottom_trim: pixels to remove from the bottom padding after positioning.

    Returns:
        Index of selected item (0-based), or -1 on cancel.
    """
    c = get_colors(colors)
    padding = 6
    item_h = 18
    max_w = 0
    for item in items:
        w = text_width(item, FONT_10)
        if w > max_w:
            max_w = w
    popup_w = max_w + padding * 2 + 4
    popup_h = len(items) * item_h + padding * 2
    # Keep on screen
    px = x - popup_w // 2
    py = y - popup_h - 5
    if px < 2:
        px = 2
    if px + popup_w > 318:
        px = 318 - popup_w
    if py < 2:
        py = y + 5
    if py + popup_h > content_bottom - 2:
        py = content_bottom - 2 - popup_h
    popup_h -= bottom_trim
    left = max(0, px - 1)
    top = max(0, py - 1)
    right = min(320, px + popup_w + 1)
    bottom = min(240, py + popup_h + 1)
    w, h = right - left, bottom - top
    if w <= 0 or h <= 0:
        return -1

    with Overlay(left, top, w, h, c['ctx_border']) as overlay:
        rect_x, rect_y = px - left, py - top
        fillrect(GR_UI_BACK, rect_x, rect_y, popup_w, popup_h, c['ctx_bg'], c['ctx_bg'])
        for i, item in enumerate(items):
            iy = rect_y + padding + i * item_h
            draw_text(GR_UI_BACK, rect_x + padding, iy + 2, item, FONT_10, c['ctx_text'])
        overlay.present()

    # Ignore the touch that opened the popup.
    mouse_clear()
    touch_down = False
    tap_x = -1
    tap_y = -1
    while True:
        k = get_key()
        if k == KEY_ESC:
            return -1
        tx, ty = get_touch()
        if tx >= 0 and ty >= 0:
            touch_down = True
            tap_x = tx
            tap_y = ty
        elif touch_down:
            if px <= tap_x <= px + popup_w and py <= tap_y <= py + popup_h:
                idx = (tap_y - py - padding) // item_h
                if 0 <= idx < len(items):
                    return idx
            return -1


# ---------------------------------------------------------------------------
# List manager (generic scrollable list with optional delete)
# ---------------------------------------------------------------------------

def show_list_manager(title, subtitle, items, empty_lines=None,
                      hint="", allow_delete=False, item_icon_color=None,
                      menu_y=220, colors=None, selection_y_offset=0,
                      selected_text_x_offset=5):
    """Show a full-screen scrollable list manager.

    Args:
        title: heading centred at top.
        subtitle: smaller text below heading.
        items: list of label strings to display.
        empty_lines: list of strings to show when items is empty.
        hint: text at bottom (e.g. key instructions).
        allow_delete: if True, shows a Del button on the selected row.
        item_icon_color: if set, draw a small colored square before each
                         unselected item (e.g. bookmark color).
        menu_y: Y position of the external menu bar, or 240 to cover the screen.
        colors: dict with keys bg, header, italic, normal, table_border,
                browser_sel, browser_sel_text.
        selection_y_offset: vertical adjustment of the selection background.
        selected_text_x_offset: horizontal adjustment of the selected label.

    Returns:
        'select:N'  — user chose item at index N.
        'delete:N'  — user asked to delete item at index N.
        None        — user cancelled (ESC).
    """
    c = get_colors(colors)
    selected = 0
    first_visible = 0
    page_size = 7
    label_x = 10
    row_top = 48
    row_height = 22
    rows_bottom = row_top + page_size * row_height
    footer_y = min(rows_bottom - 2, menu_y - 20)
    gr = GR_UI_BACK

    def draw_mgr():
        fillrect(gr, 0, 0, 320, menu_y, c['bg'], c['bg'])
        tw = text_width(title, FONT_14)
        draw_text(gr, (320 - tw) // 2, 5, title, FONT_14, c['header'])
        draw_text(gr, 10, 25, subtitle, FONT_10, c['italic'])
        draw_rectangle(gr, 5, 40, 315, 41,
                       c['table_border'], 255, c['table_border'], 255)
        if not items:
            if empty_lines:
                for j, line in enumerate(empty_lines):
                    draw_text(gr, 15, 60 + j * 15, line, FONT_10,
                              c['italic'] if j == 0 else c['normal'])
        else:
            for i in range(first_visible, min(first_visible + page_size, len(items))):
                iy = row_top + (i - first_visible) * row_height
                label = items[i]
                del_right = 280 if allow_delete else 312
                if i == selected:
                    selection_y = iy + selection_y_offset
                    draw_rectangle(gr, 8, selection_y, del_right, selection_y + 18,
                                   c['browser_sel'], 255,
                                   c['browser_sel'], 255)
                    draw_text(gr, label_x + selected_text_x_offset, iy + 2, label, FONT_10,
                              c['browser_sel_text'])
                    if allow_delete:
                        draw_rectangle(gr, 282, iy, 312, iy + 18,
                                       0xCC0000, 255, 0xCC0000, 255)
                        dw = text_width("Del", FONT_10)
                        draw_text(gr, 282 + (30 - dw) // 2, iy + 2,
                                  "Del", FONT_10, 0xFFFFFF)
                else:
                    icon_offset = 0
                    if item_icon_color is not None:
                        draw_rectangle(gr, 10, iy + 5, 14, iy + 13,
                                       item_icon_color, 255,
                                       item_icon_color, 255)
                        icon_offset = 10
                    draw_text(gr, label_x + icon_offset, iy + 2, label,
                              FONT_10, c['normal'])
        if hint:
            draw_rectangle(gr, 5, footer_y, 315, footer_y + 1,
                           c['table_border'], 255, c['table_border'], 255)
            draw_text(gr, 10, footer_y + 4, hint, FONT_10, c['italic'])
        overlay.present()

    def select(index):
        nonlocal selected, first_visible
        selected = index
        if selected < first_visible:
            first_visible = selected
        elif selected >= first_visible + page_size:
            first_visible = selected - page_size + 1
        draw_mgr()

    touch_down = False
    tap_x = -1
    tap_y = -1

    with Overlay(0, 0, 320, menu_y, c['bg']) as overlay:
        draw_mgr()
        while True:
            k = get_key()
            if k >= 0:
                if k == KEY_ESC:
                    return None
                elif k == KEY_ENTER:
                    if items:
                        return cat('select:', selected)
                elif k == KEY_BACKSPACE and allow_delete:
                    if items:
                        return cat('delete:', selected)
                elif k == KEY_UP:
                    if selected > 0:
                        select(selected - 1)
                elif k == KEY_DOWN:
                    if items and selected < len(items) - 1:
                        select(selected + 1)

            tx, ty = get_touch()
            if tx >= 0 and ty >= 0:
                touch_down = True
                tap_x = tx
                tap_y = ty
            elif touch_down:
                touch_down = False
                if items and row_top <= tap_y < rows_bottom:
                    row = (tap_y - row_top) // row_height
                    idx = first_visible + row
                    if idx < len(items):
                        if allow_delete and tap_x >= 282 and idx == selected:
                            return cat('delete:', idx)
                        elif idx == selected:
                            return cat('select:', idx)
                        else:
                            select(idx)


# ---------------------------------------------------------------------------
# Document stats dialog
# ---------------------------------------------------------------------------

def stats_region(menu_y):
    return (49, max(10, (menu_y - 110) // 2) - 1, 222, 112)


def show_stats_dialog(filename, line_count, word_count, read_min,
                      menu_y=220, colors=None):
    """Show a modal dialog with document statistics.

    Args:
        filename:   document filename.
        line_count: number of lines in the document.
        word_count: number of words.
        read_min:   estimated reading time in minutes.
        menu_y:     Y position of menu bar (dialog appears above).
        colors:     color dict.

    Blocks until the user presses ESC / Enter or taps outside the dialog.
    """
    c = get_colors(colors)
    left, top, width, height = stats_region(menu_y)
    dx, dy, dw, dh = 1, 1, width - 2, height - 2
    gr = GR_UI_BACK
    with Overlay(left, top, width, height, c['ctx_border']) as overlay:
        fillrect(gr, dx, dy, dw, dh, c['ctx_bg'], c['ctx_bg'])
        # Title
        title = "Document Info"
        tw = text_width(title, FONT_14)
        draw_text(gr, dx + (dw - tw) // 2, dy + 6, title, FONT_14,
                  c['ctx_text'])

        # Separator
        draw_rectangle(gr, dx + 10, dy + 26, dx + dw - 10, dy + 27,
                       c['ctx_border'], 255, c['ctx_border'], 255)

        # Stats
        col1_x = dx + 15
        col2_x = dx + 120
        row_y = dy + 34
        row_h = 16
        labels = ["File:", "Lines:", "Words:", "Read time:"]
        values = [
            filename if len(filename) <= 16 else filename[:14] + '..',
            cat(line_count),
            cat(word_count),
            cat(read_min, " min") if read_min > 0 else "< 1 min",
        ]
        for i in range(len(labels)):
            y = row_y + i * row_h
            draw_text(gr, col1_x, y, labels[i], FONT_10, c['ctx_text'])
            draw_text(gr, col2_x, y, values[i], FONT_10, c['ctx_text'],
                      dx + dw - col2_x - 8)

        # Hint
        hint = "Press ESC or Enter to close"
        hw = text_width(hint, FONT_10)
        draw_text(gr, dx + (dw - hw) // 2, dy + dh - 16, hint, FONT_10,
                  c['ctx_border'])
        overlay.present()

    # Drain pending touch events before waiting for dismiss
    mouse_clear()
    touch_down = False
    while True:
        k = get_key()
        if k == KEY_ESC or k == KEY_ENTER:
            return
        tx, ty = get_touch()
        if tx >= 0 and ty >= 0:
            touch_down = True
        elif touch_down:
            return


# ---------------------------------------------------------------------------
# Go-to-percent dialog
# ---------------------------------------------------------------------------

GOTO_REGION = (68, 68, 184, 104)


def show_goto_dialog(colors=None):
    """Read a document percentage, or return None on cancel."""
    c = get_colors(colors)
    border = c['ctx_border']
    bg = c['ctx_bg']
    fg = c['ctx_text']
    field_bg = c['bg']
    left, top, width, height = GOTO_REGION
    gr = GR_UI_BACK

    with Overlay(left, top, width, height, bg) as overlay:
        fillrect(gr, 0, 0, width, height, border, bg)
        draw_text(gr, 10, 8, "Go to %", FONT_14, fg)
        draw_text(gr, 10, 30, "Position (0-100)", FONT_10, fg)
        fillrect(gr, 10, 70, 72, 26, border, bg)
        fillrect(gr, 102, 70, 72, 26, border, c['ctx_sel'])
        draw_text(gr, 28, 77, "Cancel", FONT_10, fg)
        draw_text(gr, 130, 77, "OK", FONT_10, c['ctx_sel_text'])

        mouse_clear()
        value = None
        needs_draw = True
        touch = (-1, -1)
        while True:
            shown = '50' if value is None else value
            if needs_draw:
                fillrect(gr, 10, 43, 164, 20, border, field_bg)
                draw_text(gr, 16, 46, shown, FONT_12, c['normal'])
                overlay.present()
                needs_draw = False

            key = get_key()
            x, y = get_touch()
            if x >= 0:
                touch = (x - left, y - top)
            elif touch != (-1, -1):
                tx, ty = touch
                touch = (-1, -1)
                if 70 <= ty < 96:
                    if 10 <= tx < 82:
                        key = KEY_ESC
                    elif 102 <= tx < 174:
                        key = KEY_ENTER

            if key == KEY_ESC:
                return None
            if key == KEY_ENTER and shown:
                return min(100, int(shown))
            if key == KEY_BACKSPACE:
                value = shown[:-1]
                needs_draw = True
            elif key in KEY_DIGITS and (value is None or len(value) < 3):
                digit = '0123456789'[KEY_DIGITS.index(key)]
                value = cat(value or '', digit)
                needs_draw = True


# ---------------------------------------------------------------------------
# Keyboard shortcuts overlay
# ---------------------------------------------------------------------------

SHORTCUTS_REGION = (9, 7, 302, 212)


def show_shortcuts_overlay(colors=None):
    """Show all keyboard shortcuts in a full-screen overlay.

    Blocks until user presses a key or taps.
    """
    c = get_colors(colors)
    left, top, width, height = SHORTCUTS_REGION
    border = c['ctx_border']
    bg = c['ctx_bg']
    fg = c['ctx_text']
    header = c.get('header', fg)
    gr = GR_UI_BACK
    with Overlay(left, top, width, height, border) as overlay:
        dx, dy = 1, 1
        dw, dh = width - 2, height - 2
        fillrect(gr, dx, dy, dw, dh, bg, bg)
        fillrect(gr, dx + 10, dy + 22, dw - 20, 1, border, border)

        # Keep every shortcut label in the same PPL evaluation.
        labels = TextBatch(max_bytes=1536)
        draw_label = labels.draw_text
        title = "Keyboard Shortcuts"
        tw = text_width(title, FONT_14)
        draw_label(gr, dx + (dw - tw) // 2, dy + 4, title, FONT_14, header)

        shortcuts = (
            ("Up / Down", "Scroll line by line"),
            ("+ / -", "Page up / down"),
            ("Backspace", "Jump to start"),
            ("LOG", "Jump to end"),
            ("Left / Right", "Back / Forward file"),
            ("ESC", "Go back / Exit"),
            ("Drag", "Touch scroll"),
            ("Long press", "Context menu"),
            ("Tap header", "Collapse / expand"),
            ("Tap link", "Open linked .md file"),
            ("Scrollbar", "Tap or drag to seek"),
        )
        y = dy + 28
        for key, desc in shortcuts:
            draw_label(gr, dx + 15, y, key, FONT_10, header, 120)
            draw_label(gr, dx + 140, y, desc, FONT_10, fg, 155)
            y += 15

        hint = "Press any key to close"
        hw = text_width(hint, FONT_10)
        draw_label(gr, dx + (dw - hw) // 2, dy + dh - 14, hint, FONT_10, border)
        labels.flush()
        overlay.present()

    mouse_clear()
    touch_down = False
    while True:
        k = get_key()
        if k >= 0:
            return
        tx, ty = get_touch()
        if tx >= 0 and ty >= 0:
            touch_down = True
        elif touch_down:
            return
