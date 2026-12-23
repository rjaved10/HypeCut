import json
import random
import unittest

import numpy as np

from hypecut import captions, chat, export, headline, layouts, moments, transcript
from scripts.make_sample import DURATION, EVENTS, fake_chat, sample_chat, sample_transcript


class Chat(unittest.TestCase):
    def test_both_formats_are_read_and_bad_lines_reported(self):
        messages, skipped = chat.parse(
            '\ufeff[0:10] ana: later: with a colon\r\n{"t":2,"user":"bo","text":"first"}\n\nnonsense\n'
            '{"t":-1,"user":"x","text":"y"}\n{"t":NaN,"user":"x","text":"y"}\n{broken')
        self.assertEqual([m["text"] for m in messages], ["first", "later: with a colon"])
        self.assertEqual(messages[1]["t"], 10)
        self.assertEqual(skipped, [4, 5, 6, 7])

    def test_steady_chat_almost_never_spikes(self):
        spikes = 0
        for rate in (0.05, 0.5, 1, 5):
            for seed in range(5):
                counts = chat.count(fake_chat(3600, rate, seed=seed), 3600)
                spikes += int((chat.spikes(counts) >= 6).sum())
        self.assertLessEqual(spikes, 2, "in 20 hours of chat")

    def test_a_spike_in_a_quiet_hour_survives_a_busy_one(self):
        quiet = fake_chat(3600, 0.2, [(1800, 10, 2.5, ["wow"])])
        busy = [{**m, "t": m["t"] + 3600} for m in fake_chat(3600, 8, seed=2)]
        scores = chat.spikes(chat.count(quiet + busy, 7200))
        self.assertGreaterEqual(scores[360:362].max(), 6)


class Moments(unittest.TestCase):
    def score(self, db, segments=(), messages=(), duration=DURATION):
        counts = chat.count(messages, duration)
        return moments.score(np.asarray(db, float), segments, counts, duration)

    def quiet(self, seconds=DURATION, seed=0):
        return np.random.default_rng(seed).normal(-40, 1.5, int(seconds / moments.HOP))

    def test_the_sample_events_are_found_from_chat_and_speech_alone(self):
        segments, messages = sample_transcript(), sample_chat()
        picks = moments.pick(self.score([], segments, messages), segments, messages, DURATION)
        self.assertEqual(len(picks), len(EVENTS))
        for found, (at, _, _) in zip(picks, EVENTS):
            self.assertLess(found["start"], at)
            self.assertGreater(found["end"], at + 3)

    def test_a_shout_is_found_from_sound_alone(self):
        db = self.quiet()
        db[200:206] = -12
        picks = moments.pick(self.score(db), [], [], DURATION)
        self.assertEqual([p["why"] for p in picks], [["loud"]])
        self.assertTrue(98 <= picks[0]["peak"] <= 104)

    def test_a_single_bang_does_not_win(self):
        db = self.quiet()
        db[100] = -5
        db[200:206] = -15
        picks = moments.pick(self.score(db), [], [], DURATION, moments.Settings(clips=1))
        self.assertTrue(98 <= picks[0]["peak"] <= 104)

    def test_a_recording_where_nothing_happens_gives_no_clips(self):
        for seed in range(10):
            self.assertEqual(moments.pick(self.score(self.quiet(seed=seed)), [], [], DURATION), [], seed)
        self.assertEqual(moments.pick(self.score([]), [], [], DURATION), [])

    def test_sponsor_reads_are_skipped(self):
        db = self.quiet()
        db[200:206] = -12
        segments = [{"start": 99, "end": 104, "text": "This video is sponsored by a mattress!", "words": []}]
        self.assertEqual(moments.pick(self.score(db, segments), segments, [], DURATION), [])

    def test_clips_are_always_a_legal_length_and_keep_the_peak(self):
        rng = random.Random(4)
        settings = moments.Settings()
        for _ in range(3000):
            duration = rng.uniform(12, 400)
            segments, t = [], 0
            while t < duration:
                end = min(duration, t + rng.choice([1, 5, 20, 90]) * rng.random() + 0.1)
                segments.append({"start": t, "end": end})
                t = end + rng.random() * 3
            peak = rng.uniform(0, duration)
            start, end = moments.fit(peak - 14, peak + 10, peak, segments, duration, settings)
            self.assertTrue(0 <= start <= peak + 1e-6 and peak - 1e-6 <= end <= duration, (start, peak, end, duration))
            self.assertTrue(settings.min_len - 1e-6 <= end - start <= settings.max_len + 1e-6, end - start)

    def test_edges_move_out_to_whole_sentences(self):
        segments = [{"start": 10, "end": 16}, {"start": 30, "end": 36}]
        self.assertEqual(moments.fit(12, 33, 20, segments, 100, moments.Settings()), (10, 36))

    def test_one_person_repeating_a_word_does_not_make_it_popular(self):
        said = [("a", "spam spam"), ("a", "spam"), ("b", "GG"), ("c", "gg!")]
        self.assertEqual(moments.popular_words([{"user": u, "text": t} for u, t in said]), ["gg"])

    def test_results_can_be_sent_to_the_page(self):
        parts = self.score(self.quiet(), sample_transcript(), sample_chat())
        json.dumps([moments.pick(parts, [], [], DURATION), moments.graph(parts, chat.count([], DURATION))])


