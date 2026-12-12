"""HP Prime drawing, text measurement, palettes and document images."""

from hpprime import blit, fillrect, dimgrob, grobw, grobh, strblit2
from math import sqrt
from prime import FONT_12, GR_IMAGE_ATLAS, GR_TMP, cat, escape_ppl_text, heval
from uio import FileIO


def draw_rectangle(gr, x1, y1, x2, y2, edge_color, edge_alpha,
              fill_color=0x0, fill_alpha=255):
    """Draw a rectangle with edge and fill colors."""
    fillrect(gr, x1, y1, x2 - x1, y2 - y1, edge_color, fill_color)


# Cache for PPL color literals: 0xRRGGBB -> "#RRGGBB:32h"
_ppl_color_cache = {}


def _ppl_color(color):
    literal = _ppl_color_cache.get(color)
    if literal is None:
        literal = '#%06X:32h' % (color & 0xFFFFFF)
        _ppl_color_cache[color] = literal
    return literal


def _textout_command(gr, x, y, text, fontsize, text_color, width, bg_color):
    safe = escape_ppl_text(text)
    color = _ppl_color(text_color)
    suffix = ')'
    if bg_color is not None:
        suffix = cat(',', _ppl_color(bg_color), ')')
    return cat('TEXTOUT_P("', safe, '",G', gr, ',', x, ',', y, ',',
               fontsize, ',', color, ',', width, suffix)


def draw_text(gr, x, y, text, fontsize, text_color, width=320, bg_color=None):
    """Draw text at (x, y). If bg_color is None, no background is drawn."""
    _draw_text_commands([_textout_command(gr, x, y, text, fontsize, text_color, width, bg_color)])


_TEXT_BATCH_MAX_BYTES = 1024
_TEXT_BATCH_MARKER = '739481'
_TEXT_BATCH_RESULT = int(_TEXT_BATCH_MARKER)


def _draw_text_commands(commands):
    # The final expression confirms that PPL reached the end of the drawing commands.
    commands.append(_TEXT_BATCH_MARKER)
    if heval(';'.join(commands)) != _TEXT_BATCH_RESULT:
        raise RuntimeError('PPL text drawing did not complete')


class TextBatch:
    """Collect ordered TEXTOUT_P commands for a single PPL evaluation per batch."""

    def __init__(self, max_bytes=_TEXT_BATCH_MAX_BYTES):
        self._commands = []
        self._size = 0
        self._command_limit = max_bytes - len(_TEXT_BATCH_MARKER)

    def clear(self):
        del self._commands[:]
        self._size = 0

    def draw_text(self, gr, x, y, text, fontsize, color, width=320, bg_color=None):
        command = _textout_command(gr, x, y, text, fontsize, color, width, bg_color)
        size = len(command.encode('utf-8')) + 1  # Includes the separator.
        if self._size + size > self._command_limit:
            self.flush()
        if size > self._command_limit:
            _draw_text_commands([command])
            return
        self._commands.append(command)
        self._size += size

    def flush(self):
        commands = self._commands
        if not commands:
            return
        try:
            _draw_text_commands(commands)
        finally:
            self.clear()


def _textsize_command(text, fontsize):
    return cat('TEXTSIZE("', escape_ppl_text(text), '",', fontsize, ')')


def _measure_text(text, fontsize):
    width, height = heval(_textsize_command(text, fontsize))
    return int(width), int(height)


_font_metrics = {}
_text_sizes = {}  # font -> (widths by text, heights by text)
_text_size_order = []
_text_size_next = 0
_FONT_PROBES = ('WW', 'AV To fi fl Wa Yo', 'iWi  Wi')
_MAX_TEXT_SIZES = 512
_MAX_GLYPHS_PER_FONT = 256


