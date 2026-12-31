#!/usr/bin/env python3
"""Tests for .claude/hooks/rules_hook.py (AI協働共通ルール第7版の機械検査).

Covers the decision functions directly and the CLI contract (stdin JSON in,
hookSpecificOutput JSON out) via subprocess, so a broken settings.json
command line or output schema is caught without running Claude Code.
"""
import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude/hooks/rules_hook.py"
spec = importlib.util.spec_from_file_location("rules_hook", HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

CONFIG = hook.load_config()
FOLDER = CONFIG["drive"]["project_folder"]["id"]
NOW = dt.datetime(2027, 1, 1, 1, 30, tzinfo=hook.JST)
GOOD_TITLE = "code-to-ai_20270101-0125_hooks導入_報告.md"
CREATE = "mcp__Google_Drive__create_file"


def run_cli(mode, event):
    result = subprocess.run(
        [sys.executable, str(HOOK), mode], input=json.dumps(event, ensure_ascii=False),
        capture_output=True, text=True, encoding="utf-8", timeout=120, check=False,
    )
    return result.returncode, result.stdout, result.stderr


class ConfigTests(unittest.TestCase):
    def test_settings_json_registers_every_mode(self):
        settings = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
        commands = json.dumps(settings)
        for mode in ("session-start", "user-prompt", "pre-drive", "pre-bash", "post-drive-write"):
            self.assertIn(mode, commands)

    def test_delegation_is_off_until_approved(self):
        self.assertFalse(CONFIG["policy"]["drive_new_markdown_delegated"])

    def test_official_names_match_rule_v7(self):
        self.assertEqual(CONFIG["official_names"],
                         ["ai", "code", "gpt", "work", "codex", "muse", "copilot"])


class DriveTests(unittest.TestCase):
    def decide(self, tool, tool_input, config=CONFIG):
        return hook.drive_decision(tool, tool_input, config, NOW)

    def test_read_only_tools_pass_through(self):
        for tool in ("search_files", "read_file_content", "get_file_metadata",
                     "list_recent_files", "download_file_content"):
            self.assertIsNone(self.decide("mcp__Google_Drive__" + tool, {}))

    def test_missing_parent_is_denied(self):
        decision, reason = self.decide(CREATE, {"title": GOOD_TITLE})
        self.assertEqual(decision, "deny")
        self.assertIn("親フォルダID", reason)

    def test_common_folder_is_denied(self):
        decision, _ = self.decide(CREATE, {"title": GOOD_TITLE,
                                           "parentId": CONFIG["drive"]["common_folder"]["id"]})
        self.assertEqual(decision, "deny")

    def test_bad_names_are_denied(self):
        for title in ("claude-to-ai_20270101-0125_x.md",      # 旧別名
                      "ai-to-code_20270101-0125_x.md",        # 送信元が code でない
                      "code-to-chatgpt_20270101-0125_x.md",   # 宛先が正式名でない
                      "code-to-ai_20270101_x.md",             # 時刻なし
                      "code-to-ai_20270101-0125_x.txt",       # 拡張子
                      "code-to-ai_20261231-0125_x.md",        # 日時が古い
                      "code-to-ai_20271399-0125_x.md",        # 不正な日付
                      ""):
            with self.subTest(title=title):
                decision, _ = self.decide(CREATE, {"title": title, "parentId": FOLDER})
                self.assertEqual(decision, "deny")

    def test_multiple_recipients_and_japanese_subject_are_accepted_by_name_check(self):
        self.assertIsNone(hook.contact_file_name_problem(
            "code-to-ai-gpt_20270101-0125_第7版 適用 試験.md", CONFIG, NOW))

    def test_valid_create_asks_while_delegation_off(self):
        decision, reason = self.decide(CREATE, {"title": GOOD_TITLE, "parentId": FOLDER})
        self.assertEqual(decision, "ask")
        self.assertIn("事前委任は未承認", reason)

    def test_valid_create_passes_when_delegated(self):
        delegated = json.loads(json.dumps(CONFIG))
        delegated["policy"]["drive_new_markdown_delegated"] = True
        self.assertIsNone(self.decide(CREATE, {"title": GOOD_TITLE, "parentId": FOLDER},
                                      delegated))

    def test_other_writes_always_ask_even_when_delegated(self):
        delegated = json.loads(json.dumps(CONFIG))
        delegated["policy"]["drive_new_markdown_delegated"] = True
        for tool in ("update_file", "trash_file", "share_file", "copy_file"):
            with self.subTest(tool=tool):
                decision, _ = self.decide("mcp__Google_Drive__" + tool, {"fileId": "x"},
                                          delegated)
                self.assertEqual(decision, "ask")


class BashTests(unittest.TestCase):
    def test_destructive_git_asks(self):
        for command in ("git push --force origin x", "git push -f origin x",
                        "git push --force-with-lease origin x", "git reset --hard HEAD~1",
                        "git clean -fd", "git branch -D old"):
            with self.subTest(command=command):
                decision, _ = hook.bash_decision(command, CONFIG)
                self.assertEqual(decision, "ask")

    def test_push_to_protected_branch_is_denied(self):
        for command in ("git push origin main", "git push origin HEAD:main",
                        "git push -u origin master"):
            with self.subTest(command=command):
                decision, _ = hook.bash_decision(command, CONFIG)
                self.assertEqual(decision, "deny")

    def test_push_to_work_branch_runs_static_check_and_passes(self):
        self.assertIsNone(hook.bash_decision(
            "git push -u origin claude/quirky-shannon-w13nri", CONFIG))

    def test_ordinary_commands_pass(self):
        for command in ("git status", "git log --oneline -3", "ls", "git push-helper"):
            with self.subTest(command=command):
                self.assertIsNone(hook.bash_decision(command, CONFIG))


class CliTests(unittest.TestCase):
    def test_pre_drive_cli_emits_deny_json(self):
        code, out, _ = run_cli("pre-drive", {"tool_name": CREATE,
                                             "tool_input": {"title": GOOD_TITLE}})
        self.assertEqual(code, 0)
        payload = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(payload["hookEventName"], "PreToolUse")
        self.assertEqual(payload["permissionDecision"], "deny")

    def test_pre_drive_cli_is_silent_for_reads(self):
        code, out, _ = run_cli("pre-drive", {"tool_name": "mcp__Google_Drive__search_files",
                                             "tool_input": {}})
        self.assertEqual((code, out), (0, ""))

    def test_user_prompt_injects_wording_meaning(self):
        code, out, _ = run_cli("user-prompt", {"prompt": "了解。次へ"})
        self.assertEqual(code, 0)
        context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("承認でも実行指示でもない", context)
        self.assertIn("次へ＝", context)
        self.assertNotIn("停止＝", context)

    def test_session_start_injects_checklist_and_git_state(self):
        code, out, _ = run_cli("session-start", {})
        self.assertEqual(code, 0)
        context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("AI協働共通ルール_20261027-2038", context)
        self.assertIn("1weDUyU_8e-nFnMkVcEcXD4YYTSV2k5ci", context)
        self.assertIn("現在のブランチ", context)

    def test_malformed_input_fails_closed_for_guards(self):
        result = subprocess.run([sys.executable, str(HOOK), "pre-drive"], input="{not json",
                                capture_output=True, text=True, timeout=30, check=False)
        payload = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(payload["permissionDecision"], "ask")


@unittest.skipIf(os.name == "nt" or not shutil.which("sh"), "POSIX sh wrapper test")
class WrapperTests(unittest.TestCase):
    EVENT = json.dumps({"tool_name": CREATE, "tool_input": {"title": GOOD_TITLE}})

    def run_wrapper(self, env=None):
        result = subprocess.run(
            [shutil.which("sh") or "sh", str(ROOT / ".claude/hooks/run.sh"), "pre-drive"], input=self.EVENT,
            capture_output=True, text=True, timeout=30, check=False, env=env,
        )
        return result.returncode, result.stdout

    def test_wrapper_passes_decision_through(self):
        code, out = self.run_wrapper()
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_wrapper_falls_back_to_python_when_python3_is_missing(self):
        with tempfile.TemporaryDirectory() as bin_dir:
            os.symlink(sys.executable, os.path.join(bin_dir, "python"))
            os.symlink(shutil.which("dirname"), os.path.join(bin_dir, "dirname"))
            code, out = self.run_wrapper(env={"PATH": bin_dir})
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_settings_use_wrapper(self):
        settings = (ROOT / ".claude/settings.json").read_text(encoding="utf-8")
        self.assertNotIn("python3 ", settings)
        self.assertEqual(settings.count(".claude/hooks/run.sh"), 5)


if __name__ == "__main__":
    unittest.main()