class Captions(unittest.TestCase):
    def test_lines_are_short_and_never_overlap(self):
        lines = captions.lines(sample_transcript(), 0, DURATION)
        self.assertTrue(lines)
        for (_, end, text), (start, _, _) in zip(lines, lines[1:]):
            self.assertLessEqual(len(text.split()), captions.WORDS_PER_LINE)
            self.assertLessEqual(end, start)

    def test_a_caption_stops_at_the_end_of_a_sentence_and_of_the_clip(self):
        lines = captions.lines(sample_transcript(), 42, 43)
        self.assertEqual(lines[0][2], "NO WAY!")
        self.assertLessEqual(lines[-1][1], 1)

    def test_subtitle_files_are_read(self):
        segments = transcript.parse_srt(
            "1\r\n00:00:01,500 --> 00:00:03,500\r\n<i>No way!</i>\r\nIt worked\r\n\r\nrubbish\r\n\r\n"
            "2\r\n01:00:00,000 --> 01:00:02,000\r\nLater\r\n")
        self.assertEqual([(s["start"], s["end"], s["text"]) for s in segments],
                         [(1.5, 3.5, "No way! It worked"), (3600, 3602, "Later")])
        words = segments[0]["words"]
        self.assertEqual((len(words), words[0]["start"], words[-1]["end"]), (4, 1.5, 3.5))
        self.assertEqual(transcript.parse_srt(""), [])

    def test_formatting_codes_are_removed(self):
        self.assertEqual(captions.clean(r"{\b1}hi\N there"), "b1hiN there")

    def test_times_round_up_cleanly(self):
        self.assertEqual(captions.stamp(59.999), "0:01:00.00")
        self.assertEqual(captions.stamp(3661.5), "1:01:01.50")


class Export(unittest.TestCase):
    def test_bad_requests_are_refused(self):
        good = {"start": 1, "end": 5}
        self.assertEqual(export.check(good, 10)["layout"], "blur")
        for change in ({"start": 5, "end": 1}, {"end": 11}, {"start": -1}, {"start": "1"}, {"start": float("nan")},
                       {"end": 1.5}, {"layout": "../x"}, {"layout": "split"},
                       {"layout": "split", "cam": {"x": 0.9, "y": 0, "w": 0.5, "h": 0.5}},
                       {"layout": "split", "cam": {"x": 0, "y": 0, "w": 0, "h": 0.5}}):
            with self.assertRaises(export.BadRequest, msg=change):
                export.check({**good, **change}, 10)
        with self.assertRaises(export.BadRequest):
            export.check({"start": 0, "end": 500}, 1000)

    def test_names_cannot_leave_the_folder(self):
        self.assertEqual(export.safe_name("../../Evil Name!"), "clip-evil-name")
        self.assertEqual(export.safe_name("???"), "clip-untitled")

    def test_the_facecam_box_is_even_and_inside_the_picture(self):
        rng = random.Random(1)
        for _ in range(2000):
            width, height = rng.randrange(64, 2000), rng.randrange(64, 2000)
            x, y = rng.uniform(0, 0.9), rng.uniform(0, 0.9)
            cam = {"x": x, "y": y, "w": rng.uniform(0.05, 1 - x), "h": rng.uniform(0.05, 1 - y)}
            cx, cy, cw, ch = layouts.cam_pixels(cam, width, height)
            self.assertTrue(all(v % 2 == 0 for v in (cx, cy, cw, ch)))
            self.assertTrue(cw > 0 and ch > 0 and cx + cw <= width and cy + ch <= height)

    def test_headlines_wrap_and_long_words_break(self):
        lines = headline.wrap("one two abcdefghijklmno", len, 7)
        self.assertEqual(lines, ["one two", "abcdefg", "hijklmn", "o"])


if __name__ == "__main__":
    unittest.main()
