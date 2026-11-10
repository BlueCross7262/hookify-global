#!/usr/bin/env python3
"""hookify-global 회귀 스모크 테스트.

dist/ 산출물을 대상으로 한다. 실행 전 `python3 build.py`로 dist를 생성하라.
각 테스트는 임시 HOME·임시 cwd를 쓰고 실제 ~/.claude를 건드리지 않는다.
hook 동작은 dist의 실제 hook 스크립트를 subprocess로 실행해 end-to-end로 검증한다.
표준 라이브러리만 사용한다.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DIST = REPO / "dist"
HOOKS = DIST / "hooks"


def make_rule(name, event, action, field, operator, pattern, message):
    """단일 조건 규칙 마크다운을 생성한다."""
    return (
        "---\n"
        f"name: {name}\n"
        "enabled: true\n"
        f"event: {event}\n"
        f"action: {action}\n"
        "conditions:\n"
        f"  - field: {field}\n"
        f"    operator: {operator}\n"
        f"    pattern: {pattern}\n"
        "---\n"
        f"{message}\n"
    )


class Base(unittest.TestCase):
    def setUp(self):
        if not DIST.is_dir():
            self.skipTest("dist/ 없음 — 먼저 'python3 build.py' 실행")
        self.tmp = Path(tempfile.mkdtemp(prefix="hookify-test-"))
        self.home = self.tmp / "home"
        self.proj = self.tmp / "proj"
        (self.home / ".claude").mkdir(parents=True)
        (self.proj / ".claude").mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_rule(self, base, fname, content):
        (base / ".claude" / fname).write_text(content, encoding="utf-8", newline="\n")

    def env(self, home=None):
        e = dict(os.environ)
        h = str(home or self.home)
        e["HOME"] = h
        e["USERPROFILE"] = h  # Windows expanduser는 USERPROFILE을 본다
        e["CLAUDE_PLUGIN_ROOT"] = str(DIST)
        e["PYTHONPATH"] = str(DIST)
        e["PYTHONIOENCODING"] = "utf-8"
        return e

    def load_rules(self, event=None, home=None):
        code = (
            "import json\n"
            "from core.config_loader import load_rules\n"
            f"ev = {event!r}\n"
            "rs = load_rules(ev) if ev else load_rules()\n"
            "print(json.dumps([{'name': r.name, 'message': r.message,"
            " 'event': r.event, 'action': r.action} for r in rs]))\n"
        )
        r = subprocess.run([sys.executable, "-c", code], cwd=str(self.proj),
                           env=self.env(home), capture_output=True, text=True,
                           encoding="utf-8")
        self.assertEqual(r.returncode, 0, f"load_rules 실패:\n{r.stderr}")
        return json.loads(r.stdout.strip() or "[]")

    def run_hook(self, script, input_data, home=None):
        r = subprocess.run([sys.executable, str(HOOKS / script)],
                           input=json.dumps(input_data), cwd=str(self.proj),
                           env=self.env(home), capture_output=True, text=True,
                           encoding="utf-8")
        self.assertEqual(r.returncode, 0, f"{script} 실패:\n{r.stderr}")
        out = r.stdout.strip()
        return json.loads(out) if out else {}


class TestEncoding(Base):
    def test_emoji_korean_preserved(self):
        msg = "⚠️ 위험한 명령 감지! 한글 메시지 보존 확인."
        self.write_rule(self.proj, "hookify.emoji.local.md",
                        make_rule("emoji-rule", "bash", "warn",
                                  "command", "contains", "danger", msg))
        rules = self.load_rules()
        self.assertEqual(len(rules), 1)
        self.assertIn("⚠️", rules[0]["message"])
        self.assertIn("한글 메시지 보존", rules[0]["message"])


class TestGlobalDedup(Base):
    def test_global_and_project_both_load(self):
        self.write_rule(self.home, "hookify.glob.global.md",
                        make_rule("global-rule", "all", "warn",
                                  "command", "contains", "g", "global msg"))
        self.write_rule(self.proj, "hookify.proj.local.md",
                        make_rule("project-rule", "all", "warn",
                                  "command", "contains", "p", "project msg"))
        rules = self.load_rules()
        self.assertEqual(sorted(r["name"] for r in rules),
                         ["global-rule", "project-rule"])

    def test_home_local_md_not_loaded(self):
        # 방법 1: 전역 규칙은 ~/.claude/hookify.*.global.md 만 로드한다.
        # 홈의 .local.md(옛 전역 파일명)는 더 이상 로드되지 않는다.
        self.write_rule(self.home, "hookify.old.local.md",
                        make_rule("old-global", "all", "warn",
                                  "command", "contains", "o", "old global msg"))
        self.write_rule(self.home, "hookify.new.global.md",
                        make_rule("new-global", "all", "warn",
                                  "command", "contains", "n", "new global msg"))
        rules = self.load_rules()
        names = [r["name"] for r in rules]
        self.assertIn("new-global", names)
        self.assertNotIn("old-global", names)


class TestReadEvent(Base):
    def setUp(self):
        super().setUp()
        self.write_rule(self.proj, "hookify.file.local.md",
                        make_rule("file-rule", "file", "warn",
                                  "file_path", "contains", "secret", "FILE RULE FIRED"))

    def test_read_does_not_fire(self):
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Read",
            "tool_input": {"file_path": "/x/secret.txt"},
        })
        self.assertNotIn("systemMessage", out)

    def test_edit_fires(self):
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Edit",
            "tool_input": {"file_path": "/x/secret.txt",
                           "old_string": "a", "new_string": "b"},
        })
        self.assertIn("systemMessage", out)
        self.assertIn("FILE RULE FIRED", out["systemMessage"])

    def test_glob_no_path_no_fire_no_crash(self):
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Glob",
            "tool_input": {"pattern": "*.secret"},
        })
        self.assertEqual(out, {})


class TestReadEventExtraction(Base):
    """patch 05가 추가한 read 이벤트 발동 경로와 Glob path 추출 분기를 실제로 실행한다."""

    def setUp(self):
        super().setUp()
        self.write_rule(self.proj, "hookify.read.local.md",
                        make_rule("read-rule", "read", "warn",
                                  "file_path", "contains", "secret", "READ RULE FIRED"))

    def test_read_rule_fires_on_read(self):
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Read",
            "tool_input": {"file_path": "/x/secret.txt"},
        })
        self.assertIn("systemMessage", out)
        self.assertIn("READ RULE FIRED", out["systemMessage"])

    def test_glob_with_path_fires(self):
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Glob",
            "tool_input": {"path": "/x/secret", "pattern": "*"},
        })
        self.assertIn("systemMessage", out)

    def test_glob_without_path_no_fire_no_crash(self):
        # path 없는 Glob: _extract_field가 pattern을 경로로 오해하지 않고 None을 반환해
        # read 규칙이 평가는 되지만 미발동한다(분기가 실제 실행됨, NoneType 크래시 없음).
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Glob",
            "tool_input": {"pattern": "*.secret"},
        })
        self.assertEqual(out, {})


class TestBlockReason(Base):
    def test_pretooluse_permission_decision_reason(self):
        self.write_rule(self.proj, "hookify.block.local.md",
                        make_rule("bash-block", "bash", "block",
                                  "command", "contains", "rm -rf", "BLOCK rm"))
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "rm -rf /tmp"},
        })
        self.assertIn("hookSpecificOutput", out)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("permissionDecisionReason", out["hookSpecificOutput"])
        self.assertIn("BLOCK rm", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_posttooluse_top_level_reason(self):
        self.write_rule(self.proj, "hookify.block.local.md",
                        make_rule("bash-block", "bash", "block",
                                  "command", "contains", "rm -rf", "BLOCK rm"))
        out = self.run_hook("posttooluse.py", {
            "hook_event_name": "PostToolUse", "tool_name": "Bash",
            "tool_input": {"command": "rm -rf /tmp"},
        })
        self.assertEqual(out.get("decision"), "block")
        self.assertIn("reason", out)
        self.assertNotIn("hookSpecificOutput", out)

    def test_stop_top_level_reason(self):
        self.write_rule(self.proj, "hookify.stop.local.md",
                        make_rule("stop-block", "stop", "block",
                                  "reason", "contains", "STOPME", "STOP blocked"))
        out = self.run_hook("stop.py", {
            "hook_event_name": "Stop", "reason": "please STOPME now",
        })
        self.assertEqual(out.get("decision"), "block")
        self.assertIn("reason", out)
        self.assertNotIn("hookSpecificOutput", out)

    def test_userpromptsubmit_top_level_reason(self):
        self.write_rule(self.proj, "hookify.prompt.local.md",
                        make_rule("prompt-block", "prompt", "block",
                                  "user_prompt", "contains", "BADWORD", "PROMPT blocked"))
        out = self.run_hook("userpromptsubmit.py", {
            "hook_event_name": "UserPromptSubmit",
            "user_prompt": "this has BADWORD inside",
        })
        self.assertEqual(out.get("decision"), "block")
        self.assertIn("reason", out)
        self.assertNotIn("permissionDecisionReason", json.dumps(out))


class TestHooksJson(Base):
    def test_hooks_json_valid_and_shellform(self):
        data = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))
        events = data["hooks"]
        self.assertEqual(set(events),
                         {"PreToolUse", "PostToolUse", "Stop", "UserPromptSubmit"})
        for groups in events.values():
            for group in groups:
                for hook in group["hooks"]:
                    if hook.get("type") == "command":
                        self.assertIn("command", hook)
                        # patch 03: shell-form 유지(exec-form args 없음) + `py -3` 런처.
                        self.assertNotIn("args", hook)
                        self.assertTrue(hook["command"].startswith("py -3 "))


class TestPy38Import(Base):
    def test_py38_import(self):
        exe = shutil.which("python3.8")
        if not exe:
            self.skipTest("python3.8 미설치")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(DIST)
        env["PYTHONIOENCODING"] = "utf-8"
        r = subprocess.run([exe, "-c", "import core.config_loader"],
                           env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class TestCommandsGlobalGlob(unittest.TestCase):
    """patch 07: list·configure 슬래시 명령이 전역 규칙 글롭을 지시하는지(빌드 후 dist 기준)."""

    def setUp(self):
        if not DIST.is_dir():
            self.skipTest("dist/ 없음 — 먼저 'python3 build.py' 실행")

    def test_list_command_globs_global_rules(self):
        txt = (DIST / "commands" / "list.md").read_text(encoding="utf-8")
        self.assertIn("hookify.*.global.md", txt)

    def test_configure_command_globs_global_rules(self):
        txt = (DIST / "commands" / "configure.md").read_text(encoding="utf-8")
        self.assertIn("hookify.*.global.md", txt)


class TestCwdScope(Base):
    """patch 08: cwd_scope 플래그로 워크스페이스 한정 발동/스킵을 검증한다."""

    CWD_RULE = (
        "---\n"
        "name: cwd-block\n"
        "enabled: true\n"
        "event: bash\n"
        "action: block\n"
        "cwd_scope: true\n"
        r"cwd_pattern: ^D:[\\/]Project[\\/]hookify-global" "\n"
        "conditions:\n"
        "  - field: command\n"
        "    operator: regex_match\n"
        "    pattern: .\n"
        "---\n"
        "CWD SCOPED BLOCK\n"
    )

    def test_fires_when_cwd_matches(self):
        self.write_rule(self.proj, "hookify.cwd.local.md", self.CWD_RULE)
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "ls"},
            "cwd": r"D:\Project\hookify-global",
        })
        self.assertIn("hookSpecificOutput", out)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_skips_when_cwd_differs(self):
        self.write_rule(self.proj, "hookify.cwd.local.md", self.CWD_RULE)
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "ls"},
            "cwd": r"C:\Other\workspace",
        })
        self.assertEqual(out, {})

    def test_absent_flag_is_global(self):
        self.write_rule(self.proj, "hookify.plain.local.md",
                        make_rule("plain-block", "bash", "block",
                                  "command", "regex_match", ".", "PLAIN BLOCK"))
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "ls"},
            "cwd": r"C:\anywhere",
        })
        self.assertIn("hookSpecificOutput", out)

    def test_empty_pattern_fires_nowhere(self):
        # cwd_scope: true 인데 cwd_pattern 누락 → fail-safe, 어디서도 발동 안 함.
        content = (
            "---\nname: cwd-misconfig\nenabled: true\nevent: bash\naction: block\n"
            "cwd_scope: true\n"
            "conditions:\n  - field: command\n    operator: regex_match\n    pattern: .\n"
            "---\nMISCONFIG\n"
        )
        self.write_rule(self.proj, "hookify.misconfig.local.md", content)
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "ls"},
            "cwd": r"D:\Project\hookify-global",
        })
        self.assertEqual(out, {})

    def test_cwd_none_no_crash_no_fire(self):
        # cwd 가 명시적 null → 빈 문자열로 수렴, TypeError 없이 미발동.
        self.write_rule(self.proj, "hookify.cwd.local.md", self.CWD_RULE)
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "ls"},
            "cwd": None,
        })
        self.assertEqual(out, {})


class TestCwdPathScope(Base):
    """patch 09: cwd_path_scope — 명령 인자 경로가 cwd 안일 때만 발동."""

    RULE = (
        "---\nname: path-block\nenabled: true\nevent: bash\naction: block\n"
        "cwd_path_scope: true\n"
        "conditions:\n  - field: command\n    operator: regex_match\n    pattern: .\n"
        "---\nPATH SCOPED\n"
    )

    def _run(self, command):
        self.write_rule(self.proj, "hookify.path.local.md", self.RULE)
        return self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command},
            "cwd": str(self.proj),
        })

    def test_inside_relative_applies(self):
        out = self._run("cat ./src/x.txt")
        self.assertIn("hookSpecificOutput", out)

    def test_inside_absolute_applies(self):
        out = self._run(f"rm {self.proj}/y.txt")
        self.assertIn("hookSpecificOutput", out)

    def test_outside_home_skips(self):
        out = self._run("cat ~/.claude/foo.md")
        self.assertEqual(out, {})

    def test_no_path_token_skips(self):
        out = self._run("python build.py")
        self.assertEqual(out, {})

    def test_bare_command_skips(self):
        out = self._run("ls")
        self.assertEqual(out, {})

    def test_mixed_inside_outside_applies(self):
        out = self._run("cp ./a.txt ~/.claude/b.md")
        self.assertIn("hookSpecificOutput", out)

    def test_absolute_outside_skips(self):
        out = self._run("cat C:/Windows/System32/x.txt")
        self.assertEqual(out, {})

    def test_url_not_treated_as_path(self):
        out = self._run("curl http://example.com/x")
        self.assertEqual(out, {})

    def test_bare_existing_dir_applies(self):
        (self.proj / "src").mkdir()
        out = self._run("grep -rn X src")
        self.assertIn("hookSpecificOutput", out)

    def test_bare_existing_file_applies(self):
        (self.proj / "build.py").write_text("", encoding="utf-8")
        out = self._run("python build.py")
        self.assertIn("hookSpecificOutput", out)

    @unittest.skipUnless(os.name == "nt", "MSYS 경로는 Windows 전용")
    def test_msys_path_applies(self):
        p = os.path.abspath(str(self.proj)).replace("\\", "/")
        msys = "/" + p[0].lower() + p[2:]
        out = self._run(f"cd {msys} && grep -rn X nothing")
        self.assertIn("hookSpecificOutput", out)

    def test_absent_flag_fires_regardless(self):
        # cwd_path_scope 없는 룰은 경로 무관 발동(하위호환).
        self.write_rule(self.proj, "hookify.plain.local.md",
                        make_rule("plain", "bash", "block",
                                  "command", "regex_match", ".", "PLAIN"))
        out = self.run_hook("pretooluse.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "cat ~/.claude/x"},
            "cwd": str(self.proj),
        })
        self.assertIn("hookSpecificOutput", out)


if __name__ == "__main__":
    unittest.main()
