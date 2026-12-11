import unittest

from test_smoke import Base

BASH_INPUT = {"tool_name": "Bash", "tool_input": {"command": "rm -rf /tmp"}}
STOP_INPUT = {"hook_event_name": "Stop", "reason": "please STOPME now"}


def rule(hook_event_line, event="bash", action="warn"):
    if event == "stop":
        field, pattern = "reason", "STOPME"
    else:
        field, pattern = "command", "rm -rf"
    return (
        "---\n"
        "name: he\n"
        "enabled: true\n"
        f"event: {event}\n"
        f"{hook_event_line}"
        f"action: {action}\n"
        "conditions:\n"
        f"  - field: {field}\n"
        "    operator: contains\n"
        f"    pattern: {pattern}\n"
        "---\n"
        "HE\n"
    )


def value(v):
    return f"hook_event: {v}\n"


class TestHookEvent(Base):
    def setup_rule(self, hook_event_line, event="bash", action="warn"):
        self.write_rule(self.proj, "hookify.he.local.md",
                        rule(hook_event_line, event, action))

    def pre(self):
        return self.run_hook("pretooluse.py",
                             dict(BASH_INPUT, hook_event_name="PreToolUse"))

    def post(self):
        return self.run_hook("posttooluse.py",
                             dict(BASH_INPUT, hook_event_name="PostToolUse"))

    def stop(self):
        return self.run_hook("stop.py", STOP_INPUT)

    def test_01_pre_rule_fires_on_pre(self):
        self.setup_rule(value("PreToolUse"))
        self.assertIn("systemMessage", self.pre())

    def test_02_pre_rule_skips_post(self):
        self.setup_rule(value("PreToolUse"))
        self.assertEqual(self.post(), {})

    def test_03_pre_block_rule_skips_post(self):
        self.setup_rule(value("PreToolUse"), action="block")
        self.assertEqual(self.post(), {})

    def test_04_absent_key_fires_on_pre_and_post(self):
        self.setup_rule("")
        self.assertIn("systemMessage", self.pre())
        self.assertIn("systemMessage", self.post())

    def test_05_post_rule_skips_pre(self):
        self.setup_rule(value("PostToolUse"))
        self.assertEqual(self.pre(), {})

    def test_06_post_rule_fires_on_post(self):
        self.setup_rule(value("PostToolUse"))
        self.assertIn("systemMessage", self.post())

    def test_07_comma_list_fires_on_both(self):
        self.setup_rule(value("PreToolUse, PostToolUse"))
        self.assertIn("systemMessage", self.pre())
        self.assertIn("systemMessage", self.post())

    def test_08_yaml_list_fires_on_pre_only(self):
        self.setup_rule("hook_event:\n  - PreToolUse\n")
        self.assertIn("systemMessage", self.pre())
        self.assertEqual(self.post(), {})

    def test_09_lowercase_value_fires_on_pre(self):
        self.setup_rule(value("pretooluse"))
        self.assertIn("systemMessage", self.pre())

    def test_10_unknown_value_fires_nowhere(self):
        self.setup_rule(value("PreTool"))
        self.assertEqual(self.pre(), {})

    def test_11_false_value_fires_nowhere(self):
        self.setup_rule(value("false"))
        self.assertEqual(self.pre(), {})

    def test_12_stop_rule_fires_on_stop(self):
        self.setup_rule(value("Stop"), event="stop")
        self.assertIn("systemMessage", self.stop())

    def test_13_pre_stop_rule_skips_stop(self):
        self.setup_rule(value("PreToolUse"), event="stop")
        self.assertEqual(self.stop(), {})

    def test_14_missing_hook_event_name_skips(self):
        self.setup_rule(value("PreToolUse"))
        self.assertEqual(self.run_hook("pretooluse.py", BASH_INPUT), {})

    def test_15_empty_value_fires_on_pre_and_post(self):
        self.setup_rule("hook_event:\n")
        self.assertIn("systemMessage", self.pre())
        self.assertIn("systemMessage", self.post())


if __name__ == "__main__":
    unittest.main()
