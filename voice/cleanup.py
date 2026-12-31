"""按原始声道处理录音，最后才转换为配音引擎的单声道格式。"""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.signal import butter, resample_poly, sosfiltfilt

from . import RUNTIME
from .audio import RATE, check_audio, ffmpeg, level

UVR_RATE = 44100
WEIGHTS = RUNTIME / "cleanup"
Samples = NDArray[np.float32]


def decode(path: Path) -> Samples:
    if not path.is_file():
        raise ValueError(f"找不到录音文件 {path}")
    data = ffmpeg("-protocol_whitelist", "file,pipe", "-i", str(path.resolve()),
                  "-vn", "-ar", str(UVR_RATE), "-ac", "2", "-f", "f32le", "-")
    audio = np.frombuffer(data, dtype="<f4").reshape(-1, 2)
    if len(audio) < 3 * UVR_RATE:
        raise ValueError("请提供至少 3 秒的单人录音。")
    if not np.isfinite(audio).all() or np.max(np.abs(audio)) < 0.00065:
        raise ValueError("没有检测到有效声音，请检查原始录音。")
    return audio


def dereverb(stereo: Samples) -> Samples:
    from mdxnet import MDXNetDereverb

    reflection = MDXNetDereverb(15).pred.demix(stereo.T)[0].T
    return np.asarray(stereo - reflection, dtype=np.float32)


