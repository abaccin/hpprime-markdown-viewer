# MarkdownViewer for HP Prime

**The first Markdown renderer built entirely in MicroPython for the HP Prime graphing calculator.**

Read beautifully formatted Markdown documents right on your calculator's 320×240 display — no PC required.

---

## Features

### Markdown Rendering

- **Headers** — H1 through H6 with distinct sizing and color
- **Bold**, *italic*, ~~strikethrough~~, and `inline code` formatting
- **[Links](url)** rendered in a distinct color
- **Blockquotes** with accent bar (supports nesting)
- **Bullet lists** and **numbered lists** with nesting support
- **Task lists** — `- [x]` and `- [ ]` checkboxes
- **Horizontal rules** (`---`, `***`, `___`)
- **Tables** with header styling and alternating row colors (warns if too wide)
- **Embedded images** via base64-encoded raw pixel data or **image files** (PNG, etc.)
- **Math formula rendering** — fenced code blocks tagged `math`, `formula`, or `cas` render CAS expressions in pretty-print via the HP Prime CAS engine
- **Syntax highlighting** in code fences for Python, C/C++, and PPL — keywords, builtins, strings, numbers, and comments are color-coded
- **Word wrapping** that fits the 320px-wide screen

### Navigation & Viewer

- **Smooth scrolling** with Up/Down keys or **touch drag**
- **Fast drag scrolling** — pixel-shifted rendering via `strblit` for responsive touch drag
- **Scroll position indicator** — thin scrollbar on the right edge
- **Table of Contents** — press F4 or tap TOC to see all headers and jump to any section
- **Internal links** — links to other `.md` files are tappable; press ESC to go back (multi-level back-stack)
- **Document info** — open More (F5) and choose Doc Info to see line count, word count, and estimated reading time
- **Search** — press F1 for a native search dialog with case sensitivity and recent terms; F2 visits each occurrence with precise highlighting, including in headings, code, tables, and formulas
- **Reading progress** — percentage indicator at the bottom of the screen

### File Browser

- **Built-in file browser** to pick `.md` files from calculator storage
- **Favorites / pinned files** — tap the yellow \u2605 star on any row to pin it; favorites sort to the top
- **Recently opened files** — quick access to your last 10 opened files
- **Sortable column headers** — tap \u2605, Name, or Size headers to sort; tap again to reverse
- **File size display** — each file’s size is shown in its own column
- **Reading progress pie charts** — small pie chart on each file row showing how much you've read
- **Folder-prefix display** — files named `prefix_name.md` display as `prefix/name.md` for visual organization

### Themes & Persistence

- **Light / Dark theme** — press F6 to toggle, works in browser and viewer
- **Multiple bookmarks per file** — long-press to add, red indicators on scrollbar
- **Bookmark manager** — tap Marks to view, jump to, or delete bookmarks
- **Back navigation** — press ESC to return to file browser without exiting
- **Auto-save** — last opened file, scroll position, and reading progress remembered across sessions

## Demo
https://github.com/user-attachments/assets/5307571c-12e3-4f97-8d1d-4dc5f9e3dab0

## Getting Started

### Prerequisites

- An **HP Prime** graphing calculator (hardware or virtual/emulator)
- Firmware that supports MicroPython / Python apps

### Installation

1. Connect your HP Prime to your computer.
2. Copy the entire `Markdown Viewer.hpappdir` folder into the calculator's Applications Library using HP Connectivity Kit.
3. The app will appear as **Markdown Viewer** in your application list.

When upgrading from `MarkdownViewer.hpappdir`, keep a backup of the old app and copy any personal documents and reading-state files into the new app if needed. The renamed folder may be installed as a separate app. Saved reading history and positions from the contributed ZIP are intentionally not bundled.

### Adding Markdown Files

Place any `.md` files in the app's storage folder on the calculator. The built-in file browser will list them automatically.

### Usage

1. Launch **Markdown Viewer** from the app menu.
2. Use **Up / Down** to highlight a `.md` file, then press **Enter** to open it.
3. Scroll through the rendered document with **Up / Down** or by **dragging** on the touchscreen.
4. Press **ON** (or trigger a `KeyboardInterrupt`) to return to the file browser or exit.

## Controls

### File Browser

| Key | Action |
|---|---|
| **Up / Down** | Navigate file list |
| **Enter / Tap** | Open selected file |
| **Tap column header** | Sort by \u2605, Name, or Size |
| **Tap \u2605 star** | Pin / unpin a file |
| **Recent** (F1) | Show recently opened files |
| **Theme** (F6) | Toggle light / dark theme |
| **ON** | Exit app |

### Document Viewer

| Key | Action |
|---|---|
| **Up / Down** | Scroll line by line |
| **+ / -** | Scroll page by page |
| **Backspace** | Jump to start |
| **LOG** | Jump to end |
| **ESC** | Back to file browser |
| **Find** (F1) | Search for text (with case-sensitivity toggle) |
| **Next** (F2) | Jump to next search match |
| **Marks** (F3) | Open bookmark manager |
| **TOC** (F4) | Table of Contents — jump to any header |
| **More** (F5) | Font size, word wrap, split TOC pane, Go to %, shortcuts, and Doc Info |
| **Theme** (F6) | Toggle light / dark theme |
| **Long press** | Add bookmark at current position |
| **Tap .md link** | Open linked file (ESC to go back) |
| **Touch drag** | Drag to scroll document |
| **ON** | Exit app |

