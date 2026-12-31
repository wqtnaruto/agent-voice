"""用本机 FFmpeg 解码，以单声道 PCM 的实际采样数计时。"""
import json
import math
import shutil
import subprocess
import wave
from array import array
from pathlib import Path

RATE = 32000
TARGET_LUFS = -18
MAX_TP = -1.5


def ffmpeg(*args: str, data: bytes | None = None, measure: bool = False) -> bytes:
    if not shutil.which("ffmpeg"):
        raise ValueError("找不到 FFmpeg，请先在本机安装。")
    proc = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info" if measure else "error", *args],
        input=data, capture_output=True,
    )
    if proc.returncode:
        raise ValueError("音频处理失败，请检查录音能否正常播放。" + proc.stderr.decode(errors="replace")[-400:])
    return proc.stderr if measure else proc.stdout


def check_audio(raw: bytes) -> None:
    if not raw or len(raw) % 2 or max(map(abs, array("h", raw))) < 32:
        raise ValueError("没有检测到有效声音，请检查录音音量、参考文字或配音文案。")


def level(raw: bytes) -> bytes:
    # 只调整整段增益，不压缩重音，也不改变采样数。
    check_audio(raw)
    fmt = ["-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-"]
    stats = ffmpeg(*fmt, "-af", "loudnorm=print_format=json", "-f", "null", "-",
                   data=raw, measure=True)
    info = json.loads(stats[stats.rindex(b"{"):stats.rindex(b"}") + 1])
    loudness, peak = float(info["input_i"]), float(info["input_tp"])
    if not math.isfinite(peak):
        raise ValueError("合成结果没有有效声音，请核对文案。")
    gain = min(TARGET_LUFS - loudness, MAX_TP - peak) if math.isfinite(loudness) else min(0, MAX_TP - peak)
    return ffmpeg(*fmt, "-af", f"volume={gain:.3f}dB", "-f", "s16le", "-", data=raw)


def write_wav(path: Path, raw: bytes) -> None:
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(raw)


def read_wav(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wav:
        data = wav.readframes(wav.getnframes())
        if wav.getparams()[:3] != (1, 2, RATE) or len(data) != 2 * wav.getnframes():
            raise ValueError(f"音频格式不正确或内容不完整，请检查 {path}")
    check_audio(data)
    return data
