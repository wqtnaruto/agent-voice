import json
import wave
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .audio import RATE, read_wav, write_wav
from .engine import Synthesizer
from .library import identifier, speech


def scenes(path: Path) -> list[tuple[str, str]]:
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("分镜文件应为非空列表，每项需要 id 和 text。")
    result = []
    seen: set[str] = set()
    for n, row in enumerate(rows, 1):
        try:
            if not isinstance(row, dict) or row.keys() != {"id", "text"}:
                raise ValueError("每个分镜只填写 id 和 text。")
            key = identifier(row["id"])
            if key.casefold() in seen:
                raise ValueError(f"分镜编号 {key} 重复，请换一个编号。")
            seen.add(key.casefold())
            result.append((key, speech(row["text"])))
        except ValueError as exc:
            raise ValueError(f"第 {n} 个分镜有误。{exc}") from exc
    return result


def stamp(ms: int) -> str:
    seconds, frac = divmod(ms, 1000)
    minutes, sec = divmod(seconds, 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours:02}:{minute:02}:{sec:02},{frac:03}"


def single(engine: Synthesizer, text: str, output: Path) -> dict[str, object]:
    text = speech(text)
    if output.suffix.lower() != ".wav":
        raise ValueError("单段配音的输出文件请使用 .wav 后缀。")
    if output.exists():
        raise ValueError("目标文件已存在，请给新配音换一个文件名。")
    raw = engine.render(text)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "audio.wav"
        write_wav(stage, raw)
        stage.rename(output)
    return {"audio": str(output.resolve()), "duration_ms": round(len(raw) * 500 / RATE)}


def batch(engine: Synthesizer, source: Path, folder: Path) -> dict[str, object]:
    items = scenes(source)
    folder = folder.resolve()
    clips = folder / "clips"
    timeline = folder / "timeline.json"
    if folder.exists() and any(folder.iterdir()):
        previous = json.loads(timeline.read_text(encoding="utf-8")) if timeline.is_file() else None
        if not isinstance(previous, dict) or previous.get("format") != "voice-v1":
            raise ValueError("请为分镜配音指定空目录，或使用上次生成配音的目录。")
    signature = engine.fingerprint()
    folder.mkdir(parents=True, exist_ok=True)
    rows, subtitles = [], []
    samples = 0
    reused = 0
    with TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp)
        with wave.open(str(stage / "narration.wav"), "wb") as track:
            track.setparams((1, 2, RATE, 0, "NONE", ""))
            for n, (key, text) in enumerate(items, 1):
                digest = sha256((signature + text).encode()).hexdigest()[:16]
                name = f"{key}-{digest}.wav"
                try:
                    if (clips / name).is_file():
                        raw = read_wav(clips / name)
                        reused += 1
                    else:
                        raw = engine.render(text)
                        write_wav(stage / name, raw)
                except Exception as exc:
                    raise ValueError(f"分镜 {key} 配音失败。{exc}") from exc
                track.writeframesraw(raw)
                start = round(samples * 1000 / RATE)
                samples += len(raw) // 2
                end = round(samples * 1000 / RATE)
                rows.append({"id": key, "text": text, "audio": f"clips/{name}",
                             "start_ms": start, "end_ms": end, "duration_ms": end - start})
                subtitles.append(f"{n}\n{stamp(start)} --> {stamp(end)}\n{text}\n\n")
        manifest = {"format": "voice-v1", "voice": engine.voice.name, "lang": engine.lang,
                    "audio": "narration.wav", "subtitles": "narration.srt",
                    "duration_ms": round(samples * 1000 / RATE), "scenes": rows}
        (stage / "narration.srt").write_text("".join(subtitles), encoding="utf-8")
        (stage / timeline.name).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        clips.mkdir(exist_ok=True)
        for clip in stage.glob("*-*.wav"):
            clip.replace(clips / clip.name)
        for filename in ("narration.wav", "narration.srt", timeline.name):
            (stage / filename).replace(folder / filename)
    return {"timeline": str(timeline), "audio": str(folder / "narration.wav"),
            "subtitles": str(folder / "narration.srt"), "duration_ms": manifest["duration_ms"],
            "generated": len(items) - reused, "reused": reused}
