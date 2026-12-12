"""MarkdownViewer for HP Prime — main entry point."""

from hpprime import mouse
from prime import (GR_AFF, DRAG_START_THRESHOLD, DRAG_REVERSAL_THRESHOLD,
    LONG_PRESS_MS, MENU_Y, MENU_HEIGHT, VIEWER_HEIGHT_FULL, KEY_UP, KEY_DOWN, KEY_ESC,
    KEY_PLUS, KEY_MINUS, KEY_BACKSPACE, KEY_LOG, KEY_F1, KEY_F2, KEY_F3, KEY_F4, KEY_F5, KEY_F6,
    KEY_LEFT, KEY_RIGHT, VerticalDrag, cat,
    escape_ppl_text, get_key, get_menu_tap, get_ticks, heval, mouse_clear)
from markdown_viewer import MarkdownViewer, clear_scroll_buffer
from ui import (ProgressPill, is_notch_tap, show_reader_menu, show_search_input,
    show_context_menu, show_list_manager, show_stats_dialog, show_goto_dialog,
    show_shortcuts_overlay)
from graphics import clear_image_atlas
from browser import file_picker
import graphics
import storage


VIEWER_MENU = ["Find", "Next", "Marks", "TOC", "More", "Theme"]
BROWSER_MENU = ["Recent", "", "", "", "Help", "Theme"]


def _browser_menu_tap(slot, selected_file):
    """Handle menu taps in the file browser.

    Returns:
        True      — redraw the browser screen.
        'restore' — present the already drawn browser screen.
        'reload'  — rebuild file list and redraw.
        'open:f'  — open file f directly.
        False     — no action.
    """
    if slot == 0:  # Recent
        recent = storage.get_recent()
        if not recent:
            return False
        result = show_list_manager(
            title="Recent Files",
            subtitle="Last opened",
            items=recent,
            empty_lines=["No recent files."],
            hint="Enter=Open  ESC=Close",
            allow_delete=False,
            menu_y=MENU_Y,
        )
        if result is not None and result.startswith('select:'):
            idx = int(result[7:])
            if idx < len(recent):
                return 'open:' + recent[idx]
        return 'restore'
    elif slot == 4:  # Help
        return 'open:' + _find_help_file()
    elif slot == 5:  # Theme
        graphics.toggle_theme()
        return True
    return False


def _find_help_file():
    """Find the best help file based on system language."""
    code = {2: 'zh', 3: 'fr', 4: 'de', 5: 'es', 6: 'nl', 7: 'pt'}.get(heval('Language'))
    if code:
        name = 'help_' + code + '.md'
        stream = storage.open_optional_text(name)
        if stream is not None:
            stream.close()
            return name
    return 'help.md'


def _open_document(filename, position, progress_pill):
    viewer = MarkdownViewer(GR_AFF, height=VIEWER_HEIGHT_FULL,
                            progress_pill=progress_pill)
    viewer.load_markdown_file(filename)
    viewer.set_scroll_position(position)
    marks = storage.load_bookmarks(filename)
    viewer.set_bookmarks(marks)
    return viewer, marks