def _measure_text_batch(texts, fontsize):
    """Measure multiple strings using flat numeric PPL results."""
    sizes = []
    measure_command = _textsize_command
    join_parts = cat
    evaluate = heval
    for start in range(0, len(texts), 8):
        batch = texts[start:start + 8]
        commands = [measure_command(text, fontsize) for text in batch]
        while len(commands) > 1:
            pairs = [join_parts('CONCAT(', commands[i - 1], ',', commands[i], ')')
                     for i in range(1, len(commands), 2)]
            if len(commands) & 1:
                pairs.append(commands[-1])
            commands = pairs
        result = evaluate(commands[0])
        result_len = len(result)
        if result_len != 2 * len(batch):
            raise RuntimeError('PPL text measurement batch returned wrong dimensions')
        sizes.extend((int(result[i]), int(result[i + 1])) for i in range(0, result_len, 2))
    return sizes


def _sum_glyph_sizes(text, glyphs, padding, width_only=False):
    width = padding
    height = 0
    glyph_size = glyphs.get
    for ch in text:
        size = glyph_size(ch)
        if size is None:
            return None
        char_width, char_height = size
        width += char_width - padding
        if not width_only and char_height > height:
            height = char_height
    return width if width_only else (width, height)


def _calibrate_font(fontsize):
    chars = sorted(set(''.join(_FONT_PROBES)))
    measured = _measure_text_batch(chars + list(_FONT_PROBES), fontsize)
    glyphs = dict(zip(chars, measured[:len(chars)]))
    probes = measured[len(chars):]
    padding = 2 * glyphs['W'][0] - probes[0][0]
    for sample, size in zip(_FONT_PROBES, probes):
        if _sum_glyph_sizes(sample, glyphs, padding) != size:
            return None
    return (glyphs, padding)


def _simple_glyph(ch):
    code = ord(ch)
    return (32 <= code <= 126
            or 0xA0 <= code <= 0x24F and code != 0xAD
            or 0x370 <= code <= 0x3FF
            or 0x2010 <= code <= 0x2027
            or 0x2190 <= code <= 0x27BF)


def _cached_glyph_size(text, fontsize, glyphs, padding, width_only):
    size = _sum_glyph_sizes(text, glyphs, padding, width_only)
    if size is not None:
        return size
    missing = [ch for ch in set(text) if ch not in glyphs]
    if len(glyphs) + len(missing) > _MAX_GLYPHS_PER_FONT:
        return None
    for ch in missing:
        if not _simple_glyph(ch):
            return None
    sizes = _measure_text_batch(missing, fontsize)
    for ch, size in zip(missing, sizes):
        glyphs[ch] = size
    return _sum_glyph_sizes(text, glyphs, padding, width_only)


def _font_text_sizes(fontsize):
    sizes = _text_sizes.get(fontsize)
    if sizes is None:
        sizes = ({}, {})
        _text_sizes[fontsize] = sizes
    return sizes


def text_width_cache(fontsize):
    """Return the shared text widths for one font."""
    return _font_text_sizes(fontsize)[0]


def _clear_text_sizes():
    global _text_size_next
    # Keep per-font dictionaries valid for layouts holding a reference.
    for widths, heights in _text_sizes.values():
        widths.clear()
        heights.clear()
    del _text_size_order[:]
    _text_size_next = 0


def _cache_text_size(text, fontsize, sizes, width_only):
    global _text_size_next

    font = _font_metrics.get(fontsize, False)
    if font is False:
        font = _calibrate_font(fontsize)
        _font_metrics[fontsize] = font

    size = None
    if font is not None:
        size = _cached_glyph_size(text, fontsize, font[0], font[1], width_only)
    if size is None:
        width, height = _measure_text(text, fontsize)
    elif width_only:
        width, height = size, None
    else:
        width, height = size

    widths, heights = sizes
    if text not in widths:
        entry = (sizes, text)
        if len(_text_size_order) == _MAX_TEXT_SIZES:
            (old_widths, old_heights), old_text = _text_size_order[_text_size_next]
            del old_widths[old_text]
            old_heights.pop(old_text, None)
            _text_size_order[_text_size_next] = entry
            _text_size_next = (_text_size_next + 1) % _MAX_TEXT_SIZES
        else:
            _text_size_order.append(entry)
    widths[text] = width
    if height is not None:
        heights[text] = height
    return width if width_only else (width, height)


