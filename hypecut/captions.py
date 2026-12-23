"""Turns a transcript with word timings into burned-in captions."""
import re

WORDS_PER_LINE = 3

HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,86,&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,3,2,60,60,420,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def clean(text):
    # Braces and backslashes are formatting codes in subtitle files, so they must go.
    text = re.sub(r"[^\w\s.,!?'\"$%&:;()\-]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def lines(segments, start, end):
    """[(from, to, text)] in seconds from the start of the clip."""
    words = [w for s in segments for w in s.get("words", []) if w["end"] > start and w["start"] < end]
    chunks, current = [], []
    for word in words:
        current.append(word)
        # Never run a caption across the end of a sentence.
        if len(current) >= WORDS_PER_LINE or word["word"].strip()[-1:] in tuple(".?!"):
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)

    out = []
    for i, chunk in enumerate(chunks):
        text = clean(" ".join(w["word"].strip() for w in chunk)).upper()
        begin = max(0.0, chunk[0]["start"] - start)
        # Stay up a little after the last word, but never over the next caption.
        finish = min(chunk[-1]["end"] - start + 0.5, end - start)
        if i + 1 < len(chunks):
            finish = min(finish, chunks[i + 1][0]["start"] - start)
        if text and finish > begin:
            out.append((begin, finish, text))
    return out


def stamp(seconds):
    hundredths = round(max(0.0, seconds) * 100)
    return f"{hundredths // 360000}:{hundredths // 6000 % 60:02d}:{hundredths // 100 % 60:02d}.{hundredths % 100:02d}"


def ass(segments, start, end):
    """A subtitle file for the clip, or None if nobody speaks in it."""
    events = [f"Dialogue: 0,{stamp(a)},{stamp(b)},Default,,0,0,0,,{text}" for a, b, text in lines(segments, start, end)]
    return HEADER + "\n".join(events) + "\n" if events else None