## Supported Markdown Syntax

| Element | Syntax |
|---|---|
| Headings | `# H1` through `###### H6` |
| Bold | `**bold**` |
| Italic | `*italic*` |
| Strikethrough | `~~deleted~~` |
| Inline code | `` `code` `` |
| Links | `[text](url)` |
| Blockquotes | `> quote` (nest with `>>`) |
| Bullet list | `- item` or `* item` (indent for nesting) |
| Ordered list | `1. item` (indent for nesting) |
| Task list | `- [ ] todo` or `- [x] done` |
| Horizontal rule | `---`, `***`, or `___` |
| Tables | `\| col1 \| col2 \|` (up to 5 columns) |
| Code fences | ` ``` ` or ` ```python ` (syntax highlighting) |
| Math formulas | ` ```math ` / ` ```formula ` / ` ```cas ` |
| Images | `![alt](image.png)` or `![alt](data:image/raw;base64,...)` |
| Internal links | `[text](other.md)` to open another file |

> **Note:** Images can be loaded directly from files (PNG, etc.) placed in the app folder using `![alt](filename.png)`. Alternatively, images can use a custom raw format — the first 4 bytes encode width and height (2 bytes each, big-endian), followed by RGB pixel triplets, all base64-encoded. File-based images that exceed the display width are automatically scaled down.

## Project Structure

```
Markdown Viewer.hpappdir/
├── main.py              # Entry point — viewer loop + app-specific logic
├── browser.py           # Column-based file picker with sortable headers
├── ui.py                # Reusable UI: menu bar, input bar, context menu, list manager
├── markdown_viewer.py   # MarkdownViewer, MarkdownRenderer & MarkdownDocument classes
├── graphics.py          # Drawing, themes, text measurement, and image atlas
├── prime.py             # HP Prime input, constants, file listing, and PPL helpers
├── storage.py           # Preferences, bookmarks, history, and reading positions
├── help.md              # Sample Markdown file bundled with the app
├── Markdown Viewer.hpapp         # HP Prime app descriptor
└── Markdown Viewer.hpappprgm     # Launcher with loading feedback
```

The original `MarkdownViewer.hpapp*` metadata files are also retained as supplied in the ZIP. Piotr's detailed contribution notes are in [`changelog.txt`](changelog.txt); earlier repository history remains in [`CHANGELOG.md`](CHANGELOG.md).

## Sample Code

A minimal example showing how the viewer is used in `main.py`:

```python
from prime import GR_AFF
from markdown_viewer import MarkdownViewer

# Create viewer targeting the display buffer
viewer = MarkdownViewer(GR_AFF)

# Load and render a Markdown file
viewer.load_markdown_file("help.md")
viewer.render()

# Scroll through the document
viewer.scroll_by(20)   # scroll by 20px
viewer.render()

viewer.scroll_by(50)   # scroll by arbitrary pixel amount
viewer.render()
```

## How It Works

1. **`main.py`** boots the app, scans for `.md` files via `prime.list_files()` using bulk `AFilesB` names and sizes, and presents a column-based file browser with favorites, sorting, and reading progress indicators.
2. When a file is selected, a **`MarkdownViewer`** instance loads and parses the Markdown content line-by-line to conserve memory.
3. **`MarkdownRenderer`** walks each line, identifies block-level elements (headers, lists, rules, code fences, math blocks, images), then renders them with word-wrapping, inline formatting, and syntax highlighting to the HP Prime's graphics buffer using `TEXTOUT_P` and `FILLRECT` PPL commands exposed through the `hpprime` MicroPython module.
4. Scrolling adjusts a vertical offset. Small scrolls shift buffered pixels and redraw only the exposed strip; the complete reader frame is presented with `strblit2`.
5. Text measurements, recent layouts, table widths, wrapped paragraphs, and formulas are cached. Batched text drawing and a per-document image atlas keep repeated PPL calls and image decoding out of the scroll path.

## Limitations

- Tables wider than 5 columns display a warning instead of rendering
- Syntax highlighting supports Python, C/C++, and PPL; other languages render as plain text
- Internal links work for `.md` files only; web URLs are displayed but not openable
- Images must be in the custom base64-encoded raw RGB format described above, or loaded from image files in the app folder
- Search covers expanded sections and text visible before right-edge clipping
- Bold is simulated via 1px-offset double-draw (no true bold font on HP Prime)
- Italic is rendered as a distinct color (no slanted font available)

## Contributing

Contributions are welcome! Feel free to open issues or submit pull requests.

Some ideas for future improvements:

- Horizontal scrolling for wide tables and code blocks
- More syntax highlighting languages

## License

This project is provided as-is for educational and personal use.

## Author

**Andrea Baccin**

Contribution by **Piotr Kowalewski (Komame)**: hardware-tested search, rendering, input, memory, and usability improvements supplied in `Markdown Viewer 1.1.zip`. His archive uses version 1.1 independently of the earlier repository version labels.

---

*Built with ❤️ for the HP Prime community.*
