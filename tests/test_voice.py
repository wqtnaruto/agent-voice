import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from scipy.signal import resample_poly

from cli import main
from voice import cleanup, library
from voice.audio import RATE, ffmpeg, level, read_wav, write_wav
from voice.engine import Synthesizer
from voice.storyboard import batch, scenes, single, stamp


def sound(count: int = RATE * 4) -> bytes:
    return (b"\x00\x08" * 40 + b"\x00\xf8" * 40) * (count // 80) + b"\x00\x08" * (count % 80)


class VoiceTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        mock = patch.object(library, "VOICES", self.root / "音色库")
        mock.start()
        self.addCleanup(mock.stop)
        clean = patch.object(cleanup, "clean_recording", side_effect=lambda a: sound(round(len(a) * RATE / cleanup.UVR_RATE)))
        self.clean = clean.start()
        self.addCleanup(clean.stop)
        self.file = self.root / "测试 录音.wav"
        write_wav(self.file, sound())
        self.source = self.root / "分镜.json"
        self.folder = self.root / "配音"

    def engine(self) -> Synthesizer:
        library.register("示例", self.file, "zh", "你好，今天我们来做一个测试。")
        return Synthesizer(library.load("示例"), "zh")

    def test_register_mp3_once(self) -> None:
        mp3 = self.file.with_suffix(".mp3")
        ffmpeg("-i", str(self.file), str(mp3))
        before = mp3.read_bytes()
        args = ["--name", "旁白", "--audio", str(mp3)]
        with patch("voice.library.transcribe", return_value="这是一段测试。") as asr:
            result = main("voice-register", args)
            with self.assertRaisesRegex(ValueError, "已存在"):
                main("voice-register", args)
        asr.assert_called_once()
        self.assertEqual(result["duration_ms"], 4000)
        self.assertEqual(mp3.read_bytes(), before)
        self.assertEqual(library.load("旁白").prompt_text, "这是一段测试。")
        self.assertEqual(main("voice-register", ["--list"]), {"voices": ["旁白"]})

    def test_bad_audio_and_boundaries(self) -> None:
        write_wav(self.file, sound(3 * RATE - 1))
        with self.assertRaisesRegex(ValueError, "至少 3 秒"):
            cleanup.references(self.file, False)
        write_wav(self.file, sound(10 * RATE + 1))
        with self.assertRaisesRegex(ValueError, "逐字稿"):
            cleanup.references(self.file, True)
        self.clean.assert_not_called()
        for count in (3 * RATE, 10 * RATE):
            write_wav(self.file, sound(count))
            (raw, start), = cleanup.references(self.file, True)
            self.assertEqual((len(raw), start), (count * 2, 0))
        write_wav(self.file, bytes(8 * RATE))
        with self.assertRaisesRegex(ValueError, "有效声音"):
            library.register("测试", self.file, "zh", "一段录音")
        self.assertEqual(library.voices(), [])

    def test_cleanup_order_and_channel_preservation(self) -> None:
        stereo_file = self.root / "双声道.wav"
        ffmpeg("-i", str(self.file), "-af", "pan=stereo|c0=c0|c1=0.5*c0", str(stereo_file))
        for path, stereo in ((stereo_file, True), (self.file, False)):
            events: list[str] = []

            def dereverb(a: cleanup.Samples) -> cleanup.Samples:
                self.assertFalse(np.array_equal(a[:, 0], a[:, 1]))
                events.append("去混响")
                return a

            def deecho(a: cleanup.Samples, use_stereo: bool) -> cleanup.Samples:
                self.assertEqual(a.shape[1], 2)
                self.assertEqual(use_stereo, stereo)
                events.append("去回声" if use_stereo else "联合去混响和回声")
                return a

            def denoise(a: cleanup.Samples) -> cleanup.Samples:
                self.assertEqual(a.ndim, 1)
                events.append("降噪")
                return np.asarray(resample_poly(a, 160, 147), dtype=np.float32)

            with patch.object(cleanup, "dereverb", dereverb), patch.object(cleanup, "deecho", deecho), \
                    patch.object(cleanup, "denoise", denoise):
                raw = cleanup.enhance(cleanup.decode(path))
            self.assertEqual(len(raw), 8 * RATE)
            self.assertEqual(events, ["去混响", "去回声", "降噪"] if stereo else ["联合去混响和回声", "降噪"])

    def test_tail_reduction_preserves_next_onset(self) -> None:
        source = np.ones(RATE, dtype=np.float32) * 0.25
        source[8000:16000] = 0.002
        result = cleanup.soften_tails(source)
        self.assertLess(result[12000], 0.0002)
        np.testing.assert_allclose(result[16000:], source[16000:])
        self.assertGreater(result[15800], result[12000])

    def test_alignment_does_not_wrap(self) -> None:
        left = np.zeros(1000, dtype=np.float32)
        left[400] = 1
        right = np.roll(left, 4)
        right[0] = 0.25
        result = cleanup.mono(np.column_stack((left, right)))
        np.testing.assert_array_equal(result, left)

    def test_long_recording_preserves_every_sample_and_transcribes_only_primary(self) -> None:
        raw = sound(4 * RATE) + bytes(4 * RATE) + sound(6 * RATE)
        write_wav(self.file, raw)
        self.clean.side_effect = None
        self.clean.return_value = raw
        with patch("voice.library.transcribe", return_value="第二句。") as transcribe:
            result = library.register("长独白", self.file, "zh", None)
        transcribe.assert_called_once()
        self.assertEqual(transcribe.call_args.args[0].name, "reference.wav")
        self.assertEqual((result["start_ms"], result["duration_ms"]), (5000, 7000))
        self.assertEqual((result["reference_count"], result["total_ms"]), (2, 12000))
        voice = library.load("长独白")
        self.assertEqual(voice.prompt_text, "第二句。")
        self.assertEqual(read_wav(voice.reference), level(raw[10 * RATE:]))
        auxiliary, = voice.auxiliaries
        self.assertEqual(read_wav(auxiliary), level(raw[:10 * RATE]))
        with self.assertRaisesRegex(ValueError, "停顿"):
            cleanup.split_recording(sound(11 * RATE))

    def test_multi_reference_generation_and_cache(self) -> None:
        raw = (sound(5 * RATE) + bytes(RATE)) * 4
        write_wav(self.file, raw)
        self.clean.side_effect = None
        self.clean.return_value = raw
        with patch("voice.library.transcribe", return_value="第一句。"):
            result = library.register("四段", self.file, "zh", None)
        self.assertEqual((result["reference_count"], result["total_ms"]), (4, 22000))
        voice = library.load("四段")
        self.assertEqual(len(voice.auxiliaries), 3)
        engine = Synthesizer(voice, "zh")
        pipeline = Mock()
        pipeline.run.return_value = [(RATE, np.frombuffer(sound(), dtype="<i2"))]
        with patch.object(engine, "_load", return_value=pipeline), patch("voice.engine.ENGINE", self.root):
            engine.render("你好。")
        params = pipeline.run.call_args.args[0]
        self.assertEqual(params["ref_audio_path"], str(voice.reference))
        self.assertEqual(params["aux_ref_audio_paths"], [str(wav) for wav in voice.auxiliaries])
        before = engine.fingerprint()
        write_wav(voice.auxiliaries[-1], sound(5 * RATE))
        self.assertNotEqual(before, engine.fingerprint())
        voice.auxiliaries[0].rename(self.root / "暂存.wav")
        with self.assertRaisesRegex(ValueError, "缺少辅助录音"):
            library.load("四段")

    def test_cleanup_failure_does_not_register(self) -> None:
        self.clean.side_effect = ValueError("录音清理失败")
        with self.assertRaisesRegex(ValueError, "清理失败"):
            library.register("测试", self.file, "zh", "录音")
        self.assertEqual(library.voices(), [])

    def test_bad_text_and_name(self) -> None:
        for s in ("../tim", "a/b", "", "."):
            with self.assertRaises(ValueError):
                library.load(s)
        for text in ("   ", "。。", None):
            with self.assertRaises(ValueError):
                library.speech(text)
        with patch("voice.library.transcribe", return_value=""):
            with self.assertRaises(ValueError):
                library.register("测试", self.file, "en", None)
        self.assertEqual(library.voices(), [])

    def test_level_preserves_samples(self) -> None:
        raw = sound(123456)
        self.assertEqual(len(level(raw)), len(raw))
        with self.assertRaises(ValueError):
            level(bytes(64000))

    def test_single(self) -> None:
        engine = self.engine()
        with patch.object(engine, "render", return_value=sound()):
            path = self.root / "one.wav"
            self.assertEqual(single(engine, "新的一天。", path)["duration_ms"], 4000)
            self.assertEqual(read_wav(path), sound())
            for bad in (path, path.with_suffix(".mp3")):
                with self.assertRaises(ValueError):
                    single(engine, "另一个版本", bad)

    def test_validate_all_rows(self) -> None:
        row = {"id": "A", "text": "hi"}
        bad: object
        for bad in ([], {}, [row, row], [row, {"id": "a", "text": "ok"}], [row, None],
                    [{"id": "../", "text": "hi"}], [dict(row, text="")], [dict(row, speed=1)]):
            self.source.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                scenes(self.source)
        with self.assertRaisesRegex(ValueError, "配对"):
            main("voice-generate", ["--voice", "x", "--input", "a", "--output", "b.wav"])

    def test_timing_reorder_edit_and_failure(self) -> None:
        engine = self.engine()
        rows = [{"id": str(i), "text": f"镜头{i}"} for i in range(8)]
        self.source.write_text(json.dumps(rows))
        raw = sound(32015)
        with patch.object(engine, "render", return_value=raw) as render:
            r = batch(engine, self.source, self.folder)
            self.assertEqual(render.call_count, 8)
            self.assertEqual(r["duration_ms"], 8004)
            self.assertEqual(read_wav(self.folder / "narration.wav"), raw * 8)
            self.assertIn("00:00:08,004", (self.folder / "narration.srt").read_text())
            rows.reverse()
            self.source.write_text(json.dumps(rows))
            self.assertEqual(batch(engine, self.source, self.folder)["reused"], 8)
            rows[0]["text"] = "开场换一句"
            self.source.write_text(json.dumps(rows))
            self.assertEqual(batch(engine, self.source, self.folder)["generated"], 1)
            manifest = self.folder / "timeline.json"
            data = json.loads(manifest.read_text())
            self.assertEqual(data["scenes"][0]["id"], "7")
            self.assertEqual(data["scenes"][-1]["end_ms"], 8004)
            self.assertEqual(data["scenes"][1]["start_ms"], data["scenes"][0]["end_ms"])
            old = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
            write_wav(engine.voice.reference, sound(RATE * 5))
            render.side_effect = [raw, ValueError("测试失败")]
            with self.assertRaisesRegex(ValueError, "分镜 6"):
                batch(engine, self.source, self.folder)
            self.assertEqual(old, {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()})
        self.assertEqual(stamp(3661001), "01:01:01,001")

    def test_unrelated_output_untouched(self) -> None:
        engine = self.engine()
        self.source.write_text('[{"id":"start","text":"日出。"}]')
        self.folder.mkdir()
        user_file = self.folder / "narration.wav"
        user_file.write_bytes(b"original")
        with self.assertRaisesRegex(ValueError, "空目录"):
            batch(engine, self.source, self.folder)
        self.assertEqual(user_file.read_bytes(), b"original")
