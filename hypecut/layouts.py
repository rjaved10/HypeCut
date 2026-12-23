"""ffmpeg filter graphs that turn a wide video into a 1080x1920 one.

blur   the whole picture in the middle, over a blurred copy of itself
crop   the middle of the picture, filling the screen
split  the facecam on the top half, the whole picture on the bottom half
"""
W, H = 1080, 1920
HALF = H // 2
NAMES = ("blur", "crop", "split")
HEADLINE_TOP = 230      # below the buttons apps draw over the top of a video


def even(value):
    return max(2, int(value) // 2 * 2)


def over_blur(source, out, width, height):
    """Fits `source` inside width x height, with a blurred copy filling the rest."""
    small_w, small_h = even(width / 4), even(height / 4)
    return (
        f"[{source}]split[{out}1][{out}2];"
        # Blurring a small copy looks the same and is many times faster.
        f"[{out}1]scale={small_w}:{small_h}:force_original_aspect_ratio=increase,crop={small_w}:{small_h},"
        f"boxblur=6:3,scale={width}:{height}:flags=bilinear,eq=brightness=-0.08,setsar=1[{out}bg];"
        f"[{out}2]scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1[{out}fg];"
        f"[{out}bg][{out}fg]overlay=(W-w)/2:(H-h)/2[{out}]"
    )


def cam_pixels(cam, width, height):
    """Turns a box given as parts of the picture (0 to 1) into even pixels inside it."""
    x, y = int(cam["x"] * width) // 2 * 2, int(cam["y"] * height) // 2 * 2
    w = min(even(cam["w"] * width), (width - x) // 2 * 2)
    h = min(even(cam["h"] * height), (height - y) // 2 * 2)
    return x, y, w, h


def graph(layout, width, height, cam=None, headline_height=0, subtitles=None):
    """The full graph. Input 0 is the video and input 1, if there's a headline, its image."""
    if layout == "blur":
        parts = [over_blur("0:v", "base", W, H)]
    elif layout == "crop":
        parts = [f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1[base]"]
    elif layout == "split":
        x, y, w, h = cam_pixels(cam, width, height)
        # Facecams get blown up a lot, so clean up the noise first.
        parts = [
            f"[0:v]split[top0][bottom0];[top0]crop={w}:{h}:{x}:{y},hqdn3d=2:2:3:3[cam]",
            over_blur("cam", "top", W, HALF),
            over_blur("bottom0", "bottom", W, HALF),
            "[top][bottom]vstack[base]",
        ]
    else:
        raise ValueError(f"Unknown layout: {layout}")

    last = "base"
    if subtitles:
        parts.append(f"[{last}]subtitles={subtitles}[captioned]")
        last = "captioned"
    if headline_height:
        top = HALF - headline_height // 2 if layout == "split" else HEADLINE_TOP
        parts.append(f"[{last}][1:v]overlay=0:{top}[titled]")
        last = "titled"
    parts.append(f"[{last}]format=yuv420p[out]")
    return ";".join(parts)