def text_size(text, fontsize):
    """Return the width and height of text in pixels."""
    if not text:
        return (0, 0)
    sizes = _font_text_sizes(fontsize)
    widths, heights = sizes
    height = heights.get(text)
    if height is not None:
        return widths[text], height
    return _cache_text_size(text, fontsize, sizes, False)


def text_width(text, fontsize):
    if not text:
        return 0
    sizes = _font_text_sizes(fontsize)
    width = sizes[0].get(text)
    if width is None:
        return _cache_text_size(text, fontsize, sizes, True)
    return width


def text_width_clear_cache():
    """Clear the measurements when the device fonts change."""
    _font_metrics.clear()
    _clear_text_sizes()


def fill_rgb_grob(grob, pixel_data, img_width, img_height,
                  pixel_offset=0, row_stride=None):
    """Load RGB pixels into a GROB, combining runs of the same color.

    pixel_data contains RGB triplets, with optional offset and stride in bytes.
    White pixels (0xFFFFFF) use the buffer's white background.
    """
    allocate_grob(grob, img_width, img_height, 0xFFFFFF)

    if row_stride is None:
        row_stride = img_width * 3
    paint = fillrect
    pixel_end = len(pixel_data) - 2
    for row in range(img_height):
        idx = pixel_offset + row * row_stride
        run_start = 0
        run_color = -1

        for col in range(img_width):
            if idx < pixel_end:
                r = pixel_data[idx]
                g = pixel_data[idx + 1]
                b = pixel_data[idx + 2]
                color = (r << 16) | (g << 8) | b
                idx += 3
            else:
                color = -1

            # White pixels already match the buffer's background.
            if color == 0xFFFFFF:
                color = -1

            if color != run_color:
                # Flush previous run if it's a visible color
                if run_color >= 0:
                    paint(grob, run_start, row, col - run_start, 1, run_color, run_color)
                run_start = col
                run_color = color

        # Flush last run in row
        if run_color >= 0:
            paint(grob, run_start, row, img_width - run_start, 1, run_color, run_color)


def draw_image(gr, x, y, pixel_data, img_width, img_height,
               tmp_gr=GR_TMP, pixel_offset=0, row_stride=None):
    """Draw a raw RGB image through a temporary GROB."""
    fill_rgb_grob(tmp_gr, pixel_data, img_width, img_height, pixel_offset, row_stride)
    blit(gr, x, y, tmp_gr)


def open_file(gr, name, app_name=""):
    """Load an image file into a graphics buffer using AFiles.

    gr: target graphics buffer number
    name: filename (e.g. 'icon.png')
    app_name: app name for cross-app file access (optional)
    """
    if app_name == "":
        heval(cat('G', gr, ':=AFiles("', escape_ppl_text(name), '")'))
    else:
        heval(cat('G', gr, ':=EXPR(REPLACE("', app_name,
                  '"," ","_")+".AFiles(""', name, '"")")'))


def _parse_func_args(s):
    """Split comma-separated args respecting parentheses."""
    args = []
    depth = 0
    start = 0
    for i in range(len(s)):
        c = s[i]
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
        elif c == ',' and depth == 0:
            args.append(s[start:i].strip())
            start = i + 1
    args.append(s[start:].strip())
    return args


def _math_subs(s):
    """Apply Unicode math symbol substitutions."""
    s = s.replace('infinity', '\u221e')
    s = s.replace('inf', '\u221e')
    s = s.replace('pi', '\u03c0')
    s = s.replace('sqrt(', '\u221a(')
    s = s.replace('^2', '\u00b2')
    s = s.replace('^3', '\u00b3')
    s = s.replace('*', '\u00b7')
    return s


