import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import install


class InstallationTest(unittest.TestCase):
    def test_codex_archive_and_shared_commands(self) -> None:
        # 模拟从 ZIP 解压的技能。没有执行位，也没有指向原项目的链接。
        with TemporaryDirectory() as temp:
            home = Path(temp)
            base = home / ".local/share/agent-voice"
            source = home / "下载目录"
            target = home / ".codex/skills/agent-voice"
            (source / "bin").mkdir(parents=True)
            (source / "voice").mkdir()
            (base / "bin").mkdir(parents=True)
            (base / ".venv/bin").mkdir(parents=True)
            (base / ".venv/bin/python").symlink_to(sys.executable)
            for name in ("LICENSE", "SKILL.md", "setup.sh", "requirements.txt", "checksums.json",
                         "install.py", "cli.py", "prepare.py", "bin/voice-register"):
                shutil.copyfile(install.SOURCE / name, source / name)
            for path in (install.SOURCE / "voice").glob("*.py"):
                shutil.copyfile(path, source / "voice" / path.name)
            (source / "bin/voice-generate").write_text("voice-register")
            voice = base / "voices/示例"
            voice.mkdir(parents=True)
            (voice / "config.json").write_text("{}")
            (voice / "reference.wav").write_bytes(b"existing")
            media = Mock()
            media.get_ffmpeg_exe.return_value = shutil.which("ffmpeg")

            with patch.dict(sys.modules, {"imageio_ffmpeg": media}), patch.object(install, "SOURCE", source):
                install.copy_program(base)
                install.copy_program(base)
            source.rename(home / "已移动的源码")
            env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
            result = subprocess.check_output([base / "bin/voice-register", "--list"], env=env, cwd=home)
            self.assertEqual(json.loads(result), {"ok": True, "voices": ["示例"]})
            help_text = subprocess.check_output([base / "bin/voice-generate", "--help"], env=env, cwd=home, stderr=subprocess.STDOUT)
            self.assertIn(b"--voice", help_text)
            self.assertEqual((voice / "reference.wav").read_bytes(), b"existing")
            self.assertEqual((base / "LICENSE").read_bytes(), (install.SOURCE / "LICENSE").read_bytes())
            self.assertFalse(target.exists())

    def test_skill_includes_license(self) -> None:
        with TemporaryDirectory() as temp:
            home = Path(temp)
            target = home / ".codex/skills/agent-voice"
            with patch.object(install, "copy_program"), patch.object(subprocess, "run"), patch.object(
                subprocess, "check_output", return_value='{"voices":[]}'
            ):
                install.install(home, target)
            for item in ("SKILL.md", "LICENSE"):
                self.assertEqual((target / item).read_bytes(), (install.SOURCE / item).read_bytes())

    def test_native_output_never_enters_cli_json(self) -> None:
        script = """
import atexit, os, runpy, sys
from voice import library
def voices():
    os.write(1, b'progress')
    atexit.register(os.write, 1, b'done')
    return []
library.voices = voices
sys.argv = ['cli.py', 'voice-register', '--list']
runpy.run_path('cli.py', run_name='__main__')
"""
        proc = subprocess.run([sys.executable, "-c", script], cwd=install.SOURCE, capture_output=True, check=True)
        self.assertEqual(json.loads(proc.stdout), {"ok": True, "voices": []})
        self.assertIn(b"progress", proc.stderr)
        self.assertIn(b"done", proc.stderr)

    def test_failed_setup_does_not_register_skill(self) -> None:
        with TemporaryDirectory() as temp:
            home = Path(temp)
            target = home / ".codex/skills/agent-voice"
            with patch.object(install, "copy_program"), patch.object(
                subprocess, "run", side_effect=[None, subprocess.CalledProcessError(1, "verify")]
            ), self.assertRaises(subprocess.CalledProcessError):
                install.install(home, target)
            self.assertFalse(target.exists())
