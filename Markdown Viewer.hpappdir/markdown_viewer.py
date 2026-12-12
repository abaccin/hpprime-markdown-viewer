from array import array
from hpprime import dimgrob, fillrect, strblit2
from micropython import const
import graphics
from graphics import (ImageAtlas, TextBatch, allocate_grob, clear_image_atlas, draw_rectangle,
    render_formula, text_size, text_width, text_width_cache)
from prime import (FONT_10, FONT_12, FONT_14, GR_BACK, GR_READER_FRAME, GR_AFF,
    NOTCH_Y, NOTCH_TAP_PADDING, cat)
from ui import SPLIT_TOP, draw_split_outline, outline_target


# Table limits
TABLE_MAX_COLS = const(5)
TABLE_CELL_PAD = const(3)

# Scrollbar
SCROLLBAR_WIDTH = const(4)
SCROLLBAR_MIN_THUMB = const(15)

# Blockquote
BLOCKQUOTE_INDENT = const(15)
BLOCKQUOTE_BAR_WIDTH = const(3)

# Nested lists
NESTED_LIST_INDENT = const(15)


# A partially visible text line or formula still fits in the drawing buffer.
_BACK_MARGIN = 32
_BACK_HEIGHT = 240 + 2 * _BACK_MARGIN
_LAYOUT_CACHE_LIMIT = 3
_SEARCH_HIGHLIGHT_CACHE_LIMIT = 64
_SEARCH_HIGHLIGHT_MAX_TEXT = 64
_BLOCK_TOP_PADDING = {FONT_10: 2, FONT_12: 2, FONT_14: 1}
_BLOCK_BOTTOM_PADDING = {FONT_10: 1, FONT_12: 1, FONT_14: 2}
_BLOCK_MIN_INK = {FONT_10: 11, FONT_12: 14, FONT_14: 17}
_BLOCK_FIRST = 1
_BLOCK_LAST = 2
_CODE_NAMES = ('', 'python', 'py', 'c', 'cpp', 'h', 'ppl')
_CODE_STATES = {name: index + 3 for index, name in enumerate(_CODE_NAMES)}
_frame_buffer_ready = False
_frame_owner = None


def _positions():
    return array('I')


def _heading_level(line):
    level = 0
    while level < len(line) and line[level] == '#':
        level += 1
    return level


def _iter_headings(lines):
    """Yield heading candidates outside the renderer's code and math fences."""
    in_fence = False
    for i, line in enumerate(lines):
        line = line.lstrip()
        if line.startswith('```'):
            in_fence = not in_fence
        elif not in_fence and line.startswith('#'):
            yield i, line


def _outline(lines):
    headers = []
    ends = {}
    stack = []
    for i, line in _iter_headings(lines):
        depth = _heading_level(line)
        while stack and stack[-1][0] >= depth:
            ends[stack.pop()[1]] = i
        stack.append((depth, i))
        level = min(6, depth)
        title = line[level:].strip()
        if title:
            headers.append((level, title, i))
    for _, i in stack:
        ends[i] = len(lines)
    return headers, ends


def _lower_bound(values, target, lo=0, hi=None):
    if hi is None:
        hi = len(values)
    while lo < hi:
        mid = (lo + hi) // 2
        if values[mid] < target:
            lo = mid + 1
        else:
            hi = mid
    return lo


def _upper_bound(values, target):
    lo, hi = 0, len(values)
    while lo < hi:
        mid = (lo + hi) // 2
        if values[mid] <= target:
            lo = mid + 1
        else:
            hi = mid
    return lo