def _try_func(s):
    """Try to transform known CAS function patterns."""
    sl = s.lower()

    if sl.startswith('integrate(') and s.endswith(')'):
        args = _parse_func_args(s[10:-1])
        if len(args) >= 2:
            f = _math_subs(args[0])
            v = args[1]
            if len(args) == 4:
                a = _math_subs(args[2])
                b = _math_subs(args[3])
                return cat('\u222b[', a, ',', b, '] ', f, ' d', v)
            return cat('\u222b ', f, ' d', v)

    if sl.startswith('sum(') and s.endswith(')'):
        args = _parse_func_args(s[4:-1])
        if len(args) >= 4:
            f = _math_subs(args[0])
            v = args[1]
            a = _math_subs(args[2])
            b = _math_subs(args[3])
            return cat('\u03a3(', v, '=', a, '..', b, ') ', f)
        if len(args) >= 1:
            return '\u03a3 ' + _math_subs(args[0])

    if sl.startswith('diff(') and s.endswith(')'):
        args = _parse_func_args(s[5:-1])
        if len(args) >= 2:
            f = _math_subs(args[0])
            v = args[1]
            return cat('d/d', v, '(', f, ')')

    if sl.startswith('limit(') and s.endswith(')'):
        args = _parse_func_args(s[6:-1])
        if len(args) >= 3:
            f = _math_subs(args[0])
            v = args[1]
            a = _math_subs(args[2])
            return cat('lim(', v, '\u2192', a, ') ', f)

    return None


def format_math(expr):
    """Transform a CAS expression into readable math text."""
    s = expr.strip()
    result = _try_func(s)
    if result is not None:
        return result
    return _math_subs(s)


FORMULA_FONT = FONT_12


def get_formula_size(expr):
    """Get pixel dimensions for a formatted formula."""
    return text_size(format_math(expr), FORMULA_FONT)


def render_formula(gr, dest_x, dest_y, expr, expr_w, expr_h,
                   border_color, text_color, bg_color=0xF0F0FF,
                   draw_label=draw_text, formatted=None):
    """Render a formula as formatted text in a bordered box."""
    display = format_math(expr) if formatted is None else formatted
    pad = 6
    gw = expr_w + pad * 2
    gh = expr_h + pad * 2
    fillrect(gr, dest_x, dest_y, gw + 1, gh + 1, border_color, bg_color)
    draw_label(gr, dest_x + pad, dest_y + pad + 1, display, FORMULA_FONT, text_color, gw)


def get_grob_size(gr):
    return grobw(gr), grobh(gr)


def allocate_grob(gr, width, height, color):
    """Create a graphics buffer or stop if its dimensions differ."""
    dimgrob(gr, width, height, color)
    actual_width, actual_height = get_grob_size(gr)
    if (actual_width, actual_height) != (width, height):
        raise RuntimeError(cat('G', gr, ': expected ', width, 'x', height,
                               ', got ', actual_width, 'x', actual_height))


# Light and dark palettes
LIGHT = {
    'bg': 0xFFFFFF,
    'normal': 0x000000,
    'header': 0x000080,
    'code': 0x006400,
    'bold': 0x000000,
    'italic': 0x404040,
    'link': 0x0000CC,
    'code_bg': 0xE8E8E8,
    'table_border': 0xAAAAAA,
    'table_header_bg': 0xE8E8E8,
    'table_alt_bg': 0xF4F4F4,
    'warning': 0xCC6600,
    'blockquote_bar': 0x808080,
    'blockquote_bg': 0xF0F0F0,
    'scrollbar': 0xDDDDDD,
    'scrollbar_thumb': 0x888888,
    'search_hl': 0xFFFF00,
    'search_active': 0x00FFFF,
    'task_done': 0x008000,
    'strikethrough': 0x808080,
    'browser_bg': 0xF8F8F8,
    'browser_sel': 0x000080,
    'browser_text': 0x000000,
    'browser_sel_text': 0xF8F8F8,
    'browser_subtitle': 0x000080,
    'browser_border': 0x000080,
    'browser_hint': 0x808080,
    'browser_error': 0xF80000,
    'menu_bg': 0x000080,
    'menu_text': 0xFFFFFF,
    'menu_divider': 0x4040A0,
    'bookmark_mark': 0xF80000,
    'ctx_bg': 0xF0F0F0,
    'ctx_border': 0x808080,
    'ctx_text': 0x000000,
    'ctx_sel': 0x000080,
    'ctx_sel_text': 0xFFFFFF,
    'fav_star': 0xCCA000,
    'progress_bar': 0x4040C0,
    'formula_bg': 0xF0F0FF,
    'formula_border': 0xAAAACC,
    'syn_keyword': 0x0000CC,
    'syn_string': 0xA31515,
    'syn_comment': 0x808080,
    'syn_number': 0x098658,
    'syn_builtin': 0x795E26,
    'syn_decorator': 0xAF00DB,
}

