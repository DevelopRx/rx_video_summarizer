"""Design tokens: the one place where the window's colours, spacing, sizes and type are set.

Everything else in the window uses these names (SPACE.md, COLOR.surface), never a number or a
colour of its own. The values follow the Cross-Platform Desktop UI Design Guide: Windows
Fluent's 4 px spacing grid and type ramp, and colour roles with a light and a dark value, each
text pair checked for contrast (WCAG AA, at least 4.5:1). See theme.py for how they're applied.
"""
from dataclasses import dataclass, fields


@dataclass(frozen=True)
class Space:
    """Gaps, in pixels (multiples of 4)."""
    xxs: int = 4    # icon to its label, tight inline gaps
    xs: int = 8     # between buttons in a row; a control to its label above
    sm: int = 12    # a label to its control; between form rows
    md: int = 16    # padding inside cards and panels; window edge
    lg: int = 24    # between sections
    xl: int = 32    # around empty states
    xxl: int = 48


@dataclass(frozen=True)
class Size:
    control_h: int = 32        # buttons and inputs
    statusbar_h: int = 28
    border: int = 1            # every border
    focus: int = 2             # the keyboard focus ring
    reading_pad: int = 12      # inside the reading boxes, around the text


@dataclass(frozen=True)
class Colors:
    """Colour roles: (light, dark)."""
    bg: tuple = ("#F5F5F7", "#1C1C1E")              # window background
    surface: tuple = ("#FFFFFF", "#2A2A2E")         # cards, panels, inputs, reading boxes
    surface_alt: tuple = ("#EDEDF0", "#333338")     # status bar, tabs you're not on, code
    border: tuple = ("#D4D4D8", "#46464D")          # 1 px dividers between areas
    border_strong: tuple = ("#8E8E96", "#7D7D86")   # input and checkbox outlines (3:1 or more)
    text: tuple = ("#1C1C1E", "#F2F2F7")
    text_muted: tuple = ("#5E5E66", "#A1A1AA")      # secondary text, hints, the status line
    accent: tuple = ("#2563EB", "#2F6FE0")          # the primary button, selection
    accent_hover: tuple = ("#1D4ED8", "#2559C4")
    accent_text: tuple = ("#2563EB", "#6EA1FF")     # links and clickable times
    on_accent: tuple = ("#FFFFFF", "#FFFFFF")       # text on accent fills
    danger: tuple = ("#C62828", "#F87171")
    success: tuple = ("#2E7D32", "#4ADE80")
    warning: tuple = ("#B45309", "#FBBF24")
    focus: tuple = ("#2563EB", "#6EA1FF")           # keyboard focus ring
    disabled_text: tuple = ("#8E8E96", "#6B6B73")   # text of controls that can't be used now
    find: tuple = ("#FFF3A3", "#5C4D00")            # Find: every match
    find_current: tuple = ("#FFC266", "#8A4B00")    # Find: the match you're on


# The type ramp, in points (plain Tk scales points for the screen). The family is the
# system's own UI font, read from Tk's TkDefaultFont: Segoe UI on Windows, SF Pro on macOS,
# the desktop font on Linux.
TYPE_PT = {"caption": 9, "body": 10, "body_strong": 10, "subtitle": 15, "title": 21}

SPACE = Space()
SIZE = Size()
COLOR = Colors()
COLOR_ROLES = tuple(f.name for f in fields(Colors))


def pick(color, dark):
    """The light or dark value of a colour token."""
    return color[1] if dark else color[0]


class Palette:
    """Every colour role for one mode, by name: palette.text, palette.surface, ..."""

    def __init__(self, dark):
        self.dark = dark
        for name in COLOR_ROLES:
            setattr(self, name, pick(getattr(COLOR, name), dark))


def contrast(a, b):
    """WCAG contrast ratio of two "#RRGGBB" colours (1 to 21)."""
    def luminance(color):
        channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)
