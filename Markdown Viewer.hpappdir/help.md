# MarkdownViewer for HP Prime

## The First Markdown Renderer for Your Calculator!

Read beautifully formatted documents right on your HP Prime.
No PC required. See also: [Link Demo](demo.md)

## Navigation

![Navigation](Navigation_1.png)

### File Browser

- Tap a **column header** to sort by that column
- Tap the **★** star on a row to pin/unpin it
- Tap **Recent** to see recently opened files
- Tap **Theme** to switch light/dark theme
- Press **Up/Down** to navigate the file list
- Press **Enter** or tap a file to open it
- Press **ESC** or **ON** to exit

### Document Viewer

- Press **Up/Down** to scroll line by line
- Press **+/-** to scroll page by page
- Press **Backspace** to jump to start
- Press **LOG** to jump to end
- Press **Left** to go back (previous file)
- Press **Right** to go forward (next file)
- Press **ESC** to go back to file browser
- Drag on the **touchscreen** to scroll
- Press **ON** to exit

## Features

### File Browser Enhancements

#### Favorites / Pinned Files

Tap the **★** yellow star icon in the star column
of any file row to pin or unpin it.

Pinned files show a yellow **★** star. When sorting
by the star column, favorites appear at the top.
Favorites persist across app restarts.

#### Recently Opened Files

Tap **Recent** in the menu bar
to see a list of your last 10 opened files.
Select one to open it directly.

#### Help

Tap **Help** in the menu bar
to open this help file. The app automatically
selects a translated version if available
(e.g. `help_es.md` for Spanish).

#### Column Sorting

The browser has three sortable columns:

- **★** (Star) — sort favorites first
- **Name** — sort alphabetically
- **Size** — sort by file size

Tap a column header to sort by it.
Tap the same header again to reverse direction.
The active column shows **▲** (ascending)
or **▼** (descending).

#### File Organization

To organize many files, use the underscore naming
convention: `folder_filename.md`. The browser shows
these as `folder/filename.md` for visual grouping.
Files with a common prefix naturally sort together.

For example, the included `docs_lorem.md` appears
as `docs/lorem.md` in the file list. You can create
multiple "folders" this way:

- `notes_math.md` → `notes/math.md`
- `notes_physics.md` → `notes/physics.md`
- `docs_setup.md` → `docs/setup.md`

This is purely a display convention — all files
remain in the same app directory on the calculator.

#### File Tags

Long-press a file in the browser to assign a
colored tag category. Available tags:

- **None** — no tag (default)
- **Math** — blue dot
- **Science** — green dot
- **Notes** — orange dot
- **Work** — red dot
- **Personal** — purple dot

Tagged files show a small colored dot before the
filename. Tags are saved across app restarts.

### Rich Text Rendering

