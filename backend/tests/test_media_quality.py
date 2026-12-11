"""Native FFmpeg regressions: sync, complete packets, safe charts and subtitles."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from config import load_environment
load_environment()
from services.media_service import run_ffmpeg, validate_source, assert_av_sync, MediaValidationError
from ai.hook_extractor import extract_hooks, _score_segment, clean_word, HIGH_ENERGY_WORDS
from ai.face_tracker import crop_to_vertical, smooth_centers, pan_expression
from ai.zoom_engine import apply_zoom
from ai.caption_renderer import build_ass, render_captions, clean_text
from ai.music_balancer import balance_music, ensure_ambient, music_filter


class HookTests(unittest.TestCase):
    def test_hindi_keyword_matching_keeps_vowel_and_conjunct_marks(self):
        self.assertEqual(clean_word("क्यों?"), "क्यों")
        self.assertIn(clean_word("जरूरी!"), HIGH_ENERGY_WORDS)

    def words(self, duration):
        return [{"word": "Why?" if i % 7 == 0 else "important", "start": i*.5, "end": i*.5+.4, "prob": .95}
                for i in range(int(duration*2))]

    def test_long_source_has_three_distinct_hooks_and_skips_intro(self):
        clips = extract_hooks(self.words(180), total_duration=180)
        self.assertEqual(len(clips), 3)
        self.assertTrue(all(18 <= c.start < c.end <= 180 and 15 <= c.duration <= 60 for c in clips))
        chronological = sorted(clips, key=lambda c: c.start)
        self.assertTrue(all(a.end <= b.start for a, b in zip(chronological, chronological[1:])))

    def test_maximizes_count_even_when_one_long_window_scores_well(self):
        for duration, expected in [(14, 1), (20, 1), (30, 2), (45, 3), (60, 3)]:
            with self.subTest(duration=duration):
                self.assertEqual(len(extract_hooks(self.words(duration), duration)), expected)

    def test_questions_and_insights_beat_welcome_intro(self):
        def score(text):
            return _score_segment([{"word": t} for t in text.split()], 15)
        self.assertGreater(score("Why? This secret matters because risk is important."), score("Welcome my name is John in this video introduction"))

    def test_no_speech_is_an_explicit_error(self):
        with self.assertRaisesRegex(ValueError, "No usable speech"):
            extract_hooks([], 100)

    def test_standalone_sentence_boundaries_beat_mid_sentence_fragments(self):
        words = []
        for block in range(3):
            for i in range(40):
                words.append({"word": "Why?" if i == 0 else "important." if i == 39 else "insight",
                              "start": block*21+i*.5, "end": block*21+i*.5+.4})
        clips = extract_hooks(words, total_duration=63)
        self.assertEqual(len(clips), 3)
        self.assertTrue(all(c.start in (0, .5, 21, 21.5, 42, 42.5) for c in clips))

    def test_caption_unicode_and_tag_safety(self):
        self.assertEqual(clean_text("  कैसे\n  ho?\x00 "), "कैसे ho?")
        ass = build_ass([{"word": "कैसे", "start": 10, "end": 10.4},
                         {"word": "{\\pos(0,0)}", "start": 10.4, "end": 11}], 10, 2)
        self.assertEqual(ass.count("Dialogue:"), 2)
        self.assertIn("कैसे", ass)
        self.assertNotIn(r"{\pos(0,0)}", ass)
        self.assertIn(r"\c&H00D9FF&", ass)

    def test_face_pan_is_smooth_and_time_dependent(self):
        samples = smooth_centers([(0, 100), (.5, 900), (1, 100)], 1000)
        self.assertLessEqual(abs(samples[1][1]-samples[0][1]), 125)
        expression = pan_expression(samples, 1000, 300)
        self.assertIn("gte(t,", expression)
        self.assertIn("(t-", expression)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is required for media integration tests")
class NativeMediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        cls.source = cls.root / "chart25.mp4"
        run_ffmpeg(["-f", "lavfi", "-i", "color=c=blue:s=640x360:r=25:d=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=2",
                    "-vf", "drawbox=x=0:y=0:w=30:h=ih:color=red:t=fill,drawbox=x=610:y=0:w=30:h=ih:color=yellow:t=fill",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", "-shortest", str(cls.source)])

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def test_source_validation_reads_packets_and_rejects_truncated_payload(self):
        self.assertAlmostEqual(validate_source(self.source)["duration"], 2, delta=.1)
        truncated = self.root / "incomplete.crdownload.mp4"
        content = self.source.read_bytes()
        truncated.write_bytes(content[:int(len(content)*.6)])
        with self.assertRaises(MediaValidationError):
            validate_source(truncated)

    def test_zero_audio_and_garbage_are_rejected(self):
        no_audio = self.root / "silent.mp4"
        run_ffmpeg(["-i", str(self.source), "-an", "-c:v", "copy", str(no_audio)])
        with self.assertRaises(MediaValidationError):
            validate_source(no_audio)
        garbage = self.root / "garbage.mp4"
        garbage.write_bytes(b"not a video")
        with self.assertRaises(MediaValidationError):
            validate_source(garbage)

    def test_25fps_zoom_preserves_time_instead_of_speeding_video(self):
        output = self.root / "zoomed.mp4"
        apply_zoom(self.source, output, [{"word": "secret", "start": 0, "end": .5}], 0)
        info = assert_av_sync(output, expected_duration=2)
        self.assertLessEqual(abs(info["duration"]-info["audio_duration"]), .15)

    def test_chart_fit_keeps_both_edges_and_subsequent_stages_are_synced(self):
        cropped = self.root / "chart-fit.mp4"
        layout = {}
        with patch("ai.face_tracker.detect_faces", return_value=(640, 360, [])):
            crop_to_vertical(self.source, cropped, .2, 1.4, layout_info=layout)
        self.assertEqual(layout["layout"], "full_fit")
        zoomed = self.root / "chart-zoom.mp4"
        apply_zoom(cropped, zoomed, [{"word": "secret", "start": .2, "end": .6}], .2, preserve_edges=True)
        pixels = subprocess.run(["ffmpeg", "-v", "error", "-i", str(zoomed), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        def pixel(x, y):
            offset = (y*1080+x)*3
            return tuple(pixels[offset:offset+3])
        left, right = pixel(8, 960), pixel(1070, 960)
        self.assertGreater(left[0], 180); self.assertLess(left[1], 70)
        self.assertGreater(right[0], 180); self.assertGreater(right[1], 180)
        captioned = self.root / "captioned.mp4"
        render_captions(zoomed, captioned, [{"word": "कैसे", "start": .2, "end": .6},
                                          {"word": "secret?", "start": .6, "end": 1.2}], .2)
        final = self.root / "mixed.mp4"
        balance_music(captioned, final, ensure_ambient(self.root / "music"))
        self.assertEqual(assert_av_sync(final, expected_duration=1.2)["width"], 1080)
        self.assertIn("sidechaincompress", music_filter())

    def test_critical_ffmpeg_failure_never_copies_source(self):
        with patch("ai.zoom_engine.subprocess.run") as run:
            run.return_value.returncode = 1
            run.return_value.stderr = "injected encoder failure"
            with self.assertRaisesRegex(RuntimeError, "injected encoder failure"):
                apply_zoom(self.source, self.root / "failed.mp4", [], 0)

    def test_native_face_follow_pan_expression_renders_in_sync(self):
        output = self.root / "follow.mp4"
        layout = {}
        with patch("ai.face_tracker.detect_faces", return_value=(640, 360, [(0, 180), (.5, 450), (1, 250)])):
            crop_to_vertical(self.source, output, .2, 1.4, layout_info=layout)
        self.assertEqual(layout["layout"], "face_follow")
        self.assertEqual(assert_av_sync(output, expected_duration=1.2)["width"], 1080)

    def test_music_actually_ducks_during_speech_and_recovers_in_pauses(self):
        import numpy as np
        source = self.root / "speech-bursts.mp4"
        music = self.root / "steady-music.wav"
        output = self.root / "ducked.mp4"
        run_ffmpeg(["-f", "lavfi", "-i", "color=s=320x180:r=25:d=6", "-f", "lavfi", "-i",
                    "aevalsrc=if(between(t\\,1\\,3)\\,0.3*sin(2*PI*1000*t)\\,0):s=44100:d=6",
                    "-c:v", "libx264", "-c:a", "aac", "-shortest", str(source)])
        run_ffmpeg(["-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100:duration=6", str(music)])
        balance_music(source, output, music)
        def music_band(start):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-i", str(output),
                "-t", "0.4", "-vn", "-ac", "1", "-ar", "44100", "-f", "f32le", "-"], capture_output=True, check=True).stdout
            samples = np.frombuffer(raw, dtype="<f4")
            carrier = np.exp(-2j*np.pi*220*np.arange(len(samples))/44100)
            return abs(np.mean(samples*carrier))
        self.assertLess(music_band(2), music_band(4.5) * .7)