def deecho(audio: Samples, stereo: bool) -> Samples:
    import soundfile as sf
    from vr import AudioPreDeEcho

    weights = WEIGHTS / ("VR-DeEchoNormal.pth" if stereo else "VR-DeEchoDeReverb.pth")
    model = AudioPreDeEcho(10, str(weights), "cpu", False)
    with TemporaryDirectory() as folder:
        source = Path(folder) / "source.wav"
        # 多频段重建会舍去不足一帧的尾部，补在录音末尾再切回原长。
        sf.write(source, np.pad(audio, ((0, UVR_RATE // 4), (0, 0))), UVR_RATE, subtype="FLOAT")
        # 上游 DeEcho 把清理后的人声写入 ins_root，另一轨是被去掉的声音。
        model._path_audio_(str(source), ins_root=folder, format="wav")
        cleaned, rate = sf.read(Path(folder) / "vocal_source.wav_10.wav", dtype="float32")
        if rate != UVR_RATE or len(cleaned) < len(audio):
            raise ValueError("去回声后的录音不完整，请核对模型版本。")
        return np.asarray(cleaned[:len(audio)], dtype=np.float32)


def mono(audio: Samples) -> Samples:
    left, right = audio.T
    # 双麦克风近距离录音可能有不到半毫秒的时差。先对齐再合并，避免抵消高频。
    margin = UVR_RATE // 2000
    corr = np.correlate(right, left[margin:-margin], "valid")
    lag = int(np.argmax(corr)) - margin
    if lag > 0:
        right = np.pad(right[lag:], (0, lag))
    elif lag < 0:
        left = np.pad(left[-lag:], (0, -lag))
    return np.asarray((left + right) * 0.5, dtype=np.float32)


def denoise(audio: Samples) -> Samples:
    import sherpa_onnx as sherpa

    cfg = sherpa.OfflineSpeechDenoiserModelConfig()
    cfg.dpdfnet.model = str(WEIGHTS / "dpdfnet2_48khz_hr.onnx")
    model = sherpa.OfflineSpeechDenoiser(sherpa.OfflineSpeechDenoiserConfig(model=cfg))
    signal = resample_poly(audio, 160, 147)
    signal *= 0.8 / max(float(np.max(np.abs(signal))), 1e-6)
    result = model.run(np.pad(signal, (0, 4800)), 48000)
    return np.asarray(result.samples[:len(signal)], dtype=np.float32)


def soften_tails(audio: Samples) -> Samples:
    # 用 10 毫秒的平均能量估算音量，向前看一小段，保留下一句的起音。
    window = RATE // 100
    envelope = np.sqrt(uniform_filter1d(audio.astype(float) ** 2, window).clip(0))
    threshold = max(1e-6, float(np.percentile(envelope[::window // 2], 95)) * 0.08)
    nearby = maximum_filter1d(envelope, 2 * window, origin=-3 * window // 4)
    gain = uniform_filter1d(np.minimum(nearby / threshold, 1) ** 1.8, window)
    return np.asarray(audio * gain, dtype=np.float32)


def enhance(audio: Samples) -> bytes:
    stereo = not np.array_equal(audio[:, 0], audio[:, 1])
    filtered = sosfiltfilt(butter(3, 85, "highpass", fs=UVR_RATE, output="sos"), audio, axis=0)
    signal = np.asarray(filtered * (0.45 / max(float(np.max(np.abs(filtered))), 1e-6)), dtype=np.float32)
    processed = deecho(dereverb(signal) if stereo else signal, stereo)
    # 留少量原声，减轻连续分离对轻声和尾音的损伤。
    mix = 0.85 * processed + 0.15 * signal
    aligned = mono(mix) if stereo else mix[:, 0]
    filtered = sosfiltfilt(butter(3, 105, "highpass", fs=UVR_RATE, output="sos"), aligned)
    clean = denoise(np.asarray(filtered, dtype=np.float32))
    n = round(len(audio) * RATE / UVR_RATE)
    resampled = resample_poly(clean, 2, 3)[:n]
    if len(resampled) != n or not np.isfinite(resampled).all():
        raise ValueError("降噪后的录音不完整，请检查原录音和模型。")
    raw = np.clip(np.rint(soften_tails(resampled) * 32768), -32768, 32767).astype("<i2").tobytes()
    check_audio(raw)
    return bytes(raw)


def clean_recording(audio: Samples) -> bytes:
    import torch

    os.environ["NUMBA_CACHE_DIR"] = str(RUNTIME / "numba")
    torch.set_num_threads(4)
    sys.path.insert(0, str(RUNTIME / "engine/tools/uvr5"))
    try:
        return enhance(audio)
    finally:
        sys.path.pop(0)


def split_recording(raw: bytes) -> list[tuple[bytes, int]]:
    """停顿中点作为分界，所有采样恰好使用一次。第一项为带逐字稿的主参考。"""
    samples = np.frombuffer(raw, dtype="<i2")
    if len(samples) < 3 * RATE:
        raise ValueError("请提供至少 3 秒的单人录音。")
    if len(samples) <= 10 * RATE:
        return [(level(raw), 0)]

    frame = RATE // 50
    frames = np.pad(samples, (0, -len(samples) % frame)).reshape(-1, frame)
    power = np.mean(frames.astype(float) ** 2, axis=1)
    active = np.flatnonzero(power > max(32**2, np.percentile(power, 95) * 0.001))
    gaps = np.flatnonzero(np.diff(active) > 6)
    cuts = [0] + [int(active[i] + 1 + active[i+1]) * frame // 2 for i in gaps] + [len(samples)]

    # 全局选择接近六秒的分段，避免最后剩下一小截单独参与音色平均。
    cost = {0: 0.0}
    prev: dict[int, int] = {}
    for i, end in enumerate(cuts[1:], 1):
        for j in range(i - 1, -1, -1):
            start = cuts[j]
            seconds = (end - start) / RATE
            if seconds > 10:
                break
            if seconds < 3 or start not in cost:
                continue
            score = cost[start] + (seconds - 6) ** 2
            if score < cost.get(end, float("inf")):
                cost[end], prev[end] = score, start
    if len(samples) not in prev:
        raise ValueError("找不到合适的停顿，请在完整句子间保留停顿，或提供 3 到 10 秒的单人录音。")

    parts: list[tuple[bytes, int]] = []
    end = len(samples)
    while end:
        start = prev[end]
        parts.append((level(raw[2 * start:2 * end]), start))
        end = start
    parts.reverse()

    def speech_power(part: tuple[bytes, int]) -> float:
        data, offset = part
        return float(np.mean(power[offset // frame:(offset + len(data) // 2) // frame]))

    primary = max(range(len(parts)), key=lambda i: speech_power(parts[i]))
    parts.insert(0, parts.pop(primary))
    return parts


def references(path: Path, has_prompt: bool) -> list[tuple[bytes, int]]:
    audio = decode(path)
    if has_prompt and len(audio) > 10 * UVR_RATE:
        raise ValueError("长录音请省略逐字稿，工具会对主参考自动转写，其余片段也参与音色合成。")
    return split_recording(clean_recording(audio))