- **Bold text** for emphasis
- *Italic text* for style
- `Code snippets` for technical docs
- ~~Strikethrough text~~ for deleted content
- [Links](https://example.com) displayed in color
- Headers from H1 to H6

### Blockquotes

> This is a blockquote.
> It can span multiple lines.

>> Nested blockquotes are also supported.

### Lists

Bullet lists:
- First item
- Second item
  - Nested item
  - Another nested item
    - Even deeper nesting

Numbered lists:
1. First step
2. Second step
  1. Sub-step
  2. Another sub-step

### Task Lists

- [x] Completed task
- [ ] Pending task
- [x] Another done item

### Tables

| Function | HP Prime | Python |
|---|---|---|
| Print | PRINT() | print() |
| Input | INPUT() | input() |
| Wait | WAIT() | time.sleep() |

### Code Snippets

Inline code like `viewer.render()` is highlighted.

Code fences are also supported:

```
from markdown_viewer import MarkdownViewer
viewer = MarkdownViewer(0)
viewer.load_markdown_file("help.md")
viewer.render()
```

### Math Formulas

Use a fenced code block tagged with `math`, `formula`,
or `cas` to render CAS expressions in pretty-print:

```math
integrate(sin(x)^2,x)
```

```math
sum(1/n^2,n,1,infinity)
```

Each line inside a math block becomes a separate
formatted formula, centered with a bordered frame.
Formula dimensions are cached for fast scrolling.

Supported CAS functions include `integrate`, `sum`,
`diff`, `limit`, `sqrt`, `matrix`, and any valid
HP Prime CAS expression.

## Search

Tap **Find** in the menu bar to open the search form.
Enter text or choose a saved term under **Recent**.
Check **Match case** to distinguish uppercase and lowercase.
Leave **Text** empty and keep **Use typed text** to clear the search.

Find searches body text, quotes, headings, code, table cells and displayed formulas.
The counter shows the active match and the total number of occurrences.
The active match has a distinct background. Tap **Next** to move through matches
from left to right on each row.
Expand folded sections to include their contents. Search covers the visible
portion of a row clipped at the right edge.

## Table of Contents

Tap **TOC** in the menu bar to
see a list of all headers in the document.
Select a header to jump directly to that section.

## More Menu

Tap **More** in the menu bar for additional settings and tools.

### Font Size

Cycle the body text through **10px**, **12px**, and
**14px** font sizes. Headers scale proportionally.
This setting affects the current viewing session.

### Word Wrap

Toggle word wrap **ON** or **OFF**. When off, long
lines are clipped at the right edge instead of
wrapping to the next line. Useful for code-heavy
documents.

### Split View (TOC Pane)

Toggle a mini table-of-contents pane at the top
of the screen. It shows up to 5 headers around
your current position, with the active section
highlighted. Tap a header in the pane to jump
directly to that section.

### Go to %

Jump to a specific position in the document by
entering a percentage (0–100). Useful for quickly
navigating long documents.

### Keyboard Shortcuts

Show an overlay listing all keyboard shortcuts
available in the viewer. Press any key or tap to
dismiss.

### Doc Info

See document statistics:
- Filename
- Line count
- Word count
- Estimated reading time

### Forward

When available, navigate forward in your browsing
history (after using back navigation).

## Collapsible Sections

Tap a **header** in the document to collapse or
expand its content. Collapsed headers show a **▶**
indicator; expanded headers show **▼**.

All content under the header (up to the next header
of equal or higher level) is hidden when collapsed.
This works for all header levels (H1–H6).

## Internal Links

Links to other `.md` files (e.g. `[See setup](setup.md)`)
are tappable. Tap to open the linked file.
Press **Left** or **ESC** to go back to the previous file.
Press **Right** to go forward again.
Multiple levels of back/forward navigation are supported.

## Reading Progress

A percentage indicator is shown at the bottom of
the screen, showing how far you have scrolled
through the document.

Your scroll position is saved per-file, so when
you reopen a document, you pick up right where
you left off.

## Themes

Tap **Theme** in the menu bar to toggle between
light and dark themes. Works in both the file
browser and the document viewer.

## Bookmarks

Long-press anywhere in the document to open a
context menu with the following options:

- **Add Bookmark** — save current position
- **Copy Line** — copy the line at that position
  to the PPL clipboard (accessible via `AVars("Clipboard")`)
- **Tag** — cycle the file's tag category

Bookmarks appear as **red marks** on the scrollbar.

Tap **Marks** in the menu bar to open the bookmark
manager where you can:
- Jump to any saved bookmark
- Delete bookmarks you no longer need

Multiple bookmarks per file are supported and
stored automatically.

Your last opened file and scroll position are also
automatically saved. When you return to the file
browser, your last file is marked with a triangle.

## Why MarkdownViewer?

This is the *first* Markdown renderer built entirely
in MicroPython for the HP Prime graphing calculator.

### Image Support

Images can be embedded using base64-encoded raw
pixel data:

![heart](data:image/raw;base64,AAwAC////////9wUPNwUPP///////////9wUPNwUPP///////////////9wUPNwUPNwUPNwUPP///9wUPNwUPNwUPNwUPP///////9wUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPP///9wUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPP///9wUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPP///////9wUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPNwUPP///////////////9wUPNwUPNwUPNwUPNwUPNwUPNwUPP///////////////////////9wUPNwUPNwUPNwUPNwUPP///////////////////////////////9wUPNwUPNwUPP///////////////////////////////////////9wUPP///////////////////////////////////////////////////////////////////////w==)

Or loaded directly from a file:

![icon](icon.png)

Write your notes, docs, and guides in standard
Markdown on your PC, drop them onto your calculator,
and read them anywhere.

No more squinting at plain text files!

## Getting Started

1. Place your `.md` file in the app folder
2. Launch MarkdownViewer
3. Scroll and read

*Enjoy your docs on the go!*

---

*Brought to you with love by Andrea Baccin*

