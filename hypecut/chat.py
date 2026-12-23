"""Reads chat logs and scores how much busier chat is than normal."""
import json
import math
import re

import numpy as np

BUCKET = 5.0        # seconds of chat counted together
BASELINE = 300.0    # how far either side counts as "normal chat"
MIN_MESSAGES = 6    # stops three people talking at 4am from counting as a spike

_LINE = re.compile(r"^\s*\[(?:(\d+):)?(\d{1,2}):(\d{2}(?:\.\d+)?)\]\s*([^:]+):\s?(.*)$")


def parse(source):
    """Returns (messages sorted by time, line numbers that couldn't be read).

    Lines look like {"t": 12.5, "user": "ana", "text": "hello"} or [0:00:12] ana: hello
    """
    messages, skipped = [], []
    for number, line in enumerate(source.lstrip("\ufeff").splitlines(), 1):
        if not line.strip():
            continue
        message = _from_json(line) if line.lstrip().startswith("{") else _from_text(line)
        if message:
            messages.append(message)
        else:
            skipped.append(number)
    messages.sort(key=lambda m: m["t"])
    return messages, skipped


def _from_json(line):
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None
    t, user, text = data.get("t"), data.get("user"), data.get("text")
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or t < 0:
        return None
    if not isinstance(user, str) or not isinstance(text, str):
        return None
    return {"t": t, "user": user, "text": text}


def _from_text(line):
    match = _LINE.match(line)
    if not match:
        return None
    hours, minutes, seconds, user, text = match.groups()
    return {"t": int(hours or 0) * 3600 + int(minutes) * 60 + float(seconds), "user": user.strip(), "text": text}


def count(messages, duration):
    """Messages in each bucket."""
    counts = np.zeros(max(1, math.ceil(duration / BUCKET)), dtype=int)
    for message in messages:
        if message["t"] <= duration:
            counts[min(len(counts) - 1, int(message["t"] / BUCKET))] += 1
    return counts


def spikes(counts):
    """How far each bucket is above the chat around it. Steady chat rarely passes 6."""
    reach = max(1, round(BASELINE / BUCKET))
    scores = np.zeros(len(counts))
    for i, value in enumerate(counts):
        if value < MIN_MESSAGES:
            continue
        around = counts[max(0, i - reach): i + reach + 1]
        normal = np.median(around)
        variation = 1.4826 * np.median(np.abs(around - normal))
        # Random arrivals vary by about sqrt(rate) even when nothing is happening.
        scores[i] = (value - normal) / max(1.0, variation, math.sqrt(normal))
    return np.maximum(scores, 0)
