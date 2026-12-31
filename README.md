# Agent Voice

[![MIT 许可证](https://img.shields.io/badge/License-MIT-2f855a.svg)](LICENSE)

在 Apple 芯片 Mac 上用 GPT-SoVITS 给视频配音。给助手一段已获授权的录音，注册一次音色，之后就能按名字生成旁白、字幕和分镜时间表。改稿时只需重配变化的句子。

[下载安装包](https://github.com/wqtnaruto/agent-voice/releases/latest/download/agent-voice.zip) · [使用示例](#安装后可以这样说) · [技能说明](SKILL.md)

## 把这段话发给助手

> 请从 https://github.com/wqtnaruto/agent-voice 安装 Agent Voice，给当前助手使用。按仓库说明完成安装，测试配音并列出已有音色。

适用于能在本机运行命令的 Codex、Claude Code、Qoder 和 WorkBuddy。多个助手共用模型和音色。已在 Codex 验证安装和配音。

首次安装需要联网，模型和词典约 2.43 GB，另需 Python 和依赖的空间。配音和转写在本机运行。新安装的音色库为空，示例名 `tim` 需要用自己的录音注册。

## 给安装助手的步骤

1. 获取用户提供的完整仓库，核对来源和脚本。Codex 使用 GitHub 技能安装器时，选择仓库根目录 `--path . --name agent-voice`，下载后继续运行安装脚本。也可直接克隆仓库或解压源码包。
2. 在仓库根目录按当前助手运行对应的一条命令。脚本会准备 uv、Python 3.10、FFmpeg 和模型，用系统朗读声完成临时音色注册和配音测试。若系统提示缺少编译工具，先安装 Xcode 命令行工具。
3. 成功后从视频项目目录运行 `"$HOME/.local/share/agent-voice/bin/voice-register" --list`。新对话应能发现 `agent-voice`。更新时在新版源码中重新执行同一条安装命令，已通过校验的模型和已注册音色会保留。

| 本地助手 | 安装命令 | 技能位置 |
| --- | --- | --- |
| Codex | `sh setup.sh codex` | `${CODEX_HOME:-$HOME/.codex}/skills/agent-voice` |
| Claude Code | `sh setup.sh claude` | `${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/agent-voice` |
| Qoder | `sh setup.sh qoder` | `~/.qoder/skills/agent-voice` |
| WorkBuddy | `sh setup.sh workbuddy` | `~/.WorkBuddy/skills/agent-voice` |

Claude Code、Qoder 和 WorkBuddy 提供本地安装入口，尚未在对应客户端验收。WorkBuddy 的市场对话安装限市场技能，以上命令适用于允许本地命令的会话。需要手动导入时使用包含根目录 `SKILL.md` 和脚本的完整技能包。Claude 的云端会话无法直接访问本机音色库。

## 安装后可以这样说

- “这段 MP3 是我的录音，注册为 tim，把识别到的文字给我看。”
- “用 tim 给这段分镜配音，根据实际旁白长度安排镜头和字幕。”
- “只把第二句改成‘我们先从一扇窗说起’，重配后把后面的镜头一起对齐。”

支持中文、英文和日文。默认沿用录音语言，跨语言可能带有口音。名字重复时请换一个名字，便于复用旧音色。

## 录音怎么选

优先给一段没有配乐的单人原录音，保留原声道。注册时自动去混响、去回声和降噪。双声道录音先保留左右声道分别携带的信息，清理后对齐再合并。单声道录音用同一个模型处理混响和回声。清理只在注册时运行，之后配音直接复用参考片段。

3 到 10 秒的短录音整段使用，可以提供对应的逐字稿。同一个人的长录音直接提供完整文件。工具会按停顿分段，所有片段一起提供音色信息，只有主参考需要对应的文字。注册结果中的 `reference_count` 是参考片段数，`total_ms` 是全部片段的总时长，`start_ms` 和 `duration_ms` 只描述主参考。

自动分段根据停顿判断分界，无法识别说话人。只有确认存在其他人声时，才需先挑出目标说话人的录音。严重混响或重叠人声仍可能影响音色。分段失败时工具会提示检查停顿。

## 接入视频

[配音技能](SKILL.md)包含注册、单段、分镜的参数和输入示例。分镜按输入顺序排列，每条字幕对应一段配音。输出目录中的文件用途如下。

| 文件 | 用法 |
| --- | --- |
| `narration.wav` | 可直接用于剪辑的整条旁白，32 千赫、16 位、单声道 |
| `narration.srt` | 分镜级字幕，精度到毫秒 |
| `timeline.json` | 每个镜头的实际起止时间、文案和本次使用的音频相对路径 |
| `clips/` | 独立片段，保留改稿前的版本。以时间表为准 |

单段输出使用新的 WAV 路径。批量重跑使用同一个专用目录，文案、音色和设置没变的分镜会复用已有音频。已有视频需要根据旁白长度调整镜头或精简文案。

## 本地文件

共享程序、模型和音色库保存在 `~/.local/share/agent-voice/`。音色在其中的 `voices/<音色名>/`，生成结果保存在指定的视频项目中。重装技能不会把个人音色打包到仓库。请只使用本人或已获授权的录音。

[设计取舍](设计取舍.md)记录了实现时补充的选择和备选方案。

## 许可证

Agent Voice 的项目代码与文档采用 [MIT 许可证](LICENSE)。你可以使用、修改、分发和商用。分发副本或实质性部分时，请保留版权声明和完整许可文本。

第三方软件、模型权重和词典分别适用各自的许可条款。本项目的 MIT 许可证不授予使用他人录音或克隆他人声音的权利。

核心依赖为 [GPT-SoVITS 指定版本](https://github.com/RVC-Boss/GPT-SoVITS/tree/d7c2210da8c013e81a94bfc7b811a477c99fd506)、[配套预训练模型](https://huggingface.co/lj1995/GPT-SoVITS/tree/8f8857563c040d542de108a2c18b0425abd6c9c5)、[去混响和去回声模型](https://huggingface.co/lj1995/VoiceConversionWebUI/tree/e6d0c1a17da07c33557852f9dfa2bd44cc75737d/uvr5_weights)、[降噪模型](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speech-enhancement-models) 和 [Whisper](https://github.com/openai/whisper)。
