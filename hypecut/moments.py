"""Decides which parts of a recording are worth clipping.

Three signals are added together for every half second: how loud it is, what was
said, and how chat reacted. The highest points become clips.
"""
import re
from dataclasses import dataclass

import numpy as np

from . import chat

HOP = 0.5               # seconds per score
CHAT_DELAY = 4.0        # chat reacts a few seconds after the thing happens
MIN_SCORE = 2.5         # below this, a recording just doesn't have another good moment
GRAPH_STEP = 5.0        # seconds per bar on the page

EXCITED = [re.compile(p) for p in (
    r"\bha(ha)+\b", r"\blo+l\b", r"\blmao\b", r"\bomg\b", r"oh my god", r"\bno way\b", r"\bbro\b", r"\bbruh\b",
    r"what the", r"\bholy\b", r"\bdude\b", r"are you serious", r"\bwait\b", r"\binsane\b", r"\bcrazy\b",
    r"let'?s go+", r"\byo+\b", r"\bhuh\b", r"\bwon\b",
)]
FILLER = re.compile(
    r"sponsor|subscribe|link in (the )?description|promo code|smash (that|the) like|"
    r"thanks? (you )?(all )?for watching|see you (guys )?in the next|turn on notifications", re.I)


@dataclass
class Settings:
    clips: int = 6
    min_len: float = 10
    max_len: float = 60
    target_len: float = 24


def loud_score(db):
    """High where it's loud for this recording, or suddenly louder than the last ten seconds."""
    n = len(db)
    if n == 0:
        return np.zeros(0)
    middle = np.median(db)
    # The floor of 1 dB stops tiny wobbles in a very steady recording from looking huge.
    spread = max(1.0, np.median(np.abs(db - middle)) * 1.4826)
    loud = np.clip((db - middle) / spread, -3, 4)
    back = int(10 / HOP)
    total = np.concatenate([[0], np.cumsum(db)])
    index = np.arange(n)
    first = np.maximum(0, index - back)
    before = np.where(index > 0, (total[index] - total[first]) / np.maximum(1, index - first), db[0])
    jump = db - before
    jump = np.clip((jump - jump.mean()) / max(1.0, jump.std()), -3, 4)
    return 0.6 * loud + 0.4 * jump


def word_score(segments, n):
    score = np.zeros(n)
    for segment in segments:
        text = segment["text"].lower()
        hits = sum(len(p.findall(text)) for p in EXCITED) + 0.5 * text.count("!")
        if hits:
            score[int(segment["start"] / HOP): int(segment["end"] / HOP) + 1] += min(hits, 3) * 0.8
    return score


def chat_score(counts, n):
    """Moves chat's reaction back to when the thing happened."""
    if n == 0:
        return np.zeros(0)
    bucket = ((np.arange(n) * HOP + CHAT_DELAY) / chat.BUCKET).astype(int)
    padded = np.append(chat.spikes(counts), 0)
    return np.minimum(padded[np.minimum(bucket, len(counts))] / 6, 1.5) * 3


def _fill(values, n):
    out = np.zeros(n)
    out[: min(n, len(values))] = values[:n]
    return out


def score(db, segments, counts, duration):
    n = max(1, int(np.ceil(duration / HOP)))
    parts = {
        "loud": _fill(loud_score(db), n),
        "words": word_score(segments, n),
        "chat": chat_score(counts, n),
    }
    # Smoothing stops a single bang, like a dropped mug, from winning.
    return {name: np.convolve(np.pad(p, 1, mode="edge"), np.ones(3) / 3, mode="valid") for name, p in parts.items()}


def fit(start, end, peak, segments, duration, settings):
    """Moves the edges out to whole sentences, then makes the length legal. The peak
    always stays inside."""
    start, end = max(0.0, start), min(duration, end)
    for s in segments:
        if s["start"] < start < s["end"]:
            start = s["start"]
        if s["start"] < end < s["end"]:
            end = min(duration, s["end"])
    if end - start > settings.max_len:
        earliest = end - settings.max_len
        clean = [s["start"] for s in segments if earliest <= s["start"] <= peak]
        start = clean[0] if clean else min(earliest, max(0.0, peak - 2))
        end = min(end, start + settings.max_len)
    if end - start < settings.min_len:
        end = min(duration, start + settings.min_len)
        start = max(0.0, end - settings.min_len)
    return start, end


def said(segments, start, end):
    return " ".join(s["text"] for s in segments if s["end"] > start and s["start"] < end)


def pick(parts, segments, messages, duration, settings=None):
    settings = settings or Settings()
    total = sum(parts.values())
    picks = []
    for i in np.argsort(-total, kind="stable"):
        if len(picks) >= settings.clips or total[i] < MIN_SCORE:
            break
        peak = float(min(i * HOP, duration))
        start, end = fit(peak - 0.6 * settings.target_len, peak + 0.4 * settings.target_len,
                         peak, segments, duration, settings)
        if any(start < p["end"] and p["start"] < end for p in picks):
            continue
        text = said(segments, start, end)
        if FILLER.search(text):
            continue
        words = popular_words([m for m in messages if peak <= m["t"] < peak + 15])
        picks.append({
            "start": round(start, 2), "end": round(end, 2), "peak": peak, "score": round(float(total[i]), 1),
            "why": [name for name, values in parts.items() if values[i] >= 1],
            "words": words,
            "title": " ".join(text.split()[:7]) or " ".join(words),
        })
    return sorted(picks, key=lambda p: p["start"])


def popular_words(messages, limit=3):
    """What most people typed. Each person counts once per word, so spam doesn't win."""
    people = {}
    for message in messages:
        for word in set(re.findall(r"[\w']+", message["text"].lower())):
            people.setdefault(word, set()).add(message["user"])
    common = [(len(users), word) for word, users in people.items() if len(users) >= 2]
    return [word for _, word in sorted(common, key=lambda c: (-c[0], c[1]))[:limit]]


def graph(parts, counts):
    """The score every GRAPH_STEP seconds, for the page."""
    total = np.maximum(sum(parts.values()), 0)
    per = int(GRAPH_STEP / HOP)
    values = [round(float(total[i: i + per].max()), 2) for i in range(0, len(total), per)]
    return {"step": GRAPH_STEP, "values": values, "chat": [int(c) for c in counts]}