def _run(progress_pill):
    """Run the file browser and document reader."""
    graphics.init_theme()
    last_file, last_scroll = storage.load_last_file()
    clock = get_ticks
    read_key = get_key
    read_touch = mouse
    is_match_tap = progress_pill.is_match_tap
    poll_ms = 5

    while True:
        filename = file_picker(
            title="Markdown Viewer",
            subtitle="Select a Markdown file",
            ext='.md',
            menu_labels=BROWSER_MENU,
            on_menu_tap=_browser_menu_tap,
            highlight=last_file,
            menu_y=MENU_Y,
        )
        if filename is None:
            return

        storage.add_recent(filename)

        # Navigation stacks: back and forward
        nav_stack = []
        fwd_stack = []
        saved_scroll = storage.get_scroll_pos(filename)
        if not saved_scroll and filename == last_file:
            saved_scroll = last_scroll
        viewer, marks = _open_document(filename, saved_scroll, progress_pill)

        drag = VerticalDrag()
        touch_down = False
        touch_moved = False
        tap_x = -1
        tap_y = -1
        touch_start_time = 0
        long_press_fired = False
        menu_visible = False
        action = 'back'
        scrollbar_dragging = False

        def hide_menu():
            nonlocal menu_visible
            if menu_visible:
                menu_visible = False
                viewer.restore_frame(MENU_Y, MENU_HEIGHT)

        def show_menu():
            nonlocal menu_visible
            show_reader_menu(VIEWER_MENU, MENU_Y)
            menu_visible = True

        viewer.render()
        search_case = False
        search_text = ''

        def do_search():
            nonlocal search_case, search_text
            hide_menu()
            term, search_case = show_search_input(search_text, search_case,
                                                 on_close=viewer.restore_frame)
            mouse_clear()
            if term is None:
                return
            search_text = term
            if term or viewer.is_search_active():
                viewer.search(term, case_sensitive=search_case)

        def open_bookmark_mgr():
            nonlocal marks
            hide_menu()
            target = None
            labels = [cat("Position ", p) for p in marks]
            while True:
                result = show_list_manager(
                    title="Bookmarks",
                    subtitle=filename,
                    items=labels,
                    empty_lines=["No bookmarks yet.",
                                 "Long-press in the document",
                                 "to add a bookmark."],
                    hint="Enter=Go  Del=Remove  ESC=Close",
                    allow_delete=True,
                    item_icon_color=graphics.colors['bookmark_mark'],
                    menu_y=240,
                )
                if result is None:
                    break
                if result.startswith('select:'):
                    target = marks[int(result[7:])]
                    break
                if result.startswith('delete:'):
                    marks = storage.remove_bookmark(filename, marks[int(result[7:])])
                    labels = [cat("Position ", p) for p in marks]
            mouse_clear()
            viewer.set_bookmarks(marks, render=target is None)
            if target is not None:
                viewer.set_scroll_position(target)
                viewer.render()

        def open_toc():
            hide_menu()
            headers = viewer.get_headers()
            if not headers:
                return
            labels = ['  ' * (level - 1) + title for level, title, _ in headers]
            result = show_list_manager(
                title="Table of Contents",
                subtitle=filename,
                items=labels,
                hint="Enter=Jump  ESC=Close",
                menu_y=240,
                selection_y_offset=-2,
                selected_text_x_offset=0,
            )
            mouse_clear()
            if result is None:
                viewer.restore_frame()
                return
            viewer.scroll_to_line(headers[int(result[7:])][2])

        def open_stats():
            lines, words, mins = viewer.get_document_stats()
            show_stats_dialog(filename, lines, words, mins, MENU_Y)
            viewer.restore_frame()

        def switch_document(target, position):
            nonlocal filename, marks, viewer
            filename = target
            viewer = None
            viewer, marks = _open_document(filename, position, progress_pill)
            viewer.render()
            return True

        def navigate_link(url):
            if not url.endswith('.md'):
                return False
            nav_stack.append((filename, viewer.get_scroll_position()))
            del fwd_stack[:]
            return switch_document(url, storage.get_scroll_pos(url))

        def navigate_history(source, destination):
            if not source:
                return False
            destination.append((filename, viewer.get_scroll_position()))
            return switch_document(*source.pop())

        def go_to_percent():
            pct = show_goto_dialog()
            if pct is None or not viewer.scroll_to_ratio(pct / 100.0, render=True):
                viewer.restore_frame()

        def open_more_menu():
            hide_menu()
            wrap_label = "Wrap: ON" if viewer.is_word_wrap() else "Wrap: OFF"
            font_label = "Font: " + viewer.get_font_label() + "px"
            split_label = "Split: ON" if viewer.is_split_view() else "Split: OFF"
            choices = [font_label, wrap_label, split_label,
                       "Go to %", "Shortcuts", "Doc Info"]
            if fwd_stack:
                choices.append("Forward \u25B6")
            choice = show_context_menu(160, 100, choices, content_bottom=MENU_Y)
            if choice == 0:
                viewer.cycle_font(render=False)
                viewer.render()
            elif choice == 1:
                viewer.toggle_word_wrap(render=False)
                viewer.render()
            elif choice == 2:
                viewer.toggle_split_view()
            elif choice == 3:
                viewer.restore_frame()
                go_to_percent()
            elif choice == 4:
                viewer.restore_frame()
                show_shortcuts_overlay()
                viewer.restore_frame()
            elif choice == 5:
                viewer.restore_frame()
                open_stats()
            elif choice == 6 and fwd_stack:
                navigate_history(fwd_stack, nav_stack)
            else:
                viewer.restore_frame()

        try:
            last_poll = clock() - poll_ms
            while True:
                now = clock()
                while 0 <= now - last_poll < poll_ms:
                    now = clock()
                last_poll = now
                key = read_key(0, now)
                if key >= 0:
                    if menu_visible:
                        hide_menu()
                    if key in (KEY_ESC, KEY_LEFT):
                        if not navigate_history(nav_stack, fwd_stack):
                            break
                        continue
                    elif key in (KEY_UP, KEY_DOWN):
                        viewer.scroll_by(-20 if key == KEY_UP else 20)
                    elif key in (KEY_PLUS, KEY_MINUS):
                        viewer.scroll_page(1 if key == KEY_PLUS else -1)
                    elif key in (KEY_BACKSPACE, KEY_LOG):
                        viewer.scroll_to_ratio(0 if key == KEY_BACKSPACE else 1, render=True)
                    elif key == KEY_F1:
                        do_search()
                    elif key == KEY_F2:
                        viewer.search_next()
                    elif key in (KEY_F3, KEY_F4):
                        open_toc()
                    elif key == KEY_F5:
                        open_more_menu()
                    elif key == KEY_F6:
                        graphics.toggle_theme()
                        viewer.render()
                    elif key == KEY_RIGHT:
                        navigate_history(fwd_stack, nav_stack)

                tx, ty = read_touch()[0] or (-1, -1)
                if 0 <= tx < 320 and 0 <= ty < 240:
                    if not touch_down:
                        touch_down = True
                        touch_moved = False
                        tap_x = tx
                        tap_y = ty
                        drag.start(ty)
                        touch_start_time = clock()
                        long_press_fired = False
                        scrollbar_dragging = (not menu_visible
                                              and not is_notch_tap(tx, ty)
                                              and viewer.is_scrollbar_tap(tx, ty))
                        if scrollbar_dragging:
                            viewer.scroll_from_bar(ty)
                        continue

                    if long_press_fired:
                        continue
                    if scrollbar_dragging:
                        if drag.sample(ty, 1):
                            viewer.scroll_from_bar(ty)
                        continue

                    if not touch_moved:
                        touch_moved = (abs(tx - tap_x) + abs(ty - tap_y)
                                       >= DRAG_START_THRESHOLD)
                    if menu_visible:
                        if not touch_moved or tap_y >= MENU_Y:
                            continue
                        hide_menu()
                    if touch_moved:
                        if ty < MENU_Y or tap_y < MENU_Y:
                            delta = drag.sample(ty, DRAG_REVERSAL_THRESHOLD)
                            if delta:
                                viewer.scroll_by(delta)
                    elif tap_y < MENU_Y and clock() - touch_start_time >= LONG_PRESS_MS:
                        long_press_fired = True
                        cur_tag = storage.get_tag(filename)
                        ctx_items = ["Add Bookmark", "Copy Line",
                                     "Tag: " + storage.TAG_NAMES[cur_tag]]
                        choice = show_context_menu(tap_x, tap_y, ctx_items, content_bottom=240)
                        if choice == 0:
                            pos = viewer.get_scroll_position()
                            marks = storage.add_bookmark(filename, pos)
                            viewer.set_bookmarks(marks, render=True)
                        elif choice == 1:
                            line_text = viewer.get_line_text_at_y(tap_y)
                            if line_text:
                                safe = escape_ppl_text(line_text)
                                heval(cat('AVars("Clipboard"):="', safe, '"'))
                        elif choice == 2:
                            new_tag = (cur_tag + 1) % len(storage.TAG_NAMES)
                            storage.set_tag(filename, new_tag)
                        if choice != 0:
                            viewer.restore_frame()
                elif touch_down and tx == -1 and ty == -1:
                    touch_down = False
                    if long_press_fired or touch_moved or scrollbar_dragging:
                        scrollbar_dragging = False
                        continue
                    if menu_visible:
                        slot = get_menu_tap(tap_x, tap_y, MENU_Y)
                        if slot == 0:
                            do_search()
                        elif slot == 1:
                            hide_menu()
                            viewer.search_next()
                        elif slot == 2:
                            open_bookmark_mgr()
                        elif slot == 3:
                            open_toc()
                        elif slot == 4:
                            open_more_menu()
                        elif slot == 5:
                            hide_menu()
                            graphics.toggle_theme()
                            viewer.render()
                        else:
                            hide_menu()
                    elif is_notch_tap(tap_x, tap_y):
                        show_menu()
                    elif is_match_tap(tap_x, tap_y):
                        viewer.search_next()
                    elif not viewer.outline_tap(tap_y):
                        if viewer.toggle_collapse_at(tap_x, tap_y, render=False):
                            viewer.render()
                        else:
                            url = viewer.get_link_at(tap_x, tap_y)
                            if url:
                                navigate_link(url)
        except KeyboardInterrupt:
            action = 'exit'

        progress_pill.release()
        clear_scroll_buffer()
        last_file = filename
        last_scroll = viewer.get_scroll_position()
        storage.save_last_file(filename, last_scroll)
        storage.set_scroll_pos(filename, last_scroll)
        storage.set_progress(filename, viewer.get_progress_percent())
        viewer = None
        clear_image_atlas()

        if action == 'exit':
            return


def main():
    """Run one app session and restore the calculator's decimal separator."""
    progress_pill = ProgressPill()
    saved_separator = int(heval('HSeparator'))
    try:
        if saved_separator:
            heval('HSeparator:=0')
        _run(progress_pill)
    finally:
        try:
            progress_pill.release()
            clear_scroll_buffer()
            clear_image_atlas()
        finally:
            if saved_separator:
                heval(cat('HSeparator:=', saved_separator))


try:
    main()
except KeyboardInterrupt:
    pass