DARK = {
    'bg': 0x1E1E1E,
    'normal': 0xD4D4D4,
    'header': 0x569CD6,
    'code': 0x6A9955,
    'bold': 0xD4D4D4,
    'italic': 0x9CDCFE,
    'link': 0x4EC9B0,
    'code_bg': 0x2D2D2D,
    'table_border': 0x404040,
    'table_header_bg': 0x333333,
    'table_alt_bg': 0x252525,
    'warning': 0xCE9178,
    'blockquote_bar': 0x569CD6,
    'blockquote_bg': 0x252525,
    'scrollbar': 0x333333,
    'scrollbar_thumb': 0x666666,
    'search_hl': 0x984900,
    'search_active': 0x006C7B,
    'task_done': 0x6A9955,
    'strikethrough': 0x808080,
    'browser_bg': 0x1E1E1E,
    'browser_sel': 0x264F78,
    'browser_text': 0xD4D4D4,
    'browser_sel_text': 0xFFFFFF,
    'browser_subtitle': 0x569CD6,
    'browser_border': 0x404040,
    'browser_hint': 0x808080,
    'browser_error': 0xF44747,
    'menu_bg': 0x333333,
    'menu_text': 0xD4D4D4,
    'menu_divider': 0x555555,
    'bookmark_mark': 0xF80000,
    'ctx_bg': 0x2D2D2D,
    'ctx_border': 0x555555,
    'ctx_text': 0xD4D4D4,
    'ctx_sel': 0x264F78,
    'ctx_sel_text': 0xFFFFFF,
    'fav_star': 0xFFD700,
    'progress_bar': 0x569CD6,
    'formula_bg': 0x1E1E2E,
    'formula_border': 0x404060,
    'syn_keyword': 0x569CD6,
    'syn_string': 0xCE9178,
    'syn_comment': 0x6A9955,
    'syn_number': 0xB5CEA8,
    'syn_builtin': 0xDCDCAA,
    'syn_decorator': 0xC586C0,
}

# Current active theme colors (mutable dict)
colors = dict(LIGHT)
_is_dark = False


def get_colors(override=None):
    return colors if override is None else override


def init_theme():
    """Initialize theme from system setting. Call once at startup."""
    global _is_dark
    _is_dark = heval('Theme(1)') == 2
    colors.update(DARK if _is_dark else LIGHT)


def toggle_theme():
    """Toggle between light and dark themes."""
    global _is_dark
    _is_dark = not _is_dark
    colors.update(DARK if _is_dark else LIGHT)


def is_dark():
    """Return True if dark theme is active."""
    return _is_dark


# Document image atlas
_TRANSPARENT = 0xFF000000
_RECENT_SHELVES = 5
_BASE64 = {ch: i for i, ch in enumerate(
    'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/')}
_active_atlas = None