class MarkdownViewer:
    """A simple markdown viewer for HP Prime."""

    def __init__(self, gr, height=230, progress_pill=None):
        self.height = height
        self.document = MarkdownDocument(progress_pill, gr)

    def load_markdown_file(self, filename):
        """Load markdown content from a file."""
        return self.document.load_file(filename)

    def render(self):
        """Render the loaded markdown document."""
        self.document.render(height=self.height)

    def restore_frame(self, y=0, height=240):
        self.document.restore_frame(y, height)

    def scroll_by(self, delta):
        return self.document.scroll_to(self.get_scroll_position() + delta)

    def scroll_page(self, direction):
        r = self.document.renderer
        return self.scroll_by(direction * r.height) if r else False

    def toggle_theme(self):
        """Toggle light/dark theme and re-render."""
        graphics.toggle_theme()
        self.render()

    def search(self, term, case_sensitive=False, render=True):
        """Search for term in the document."""
        if not self.document.renderer:
            return False
        r = self.document.renderer
        lines = self.document.lines
        r.prepare_layout(lines)
        term = (term if case_sensitive else term.lower()) if term else None
        if term != r._search_term or case_sensitive != r._search_case:
            r._search_case = case_sensitive
            r._search_term = term
            r._search_highlight_cache.clear()
            r._collect_search(lines)
        else:
            r._restart_search(lines)
        if r._search_count:
            r.scroll_offset = r._search_position(0)
        if render:
            self.render()
        return bool(r._search_count)

    def search_next(self):
        """Jump to next search match."""
        if not self.document.renderer:
            return
        r = self.document.renderer
        if not r._search_count:
            return
        if r._search_count > 1:
            r._advance_search(self.document.lines)
        moved = self.document.scroll_to(r._search_position(r._search_row_idx))
        if not moved and r._search_count > 1:
            self.document.refresh_frame()
            return True
        return moved

    def is_search_active(self):
        r = self.document.renderer
        return r is not None and bool(r._search_term)

    def get_search_info(self):
        """Return (current_match_1based, total_matches) or None."""
        r = self.document.renderer
        return r.get_search_info() if r else None

    def clear_search(self):
        """Clear search highlighting."""
        self.search(None)

    def get_scroll_position(self):
        """Get current scroll offset for bookmarking."""
        if self.document.renderer:
            return self.document.renderer.scroll_offset
        return self.document.start_offset

    def set_scroll_position(self, pos):
        """Restore a saved scroll offset."""
        if self.document.renderer:
            self.document.renderer.scroll_offset = pos
        else:
            self.document.start_offset = pos

    def is_scrollbar_tap(self, x, y):
        """Check the scrollbar track and the margin at its right."""
        r = self.document.renderer
        if not r:
            return False
        bar_x = r.x + r.width - SCROLLBAR_WIDTH
        bar_y = r.screen_y
        return bar_x <= x < 320 and bar_y <= y < bar_y + r._scrollbar_height()

    def scroll_to_ratio(self, ratio, render=False):
        """Set a position from a 0.0–1.0 ratio and report whether it changed."""
        if not self.document.renderer:
            return False
        r = self.document.renderer
        max_scroll = r._max_scroll()
        if max_scroll <= 0:
            return False
        target_offset = int(max_scroll * max(0.0, min(1.0, ratio)))
        return self.document.scroll_to(target_offset, render)

    def scroll_from_bar(self, y):
        """Scroll to the position indicated by a touch on the track."""
        r = self.document.renderer
        if not r:
            return False
        # The last row of the track represents the end of the document.
        span = r._scrollbar_height() - 1
        if span <= 0:
            return False
        local_y = max(0, min(span, y - r.screen_y))
        return self.document.scroll_to(r._max_scroll() * local_y // span)

    def set_bookmarks(self, positions, render=False):
        """Set bookmark positions for scrollbar display."""
        r = self.document.renderer
        if not r:
            self.document.start_bookmarks = positions
            return
        changed = positions != r._bookmarks
        r._bookmarks = positions
        if render:
            if changed and r._scrollbar_height():
                self.document.refresh_frame()
            else:
                self.restore_frame()

    def get_content_height(self):
        """Get total content height (for bookmark position context)."""
        if self.document.renderer:
            return self.document.renderer._content_height
        return 0

    def get_headers(self):
        """Extract table of contents from the document.

        Returns list of (level, title, line_index) tuples.
        """
        r = self.document.renderer
        lines = self.document.lines
        if not r or r._source_lines is not lines:
            return _outline(lines)[0]
        return r._get_headers(lines)

    def scroll_to_line(self, line_index, render=True):
        """Scroll so that the given source line index is visible."""
        r = self.document.renderer
        if r and 0 <= line_index < len(self.document.lines):
            r.prepare_layout(self.document.lines)
            r.scroll_offset = r._line_offset(line_index)
            if render:
                self.render()

    def get_link_at(self, tx, ty):
        """Return the URL of a link at screen coordinates, or None."""
        r = self.document.renderer
        if not r or not (r.screen_y <= ty < r.screen_y + r.height):
            return None
        ty += r.buffer_margin
        for x1, y1, x2, y2, url in r._link_zones:
            if x1 <= tx <= x2 and y1 <= ty < y2:
                return url
        return None

    def get_progress_percent(self):
        """Return scroll progress as 0–100 integer."""
        r = self.document.renderer
        return r.get_progress_percent() if r else 0

    def cycle_font(self, render=True):
        """Cycle body font through 10px, 12px, 14px."""
        if not self.document.renderer:
            return
        r = self.document.renderer
        fonts = [FONT_10, FONT_12, FONT_14]
        heights = [12, 14, 16]
        idx = fonts.index(r._body_font) if r._body_font in fonts else 0
        idx = (idx + 1) % 3
        r._body_font = fonts[idx]
        r.line_height = heights[idx]
        if render:
            self.render()

    def get_font_label(self):
        """Return current body font size as string label."""
        if not self.document.renderer:
            return '10'
        f = self.document.renderer._body_font
        return {FONT_10: '10', FONT_12: '12', FONT_14: '14'}.get(f, '10')

    def toggle_word_wrap(self, render=True):
        """Toggle word wrap on/off."""
        if not self.document.renderer:
            return
        r = self.document.renderer
        r._word_wrap = not r._word_wrap
        if render:
            self.render()

    def is_word_wrap(self):
        """Return True if word wrap is enabled."""
        if self.document.renderer:
            return self.document.renderer._word_wrap
        return True

    def toggle_collapse_at(self, tx, ty, render=True):
        """Toggle collapse for a header at screen coords. Returns True if toggled."""
        r = self.document.renderer
        if not r or not (r.screen_y <= ty < r.screen_y + r.height):
            return False
        ty += r.buffer_margin
        for x1, y1, x2, y2, line_idx in r._header_zones:
            if x1 <= tx <= x2 and y1 <= ty < y2:
                r.toggle_section(self.document.lines, line_idx)
                if render:
                    self.render()
                return True
        return False

    def get_line_text_at_y(self, screen_y):
        """Get source text of the line at screen Y coordinate."""
        if not self.document.renderer or not self.document.lines:
            return None
        r = self.document.renderer
        if r._source_lines is not self.document.lines or not r._line_y_cache:
            return None
        abs_y = screen_y + r.scroll_offset - r.screen_y
        return self.document.lines[r._find_first_visible(abs_y)]

    def set_split_viewport(self, y, height):
        """Set the renderer viewport for split-view mode."""
        if self.document.renderer:
            r = self.document.renderer
            r.y = y + r.buffer_margin
            r.height = height
            r._search_bands = None

    def is_split_view(self):
        r = self.document.renderer
        return bool(r and r.screen_y == SPLIT_TOP)

    def toggle_split_view(self):
        top = 5 if self.is_split_view() else SPLIT_TOP
        self.set_split_viewport(top, self.height + 5 - top)
        self.render()

    def outline_tap(self, y):
        if not self.is_split_view() or y >= SPLIT_TOP:
            return False
        line = outline_target(y, self.get_headers(), self.get_current_header_idx())
        if line is not None:
            self.scroll_to_line(line)
        return True

    def get_current_header_idx(self):
        """Return index of the header nearest to current scroll position."""
        headers = self.get_headers()
        r = self.document.renderer
        if not headers or not r or r._source_lines is not self.document.lines:
            return 0
        return r.current_header_index(headers)

    def get_document_stats(self):
        """Return (line_count, word_count, read_time_min) for the document."""
        lines = self.document.lines
        if not lines:
            return (0, 0, 0)
        line_count = len(lines)
        word_count = 0
        for line in lines:
            words = line.split()
            word_count += len(words)
        # Average reading speed: ~200 words/min
        read_min = (word_count + 199) // 200
        if read_min < 1 and word_count > 0:
            read_min = 1
        return (line_count, word_count, read_min)


class MarkdownRenderer:
    """Lightweight markdown renderer for HP Prime display (320x240)."""

    def __init__(self, gr, x=5, y=5, width=310, height=230, buffer_margin=0,
                 show_loading=None):
        self.gr = gr
        self.x = x
        self.buffer_margin = buffer_margin
        self.y = y + buffer_margin
        self.width = width
        self.height = height
        self._show_loading = show_loading
        self._paint_top = self.y
        self._paint_bottom = self.y + height
        self.current_y = self.y
        self.line_height = 12
        self.scroll_offset = 0
        self._text_batch = TextBatch()
        self._table_buffer = None
        self._table_start = -1
        self._table_interrupted = False
        self._table_widths = []
        self._table_num_cols = 0
        self._table_rows = {}
        self._tables = {}
        self._table_starts = []
        self._long_segments = {}
        self._wrapped_lines = {}
        self._block_heights = {}
        self._blocks = ((), ())
        self._block_edges = {}
        self._block_last_line = -1
        self._block_continues = False
        self._line_index = -1
        self._in_code_fence = False
        self._code_lang = ''
        self._content_height = 0
        self._search_term = None
        self._search_case = False
        self._search_base = ()
        self._search_spans = []
        self._search_total = 0
        self._search_section_counts = {}
        self._search_count = 0
        self._search_row_count = 0
        self._search_collector = None
        self._search_probe_y = None
        self._search_bands = None
        self._search_match_idx = 0
        self._search_row_idx = 0
        self._search_in_row = 0
        self._search_row_size = 0
        self._search_box = None
        self._search_highlight_cache = {}
        self._bookmarks = []
        self._link_zones = []  # [(x1, y1, x2, y2, url)] for tap detection
        self._header_zones = []  # [(x1, y1, x2, y2, line_idx)] for collapse taps
        self._line_y_cache = []     # abs Y offset per source line
        self._line_fence_cache = None  # One byte per source line, shared by every layout.
        self._source_lines = None
        self._layout_key = None
        self._layouts = {}
        self._layout_order = []
        self._measuring = False
        self._in_math_fence = False
        self._math_buffer = []
        self._formula_cache = {}    # expr -> (width, height)
        self._image_atlas = ImageAtlas()
        self._body_font = FONT_10
        self._space_width = None
        self._word_wrap = True
        self._collapsed_headers = set()
        self._collapsed_ranges = {}
        self._headings = None
        self._section_ends = {}
        self._fold_starts = ()
        self._fold_tops = ()
        self._fold_shifts = ()

    @property
    def screen_y(self):
        return self.y - self.buffer_margin

    def _scrollbar_height(self):
        if self._content_height <= self.height or self.width <= SCROLLBAR_WIDTH:
            return 0
        bottom = NOTCH_Y - NOTCH_TAP_PADDING
        return max(0, min(self.height, bottom - self.screen_y))

    def current_header_index(self, headers):
        lo, hi = 0, len(headers)
        while lo < hi:
            mid = (lo + hi) // 2
            if self._line_offset(headers[mid][2]) <= self.scroll_offset:
                lo = mid + 1
            else:
                hi = mid
        return max(0, lo - 1)

    def get_search_info(self):
        if self._search_count:
            return self._search_match_idx + 1, self._search_count
        return None

    def _in_view(self, y, h, lookahead=0):
        """Check whether the element overlaps the area being painted."""
        return y < self._paint_bottom + lookahead and y + h > self._paint_top

    def _line_offset(self, index):
        y = self._line_y_cache[index]
        fold = _upper_bound(self._fold_starts, index) - 1
        if fold < 0:
            return y
        start = self._fold_starts[fold]
        if index < self._collapsed_ranges[start]:
            return self._fold_tops[fold]
        return y - self._fold_shifts[fold]

    def _expanded_offset(self, offset):
        fold = _upper_bound(self._fold_tops, offset) - 1
        return offset + self._fold_shifts[fold] if fold >= 0 else offset

    def _find_first_visible(self, offset):
        index = _upper_bound(self._line_y_cache, self._expanded_offset(offset)) - 1
        return max(0, min(len(self._line_y_cache) - 2, index))

    def _reset_line_state(self):
        self._space_width = None
        self._table_buffer = None
        self._table_interrupted = False
        self._in_code_fence = False
        self._in_math_fence = False
        del self._math_buffer[:]

    def _begin_paint(self, top, bottom):
        self._paint_top = top
        self._paint_bottom = bottom
        self._text_batch.clear()
        bg = graphics.colors['bg']
        draw_rectangle(self.gr, self.x, top, self.x + self.width, bottom,
                       bg, 255, bg, 255)
        self.current_y = self.y - self.scroll_offset
        self._reset_line_state()

    def _draw_rectangle(self, x1, y1, x2, y2, edge_color, fill_color):
        self._text_batch.flush()
        draw_rectangle(self.gr, x1, y1, x2, y2, edge_color, 255, fill_color, 255)

    def _restore_fence(self, state):
        self._in_code_fence = state >= 3
        if self._in_code_fence:
            self._code_lang = _CODE_NAMES[state - 3]
        self._in_math_fence = state == 2

    def _measure_layout(self, lines):
        self._line_y_cache = offsets = _positions()
        self._tables = {}
        self._table_starts = _positions()
        self._wrapped_lines = {}
        self._blocks = ([], _positions())
        self._block_edges = {}
        self._block_last_line = -1
        self._block_continues = False
        fences = self._line_fence_cache
        record_fences = fences is None
        if record_fences:
            fences = bytearray(len(lines))
        self._reset_line_state()
        self.current_y = 0
        self._paint_top = self._paint_bottom = -1
        self._measuring = True
        append_offset = offsets.append
        render_line = self._render_line
        code_state = _CODE_STATES.get
        try:
            for index, line in enumerate(lines):
                append_offset(self.current_y)
                if record_fences:
                    if self._in_math_fence:
                        fences[index] = 2
                    elif self._in_code_fence:
                        fences[index] = code_state(self._code_lang, 3)
                render_line(line, index)
            if self._table_buffer:
                self._flush_table(len(lines))
            append_offset(self.current_y)
        finally:
            self._measuring = False
        self._line_fence_cache = fences
        return (offsets, self._tables, self._table_starts, self._wrapped_lines,
                self._blocks, self._block_edges)

    def _settings(self):
        return self.width, self._body_font, self.line_height, self._word_wrap

    def prepare_layout(self, lines):
        key = self._settings()
        new_document = self._source_lines is not lines
        if self._show_loading and (new_document or key not in self._layouts):
            self._show_loading()
        self._image_atlas.prepare(lines, self.width)
        if new_document:
            self._source_lines = lines
            self._layout_key = None
            self._layouts.clear()
            del self._layout_order[:]
            self._line_fence_cache = None
            self._headings = None
            self._section_ends = {}
            self._collapsed_headers.clear()
            self._formula_cache.clear()
            self._table_rows.clear()
            self._long_segments.clear()
            self._search_highlight_cache.clear()
        if self._layout_key == key:
            return
        layout = self._layouts.get(key)
        if layout is None:
            if len(self._layout_order) >= _LAYOUT_CACHE_LIMIT:
                del self._layouts[self._layout_order.pop(0)]
            self._layout_key = None
            layout = self._measure_layout(lines)
            self._layouts[key] = layout
        else:
            (self._line_y_cache, self._tables, self._table_starts,
             self._wrapped_lines, self._blocks, self._block_edges) = layout
            self._layout_order.remove(key)
        self._layout_order.append(key)
        self._layout_key = key
        self._update_folds(lines)
        self._collect_search(lines)

    def render(self, lines):
        """Measure the document if needed and paint its visible area."""
        global _frame_owner
        _frame_owner = None
        self.prepare_layout(lines)
        self.scroll_offset = max(0, min(self.scroll_offset, self._max_scroll()))
        self._begin_paint(self.y, self.y + self.height)
        del self._link_zones[:]
        del self._header_zones[:]
        self._render_visible(lines)
        self._text_batch.flush()

    def render_band(self, lines, top, bottom, delta):
        """Paint a document strip, shifting its tap areas when scrolling."""
        self._begin_paint(top, bottom)
        if delta:
            if self._link_zones:
                self._link_zones = self._shift_zones(self._link_zones, top, bottom, delta)
            if self._header_zones:
                self._header_zones = self._shift_zones(self._header_zones, top, bottom, delta)
        else:
            link_count = len(self._link_zones)
            header_count = len(self._header_zones)
        self._render_visible(lines)
        self._text_batch.flush()
        if not delta:
            # Repainting a highlight leaves the original tap locations valid.
            del self._link_zones[link_count:]
            del self._header_zones[header_count:]

    def _shift_zones(self, zones, top, bottom, delta):
        # Zones intersecting the strip will be generated again by the painter.
        if delta > 0:
            return [(x1, y1 - delta, x2, y2 - delta, target)
                    for x1, y1, x2, y2, target in zones
                    if self.y + delta < y2 <= top + delta]
        end_y = self.y + self.height
        return [(x1, y1 - delta, x2, y2 - delta, target)
                for x1, y1, x2, y2, target in zones
                if bottom + delta <= y1 < end_y + delta]

    def _render_visible(self, lines):
        if not lines:
            return
        offset = self.scroll_offset + self._paint_top - self.y
        if self._blocks[0]:
            self._draw_block_backgrounds()
            # The preceding line's descenders can reach the exposed pixels.
            offset -= max(0, self._block_ink_height() - self.line_height)
        n = len(lines)
        i = self._find_first_visible(offset)
        table_starts = self._table_starts
        tables = self._tables
        fences = self._line_fence_cache
        table_index = _upper_bound(table_starts, i) - 1
        if table_index >= 0:
            table_start = table_starts[table_index]
            if i <= tables[table_start][0]:
                i = table_start
        # Math is painted when its closing fence is reached.
        while i > 0 and fences[i] == 2:
            i -= 1
        fold = _upper_bound(self._fold_starts, i) - 1
        if fold >= 0:
            i = max(i, self._collapsed_ranges[self._fold_starts[fold]])
        if i >= n:
            return
        self._restore_fence(fences[i])
        self.current_y = self.y + self._line_offset(i) - self.scroll_offset

        ranges = self._collapsed_ranges
        render_line = self._render_line
        table_for = tables.get
        # A match can extend one pixel above its text row.
        paint_bottom = self._paint_bottom + bool(self._search_term)
        while i < n and self.current_y < paint_bottom:
            if i in ranges:
                i = ranges[i]
                if i < n:
                    self._restore_fence(fences[i])
                continue
            table = table_for(i)
            if table and not table[3]:
                end, rows, columns, _ = table
                self._paint_table(rows, columns, lines)
                i = end
            else:
                render_line(lines[i], i)
                i += 1
        if self._table_buffer:
            self._flush_table()

    def _block_ink_height(self):
        font = self._body_font
        height = self._block_heights.get(font)
        if height is None:
            # Include ascenders, accents and descenders in the font probe.
            _, ink_height = text_size('HÁgjpqy', font)
            height = max(_BLOCK_MIN_INK[font], ink_height)
            self._block_heights[font] = height
        return height

    def _begin_block_line(self, quote_depth=0):
        index = self._line_index
        if self._measuring:
            continued = self._block_last_line == index - 1 and self._block_continues
            flags = 0 if continued else _BLOCK_FIRST
            lines = self._source_lines
            following = lines[index + 1].lstrip() if index + 1 < len(lines) else None
            if following is None:
                self._block_continues = False
            elif quote_depth:
                self._block_continues = following.startswith('>')
            else:
                self._block_continues = not following.startswith('```')
            if not self._block_continues:
                flags |= _BLOCK_LAST
            if flags:
                self._block_edges[index] = flags
        else:
            flags = self._block_edges.get(index, 0)
        if flags & _BLOCK_FIRST:
            self.current_y += _BLOCK_TOP_PADDING[self._body_font]
        return flags

    def _end_block_line(self, flags, ink_height, quote_depth=0):
        if flags & _BLOCK_LAST:
            self.current_y += (_BLOCK_BOTTOM_PADDING[self._body_font]
                               + max(0, ink_height - self.line_height))
        if self._measuring:
            self._record_block(quote_depth)

    def _record_block(self, quote_depth=0):
        runs, bottoms = self._blocks
        line = self._line_index
        if runs and self._block_last_line == line - 1 and runs[-1][1] == quote_depth:
            bottoms[-1] = self.current_y
        else:
            runs.append((line, quote_depth))
            bottoms.append(self.current_y)
        self._block_last_line = line

    def _visible_blocks(self):
        runs, bottoms = self._blocks
        screen_origin = self.y - self.scroll_offset
        paint_top, paint_bottom = self._paint_top, self._paint_bottom
        first = self._expanded_offset(paint_top - screen_origin)
        i = _upper_bound(bottoms, first)
        offsets = self._line_y_cache
        while i < len(runs):
            line, depth = runs[i]
            fold = _upper_bound(self._fold_starts, line) - 1
            shift = 0
            if fold >= 0:
                hidden_end = self._collapsed_ranges[self._fold_starts[fold]]
                if line < hidden_end:
                    i = _upper_bound(bottoms, offsets[hidden_end])
                    continue
                shift = self._fold_shifts[fold]
            top = screen_origin + offsets[line] - shift
            if top >= paint_bottom:
                break
            # Fill only the repaint band, which can be a single row of the GROB.
            bottom = screen_origin + bottoms[i] - shift
            yield max(paint_top, top), min(paint_bottom, bottom), depth
            i += 1

    def _draw_block_backgrounds(self):
        """Paint contiguous backgrounds once, before drawing any glyphs."""
        gr, left, right = self.gr, self.x, self.x + self.width
        colors = graphics.colors
        start = end = self._paint_top
        color = None
        quote_bars = []
        for top, bottom, depth in self._visible_blocks():
            bg = colors['blockquote_bg'] if depth else colors['code_bg']
            if top != end or bg != color:
                if start < end:
                    draw_rectangle(gr, left, start, right, end, color, 255, color, 255)
                start, color = top, bg
            end = bottom
            if depth:
                quote_bars.append((top, bottom, depth))
        if start < end:
            draw_rectangle(gr, left, start, right, end, color, 255, color, 255)
        bar = colors['blockquote_bar']
        for top, bottom, depth in quote_bars:
            for d in range(depth):
                x = left + d * BLOCKQUOTE_INDENT + 3
                draw_rectangle(gr, x, top, x + BLOCKQUOTE_BAR_WIDTH, bottom,
                               bar, 255, bar, 255)

    def _get_headers(self, lines):
        if self._headings is None:
            self._headings, self._section_ends = _outline(lines)
        return self._headings

    def toggle_section(self, lines, header):
        self.prepare_layout(lines)
        previous_ranges = self._collapsed_ranges
        if header in self._collapsed_headers:
            self._collapsed_headers.discard(header)
        else:
            self._collapsed_headers.add(header)
        self._update_folds(lines)
        if self._search_base:
            self._update_search_fold(lines, header + 1, previous_ranges)

    def _update_search_fold(self, lines, first, previous_ranges):
        closing = first in self._collapsed_ranges
        opening = first in previous_ranges
        if closing == opening:
            return

        offsets = self._line_y_cache
        end = self._collapsed_ranges[first] if closing else previous_ranges[first]
        old_count = self._search_count
        old_rows = self._search_row_count
        active_y, old_shift = self._search_entry(self._search_row_idx)
        self._project_search()
        if old_count == 0 or (closing and offsets[first] <= active_y < offsets[end]):
            self._restart_search(lines)
        else:
            if active_y >= offsets[end]:
                self._search_row_idx += self._search_row_count - old_rows
                self._search_match_idx += self._search_count - old_count
            if offsets[first - 1] <= active_y < offsets[first]:
                # The heading's collapse indicator can change the match's X position.
                self._select_search_hit(lines)
            else:
                _, shift = self._search_entry(self._search_row_idx)
                if shift != old_shift:
                    left, top, right, bottom = self._search_box
                    dy = old_shift - shift
                    self._search_box = left, top + dy, right, bottom + dy

    def _update_folds(self, lines):
        starts, tops, shifts = [], [], []
        ranges = {}
        offsets = self._line_y_cache
        shift = 0
        covered_until = 0
        if self._collapsed_headers:
            self._get_headers(lines)
            for header in sorted(self._collapsed_headers):
                start = header + 1
                end = self._section_ends.get(header, start)
                if header >= covered_until and end > start:
                    ranges[start] = end
                    starts.append(start)
                    tops.append(offsets[start] - shift)
                    shift += offsets[end] - offsets[start]
                    shifts.append(shift)
                    covered_until = end
        self._collapsed_ranges = ranges
        self._fold_starts, self._fold_tops, self._fold_shifts = starts, tops, shifts
        self._content_height = offsets[-1] - shift
        self.scroll_offset = min(self.scroll_offset, self._max_scroll())

    def _matches_search(self, text):
        term = self._search_term
        return term and term in (text if self._search_case else text.lower())

    def _count_matches(self, text):
        haystack = text if self._search_case else text.lower()
        return haystack.count(self._search_term)

    def _search_ranges(self, text):
        term = self._search_term
        if not term:
            return
        haystack = text if self._search_case else text.lower()
        find = haystack.find
        start = find(term)
        if start < 0:
            return
        source_indices = None
        if len(haystack) != len(text):
            # Lowercasing can expand one source character into several characters.
            source_indices = _positions()
            append_index = source_indices.append
            for index, char in enumerate(text):
                for _ in char.lower():
                    append_index(index)

        term_length = len(term)
        while start >= 0:
            end = start + term_length
            if source_indices is None:
                yield start, end
            else:
                yield source_indices[start], source_indices[end - 1] + 1
            start = find(term, end)

    def _measure_search_ranges(self, text, font, skip):
        measure = text_width
        for start, end in self._search_ranges(text[skip:] if skip else text):
            yield measure(text[:skip + start], font), measure(text[:skip + end], font)

    def _search_pixel_ranges(self, text, font, skip):
        if len(text) > _SEARCH_HIGHLIGHT_MAX_TEXT:
            return self._measure_search_ranges(text, font, skip)
        widths = self._search_highlight_cache.get(font)
        if widths is None:
            widths = {}
            self._search_highlight_cache[font] = widths
        key = (text, skip) if skip else text
        ranges = widths.get(key)
        if ranges is None:
            ranges = tuple(self._measure_search_ranges(text, font, skip))
            if len(widths) >= _SEARCH_HIGHLIGHT_CACHE_LIMIT:
                widths.clear()
            widths[key] = ranges
        return ranges

    def _search_bounds(self, y, height, font, overhang):
        if font != FONT_14:
            y -= 1
        return y + min(overhang, height - 1), y + height

    def _highlight_search_span(self, x, y, width, height, font, overhang=0):
        top, bottom = self._search_bounds(y, height, font, overhang)
        right = x + width
        key = 'search_hl'
        box = self._search_box
        if box is not None and box[0] <= x and right <= box[2]:
            offset = self.scroll_offset - self.y
            if top + offset == box[1] and bottom + offset == box[3]:
                key = 'search_active'
        color = graphics.colors[key]
        self._draw_rectangle(x, top, right, bottom, color, color)

    def _highlight_search_text(self, text, x, y, width, font, height=None, overhang=0, skip=0,
                               row_y=None, measured_width=None):
        if not text or width <= 0:
            return
        collect = self._search_collector
        if collect is not None:
            probe = self._search_probe_y
            if row_y is None:
                row_y = y
            if probe is not None and row_y != probe:
                return
            if probe is None:
                count = self._count_matches(text[skip:] if skip else text)
                if not count:
                    return
                if measured_width is None:
                    measured_width = text_width(text, font)
                if measured_width < width:
                    collect(row_y, count)
                    return
        for left, right in self._search_pixel_ranges(text, font, skip):
            if left >= width:
                break
            right = min(max(left + 1, right), width)
            if left < right:
                if collect is not None and probe is None:
                    collect(row_y, 1)
                    continue
                if height is None:
                    height = text_size(text, font)[1]
                if collect is None:
                    self._highlight_search_span(x + left, y, right - left, height, font, overhang)
                else:
                    top, bottom = self._search_bounds(y, height, font, overhang)
                    collect(row_y, 1, (x + left, top, x + right, bottom))

    def _collect_search(self, lines):
        term = self._search_term
        hits = _positions() if term else ()
        self._search_base = hits
        self._search_total = 0
        self._search_section_counts.clear()
        if term:
            if self._show_loading:
                self._show_loading(label='Searching...')
            self._search_total = self._index_search(lines, hits)
        self._project_search()
        self._restart_search(lines)

    def _index_search(self, lines, hits):
        """Record result rows and the occurrence total for each foldable section."""
        self._get_headers(lines)
        offsets = self._line_y_cache
        sections = self._section_ends
        prefix = {}
        for header, end in sections.items():
            first = header + 1
            if first < end:
                prefix[offsets[first]] = 0
                prefix[offsets[end]] = 0
        boundaries = sorted(prefix)
        boundary_count = len(boundaries)
        total = boundary = 0
        append_hit = hits.append

        def collect(y, occurrences):
            nonlocal total, boundary
            # A boundary stores the number of occurrences strictly above it.
            while boundary < boundary_count and boundaries[boundary] <= y:
                prefix[boundaries[boundary]] = total
                boundary += 1
            if not hits or hits[-1] != y:
                append_hit(y)
            total += occurrences

        self._scan_search(lines, collect)
        for index in range(boundary, boundary_count):
            prefix[boundaries[index]] = total
        for header, end in sections.items():
            first = header + 1
            if first < end:
                occurrences = prefix[offsets[end]] - prefix[offsets[first]]
                if occurrences:
                    self._search_section_counts[first] = occurrences
        return total

    def _scan_search(self, lines, collect, target_y=None):
        top, bottom = self._paint_top, self._paint_bottom
        self._reset_line_state()
        self._paint_top = self._paint_bottom = -1
        self._search_collector = collect
        self._search_probe_y = target_y
        try:
            if target_y is not None:
                self._scan_search_row(lines, target_y)
                return
            first = 0
            for start in self._table_starts:
                stop, rows, columns, _ = self._tables[start]
                self._collect_text_matches(lines, first, stop)
                if columns[1] is not None:
                    # The end offset includes the table, also after a fence.
                    self.current_y = self._line_y_cache[stop] - self._table_height(rows)
                    self._paint_table(rows, columns, lines)
                first = stop
            self._collect_text_matches(lines, first, len(lines))
        finally:
            self._search_collector = None
            self._search_probe_y = None
            self._paint_top, self._paint_bottom = top, bottom

    def _scan_search_row(self, lines, y):
        offsets = self._line_y_cache
        source = _upper_bound(offsets, y) - 1
        table_index = _upper_bound(self._table_starts, source) - 1
        if table_index >= 0:
            end, rows, columns, _ = self._tables[self._table_starts[table_index]]
            table_y = offsets[end] - self._table_height(rows)
            if columns[1] is not None and 0 <= (y - table_y) // (self.line_height + 2) < len(rows):
                self.current_y = table_y
                self._paint_table(rows, columns, lines)
                return

        first = source
        if self._line_fence_cache[source] == 2:
            while first > 0 and self._line_fence_cache[first - 1] == 2:
                first -= 1
        self._collect_text_matches(lines, first, source + 1)

    def _collect_text_matches(self, lines, first, end):
        fences = self._line_fence_cache
        offsets = self._line_y_cache
        matches = self._matches_search
        render_line = self._render_line
        render_formula = self._render_formula
        for i in range(first, end):
            line = lines[i]
            state = fences[i]
            if state == 2:
                # The renderer draws all expressions at the closing math fence.
                if line.lstrip().startswith('```'):
                    start = i
                    while start > first and fences[start - 1] == 2:
                        start -= 1
                    self.current_y = offsets[i]
                    for j in range(start, i):
                        expr = lines[j].strip()
                        if expr:
                            render_formula(expr)
            elif (line and (state or line[0] != '|') and matches(line)
                  and not line.lstrip().startswith('```')):
                self.current_y = offsets[i]
                self._restore_fence(state)
                render_line(line, i)

    def _project_search(self):
        spans = []
        hits = self._search_base
        skipped = previous = shift = 0
        hidden = 0
        if hits:
            for i, start in enumerate(self._fold_starts):
                hidden += self._search_section_counts.get(start, 0)
                top = self._line_y_cache[start]
                end = self._line_y_cache[self._collapsed_ranges[start]]
                first = _lower_bound(hits, top)
                after = _lower_bound(hits, end)
                if first > previous:
                    spans.append((first - skipped, skipped, shift))
                skipped += after - first
                previous = after
                shift = self._fold_shifts[i]
            if previous < len(hits):
                spans.append((len(hits) - skipped, skipped, shift))
        self._search_spans = spans
        self._search_row_count = len(hits) - skipped
        self._search_count = self._search_total - hidden
        self._search_bands = None

    def _search_entry(self, index):
        for end, skipped, shift in self._search_spans:
            if index < end:
                return self._search_base[index + skipped], shift
        return 0, 0

    def _search_position(self, index):
        y, shift = self._search_entry(index)
        return y - shift

    def _restart_search(self, lines):
        self._search_match_idx = self._search_row_idx = self._search_in_row = 0
        self._select_search_hit(lines)

    def _advance_search(self, lines):
        if self._search_match_idx + 1 == self._search_count:
            self._restart_search(lines)
            return
        self._search_match_idx += 1
        self._search_in_row += 1
        if self._search_in_row == self._search_row_size:
            self._search_row_idx += 1
            self._search_in_row = 0
        self._select_search_hit(lines)

    def _select_search_hit(self, lines):
        self._search_box = None
        self._search_row_size = 0
        if not self._search_count:
            return
        y, shift = self._search_entry(self._search_row_idx)
        selected = self._search_in_row
        box = None
        count = 0

        def collect(_, occurrences, rect):
            nonlocal count, box
            if count == selected:
                box = rect
            count += occurrences

        self._scan_search(lines, collect, target_y=y)
        if box is None:
            raise RuntimeError('Could not locate current search match')
        left, top, right, bottom = box
        self._search_box = left, top - shift, right, bottom - shift
        self._search_row_size = count

    def _render_line(self, line, line_idx=-1):
        """Render a single line of markdown."""
        self._line_index = line_idx
        images = self._image_atlas.images
        if line_idx in images:
            if self._table_buffer:
                self._flush_table(line_idx)
            self._render_image(images[line_idx])
            return

        line = line.rstrip()
        stripped = line.lstrip()

        # Handle code/math fences
        if stripped.startswith('```'):
            if self._table_buffer:
                self._table_interrupted = True
            if self._in_math_fence:
                self._in_math_fence = False
                self._flush_math()
                return
            elif self._in_code_fence:
                self._in_code_fence = False
                return
            else:
                tag = stripped[3:].strip().lower()
                if tag in ('math', 'formula', 'cas'):
                    self._in_math_fence = True
                    self._math_buffer = []
                    return
                else:
                    self._in_code_fence = True
                    self._code_lang = tag
                    return

        if self._in_math_fence:
            self._math_buffer.append(line)
            return

        if self._in_code_fence:
            self._render_code_line(line)
            return

        # Check if we're collecting table rows
        if self._table_buffer:
            if line.startswith('|'):
                self._buffer_table_line(line, line_idx)
                return
            else:
                self._flush_table(line_idx)

        if not stripped:
            self.current_y += self.line_height // 2
            return

        if line.startswith('|'):
            self._buffer_table_line(line, line_idx)
        elif line.startswith('#'):
            self._render_header(line, line_idx)
        elif stripped == '---' or stripped == '***' or stripped == '___':
            self._render_hr()
        elif stripped.startswith('>'):
            self._render_blockquote(stripped)
        else:
            # Detect indentation for nested lists
            sl = line.lstrip(' ')
            level = (len(line) - len(sl)) // 2

            # Task list
            if (sl.startswith('- [ ] ') or
                    sl.startswith('- [x] ') or
                    sl.startswith('- [X] ')):
                checked = sl[3] in ('x', 'X')
                self._render_task_list_item(sl[6:], checked, level)
            # Unordered list
            elif sl.startswith('- ') or sl.startswith('* '):
                self._render_list_item(sl[2:], indent_level=level)
            # Ordered list
            elif self._is_ordered_list(sl):
                dot = sl.index('.')
                num = sl[:dot]
                text = sl[dot + 1:].lstrip()
                if text:
                    self._render_list_item(text, bullet=num + '.', indent_level=level)
            else:
                self._render_paragraph(line)

    # Keywords per language for syntax highlighting
    _KW = {
        'python': {'False','None','True','and','as','assert','async',
            'await','break','class','continue','def','del','elif',
            'else','except','finally','for','from','global','if',
            'import','in','is','lambda','not','or','pass','raise',
            'return','try','while','with','yield'},
        'c': {'auto','break','case','char','const','continue',
            'default','do','double','else','enum','extern','float',
            'for','goto','if','int','long','register','return',
            'short','signed','sizeof','static','struct','switch',
            'typedef','union','unsigned','void','volatile','while',
            'include','define','ifdef','ifndef','endif','pragma'},
        'ppl': {'BEGIN','END','IF','THEN','ELSE','FOR','FROM','TO',
            'STEP','DO','WHILE','REPEAT','UNTIL','RETURN','LOCAL',
            'EXPORT','CASE','DEFAULT','IFERR','KILL','PRINT',
            'FREEZE','MSGBOX','INPUT','CHOOSE','TEXTOUT_P',
            'RECT_P','LINE_P','ARC_P','BLIT_P','DRAWMENU',
            'GROBW_P','GROBH_P','DIMGROB_P','RGB','GETKEY',
            'MOUSE','WAIT','SIZE','DIM','MAKELIST','CONCAT'},
    }
    _KW['cpp'] = _KW['c']
    _KW['h'] = _KW['c']
    _KW['py'] = _KW['python']

    _BUILTINS = {
        'python': {'abs','all','any','bin','bool','bytes','chr',
            'dict','dir','enumerate','eval','filter','float',
            'format','getattr','hasattr','hex','id','input','int',
            'isinstance','iter','len','list','map','max','min',
            'next','object','oct','open','ord','pow','print',
            'range','repr','reversed','round','set','setattr',
            'slice','sorted','str','sum','super','tuple','type',
            'vars','zip','self'},
    }
    _BUILTINS['py'] = _BUILTINS['python']

    def _tokenize_code(self, line, lang):
        """Tokenize a code line into (text, color_key) segments."""
        c = graphics.colors
        code_c = c['code']
        kw_c = c.get('syn_keyword', code_c)
        str_c = c.get('syn_string', code_c)
        cmt_c = c.get('syn_comment', code_c)
        num_c = c.get('syn_number', code_c)
        bi_c = c.get('syn_builtin', code_c)
        dec_c = c.get('syn_decorator', code_c)
        kw_set = self._KW.get(lang)
        bi_set = self._BUILTINS.get(lang)
        tokens = []
        append_token = tokens.append
        i = 0
        n = len(line)
        while i < n:
            ch = line[i]
            # Comments: # (python/ppl) or // (c/cpp)
            if ch == '#' and lang in ('python', 'py', 'ppl'):
                # But skip #include, #define etc in PPL context
                if lang == 'ppl' or (i == 0 or line[i-1] == ' '):
                    append_token((line[i:], cmt_c))
                    break
            if ch == '/' and i + 1 < n and line[i+1] == '/' and lang in ('c', 'cpp', 'h', 'ppl'):
                append_token((line[i:], cmt_c))
                break
            # Strings
            if ch in ('"', "'"):
                q = ch
                j = i + 1
                while j < n:
                    if line[j] == '\\':
                        j += 2
                        continue
                    if line[j] == q:
                        j += 1
                        break
                    j += 1
                append_token((line[i:j], str_c))
                i = j
                continue
            # Decorator
            if ch == '@' and lang in ('python', 'py') and (i == 0 or line[i-1] == ' '):
                j = i + 1
                while j < n and (line[j].isalpha() or line[j] == '_' or line[j] == '.'):
                    j += 1
                append_token((line[i:j], dec_c))
                i = j
                continue
            # Numbers
            if ch.isdigit() or (ch == '.' and i + 1 < n and line[i+1].isdigit()):
                j = i + 1
                while j < n and (line[j].isdigit() or line[j] in '.xXabcdefABCDEF_'):
                    j += 1
                append_token((line[i:j], num_c))
                i = j
                continue
            # Identifiers / keywords
            if ch.isalpha() or ch == '_':
                j = i + 1
                while j < n and (line[j].isalpha() or line[j].isdigit() or line[j] == '_'):
                    j += 1
                word = line[i:j]
                if kw_set and word in kw_set:
                    append_token((word, kw_c))
                elif bi_set and word in bi_set:
                    append_token((word, bi_c))
                else:
                    append_token((word, code_c))
                i = j
                continue
            # Other characters (operators, whitespace, etc.)
            j = i + 1
            while j < n and not (line[j].isalpha() or line[j] == '_' or
                    line[j].isdigit() or line[j] in '#@"\'/' or
                    (line[j] == '.' and j + 1 < n and line[j+1].isdigit())):
                j += 1
            append_token((line[i:j], code_c))
            i = j
        return tokens

    def _code_runs(self, line, left, right):
        lang = self._code_lang
        if lang not in self._KW:
            yield left, line, graphics.colors['code']
            return
        x = left
        font = self._body_font
        measure = text_width
        for text, color in self._tokenize_code(line, lang):
            width = measure(text, font)
            if x + width > right:
                break
            yield x, text, color
            x += width

    def _highlight_code_matches(self, line, runs, right, overhang):
        font = self._body_font
        collect = self._search_collector
        y = self.current_y
        probe = self._search_probe_y
        if probe is not None and probe != y:
            return
        measure = text_width
        if collect is not None and probe is None and runs:
            last_x, last_text, _ = runs[-1]
            if (last_x + measure(last_text, font) < right
                    and sum(len(text) for _, text, _ in runs) == len(line)):
                collect(y, self._count_matches(line))
                return
        run_index = 0
        offset = 0
        line_height = self.line_height
        highlight_span = self._highlight_search_span
        for start, end in self._search_ranges(line):
            left = right_edge = None
            while run_index < len(runs):
                x, text, _ = runs[run_index]
                run_end = offset + len(text)
                if start < run_end:
                    left_px = x + measure(text[:max(0, start - offset)], font)
                    right_px = min(right, max(left_px + 1, x + measure(text[:end - offset], font)))
                    if left_px < right_px:
                        if collect is None:
                            highlight_span(left_px, y, right_px - left_px, line_height, font, overhang)
                        else:
                            if left is None:
                                left = left_px
                            right_edge = right_px
                if end <= run_end:
                    break
                offset = run_end
                run_index += 1
            if left is not None:
                # One occurrence may cross several syntax colors.
                if probe is None:
                    collect(y, 1)
                else:
                    top, bottom = self._search_bounds(y, line_height, font, overhang)
                    collect(y, 1, (left, top, right_edge, bottom))
            if run_index == len(runs):
                break

    def _render_code_line(self, line):
        """Render a line inside a code fence with syntax highlighting."""
        ink_height = self._block_ink_height()
        flags = self._begin_block_line()
        visible = self._in_view(self.current_y, ink_height, bool(self._search_term))
        collect = self._search_collector is not None
        matched = (visible or collect) and self._matches_search(line)
        if line and (visible or matched):
            left = self.x + 4
            right = self.x + self.width
            runs = self._code_runs(line, left, right)
            if matched:
                overhang = max(0, ink_height - self.line_height)
                if self._code_lang in self._KW:
                    runs = tuple(runs)
                    self._highlight_code_matches(line, runs, right, overhang)
                else:
                    self._highlight_search_text(line, left, self.current_y, right - left,
                                                self._body_font, self.line_height, overhang)
            if visible:
                draw_text = self._text_batch.draw_text
                text_y = self.current_y
                font = self._body_font
                for x, text, color in runs:
                    draw_text(self.gr, x, text_y, text, font, color, right - x)
        self.current_y += self.line_height
        self._end_block_line(flags, ink_height)

    def _flush_math(self):
        """Render collected math fence lines as pretty-printed formulas."""
        for line in self._math_buffer:
            expr = line.strip()
            if expr:
                self._render_formula(expr)
        del self._math_buffer[:]

    def _render_formula(self, expr):
        """Render a CAS expression as a formatted formula."""
        formula = self._formula_cache.get(expr)
        if formula is None:
            display = graphics.format_math(expr)
            fw, fh = text_size(display, graphics.FORMULA_FONT)
            formula = (display, fw, fh)
            self._formula_cache[expr] = formula
        display, fw, fh = formula
        pad = 6
        total_w = fw + pad * 2 + 2
        total_h = fh + pad * 2 + 2

        # Clamp width to available area
        if total_w > self.width:
            total_w = self.width

        # Center horizontally
        fx = self.x + (self.width - total_w) // 2

        visible = self._in_view(self.current_y, total_h)
        matched = (visible or self._search_collector is not None) and self._matches_search(display)
        if matched and self._search_collector is not None:
            label_x = fx + pad
            self._highlight_search_text(display, label_x, self.current_y + pad + 1,
                                        self.x + self.width - label_x, graphics.FORMULA_FONT, fh,
                                        row_y=self.current_y, measured_width=fw)
        c = graphics.colors
        if visible:
            self._text_batch.flush()
            draw_label = self._text_batch.draw_text
            if matched:
                def draw_label(gr, x, y, text, font, color, width):
                    clip = min(width, self.x + self.width - x)
                    self._highlight_search_text(text, x, y, clip, font, fh)
                    self._text_batch.draw_text(gr, x, y, text, font, color, width)
            render_formula(self.gr, fx, self.current_y,
                           expr, fw, fh,
                           c.get('formula_border', c['table_border']),
                           c['normal'],
                           c.get('formula_bg', 0xF0F0FF),
                           draw_label=draw_label, formatted=display)

        self.current_y += total_h + 4

    def _is_ordered_list(self, line):
        """Check if line starts with a number followed by '. '."""
        dot = line.find('.')
        if dot > 0 and dot < len(line) - 1 and line[dot + 1] == ' ':
            return line[:dot].isdigit()
        return False

    def _render_hr(self):
        """Render a horizontal rule."""
        self.current_y += 4
        if self._in_view(self.current_y, 1):
            c = graphics.colors
            self._draw_rectangle(self.x, self.current_y,
                                 self.x + self.width, self.current_y + 1,
                                 c['normal'], c['normal'])
        self.current_y += 6

    def _header_style(self, level):
        bf = self._body_font
        if level == 1:
            return max(FONT_14, bf), 3
        if level == 2:
            return max(FONT_12, bf), 2
        return bf, 0

    def _render_header(self, line, line_idx=-1):
        """Render a header line (# Header)."""
        level = min(6, _heading_level(line))
        text = line[level:].strip()
        fontsize, padding = self._header_style(level)
        self.current_y += padding

        # Collapse indicator
        collapsed = line_idx >= 0 and line_idx in self._collapsed_headers
        prefix = '\u25B6 ' if collapsed else '\u25BC '
        display = prefix + text

        h = self.line_height + fontsize * 4
        visible = self._in_view(self.current_y, h, bool(self._search_term))
        if self._search_term and (visible or self._search_collector is not None):
            self._highlight_search_text(display, self.x, self.current_y, self.width,
                                        fontsize, skip=len(prefix))
        if visible:
            self._text_batch.draw_text(self.gr, self.x, self.current_y,
                                       display, fontsize, graphics.colors['header'],
                                       self.width)
            # Record tappable header zone
            if line_idx >= 0 and self.current_y < self._paint_bottom:
                self._header_zones.append((
                    self.x, self.current_y,
                    self.x + self.width,
                    self.current_y + h, line_idx))
        self.current_y += h
        self.current_y += 3

    def _render_blockquote(self, line):
        """Render a blockquote line (> text), supports nesting."""
        depth = 0
        temp = line
        while temp.startswith('>'):
            depth += 1
            temp = temp[1:]
            if temp.startswith(' '):
                temp = temp[1:]

        text_x = self.x + depth * BLOCKQUOTE_INDENT
        ink_height = self._block_ink_height()
        flags = self._begin_block_line(depth)
        self._render_wrapped(temp.strip(), text_x, ink_height)
        self._end_block_line(flags, ink_height, depth)

    def _render_task_list_item(self, text, checked, indent_level=0):
        """Render a task list item with checkbox."""
        indent = indent_level * NESTED_LIST_INDENT
        box_x = self.x + 10 + indent
        box_y = self.current_y + 2
        box_size = 8
        text_x = box_x + box_size + 5

        if self._in_view(self.current_y, self.line_height):
            c = graphics.colors
            # Draw checkbox border
            self._draw_rectangle(box_x, box_y,
                                 box_x + box_size, box_y + box_size,
                                 c['normal'], c['bg'])
            if checked:
                # Draw filled check indicator
                self._draw_rectangle(box_x + 2, box_y + 2,
                                     box_x + box_size - 2, box_y + box_size - 2,
                                     c['task_done'], c['task_done'])

        self._render_wrapped(text, text_x)

    def _render_list_item(self, text, bullet='\u2022', indent_level=0):
        """Render a list item with bullet or number prefix."""
        indent = indent_level * NESTED_LIST_INDENT
        bullet_x = self.x + 10 + indent
        text_x = self.x + 25 + indent

        if self._in_view(self.current_y, self.line_height):
            self._text_batch.draw_text(self.gr, bullet_x, self.current_y,
                                       bullet, self._body_font,
                                       graphics.colors['normal'],
                                       self.x + self.width - bullet_x)
        self._render_wrapped(text, text_x)

    def _is_table_separator(self, cells):
        """Check if cells form a separator row like |---|---|."""
        for c in cells:
            stripped = c.replace('-', '').replace(':', '').replace(' ', '')
            if stripped != '':
                return False
        return True

    def _table_cells(self, line):
        parts = line.split('|')
        if parts and parts[0].strip() == '':
            parts = parts[1:]
        if parts and parts[-1].strip() == '':
            parts = parts[:-1]
        return [cell.strip() for cell in parts]

    def _buffer_table_line(self, line, line_idx):
        """Buffer a table row for measuring the columns."""
        cells = self._table_cells(line)
        if self._is_table_separator(cells):
            return
        if not self._table_buffer:
            self._table_start = line_idx
            self._table_buffer = _positions()
            self._table_widths = []
            self._table_num_cols = 0
        self._table_buffer.append(line_idx)
        if self._measuring:
            count = len(cells)
            self._table_num_cols = max(self._table_num_cols, count)
            if self._table_num_cols <= TABLE_MAX_COLS:
                widths = self._table_widths
                if len(widths) < count:
                    widths.extend([0] * (count - len(widths)))
                for i, cell in enumerate(cells):
                    w = text_width(cell, self._body_font)
                    if w > widths[i]:
                        widths[i] = w

    def _table_columns(self):
        num_cols = self._table_num_cols
        if not num_cols or num_cols > TABLE_MAX_COLS:
            return (num_cols, None)
        col_widths = self._table_widths
        pad = TABLE_CELL_PAD
        total_w = sum(w + pad * 2 for w in col_widths) + num_cols + 1

        if total_w > self.width:
            avail = self.width - (num_cols + 1)
            per_col = avail // num_cols - pad * 2
            if per_col < 10:
                return (num_cols, None)
            col_widths = [per_col] * num_cols
        return (num_cols, col_widths)

    def _flush_table(self, end_index=-1):
        """Render visible rows with the table's cached column widths."""
        rows = self._table_buffer
        self._table_buffer = None
        if not rows:
            return
        table = self._tables.get(self._table_start)
        if table is None:
            columns = self._table_columns()
            if self._table_start >= 0 and end_index >= 0:
                sources = self._table_rows.get(self._table_start)
                if sources is None:
                    sources = self._table_rows[self._table_start] = rows
                self._table_starts.append(self._table_start)
                self._tables[self._table_start] = (
                    end_index, sources, columns, self._table_interrupted)
        else:
            columns = table[2]
        self._table_interrupted = False
        self._paint_table(rows, columns, self._source_lines)
        if self._measuring and 0 <= end_index < len(self._line_y_cache):
            self._line_y_cache[end_index] = self.current_y

    def _table_height(self, rows):
        return len(rows) * (self.line_height + 2) + 4

    def _paint_table(self, rows, columns, lines):
        num_cols, col_widths = columns
        if col_widths is None:
            self._render_table_warning(num_cols)
            return

        row_h = self.line_height + 2
        start_y = self.current_y
        table_end = start_y + self._table_height(rows)
        pad = TABLE_CELL_PAD
        if self._search_collector is not None:
            probe = self._search_probe_y
            first, stop = 0, len(rows)
            if probe is not None:
                first = (probe - start_y) // row_h
                stop = first + 1
            for ri in range(first, stop):
                line = lines[rows[ri]]
                if not self._matches_search(line):
                    continue
                row_y = start_y + ri * row_h
                cx = self.x
                for cell, width in zip(self._table_cells(line), col_widths):
                    self._highlight_search_text(cell, cx + pad, row_y + 3, width,
                                                FONT_10, row_h - 2, row_y=row_y)
                    cx += width + pad * 2
            self.current_y = table_end
            return

        end_y = self._paint_bottom
        # Cell borders extend one pixel past the nominal row height.
        first = max(0, (self._paint_top - start_y - 1) // row_h)
        stop = min(len(rows), (end_y - start_y + row_h - 1) // row_h)
        self.current_y = table_end
        if first >= stop:
            return

        c = graphics.colors
        th_bg = c['table_header_bg']
        alt_bg = c['table_alt_bg']
        bg = c['bg']
        t_border = c['table_border']
        c_bold = c['bold']
        c_normal = c['normal']
        draw_text = self._text_batch.draw_text
        gr = self.gr

        for ri in range(first, stop):
            row = self._table_cells(lines[rows[ri]])
            row_y = start_y + ri * row_h
            is_header = (ri == 0)

            if is_header:
                row_bg = th_bg
            elif ri % 2 == 0:
                row_bg = alt_bg
            else:
                row_bg = bg

            cx = self.x
            txt_color = c_bold if is_header else c_normal
            for ci in range(num_cols):
                cell_w = col_widths[ci] + pad * 2
                cell_text = row[ci] if ci < len(row) else ''
                # Overlap adjacent borders by one pixel.
                self._draw_rectangle(cx, row_y, cx + cell_w + 1, row_y + row_h + 1,
                                     t_border, row_bg)
                if self._search_term:
                    self._highlight_search_text(cell_text, cx + pad, row_y + 3, col_widths[ci],
                                                FONT_10, row_h - 2)

                draw_text(gr, cx + pad, row_y + 3,
                          cell_text, FONT_10, txt_color, col_widths[ci])
                if is_header:
                    draw_text(gr, cx + pad + 1, row_y + 3,
                              cell_text, FONT_10, c_bold,
                              col_widths[ci])
                cx += cell_w

    def _render_table_warning(self, num_cols):
        """Show a warning when a table is too wide to render."""
        msg = cat('[Table too wide (', num_cols, ' cols)]')
        if self._in_view(self.current_y, self.line_height):
            self._text_batch.draw_text(self.gr, self.x, self.current_y,
                                       msg, self._body_font, graphics.colors['warning'],
                                       self.width)
        self.current_y += self.line_height

    def _render_paragraph(self, line):
        """Render a paragraph with inline formatting."""
        self._render_wrapped(line, self.x)

    def _row_segments(self, segments, breaks, first, stop):
        first_segment, start = breaks[first * 2], breaks[first * 2 + 1]
        end_segment, end = len(segments), 0
        if stop * 2 < len(breaks):
            end_segment, end = breaks[stop * 2], breaks[stop * 2 + 1]
        for i in range(first_segment, min(len(segments), end_segment + 1)):
            if i == end_segment and not end:
                break
            seg = segments[i]
            left = start if i == first_segment else 0
            # The space before the first word on the next row belongs to
            # the wrap, so it must not be interpreted again at the edge.
            right = end - 1 if i == end_segment else len(seg[1])
            yield (seg[0], seg[1][left:right]) + seg[2:]

    def _render_wrapped(self, text, start_x, ink_height=0):
        """Render text with word wrapping and inline formatting."""
        lh = self.line_height
        view_height = max(lh, ink_height)
        overhang = view_height - lh
        in_view = self._in_view
        wrap = self._word_wrap
        measuring = self._measuring
        search_words = bool(self._search_term and ' ' not in self._search_term)
        collect_search = self._search_collector is not None
        if not wrap and not in_view(self.current_y, view_height, search_words) and not collect_search:
            self.current_y += lh
            return

        end_y = None
        breaks = None
        clipped = False
        layout = self._wrapped_lines.get(self._line_index)
        if layout is not None:
            segments, rows, clipped = layout
            row_count = len(rows) // 2
            top = self.current_y
            end_y = top + row_count * lh
            if collect_search:
                if not search_words:
                    self.current_y = end_y
                    return
                probe = self._search_probe_y
                if probe is None:
                    if not clipped:
                        collect = self._search_collector
                        count = self._count_matches
                        for row in range(row_count):
                            occurrences = sum(count(seg[1]) for seg in
                                              self._row_segments(segments, rows, row, row + 1))
                            if occurrences:
                                collect(top + row * lh, occurrences)
                        self.current_y = end_y
                        return
                    first, stop = 0, row_count
                else:
                    first = max(0, (probe - top) // lh)
                    stop = min(row_count, first + 1)
            else:
                first = max(0, (self._paint_top - top - overhang) // lh)
                stop = min(row_count, (self._paint_bottom + search_words - top + lh - 1) // lh)
            if first >= stop:
                self.current_y = end_y
                return
            self.current_y = top + first * lh
            segments = self._row_segments(segments, rows, first, stop)
        else:
            segments = self._long_segments.get(self._line_index)
            if segments is None:
                segments = self._parse_inline(text)
            if wrap and measuring and len(text) > 256:
                breaks = _positions()
                append_break = breaks.append
                append_break(0)
                append_break(0)

        line_y = self.current_y
        visible = in_view(line_y, view_height, search_words)
        current_x = start_x
        max_x = self.x + self.width - SCROLLBAR_WIDTH - 1

        c = graphics.colors
        normal_color = c['normal']
        bf = self._body_font
        measure = text_width
        if self._space_width is None:
            self._space_width = measure(' ', bf)
        sp_w = self._space_width
        cached_width = text_width_cache(bf).get
        gr = self.gr
        draw_text = self._text_batch.draw_text
        highlight_text = self._highlight_search_text if search_words else None

        for segment_index, seg in enumerate(segments):
            seg_type = seg[0]
            seg_text = seg[1]
            seg_url = seg[2] if len(seg) > 2 else None
            color = c.get(seg_type, normal_color)
            search_segment = search_words and not measuring and self._matches_search(seg_text)

            words = seg_text.split(' ')
            char_index = 0
            for wi in range(len(words)):
                word = words[wi]
                word_start = char_index
                if breaks is not None:
                    char_index += len(word) + 1
                if wi > 0:
                    if current_x + sp_w > max_x and current_x > start_x:
                        if wrap:
                            if breaks is not None:
                                append_break(segment_index)
                                append_break(word_start)
                            line_y += lh
                            current_x = start_x
                            visible = in_view(line_y, view_height, search_words)
                    else:
                        current_x += sp_w

                if not word:
                    continue

                w = cached_width(word)
                if w is None:
                    w = measure(word, bf)
                if current_x + w > max_x and current_x > start_x:
                    if wrap:
                        if breaks is not None:
                            append_break(segment_index)
                            append_break(word_start)
                        line_y += lh
                        current_x = start_x
                        visible = in_view(line_y, view_height, search_words)

                if breaks is not None and current_x + w >= max_x:
                    clipped = True
                if not visible and not collect_search:
                    current_x += w
                    continue
                clip_w = max_x - current_x
                if clip_w <= 0:
                    if not wrap:
                        self.current_y = line_y + lh
                        return
                    current_x += w
                    continue

                if search_segment:
                    # Keep descenders from the preceding quote row visible.
                    highlight_text(word, current_x, line_y, clip_w,
                                   bf, lh, overhang, measured_width=w)
                if visible:
                    draw_text(gr, current_x, line_y, word, bf, color, clip_w)
                    if seg_type == 'bold':
                        draw_text(gr, current_x + 1, line_y, word, bf, color, clip_w)

                    # Strikethrough line
                    if seg_type == 'strikethrough':
                        mid_y = line_y + lh // 2 - (2 if bf == FONT_10 else 0)
                        self._draw_rectangle(current_x, mid_y, current_x + w,
                                             mid_y + 1, color, color)

                    # Record link zones for tap detection
                    if seg_type == 'link' and seg_url and in_view(line_y, lh):
                        self._link_zones.append((
                            current_x, line_y,
                            current_x + w,
                            line_y + lh,
                            seg_url))

                current_x += w

        if breaks is not None and len(breaks) > 8:
            self._long_segments[self._line_index] = segments
            self._wrapped_lines[self._line_index] = (segments, breaks, clipped)
        self.current_y = line_y + lh if end_y is None else end_y

    def _parse_inline(self, text):
        """Parse inline markdown formatting.

        Returns list of tuples: (type, text) or (type, text, url) for links.
        Type is one of: 'normal', 'bold', 'italic', 'code', 'strikethrough', 'link'.

        Uses index tracking instead of character-by-character buffering
        to minimize temporary string allocations on constrained hardware.
        """
        if '[' not in text and '*' not in text and '`' not in text and '~~' not in text:
            return [('normal', text)]

        segments = []
        append_segment = segments.append
        find = text.find
        i = 0
        n = len(text)
        ns = 0  # start of current normal-text span

        while i < n:
            ch = text[i]

            # ~~strikethrough~~
            if ch == '~' and i + 1 < n and text[i + 1] == '~':
                if i > ns:
                    append_segment(('normal', text[ns:i]))
                end = find('~~', i + 2)
                if end != -1:
                    append_segment(('strikethrough', text[i + 2:end]))
                    i = end + 2
                    ns = i
                    continue
                ns = i

            # [link text](url)
            if ch == '[':
                bracket_end = find(']', i + 1)
                if (bracket_end != -1 and bracket_end + 1 < n
                        and text[bracket_end + 1] == '('):
                    paren_end = find(')', bracket_end + 2)
                    if paren_end != -1:
                        if i > ns:
                            append_segment(('normal', text[ns:i]))
                        append_segment(('link', text[i + 1:bracket_end],
                                         text[bracket_end + 2:paren_end]))
                        i = paren_end + 1
                        ns = i
                        continue

            # **bold**
            if ch == '*' and i + 1 < n and text[i + 1] == '*':
                if i > ns:
                    append_segment(('normal', text[ns:i]))
                end = find('**', i + 2)
                if end != -1:
                    append_segment(('bold', text[i + 2:end]))
                    i = end + 2
                    ns = i
                    continue
                ns = i

            # *italic*
            elif ch == '*':
                if i > ns:
                    append_segment(('normal', text[ns:i]))
                end = find('*', i + 1)
                if end != -1:
                    append_segment(('italic', text[i + 1:end]))
                    i = end + 1
                    ns = i
                    continue
                ns = i

            # `code`
            elif ch == '`':
                if i > ns:
                    append_segment(('normal', text[ns:i]))
                end = find('`', i + 1)
                if end != -1:
                    append_segment(('code', text[i + 1:end]))
                    i = end + 1
                    ns = i
                    continue
                ns = i

            i += 1

        if ns < n:
            append_segment(('normal', text[ns:n]))

        return segments if segments else [('normal', text)]

    def _render_image(self, image):
        """Draw the visible rows of a prepared document image."""
        if image is None:
            return

        top = max(self.current_y, self._paint_top)
        bottom = min(self.current_y + image.height, self._paint_bottom)
        if top < bottom and image.position is not None:
            x = self.x + (self.width - image.width) // 2
            self._text_batch.flush()
            self._image_atlas.draw(self.gr, image, x, top,
                                   top - self.current_y, bottom - top)
        self.current_y += image.height + 4

    def draw_scrollbar(self, gr):
        """Draw a scrollbar on the right edge."""
        bar_h = self._scrollbar_height()
        if not bar_h:
            return
        bar_x = self.x + self.width - SCROLLBAR_WIDTH
        bar_y = self.y

        if bar_h < self.height:
            bg = graphics.colors['bg']
            fillrect(gr, bar_x, bar_y + bar_h, SCROLLBAR_WIDTH, self.height - bar_h, bg, bg)

        # Track
        draw_rectangle(gr, bar_x, bar_y,
                       bar_x + SCROLLBAR_WIDTH, bar_y + bar_h,
                       graphics.colors['scrollbar'], 255,
                       graphics.colors['scrollbar'], 255)

        # Thumb
        thumb_h = min(bar_h, max(SCROLLBAR_MIN_THUMB, bar_h * self.height // self._content_height))
        thumb_y = bar_y + (bar_h - thumb_h) * self.scroll_offset // self._max_scroll()

        draw_rectangle(gr, bar_x, thumb_y,
                       bar_x + SCROLLBAR_WIDTH, thumb_y + thumb_h,
                       graphics.colors['scrollbar_thumb'], 255,
                       graphics.colors['scrollbar_thumb'], 255)

        mark_h = min(2, bar_h)
        last_mark_row = bar_h - mark_h

        # Bookmark marks (red indicators)
        if self._bookmarks:
            for bpos in self._bookmarks:
                if bpos <= self._content_height:
                    row = bar_h * bpos // self._content_height
                    mark_y = bar_y + max(0, min(last_mark_row, row))
                    draw_rectangle(gr, bar_x - 1, mark_y,
                                   bar_x + SCROLLBAR_WIDTH, mark_y + mark_h,
                                   graphics.colors['bookmark_mark'], 255,
                                   graphics.colors['bookmark_mark'], 255)

        # Search match marks (yellow indicators)
        if self._search_count:
            if self._search_bands is None:
                self._search_bands = self._search_marker_bands(bar_h, last_mark_row, mark_h)
            hl_c = graphics.colors['search_hl']
            for start, end in self._search_bands:
                draw_rectangle(gr, bar_x, bar_y + start,
                               bar_x + SCROLLBAR_WIDTH, bar_y + end,
                               hl_c, 255, hl_c, 255)

    def _search_marker_bands(self, bar_h, last, mark_h):
        bands = []
        end = -1
        previous = 0
        hits = self._search_base
        height = self._content_height
        for stop, skipped, shift in self._search_spans:
            index, limit = previous + skipped, stop + skipped
            previous = stop
            while index < limit:
                row = min(last, bar_h * (hits[index] - shift) // height)
                if row > end:
                    bands.append((row, row + mark_h))
                else:
                    bands[-1] = (bands[-1][0], row + mark_h)
                end = row + mark_h
                if row == last:
                    return bands
                # All matches through this pixel produce the same mark.
                next_row = shift + (height * (row + 1) + bar_h - 1) // bar_h
                index += 1
                if index < limit and hits[index] < next_row:
                    index = _lower_bound(hits, next_row, index + 1, limit)
        return bands

    def _max_scroll(self):
        """Get the maximum scroll offset."""
        max_off = self._content_height - self.height
        return max_off if max_off > 0 else 0

    def get_progress_percent(self):
        limit = self._max_scroll()
        if not limit:
            return 100
        return max(0, min(100, self.scroll_offset * 100 // limit))


def _ensure_frame_buffer():
    global _frame_buffer_ready
    if not _frame_buffer_ready:
        allocate_grob(GR_READER_FRAME, 320, _BACK_HEIGHT, 0)
        _frame_buffer_ready = True


def clear_scroll_buffer():
    """Release the presented frame and invalidate retained reader pixels."""
    global _frame_buffer_ready, _frame_owner
    _frame_owner = None
    if _frame_buffer_ready:
        dimgrob(GR_READER_FRAME, 0, 0, 0)
    _frame_buffer_ready = False


class MarkdownDocument:
    """Loads and manages markdown document content."""

    def __init__(self, progress_pill=None, screen=GR_AFF):
        self.lines = []
        self.renderer = None
        self.start_offset = 0
        self.start_bookmarks = ()
        self._progress_pill = progress_pill
        self._screen = screen
        self._back_inited = False
        self._frame_lines = None
        self._frame_layout = None
        self._frame_folds = None
        self._frame_viewport = None
        self._frame_offset = 0
        self._frame_dark = None
        self._frame_header = None
        self._frame_search_box = None

    def load_file(self, filename):
        """Load markdown from a text file line-by-line to reduce peak memory."""
        clear_scroll_buffer()
        clear_image_atlas()
        self._frame_lines = None
        self._frame_layout = None
        if self._progress_pill is not None:
            _ensure_frame_buffer()
            bg = graphics.colors['bg']
            fillrect(GR_READER_FRAME, 0, _BACK_MARGIN, 320, 240, bg, bg)
            self._progress_pill.show_loading(GR_READER_FRAME, _BACK_MARGIN + NOTCH_Y)
            self._present()
        lines = []
        with open(filename, 'r') as f:
            for line in f:
                lines.append(line.rstrip('\r\n'))
        self.lines = lines
        return True

    def _ensure_back_buffer(self):
        """Create the drawing buffer with room beyond the viewport edges."""
        if not self._back_inited:
            allocate_grob(GR_BACK, 320, _BACK_HEIGHT, 0)
            self._back_inited = True

    def _draw_scrolled_frame(self, delta):
        r = self.renderer
        end_y = r.y + r.height
        kept_h = r.height - abs(delta)
        r.gr = GR_READER_FRAME
        try:
            if delta > 0:
                r.render_band(self.lines, end_y - delta, end_y, delta)
                dest_y = r.y
                src_y = r.y + delta
            else:
                r.render_band(self.lines, r.y, r.y - delta, delta)
                dest_y = r.y - delta
                src_y = r.y
        finally:
            r.gr = GR_BACK
        # A glyph can extend past the strip. Copy the retained pixels last
        # to keep that spill outside the strip from changing the frame.
        strblit2(GR_READER_FRAME, r.x, dest_y, r.width, kept_h,
                 GR_BACK, r.x, src_y, r.width, kept_h)
        # Retain clean document pixels before the fixed controls cover them.
        strblit2(GR_BACK, r.x, r.y, r.width, r.height,
                 GR_READER_FRAME, r.x, r.y, r.width, r.height)

    def _frame_matches_layout(self, r):
        return (r is not None and _frame_owner is self and self._frame_lines is self.lines
                and r._layout_key == r._settings()
                and self._frame_layout is r._line_y_cache
                and self._frame_folds is r._collapsed_ranges
                and self._frame_viewport == (r.y, r.height)
                and self._frame_dark == graphics.is_dark())

    def _copy_document_to_frame(self, r):
        strblit2(GR_READER_FRAME, r.x, r.y, r.width, r.height,
                 GR_BACK, r.x, r.y, r.width, r.height)

    def _repaint_search_change(self, r):
        """Update strips containing the previous and current active backgrounds."""
        if self._frame_search_box == r._search_box:
            return False
        origin = r.y - r.scroll_offset
        bands = set()
        for box in (self._frame_search_box, r._search_box):
            if box is not None:
                top = max(r.y, box[1] + origin)
                bottom = min(r.y + r.height, box[3] + origin)
                if top < bottom:
                    bands.add((top, bottom))
        if not bands:
            return False
        r.gr = GR_READER_FRAME
        try:
            for top, bottom in bands:
                r.render_band(self.lines, top, bottom, 0)
                # Keep any pixels painted past the strip out of the document buffer.
                strblit2(GR_BACK, r.x, top, r.width, bottom - top,
                         GR_READER_FRAME, r.x, top, r.width, bottom - top)
        finally:
            r.gr = GR_BACK
        return True

    def _draw(self, scroll=False):
        """Assemble and publish one frame for the document and its controls."""
        global _frame_owner
        r = self.renderer
        delta = r.scroll_offset - self._frame_offset
        reuse = (scroll and 0 < abs(delta) <= r.height // 2
                 and self._frame_matches_layout(r))
        _frame_owner = None
        _ensure_frame_buffer()
        if reuse:
            self._draw_scrolled_frame(delta)
            if self._repaint_search_change(r):
                self._copy_document_to_frame(r)
        else:
            r.render(self.lines)
            self._copy_document_to_frame(r)
        self._compose(r, reuse_header=reuse)
        self._present()
        self._frame_lines = self.lines
        self._frame_layout = r._line_y_cache
        self._frame_folds = r._collapsed_ranges
        self._frame_viewport = r.y, r.height
        self._frame_offset = r.scroll_offset
        self._frame_dark = graphics.is_dark()
        self._frame_search_box = r._search_box
        _frame_owner = self

    def _stage_top(self, r, reuse_header, bg):
        if r.screen_y <= 0:
            return
        top = r.buffer_margin
        selected = None
        if r.screen_y == SPLIT_TOP:
            headers = r._get_headers(self.lines)
            selected = r.current_header_index(headers)
        # The split outline in G1 stays outside the copied document rectangle.
        if not reuse_header or selected != self._frame_header:
            fillrect(GR_BACK, 0, top, 320, r.screen_y, bg, bg)
            if selected is not None:
                draw_split_outline(GR_BACK, top, headers, selected)
            self._frame_header = selected
        strblit2(GR_READER_FRAME, 0, top, 320, r.screen_y,
                 GR_BACK, 0, top, 320, r.screen_y)

    def _require_current_frame(self):
        r = self.renderer
        if not self._frame_matches_layout(r) or self._frame_offset != r.scroll_offset:
            raise RuntimeError('No current reader frame to restore')
        return r

    def restore_frame(self, y=0, height=240):
        self._require_current_frame()
        self._present(y, height)

    def refresh_frame(self):
        """Refresh controls and the active search background."""
        r = self._require_current_frame()
        self._repaint_search_change(r)
        self._copy_document_to_frame(r)
        self._compose(r, reuse_header=True)
        self._present()
        self._frame_search_box = r._search_box

    def _compose(self, r, reuse_header):
        gr = GR_READER_FRAME
        bg = graphics.colors['bg']
        self._stage_top(r, reuse_header, bg)
        right = r.x + r.width
        bottom = r.y + r.height
        screen_bottom = r.buffer_margin + 240
        if r.x > 0:
            fillrect(gr, 0, r.y, r.x, r.height, bg, bg)
        if right < 320:
            fillrect(gr, right, r.y, 320 - right, r.height, bg, bg)
        if bottom < screen_bottom:
            fillrect(gr, 0, bottom, 320, screen_bottom - bottom, bg, bg)
        r.draw_scrollbar(gr)
        if self._progress_pill is not None:
            self._progress_pill.draw(gr, r.buffer_margin, r.get_progress_percent(), r.get_search_info())

    def _present(self, y=0, height=240):
        strblit2(self._screen, 0, y, 320, height,
                 GR_READER_FRAME, 0, _BACK_MARGIN + y, 320, height)

    def render(self, x=5, y=5, width=310, height=230):
        """Render the document to the back buffer, then flip to screen."""
        self._ensure_back_buffer()
        if not self.renderer:
            loading = self._progress_pill.show_loading if self._progress_pill is not None else None
            self.renderer = MarkdownRenderer(GR_BACK, x, y, width, height, _BACK_MARGIN, loading)
            self.renderer.scroll_offset = max(0, self.start_offset)
            self.renderer._bookmarks = self.start_bookmarks
            self.start_bookmarks = ()
        self._draw()

    def scroll_to(self, offset, render=True):
        """Move within the document, presenting a frame only when needed."""
        r = self.renderer
        if not r:
            return False
        offset = max(0, min(r._max_scroll(), offset))
        if offset == r.scroll_offset:
            return False
        r.scroll_offset = offset
        if render:
            self._draw(scroll=True)
        return True
