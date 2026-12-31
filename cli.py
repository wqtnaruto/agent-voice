import argparse
import json
import os
import sys
from pathlib import Path
from typing import NoReturn

from voice import library
from voice.engine import Synthesizer
from voice.storyboard import batch, single


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ValueError(f"参数有误，请查看 {self.prog} --help。{message}")


def main(command: str, args: list[str]) -> dict[str, object]:
    if command == "voice-register":
        p = Parser(prog=command, description="注册本人或经授权的本地音色，或列出可用音色。")
        p.add_argument("--list", action="store_true", help="列出已注册的音色")
        p.add_argument("--name", help="音色名")
        p.add_argument("--audio", type=Path, help="单人原录音，自动去混响、去回声和降噪，超过 10 秒按停顿分段，全部参与音色合成")
        p.add_argument("--lang", choices=library.LANGUAGES, help="录音语言，默认中文")
        p.add_argument("--prompt-text", help="限 3 到 10 秒录音，长录音自动转写主参考")
        a = p.parse_args(args)
        if a.list and len(args) == 1:
            return {"voices": library.voices()}
        if a.list or not (a.name and a.audio):
            raise ValueError("注册时同时提供 --name 和 --audio，列出音色时只用 --list。")
        return library.register(a.name, a.audio, a.lang or "zh", a.prompt_text)
    if command != "voice-generate":
        raise ValueError("请使用 voice-register 或 voice-generate。")
    p = Parser(prog=command, description="单段生成 WAV，或按分镜生成配音、字幕和时间表。")
    p.add_argument("--voice", required=True, help="已注册的音色名称")
    p.add_argument("--lang", choices=library.LANGUAGES, help="旁白语言，默认沿用录音语言")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--text", help="单段文案，配合 --output")
    group.add_argument("--input", type=Path, help="分镜文件，配合 --output-dir")
    p.add_argument("--output", type=Path, help="单段配音的 WAV 路径")
    p.add_argument("--output-dir", type=Path, help="这部视频专用的配音目录")
    a = p.parse_args(args)
    if (a.text is not None) != (a.output is not None) or (a.input is not None) != (a.output_dir is not None):
        raise ValueError("单段请配对使用 --text 和 --output，分镜请配对使用 --input 和 --output-dir。")
    voice = library.load(a.voice)
    engine = Synthesizer(voice, a.lang or voice.prompt_lang)
    if a.input is not None:
        return batch(engine, a.input, a.output_dir)
    return single(engine, a.text, a.output)


if __name__ == "__main__":
    # 日语词典的原生库直接写文件描述符，甚至会在 Python 退出时才刷新。
    # 保留原输出给唯一的 JSON 结果，其他输出直到进程结束都走错误流。
    with os.fdopen(os.dup(1), "w", encoding="utf-8") as response:
        os.dup2(2, 1)
        try:
            result = main(sys.argv[1], sys.argv[2:])
            print(json.dumps({"ok": True, **result}, ensure_ascii=False), file=response)
        except Exception as exc:
            print(json.dumps({"ok": False, "error": str(exc) or type(exc).__name__}, ensure_ascii=False), file=sys.stderr)
            sys.exit(1)
