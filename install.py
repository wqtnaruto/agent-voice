"""安装共享引擎。只在完成合成测试后向当前助手注册技能。"""
import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

SOURCE = Path(__file__).resolve().parent


def copy_program(base: Path) -> None:
    import imageio_ffmpeg

    (base / "voice").mkdir(exist_ok=True)
    for item in ("LICENSE", "cli.py", "install.py", "prepare.py", "checksums.json"):
        shutil.copyfile(SOURCE / item, base / item)
    for path in (SOURCE / "voice").glob("*.py"):
        shutil.copyfile(path, base / "voice" / path.name)
    for name in ("voice-register", "voice-generate"):
        # GitHub 的 ZIP 解压后可能没有执行位，符号链接也可能成为文本文件。
        subprocess.run(["/usr/bin/install", "-m", "755", SOURCE / "bin/voice-register", base / "bin" / name],
                       check=True)
    ffmpeg = base / "bin/ffmpeg"
    executable = Path(imageio_ffmpeg.get_ffmpeg_exe()).resolve()
    if not executable.is_file():
        raise ValueError("未找到本地 FFmpeg，请检查安装包。")
    if ffmpeg.resolve() != executable:
        link = base / "bin/ffmpeg.next"
        link.symlink_to(executable)
        link.replace(ffmpeg)


def verify(base: Path) -> None:
    from voice import library
    from voice.audio import read_wav
    from voice.engine import Synthesizer
    from voice.storyboard import single

    with TemporaryDirectory(dir=base) as folder:
        temp = Path(folder)
        # 只在自检进程的临时音色库里使用系统朗读声。
        library.VOICES = temp / "voices"
        text = "The rain has stopped. Let us go for a short walk outside today."
        source = temp / "sample.aiff"
        subprocess.run(["/usr/bin/say", "-v", "Samantha", "-o", source, text], check=True)
        library.register("demo", source, "en", text)
        output = temp / "check.wav"
        single(Synthesizer(library.load("demo"), "en"), "Hello, the sun is out.", output)
        read_wav(output)


def install(base: Path, target: Path) -> None:
    copy_program(base)
    subprocess.run([sys.executable, base / "prepare.py"], check=True)
    print("正在使用系统朗读声测试注册和配音。首次运行需要加载模型。", flush=True)
    subprocess.run([sys.executable, base / "install.py", "--verify", base], check=True)
    result = subprocess.check_output([base / "bin/voice-register", "--list"], text=True)
    voices = json.loads(result)["voices"]
    target.mkdir(parents=True, exist_ok=True)
    if SOURCE != target.resolve():
        for item in ("SKILL.md", "LICENSE"):
            shutil.copyfile(SOURCE / item, target / item)
    print(f"配音测试通过，已安装到 {target}。音色数量 {len(voices)}。")


if __name__ == "__main__":
    if sys.argv[1] == "--verify":
        verify(Path(sys.argv[2]))
    else:
        install(Path(sys.argv[1]), Path(sys.argv[2]))