def _png_size(filename):
    """Read PNG dimensions from IHDR without decoding pixel data."""
    with FileIO(filename, 'rb') as file:
        header = file.read(24)
    if header[:8] != b'\x89PNG\r\n\x1a\n':
        return None
    if len(header) != 24 or header[12:16] != b'IHDR':
        raise ValueError(cat('Invalid PNG header: ', filename))
    width = int.from_bytes(header[16:20], 'big')
    height = int.from_bytes(header[20:24], 'big')
    if not width or not height:
        raise ValueError(cat('Invalid PNG dimensions: ', filename))
    return width, height


def _stage_file(filename, expected_size=None):
    """Load once into G5 and check its dimensions when known."""
    sentinel = (2, 1) if expected_size == (1, 1) else (1, 1)
    allocate_grob(GR_TMP, sentinel[0], sentinel[1], 0)
    open_file(GR_TMP, filename)
    size = get_grob_size(GR_TMP)
    if min(size) <= 0 or (expected_size is not None and size != expected_size):
        raise RuntimeError(cat('Could not load image with expected dimensions: ', filename))
    return size


def _decode_base64(source, start, end, size, skip=0, row_width=0, row_gap=0):
    """Decode a byte range with bounded temporary input slices."""
    result = bytearray()
    append_byte = result.append
    decode_char = _BASE64.get
    written = 0
    buf = 0
    bits = 0
    for i in range(start, end, 256):
        for ch in source[i:min(i + 256, end)]:
            value = decode_char(ch)
            if value is not None:
                buf = (buf << 6) | value
                bits += 6
                if bits >= 8:
                    bits -= 8
                    if skip:
                        skip -= 1
                    else:
                        append_byte(buf >> bits)
                        written += 1
                        if written == size:
                            return result
                        if row_gap and written % row_width == 0:
                            skip = row_gap
                    buf &= (1 << bits) - 1
    return result


def _image_bounds(line):
    bracket = line.find(']')
    if bracket != -1:
        start = line.find('(', bracket) + 1
        end = line.rfind(')')
        if 0 < start <= end:
            return start, end
    return None


