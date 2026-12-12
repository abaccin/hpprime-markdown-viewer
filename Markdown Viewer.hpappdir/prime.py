"""HP Prime input, graphics identifiers and PPL helpers."""

from hpprime import eval as heval, keyboard, mouse, ticks
from micropython import const


GR_AFF = const(0)
GR_BACK = const(1)
GR_IMAGE_ATLAS = const(2)
GR_READER_FRAME = const(3)
GR_PROGRESS = const(4)
GR_TMP = const(5)
GR_UI_BACK = const(8)

# Font sizes for TEXTOUT_P
FONT_10 = const(1)        # Size 10 font
FONT_12 = const(2)        # Size 12 font
FONT_14 = const(3)        # Size 14 font

# Menu bar
MENU_Y = const(220)
MENU_HEIGHT = const(20)
VIEWER_HEIGHT_FULL = const(232)

# Notch (bottom-right menu trigger)
NOTCH_X = const(282)
NOTCH_Y = const(227)
NOTCH_W = const(38)
NOTCH_H = const(13)
NOTCH_TAP_PADDING = const(4)

# Touch/drag scrolling
DRAG_START_THRESHOLD = const(9)
DRAG_REVERSAL_THRESHOLD = const(3)

# Long press (milliseconds)
LONG_PRESS_MS = const(600)


KEY_F1 = const(0)
KEY_F2 = const(5)
KEY_F3 = const(10)
KEY_F4 = const(1)
KEY_F5 = const(6)
KEY_F6 = const(11)
KEY_UP = const(2)
KEY_DOWN = const(12)
KEY_LEFT = const(7)
KEY_RIGHT = const(8)
KEY_ESC = const(4)
KEY_ENTER = const(30)
KEY_BACKSPACE = const(19)
KEY_ON = const(46)
KEY_PLUS = const(50)
KEY_MINUS = const(45)
KEY_LOG = const(25)

KEY_DIGITS = (47, 42, 43, 44, 37, 38, 39, 32, 33, 34)


_REPEAT_KEYS = (KEY_UP, KEY_DOWN, KEY_PLUS, KEY_MINUS)
_held_keys = keyboard()
_repeat_key = -1
_repeat_at = 0


def wait(seconds):
    """Wait using the calculator's millisecond clock."""
    clock = ticks
    start = clock()
    duration = int(seconds * 1000)
    while 0 <= clock() - start < duration:
        pass


def sync_keyboard():
    """Ignore keys still held after a blocking system input."""
    global _held_keys, _repeat_key
    _held_keys = keyboard()
    _repeat_key = -1


def drain_keys():
    """Consume pending key events before opening the native text input."""
    while heval('GETKEY()') >= 0:
        pass


def _poll_key(timeout_ms, now=None):
    global _held_keys, _repeat_key, _repeat_at
    start = ticks() if now is None else now
    while True:
        state = keyboard()
        pressed = state & ~_held_keys
        _held_keys = state
        if now is None:
            now = ticks()
        if pressed:
            key = 0
            while not (pressed & 1):
                pressed >>= 1
                key += 1
            _repeat_key = key if key in _REPEAT_KEYS else -1
            _repeat_at = now + 350
            return key
        if _repeat_key >= 0:
            if not (state & (1 << _repeat_key)):
                _repeat_key = -1
            elif now >= _repeat_at:
                _repeat_at = now + 70
                return _repeat_key
        if not (0 <= now - start < timeout_ms):
            return -1
        wait(0.005)
        now = None


def get_key(timeout_ms=50, now=None):
    """Wait for a key or sample once with a zero timeout.

    Use the supplied timestamp for the first sample when available.
    """
    return _poll_key(timeout_ms, now)


def get_key_fast():
    """Poll for a key for up to 20 ms."""
    return _poll_key(20)


def get_touch():
    """Get the primary touch coordinates, or (-1, -1) if released."""
    touch = mouse()[0]
    if touch:
        return (touch[0], touch[1])
    return (-1, -1)


def get_touch_y():
    """Get the Y coordinate of the current touch, or -1 if released."""
    return get_touch()[1]


class VerticalDrag:
    """Track whole-pixel motion and confirm reversals before scrolling."""

    def __init__(self):
        self.start(0)

    def start(self, y):
        self._y = y
        self._direction = 0
        self._reverse_y = None

    def sample(self, y, reversal_step):
        delta = self._y - y
        if not delta:
            self._reverse_y = None
            return 0
        direction = 1 if delta > 0 else -1
        if self._direction == -direction:
            if abs(delta) < reversal_step:
                self._reverse_y = None
                return 0
            # A missed release can make a new contact look like a reversal.
            reverse_y = self._reverse_y
            if reverse_y is None:
                self._reverse_y = y
                return 0
            delta = reverse_y - y
            if abs(delta) < reversal_step:
                return 0
            direction = 1 if delta > 0 else -1
        self._y = y
        self._direction = direction
        self._reverse_y = None
        return delta


def mouse_clear():
    """Wait for the touch that opened a dialog to be released."""
    while True:
        primary, secondary = mouse()
        if not primary and not secondary:
            return
        wait(0.01)


def get_ticks():
    """Get current tick count in milliseconds."""
    return ticks()


def get_menu_tap(tx, ty, menu_y=220, menu_h=20):
    """If (tx, ty) is in a 6-slot menu bar, return slot index 0-5. Else -1."""
    if ty >= menu_y and ty < menu_y + menu_h:
        slot = tx // 53
        if slot > 5:
            slot = 5
        return slot
    return -1


def cat(*parts):
    # Keep existing strings when building PPL commands on HP Prime.
    return ''.join([part if type(part) is str else str(part) for part in parts])


def escape_ppl_text(text):
    """Escape special characters for use in PPL eval strings."""
    return text.replace('\\', '\\\\').replace('"', '\\"')


def list_files(ext=None):
    """Return pairs of app file name and size in bytes."""
    names = heval("AFilesB()")
    if not names:
        return []

    sizes = heval("AFilesB(AFilesB)")
    entries = []
    for name, size in zip(names, sizes):
        if ext is None or name.endswith(ext):
            entries.append((name, int(size)))
    return entries
