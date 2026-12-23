"""Draws the headline: black text in white rounded boxes, one box per line."""
from PIL import Image, ImageDraw, ImageFont

WIDTH = 1080
SIZE = 54
MAX_LINE = 860
MAX_LINES = 4


def wrap(text, measure, limit):
    lines, current = [], ""
    for word in text.split():
        # A single word wider than the box gets broken, or it would run off the video.
        while measure(word) > limit:
            cut = next(n for n in range(len(word) - 1, 0, -1) if n == 1 or measure(word[:n]) <= limit)
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:cut])
            word = word[cut:]
        trial = f"{current} {word}".strip()
        if not current or measure(trial) <= limit:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def draw(text, path):
    """Saves the headline as a see-through image and returns its height."""
    font = ImageFont.load_default(SIZE)
    lines = wrap(text.upper(), font.getlength, MAX_LINE)[:MAX_LINES]
    pad_x, pad_y, line_height = 18, 8, int(SIZE * 1.15)
    image = Image.new("RGBA", (WIDTH, line_height * len(lines) + pad_y * 2), (0, 0, 0, 0))
    canvas = ImageDraw.Draw(image)
    middle = WIDTH / 2
    # All boxes first, so one line's box never covers the text above it.
    for i, line in enumerate(lines):
        half = font.getlength(line) / 2 + pad_x
        top = i * line_height
        canvas.rounded_rectangle([middle - half, top, middle + half, top + line_height + pad_y * 2], 14, fill="white")
    for i, line in enumerate(lines):
        canvas.text((middle, pad_y + (i + 0.5) * line_height), line, font=font, fill="black", anchor="mm",
                    stroke_width=1, stroke_fill="black")
    image.save(path)
    return image.height
