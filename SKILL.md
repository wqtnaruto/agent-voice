---
name: agent-voice
description: 使用 Agent Voice 和本地 GPT-SoVITS 从授权录音注册音色，按音色名为视频生成旁白、分镜字幕和时间表，或重配改动的台词。适用于安装 Agent Voice、本地声音克隆、指定音色的语音合成和视频配音。
---

# Agent Voice

在 Apple 芯片 Mac 本地运行。多个助手共用同一套引擎和用户音色。用户发来 GitHub 链接要求安装时，获取完整仓库，确认来源和安装脚本，按当前助手运行安装。避免只复制本文件。

## 安装和检查

首次使用前检查 `$HOME/.local/share/agent-voice/bin/voice-register`。如果尚未安装，或用户要求更新，从完整仓库根目录运行 `sh setup.sh codex`。使用 Claude Code、Qoder、WorkBuddy 时将最后一个参数分别替换为 `claude`、`qoder`、`workbuddy`，只安装当前用户指定的助手。通过技能安装器下载整包时，`setup.sh` 与本文件同目录。首次安装需联网，安装程序会测试注册和语音合成。收到成功结果后再确认音色列表。若安装失败，说明具体阻塞原因，避免用其他声音替代。

## 在视频项目中调用

在当前视频项目目录执行。每次开启新终端都先设置工具路径。安装完成后只需读取本机文件。

```sh
tool="$HOME/.local/share/agent-voice"
"$tool/bin/voice-register" --list
```

先查音色。用户说“我的声音”时使用已确认属于用户的名字。没有相应音色时查当前对话的录音附件，缺少素材才请用户提供。不要把测试声、视频原声或不明来源的人声当成本人。注册和生成均在本机执行。

用户确认是同一人时，保留全部语气和原声道，整段交给注册工具。只有确认存在其他说话人时，才先选出目标说话人的素材。工具自动去混响、去回声、降噪，避免提前合并声道或反复降噪。

3 到 10 秒的短录音有准确逐字稿时加 `--prompt-text`。更长的录音省略该参数，工具按停顿分段，自动转写主参考，所有片段共同提供音色信息。没有合适停顿时，按语义在句间留出停顿再注册。

注册后核对 `reference_count` 和 `total_ms` 是否覆盖全部素材。`start_ms` 和 `duration_ms` 只对应主参考。回听 `$tool/voices/<音色名>/reference.wav`，核对返回的 `prompt_text`，特别留意专名、数字和断句。听清原音后可校正 `$tool/voices/<音色名>/config.json` 中的同名字段。试配一句，检查回声、轻声、句尾和是否夹带原录音的台词。

```sh
tool="$HOME/.local/share/agent-voice"
"$tool/bin/voice-register" --name tim --audio ./sample.mp3 --lang zh
"$tool/bin/voice-generate" --voice tim --text "雨停了，窗外的树叶还在滴水。" --output ./intro.wav
"$tool/bin/voice-generate" --voice tim --input ./storyboard.json --output-dir ./audio
```

分镜文件用下面的数组。按短句划分，给每句一个不随排序改变的编号。

```json
[{"id":"window","text":"雨停了。"},{"id":"tree","text":"窗外的树叶还在滴水。"}]
```

按视频目标语言配音。省略语言时默认沿用录音语言，跨语言时用 `--lang zh`、`en` 或 `ja` 指定目标。成功时读取标准输出的单个 JSON 对象，失败时读错误流末行。不得用静音补齐或替换成其他人的声音。

- 用专用输出目录。剪辑只读这次成功返回的 `timeline.json`，其中的路径相对于该文件所在目录。按每个分镜的 `start_ms` 和 `end_ms` 排画面。片段已含停顿，直接用 `narration.wav` 做完整声轨、`narration.srt` 做分镜字幕。
- 只改一句时保留分镜编号和输出目录，修改文案后重跑批量生成。核对 `generated`、`reused`、改动处发音和新总时长，再合成视频。不要枚举旧片段拼接。
- 如果画面已锁定，先比较实测旁白时长与可用时长。超时优先精简同义文案并重配，不截断语音。交付前检查成片开头、改动处和结尾的声画同步。关键句回听人名、缩写和句尾。若回转文字与文案不一致，先听原音确认，避免把同音字识别错误当作配音错误。
