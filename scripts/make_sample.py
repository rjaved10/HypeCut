"""Rebuilds recordings/sample. Everything in it is generated, so there's no real
footage, voices or chat in it. Run with: python scripts/make_sample.py"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DURATION = 180
# What the streamer "says" as something happens, and what chat types a few seconds later.
EVENTS = [
    (42, "No way! That actually worked!", ["no way", "NO WAY", "how did that work", "clip that"]),
    (97, "Wait, what the, why is it upside down?", ["LOL", "lol the timing", "im crying lol", "hahaha"]),
    (147, "Let's go! We finally won!", ["GG", "gg", "gg that was so good", "lets go"]),
]
TALK = [(12, "Okay, so the plan for today is pretty simple."), (70, "I think this part goes over here."),
        (125, "Give me a second to line this up.")]
SMALL_TALK = ["hi everyone", "what did i miss", "love this song", "first time here", "good evening",
              "that color looks great", "brb getting food", "nice setup"]
NAMES = ["mossy", "kettle", "juno", "pixelpat", "orbit", "tamsin", "waffle", "rook", "dizzy", "nimbus"]


def fake_chat(duration, per_second=0.5, spikes=(), seed=1):
    """`spikes` is a list of (at, seconds, messages a second, lines). Same seed, same chat."""
    rng = random.Random(seed)
    messages = []
    for at, seconds, rate, lines in [(0, duration, per_second, SMALL_TALK), *spikes]:
        t = at + rng.expovariate(rate)
        while t < min(duration, at + seconds):
            messages.append({"t": round(t, 2), "user": f"{rng.choice(NAMES)}{rng.randrange(40)}",
                             "text": rng.choice(lines)})
            t += rng.expovariate(rate)
    return sorted(messages, key=lambda m: m["t"])


def sample_chat():
    return fake_chat(DURATION, 0.5, [(at + 3, 10, 5, lines) for at, _, lines in EVENTS], seed=7)


def sample_transcript():
    segments = []
    for at, text in sorted([(a, t) for a, t, _ in EVENTS] + TALK):
        words = [{"start": round(at + i * 0.35, 2), "end": round(at + i * 0.35 + 0.3, 2), "word": w}
                 for i, w in enumerate(text.split())]
        segments.append({"start": at, "end": words[-1]["end"], "text": text, "words": words})
    return segments


def main():
    from hypecut.media import run

    folder = ROOT / "recordings" / "sample"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "chat.jsonl").write_text("".join(json.dumps(m) + "\n" for m in sample_chat()), encoding="utf-8")
    (folder / "transcript.json").write_text(json.dumps(sample_transcript(), indent=1), encoding="utf-8")
    (folder / "recording.json").write_text('{"title": "Sample recording"}\n', encoding="utf-8")
    loud = "+".join(f"between(t,{at},{at + 4})" for at, _, _ in EVENTS)
    # A test pattern stands in for the game and a bouncing dot for the facecam, bottom left.
    # It's WebM because some browsers can't play H.264.
    run(["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi", "-i", f"testsrc=size=1280x720:rate=15:duration={DURATION}",
         "-f", "lavfi", "-i", f"color=0x335577:size=320x200:rate=15:duration={DURATION}",
         "-f", "lavfi", "-i", f"color=0xffcc66:size=80x80:rate=15:duration={DURATION}",
         "-f", "lavfi", "-i", f"anoisesrc=color=pink:seed=3:duration={DURATION}",
         "-filter_complex",
         "[1][2]overlay=x=120+60*sin(t*2):y=60+20*sin(t*5)[cam];[0][cam]overlay=0:H-h[v];"
         f"[3]volume='if({loud},0.5,0.04)':eval=frame[a]",
         "-map", "[v]", "-map", "[a]",
         "-c:v", "libvpx-vp9", "-crf", "42", "-b:v", "0", "-g", "30", "-deadline", "realtime", "-cpu-used", "8",
         "-row-mt", "1", "-threads", "4", "-c:a", "libopus", "-b:a", "32k", str(folder / "video.webm")])
    print(f"Sample recording written to {folder}")


if __name__ == "__main__":
    main()
