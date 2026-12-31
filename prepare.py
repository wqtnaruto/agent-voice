"""首次安装时联网取公开资源。生成时只读本机文件。"""
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile

from voice import ROOT, RUNTIME

CODE = "d7c2210da8c013e81a94bfc7b811a477c99fd506"
MODELS = "8f8857563c040d542de108a2c18b0425abd6c9c5"
UVR = "e6d0c1a17da07c33557852f9dfa2bd44cc75737d"
ENGINE = RUNTIME / "engine"


def checksum(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def download(name: str, digest: str) -> None:
    path = RUNTIME / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and checksum(path) == digest:
        return
    urls = {
        "upstream.zip": f"https://codeload.github.com/RVC-Boss/GPT-SoVITS/zip/{CODE}",
        "base.pt": f"https://openaipublic.azureedge.net/main/whisper/models/{digest}/base.pt",
        "g2pw.zip": "https://www.modelscope.cn/models/kamiorinn/g2pw/resolve/master/G2PWModel_1.1.zip",
        "lid.176.bin": "https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.bin",
    }
    if name.startswith("models/"):
        url = f"https://huggingface.co/lj1995/GPT-SoVITS/resolve/{MODELS}/{name[7:]}?download=true"
    elif name == "cleanup/dpdfnet2_48khz_hr.onnx":
        url = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/speech-enhancement-models/{path.name}"
    elif name.startswith("cleanup/"):
        url = f"https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/{UVR}/uvr5_weights/{name[8:]}?download=true"
    elif name.startswith("nltk_data/"):
        url = f"https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/{name[10:]}"
    else:
        url = urls[name]
    cached = Path.home() / ".cache/whisper/base.pt"
    if name == "base.pt" and cached.is_file() and checksum(cached) == digest:
        shutil.copyfile(cached, path)
        return
    print(f"下载 {name}", flush=True)
    part = path.with_name(path.name + ".part")
    subprocess.run(["curl", "-fLsS", "--retry", "5", "--retry-all-errors", "--retry-delay", "2",
                    "--continue-at", "-", "-o", str(part), url], check=True)
    if checksum(part) != digest:
        raise ValueError(f"{name} 校验失败，请核对来源和文件内容。")
    part.replace(path)


def prepare_code() -> None:
    if not ENGINE.exists():
        with ZipFile(RUNTIME / "upstream.zip") as archive:
            archive.extractall(RUNTIME)
        (RUNTIME / f"GPT-SoVITS-{CODE}").rename(ENGINE)
    # 上游的音频读取模块在导入时顺带加载界面和训练依赖。把这些依赖移到各自使用处。
    helpers = ENGINE / "tools/my_utils.py"
    content = helpers.read_text(encoding="utf-8")
    if "\nimport gradio as gr\n" in content:
        content = content.replace("\nimport gradio as gr\n", "\n").replace("\nimport pandas as pd\n", "\n")
        content = re.sub(r"(?m)^def check_for_existance\(.*:$", r"\g<0>\n    import gradio as gr", content)
        content = re.sub(r"(?m)^def check_details\(.*:$", r"\g<0>\n    import gradio as gr\n    import pandas as pd", content)
        helpers.write_text(content, encoding="utf-8")
    dereverb = ENGINE / "tools/uvr5/uvr5_weights/onnx_dereverb_By_FoxJoy"
    dereverb.parent.mkdir(exist_ok=True)
    if not dereverb.is_symlink():
        dereverb.symlink_to("../../../../cleanup/onnx_dereverb_By_FoxJoy")
    pretrained = ENGINE / "GPT_SoVITS/pretrained_models"
    for model in ("chinese-hubert-base", "chinese-roberta-wwm-ext-large", "s1v3.ckpt", "sv", "v2Pro"):
        link = pretrained / model
        if not link.is_symlink():
            link.symlink_to(Path("../../../models") / model)
    lid = pretrained / "fast_langdetect/lid.176.bin"
    lid.parent.mkdir(exist_ok=True)
    if not lid.is_symlink():
        lid.symlink_to("../../../../lid.176.bin")


def dictionaries() -> None:
    text_dir = ENGINE / "GPT_SoVITS/text"
    if not (text_dir / "G2PWModel").exists():
        with ZipFile(RUNTIME / "g2pw.zip") as archive:
            archive.extractall(text_dir)
        (text_dir / "G2PWModel_1.1").rename(text_dir / "G2PWModel")
    for file in (RUNTIME / "nltk_data").glob("*/*.zip"):
        if not file.with_suffix("").exists():
            with ZipFile(file) as archive:
                archive.extractall(file.parent)


if __name__ == "__main__":
    for name, digest in json.loads((ROOT / "checksums.json").read_text()).items():
        download(name, digest)
    prepare_code()
    dictionaries()
    print("配音引擎、录音清理模型、转写模型和词典已安装。")