class _Image:
    def __init__(self, source, size, view_width, raw):
        self.source = source
        self.original_size = size
        self.raw = raw
        self.width = min(size[0], view_width)
        self.height = size[1] if raw else max(1, size[1] * self.width // size[0])
        self.position = None


def _shelves(images, row_limit, shelf_limit):
    """Pack height-sorted rectangles, reusing room in recent shelves."""
    placed = []
    shelves = []
    atlas_w = 0
    atlas_h = 0
    for image in images:
        w, h = image.width, image.height
        # All older shelves are tall enough because images arrive by height.
        for index in range(len(shelves) - 1, -1, -1):
            x, y = shelves[index]
            if x + w <= row_limit:
                break
        else:
            index = len(shelves)
            x, y = 0, atlas_h
        next_w = max(atlas_w, x + w)
        next_h = max(atlas_h, y + h)
        placed.append((image, x, y))
        atlas_w, atlas_h = next_w, next_h
        if index == len(shelves):
            if len(shelves) == shelf_limit:
                shelves.pop(0)
            shelves.append((x + w, y))
        else:
            shelves[index] = (x + w, y)
    return atlas_w, atlas_h, placed


def _pack(images):
    """Compare the original layouts with layouts that reuse shelf space."""
    images.sort(key=lambda image: image.height, reverse=True)
    widest = max(image.width for image in images)
    area = sum(image.width * image.height for image in images)
    row_limit = max(widest, int(sqrt(area)))
    best = None
    best_area = None
    for shelf_limit in (1, _RECENT_SHELVES):
        for limit in (row_limit, 2 * row_limit):
            layout = _shelves(images, limit, shelf_limit)
            packed_area = layout[0] * layout[1]
            if packed_area == area:
                return layout
            if best_area is None or packed_area < best_area:
                best, best_area = layout, packed_area
    return best


def clear_image_atlas():
    """Release the active atlas and its loading buffer."""
    global _active_atlas
    active = _active_atlas
    if active is not None:
        _active_atlas = None
        active._lines = None
        active.images.clear()
        if active._allocated:
            dimgrob(GR_IMAGE_ATLAS, 0, 0, 0)
        if active._uses_scratch:
            dimgrob(GR_TMP, 0, 0, 0)


class ImageAtlas:
    def __init__(self):
        self.images = {}
        self._lines = None
        self._view_width = 0
        self._allocated = False
        self._uses_scratch = False

    def prepare(self, lines, view_width):
        """Read dimensions, pack images and fill the atlas for this document."""
        global _active_atlas
        if self._lines is lines and self._view_width == view_width:
            return
        clear_image_atlas()
        _active_atlas = self
        self._view_width = view_width
        self._allocated = False
        self._uses_scratch = False
        images = self.images
        images.clear()

        sources = {}
        find_source = sources.get
        image_bounds = _image_bounds
        describe = self._describe
        in_fence = False
        for line_idx, line in enumerate(lines):
            first = 0
            line_end = len(line)
            while first < line_end and line[first].isspace():
                first += 1
            if line.startswith('```', first):
                in_fence = not in_fence
            if in_fence or not line.startswith('![', first):
                continue
            bounds = image_bounds(line)
            if bounds is None:
                continue
            start, end = bounds
            marker = line.find('base64,', start, end)
            if marker >= 0:
                # The document already owns the encoded string.
                source = (line, marker + 7, end)
                key = (True, source)
            else:
                source = line[start:end]
                key = (False, source)
            image = find_source(key)
            if image is None:
                image = describe(source, marker >= 0)
                sources[key] = image
            images[line_idx] = image

        if sources:
            self._build_atlas(list(sources.values()))
        if self._uses_scratch:
            dimgrob(GR_TMP, 0, 0, 0)
            self._uses_scratch = False
        self._lines = lines

    def _build_atlas(self, entries):
        self._uses_scratch = True
        self._allocated = True
        width, height, places = _pack(entries)
        allocate_grob(GR_IMAGE_ATLAS, width, height, _TRANSPARENT)
        for image, x, y in places:
            self._add_image(image, x, y)

    def _describe(self, source, raw):
        if raw:
            line, start, end = source
            header = _decode_base64(line, start, end, 4)
            if len(header) != 4:
                raise ValueError('Invalid Base64 image header')
            w, h = (header[0] << 8) | header[1], (header[2] << 8) | header[3]
            need = ((4 + w * h * 3) * 8 + 5) // 6
            if not w or not h or end - start < need:
                raise ValueError('Invalid Base64 image size')
            size = (w, h)
        else:
            size = _png_size(source)
            if size is None:
                self._uses_scratch = True
                size = _stage_file(source)
        return _Image(source, size, self._view_width, raw)

    def _load_rgb(self, image):
        w = image.original_size[0]
        stride = w * 3
        line, start, end = image.source
        left = (w - image.width + 1) // 2
        row_width = image.width * 3
        count = row_width * image.height
        skip = 4 + left * 3
        pixels = _decode_base64(line, start, end, count, skip,
                                row_width, stride - row_width)
        if len(pixels) != count:
            raise ValueError('Incomplete Base64 image data')
        fill_rgb_grob(GR_TMP, pixels, image.width, image.height)

    def _add_image(self, image, x, y):
        if image.raw:
            self._load_rgb(image)
            size = (image.width, image.height)
        else:
            size = _stage_file(image.source, image.original_size)
        if size == (image.width, image.height):
            blit(GR_IMAGE_ATLAS, x, y, GR_TMP)
        else:
            strblit2(GR_IMAGE_ATLAS, x, y, image.width, image.height,
                     GR_TMP, 0, 0, size[0], size[1])
        image.position = (x, y)

    def draw(self, gr, image, x, y, first_row, height):
        """Copy the visible rows from the atlas."""
        src_x, src_y = image.position
        strblit2(gr, x, y, image.width, height, GR_IMAGE_ATLAS,
                 src_x, src_y + first_row, image.width, height)
