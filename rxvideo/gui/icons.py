"""The editor's toolbar icons (0.81): B, I, H, a bulleted list, undo and redo, drawn with Pillow at
the size of the text and in the colors of light or dark mode, so they're sharp at any display
scaling. Without Pillow the buttons show a letter or an arrow instead (LETTERS)."""
from ..config import asset_path

try:
    from PIL import Image, ImageDraw, ImageFont, ImageTk
except ImportError:
    Image = None

LETTERS = {"bold": "B", "italic": "I", "heading": "H", "bullets": "•", "undo": "↶", "redo": "↷"}
_SCALE = 8     # drawn this much larger, then made smaller: smooth edges
_GRID = 20     # the drawings below are on a 20 by 20 grid


def icon(name, size, color, accent):
    """The icon as a Tk image of size by size pixels, or None without Pillow."""
    if Image is None:
        return None
    try:
        return ImageTk.PhotoImage(draw(name, size, color, accent))
    except Exception:   # a damaged font file, say: the button shows its letter
        return None


def draw(name, size, color, accent):
    big = size * _SCALE
    unit = big / _GRID
    image = Image.new("RGBA", (big, big), color + "00")   # clear, in the icon's color: no dark edges
    pen = ImageDraw.Draw(image)
    at = lambda *points: [(x * unit, y * unit) for x, y in points]
    wide = lambda width: max(1, round(width * unit))

    if name in ("bold", "heading"):
        font = ImageFont.truetype(str(asset_path("OpenSans-Bold.ttf")), round(18 * unit))
        pen.text((big / 2, 16.5 * unit), "B" if name == "bold" else "H", font=font, fill=color, anchor="ms")
    elif name == "italic":
        pen.line(at((11.8, 3.9), (8.2, 16.1)), fill=color, width=wide(1.7))
        pen.line(at((8.6, 3.9), (15, 3.9)), fill=color, width=wide(1.4))
        pen.line(at((5, 16.1), (11.4, 16.1)), fill=color, width=wide(1.4))
    elif name == "bullets":
        for y in (4.2, 10, 15.8):
            pen.ellipse(at((1.6, y - 1.6), (4.8, y + 1.6)), fill=accent)
            pen.line(at((7.6, y), (18.6, y)), fill=color, width=wide(1.5))
    else:   # undo: an arrow curving back to the left; redo is its mirror image
        pen.arc(at((5, 6.2), (16.8, 16.2)), start=-90, end=90, fill=color, width=wide(1.7))
        pen.line(at((4.6, 7), (11, 7)), fill=color, width=wide(1.7))
        pen.line(at((7, 15.4), (11, 15.4)), fill=color, width=wide(1.7))
        pen.polygon(at((1.6, 7), (7, 2.8), (7, 11.2)), fill=color)
        if name == "redo":
            image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return image.resize((size, size), Image.Resampling.LANCZOS)
