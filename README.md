# HypeCut

Turns a long recording into short vertical clips. It finds the exciting parts from sound, speech and chat, then you trim them, pick a layout and export.

It runs in your browser, works offline, and uses no AI models.

## Run it

You need Python 3.10 or newer and [FFmpeg](https://ffmpeg.org).

```
pip install -r requirements.txt
python -m hypecut
```

Then open http://localhost:4180. A generated sample recording is included, with a made-up chat and transcript.

Run the tests with `python -m unittest`. Rebuild the sample with `python scripts/make_sample.py`.

## Add a recording

Make a folder in `recordings/` whose name only uses letters, numbers, `-` and `_`. Put these in it:

- One video: `.webm`, `.mp4`, `.m4v` or `.mov`
- Optionally the chat, as `chat.jsonl` or `chat.txt`, with times counted from the start of the video
- Optionally the subtitles, as `captions.srt`, for captions and for finding moments from what was said
- Optionally `recording.json`, like `{"title": "Friday"}`

A chat line can look like either of these:

```
{"t": 12.5, "user": "ana", "text": "hello"}
[0:00:12] ana: hello
```

Only use recordings you own or have permission to use. Git ignores everything in `recordings/` except the sample, but a zip of this folder would include them.

## How moments are found

Every half second gets a score, which is three scores added together:

- **Sound:** louder than usual for this recording, or suddenly louder than the last ten seconds
- **Speech:** excited words and exclamation marks in the subtitles
- **Chat:** many more messages than in the five minutes on either side, moved back a few seconds because chat reacts late

The highest points become clips. Edges move out to whole sentences, and sponsor reads are skipped. The settings are at the top of `hypecut/moments.py`.

## Not done yet

- You draw the facecam box yourself, and it stays put for the whole clip
- No preview of the finished layout before exporting
- Captions have one style, can't be corrected in the app, and guess each word's timing from its line
- Found moments are forgotten when the page is reloaded
- Waiting exports are lost if the app is closed
- Headlines only support Latin letters, with no emoji
- Not yet tried on recordings that are hours long

## Layout

| Path | What's in it |
|---|---|
| `hypecut/moments.py` | Scoring and picking moments |
| `hypecut/chat.py` | Reading chat and finding spikes |
| `hypecut/media.py` | Everything that runs FFmpeg |
| `hypecut/layouts.py`, `captions.py`, `headline.py` | How a clip looks |
| `hypecut/export.py`, `jobs.py` | Making clips, one at a time, with progress and cancel |
| `hypecut/server.py`, `library.py` | Web server and recordings on disk |
| `web/` | The page |
