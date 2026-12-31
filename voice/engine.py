import os
import re
import sys
from contextlib import redirect_stdout
from dataclasses import asdict
from hashlib import sha256
from typing import Any

from . import RUNTIME
from .audio import MAX_TP, RATE, TARGET_LUFS, level
from .library import Voice

VERSION = "v2ProPlus"
ENGINE = RUNTIME / "engine"
OPTIONS = {"text_split_method": "cut2", "fragment_interval": 0.2, "seed": 42, "batch_size": 1}


def language(lang: str, text: str) -> str:
    if lang in ("zh", "ja") and not re.search("[a-zA-Z]", text):
        return "all_" + lang
    return lang


class Synthesizer:
    def __init__(self, voice: Voice, lang: str) -> None:
        self.voice = voice
        self.lang = lang
        self._pipeline: Any = None

    def _load(self) -> Any:
        if not (ENGINE / "GPT_SoVITS" / "TTS_infer_pack" / "TTS.py").is_file():
            raise ValueError("还没有安装配音引擎，请先运行 setup.sh。")
        # 这些词典缺失时，上游依赖会尝试在线下载。只允许在安装阶段获取。
        for resource in (ENGINE / "GPT_SoVITS/text/G2PWModel/g2pW.onnx",
                         ENGINE / "GPT_SoVITS/pretrained_models/fast_langdetect/lid.176.bin",
                         RUNTIME / "nltk_data/corpora/cmudict", RUNTIME / "nltk_data/taggers/averaged_perceptron_tagger",
                         RUNTIME / "nltk_data/taggers/averaged_perceptron_tagger_eng"):
            if not resource.exists():
                raise ValueError(f"缺少本地词典 {resource.name}，请运行 setup.sh。")
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", NLTK_DATA=str(RUNTIME / "nltk_data"),
                          TOKENIZERS_PARALLELISM="false", MPLCONFIGDIR=str(RUNTIME / "matplotlib"),
                          NUMBA_CACHE_DIR=str(RUNTIME / "numba"), language="zh_CN")
        sys.path[:0] = [str(ENGINE / "GPT_SoVITS"), str(ENGINE)]
        import torch
        torch.set_num_threads(4)
        from TTS_infer_pack.TTS import TTS, TTS_Config

        config = TTS_Config({"custom": TTS_Config.default_configs[VERSION].copy()})
        # 上游切换权重时会写回配置，独立任务无需修改安装目录。
        config.configs_path = os.devnull
        return TTS(config)

    def render(self, text: str) -> bytes:
        # 上游按当前目录寻找模型和词典。对外路径始终相对于调用者。
        params = {"text": text, "text_lang": language(self.lang, text),
                  "prompt_text": self.voice.prompt_text,
                  "prompt_lang": language(self.voice.prompt_lang, self.voice.prompt_text),
                  "ref_audio_path": str(self.voice.reference),
                  "aux_ref_audio_paths": [str(p) for p in self.voice.auxiliaries], **OPTIONS}
        current = os.getcwd()
        try:
            if not ENGINE.is_dir():
                raise ValueError("缺少本地配音引擎，请运行 setup.sh。")
            os.chdir(ENGINE)
            # 上游会打印完整参考文稿和每句台词，不把这些内容写进调用日志。
            with open(os.devnull, "w") as quiet, redirect_stdout(quiet):
                if self._pipeline is None:
                    self._pipeline = self._load()
                # 上游发生异常时可能先返回静音，再抛出错误，须读取到结束。
                (rate, samples), = self._pipeline.run(params)
        finally:
            os.chdir(current)
        if rate != RATE or samples.ndim != 1 or samples.dtype.name != "int16":
            raise ValueError("引擎未生成有效的单声道配音，请检查参考音色和文案。")
        return level(samples.tobytes())

    def fingerprint(self) -> str:
        values = (asdict(self.voice), self.lang, VERSION, OPTIONS, RATE, TARGET_LUFS, MAX_TP)
        digest = sha256(repr(values).encode())
        for path in (self.voice.reference, *self.voice.auxiliaries):
            digest.update(path.read_bytes())
        return digest.hexdigest()
