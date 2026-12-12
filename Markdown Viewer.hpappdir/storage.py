"""Persistent file preferences, bookmarks and search history.

Favorites, recent files and search terms use one entry per line.
Progress, scroll positions and tags use filename:integer records.
The last document and the bookmark list have their own legacy formats.
Load a fresh default for each missing or malformed state file.
"""

from micropython import const
from prime import cat
from uerrno import ENOENT


MAX_RECENT = const(10)

_favorites = None
_recent = None


def open_optional_text(path):
    """Open an optional text file or return None for a missing file."""
    try:
        return open(path, 'r')
    except OSError as error:
        # HP Prime can report a missing file as OSError(0).
        if error.args and error.args[0] in (0, ENOENT):
            return None
        raise


def _load_list(path, limit=None):
    stream = open_optional_text(path)
    if stream is None:
        return []
    try:
        with stream:
            text = stream.read().strip()
    except UnicodeError:
        return []
    items = [line.strip() for line in text.split('\n') if line.strip()]
    return items if limit is None else items[:limit]


def _write_lines(path, lines):
    with open(path, 'w') as f:
        for line in lines:
            f.write(line + '\n')


def _load_int_map(path, max_value=None):
    values = {}
    stream = open_optional_text(path)
    if stream is None:
        return values
    try:
        with stream:
            for raw_line in stream:
                line = raw_line.strip()
                if not line:
                    continue
                separator = line.rfind(':')
                if separator <= 0:
                    return {}
                value = int(line[separator + 1:])
                if max_value is not None and not 0 <= value <= max_value:
                    return {}
                values[line[:separator]] = value
    except (ValueError, UnicodeError):
        return {}
    return values


def _write_int_map(path, values, positive_only=False):
    with open(path, 'w') as f:
        for name in values:
            value = values[name]
            if not positive_only or value > 0:
                f.write(cat(name, ':', value, '\n'))


def get_favorites():
    """Get the list of favorite/pinned filenames."""
    global _favorites
    if _favorites is None:
        _favorites = _load_list('.favorites')
    return _favorites


def toggle_favorite(filename):
    """Toggle pin status. Returns (updated_list, is_now_pinned)."""
    global _favorites
    favs = list(get_favorites())
    if filename in favs:
        favs.remove(filename)
        is_pinned = False
    else:
        favs.append(filename)
        is_pinned = True
    _favorites = favs
    _write_lines('.favorites', favs)
    return favs, is_pinned


def get_recent():
    """Get the list of recently opened filenames (most recent first)."""
    global _recent
    if _recent is None:
        _recent = _load_list('.recent', MAX_RECENT)
    return _recent


def add_recent(filename):
    """Add a file to the recent list. Returns updated list."""
    global _recent
    recent = list(get_recent())
    if filename in recent:
        recent.remove(filename)
    recent.insert(0, filename)
    recent = recent[:MAX_RECENT]
    _recent = recent
    _write_lines('.recent', recent)
    return recent


# --- Reading progress per file ---

_progress = None


def get_progress(filename=None):
    """Get reading progress. If filename given, returns 0-100 int.
    If None, returns the full dict."""
    global _progress
    if _progress is None:
        _progress = _load_int_map('.progress', max_value=100)
    if filename is None:
        return _progress
    return _progress.get(filename, 0)


def set_progress(filename, percent):
    """Save reading progress (0-100) for a file."""
    progress = get_progress()
    pct = max(0, min(100, int(percent)))
    progress[filename] = pct
    _write_int_map('.progress', progress)


# --- Per-file scroll positions ---

_positions = None


def get_scroll_pos(filename):
    """Get saved scroll position for a file. Returns 0 if not saved."""
    global _positions
    if _positions is None:
        _positions = _load_int_map('.positions')
    return _positions.get(filename, 0)


def set_scroll_pos(filename, pos):
    """Save scroll position for a file."""
    global _positions
    if _positions is None:
        _positions = _load_int_map('.positions')
    _positions[filename] = int(pos)
    _write_int_map('.positions', _positions)


# --- File tags / categories ---

TAG_COLORS = [0x000000, 0x0000CC, 0x008800, 0xCC6600, 0xCC0000, 0x8800AA]
TAG_NAMES = ['None', 'Math', 'Science', 'Notes', 'Work', 'Personal']

_tags = None


def get_tag(filename):
    """Get tag ID for a file. Returns 0 (None) if not tagged."""
    global _tags
    if _tags is None:
        _tags = _load_int_map('.tags', max_value=len(TAG_NAMES) - 1)
    return _tags.get(filename, 0)


def set_tag(filename, tag_id):
    """Set tag ID for a file (0 = no tag)."""
    global _tags
    if _tags is None:
        _tags = _load_int_map('.tags', max_value=len(TAG_NAMES) - 1)
    _tags[filename] = tag_id
    _write_int_map('.tags', _tags, positive_only=True)


# Bookmarks are saved in file: sections followed by positions.
def _load_bookmarks():
    """Load all bookmarks from .bookmarks file. Returns dict {filename: [positions]}."""
    data = {}
    stream = open_optional_text('.bookmarks')
    if stream is None:
        return data
    current = None
    try:
        with stream:
            for raw_line in stream:
                line = raw_line.strip()
                if line.startswith('file:'):
                    current = line[5:]
                    if not current:
                        return {}
                    if current not in data:
                        data[current] = []
                elif line:
                    if current is None:
                        return {}
                    data[current].append(int(line))
    except (ValueError, UnicodeError):
        return {}
    return data


def _save_bookmarks(data):
    """Save all bookmarks to .bookmarks file."""
    with open('.bookmarks', 'w') as f:
        for fname in data:
            if data[fname]:
                f.write(cat('file:', fname, '\n'))
                for pos in data[fname]:
                    f.write(cat(pos, '\n'))


def load_bookmarks(filename):
    """Load bookmarks for a specific file. Returns sorted list of positions."""
    data = _load_bookmarks()
    positions = data.get(filename, [])
    positions.sort()
    return positions


def add_bookmark(filename, pos):
    """Add a bookmark at scroll position. Returns updated list."""
    data = _load_bookmarks()
    if filename not in data:
        data[filename] = []
    if pos not in data[filename]:
        data[filename].append(pos)
        data[filename].sort()
    _save_bookmarks(data)
    return data[filename]


def remove_bookmark(filename, pos):
    """Remove a bookmark. Returns updated list."""
    data = _load_bookmarks()
    if filename in data and pos in data[filename]:
        data[filename].remove(pos)
        if not data[filename]:
            del data[filename]
    _save_bookmarks(data)
    return data.get(filename, [])


def save_last_file(filename, scroll_pos):
    """Save last opened file and scroll position."""
    with open('.bookmark', 'w') as f:
        f.write(cat(filename, '\n', scroll_pos))


def load_last_file():
    """Load last opened file and scroll position."""
    stream = open_optional_text('.bookmark')
    if stream is None:
        return None, 0
    try:
        with stream:
            lines = stream.read().strip().split('\n')
        if not lines[0] or len(lines) > 2:
            return None, 0
        return lines[0], int(lines[1]) if len(lines) == 2 else 0
    except (ValueError, UnicodeError):
        return None, 0


_MAX_HISTORY = 10

def load_search_history():
    return _load_list('.search_history', _MAX_HISTORY)


def add_to_search_history(term):
    history = load_search_history()
    if term in history:
        history.remove(term)
    history.insert(0, term)
    _write_lines('.search_history', history[:_MAX_HISTORY])
