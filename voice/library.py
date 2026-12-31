import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from . import ROOT, RUNTIME
from .audio import RATE, read_wav, write_wav

VOICES = ROOT / "voices"
LANGUAGES = ("zh", "en", "ja")


def identifier(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[\w-]{1,64}", value):
        raise ValueError("音色名和分镜编号限用 1 到 64 个文字、数字、下划线或连字符。")
    return value


def speech(value: object) -> str:
    if not isinstance(value, str) or not any(c.isalnum() for c in value):
        raise ValueError("请填写可以朗读的文字，不能只有空格、符号或表情。")
    return " ".join(value.split())


def transcribe(path: Path, lang: str) -> str:
    import torch
    import whisper

    model_file = RUNTIME / "base.pt"
    if not model_file.exists():
        raise ValueError("缺少本地转写模型，请运行 setup.sh 或提供录音的逐字稿。")
    torch.set_num_threads(4)
    model = whisper.load_model(str(model_file), device="cpu")
    result = model.transcribe(str(path), language=lang, fp16=False, temperature=0,
                              verbose=None, condition_on_previous_text=False)
    if not result["text"].strip():
        raise ValueError("没能识别出人声，请换一段清晰的独白或提供逐字稿。")
    return str(result["text"])


@dataclass(frozen=True)
class Voice:
    name: str
    prompt_lang: str
    prompt_text: str
    ref_audio_path: str = "reference.wav"
    aux_ref_audio_paths: tuple[str, ...] = ()

    @property
    def auxiliaries(self) -> tuple[Path, ...]:
        return tuple(self.reference.parent / file for file in self.aux_ref_audio_paths)

    @property
    def reference(self) -> Path:
        return VOICES / self.name / self.ref_audio_path


def register(name: str, audio: Path, lang: str, prompt: str | None) -> dict[str, object]:
    folder = VOICES / identifier(name)
    if folder.exists():
        raise ValueError(f"音色 {name} 已存在，请用另一个名字保存这段录音。")
    if lang not in LANGUAGES:
        raise ValueError("录音语言请选择 zh、en 或 ja。")
    from .cleanup import references
    parts = references(audio, prompt is not None)
    raw, start = parts[0]
    extras = tuple(f"aux-{i}.wav" for i in range(1, len(parts)))
    VOICES.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=VOICES, prefix=".") as temp:
        stage = Path(temp)
        wav = stage / "reference.wav"
        write_wav(wav, raw)
        text = speech(transcribe(wav, lang) if prompt is None else prompt)
        for filename, (data, _) in zip(extras, parts[1:]):
            write_wav(stage / filename, data)
        profile = Voice(name, lang, text, aux_ref_audio_paths=extras)
        config = asdict(profile)
        (stage / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        stage.rename(folder)
    return {"name": name, "lang": lang, "prompt_text": text, "transcribed": prompt is None,
            "reference_count": len(parts), "total_ms": round(sum(len(data) for data, _ in parts) * 500 / RATE),
            "start_ms": round(start * 1000 / RATE), "duration_ms": round(len(raw) * 500 / RATE)}


def load(name: str) -> Voice:
    path = VOICES / identifier(name) / "config.json"
    if not path.is_file():
        raise ValueError(f"没有找到音色 {name}，请先提供本人或已获授权的录音并注册。")
    config = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(config, dict) or config.get("name") != name or
            config.get("prompt_lang") not in LANGUAGES or config.get("ref_audio_path") != "reference.wav"):
        raise ValueError(f"请核对音色配置 {path}")
    extras = config.get("aux_ref_audio_paths", [])
    if not isinstance(extras, list) or extras != [f"aux-{i+1}.wav" for i in range(len(extras))]:
        raise ValueError(f"请核对音色 {name} 的辅助录音列表。")
    voice = Voice(name, config["prompt_lang"], speech(config.get("prompt_text")), aux_ref_audio_paths=tuple(extras))
    for wav in voice.auxiliaries:
        if not wav.is_file():
            raise ValueError(f"音色 {name} 缺少辅助录音 {wav.name}，请恢复该文件。")
        read_wav(wav)
    raw = read_wav(voice.reference)
    if not 3 * RATE <= len(raw) // 2 <= 10 * RATE:
        raise ValueError("参考录音长度需要在 3 到 10 秒之间。")
    return voice


def voices() -> list[str]:
    return sorted(p.parent.name for p in VOICES.glob("*/config.json")
                  if (p.parent / "reference.wav").is_file() and not p.parent.name.startswith("."))
