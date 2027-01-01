"""Tests for ai_rules.py. Run: python3 .claude/hooks/test_ai_rules.py"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "ai_rules.py"
JST = dt.timezone(dt.timedelta(hours=9))
FOLDER = "0" * 33  # placeholder parent ID shape; no real folder ID in tests


OTHER_FOLDER = "1" * 33  # another project's contact folder (placeholder)


def run(event: str, payload: dict, state_dir: str, cwd: str | None = None,
        env_extra: dict | None = None) -> dict | None:
    # By default the allowed parent is FOLDER and any real local config file
    # is ignored, so tests never depend on the developer's machine.
    env = dict(os.environ, AI_RULES_STATE_DIR=state_dir, AI_RULES_DRIVE_PARENT_IDS=FOLDER,
               AI_RULES_LOCAL_CONFIG=os.path.join(state_dir, "no-local-config.json"))
    env.update(env_extra or {})
    proc = subprocess.run([sys.executable, str(HOOK), event], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, cwd=cwd, timeout=60)
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout.strip()
    return json.loads(out) if out else None


def decision(result: dict | None) -> str | None:
    if not result:
        return None
    return result.get("hookSpecificOutput", {}).get("permissionDecision")


def stamp(minutes: int = 0) -> str:
    return (dt.datetime.now(JST) + dt.timedelta(minutes=minutes)).strftime("%Y%m%d-%H%M")


class HookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = self.tmp.name
        self.sid = "test-session"

    def tearDown(self):
        self.tmp.cleanup()

    def pre(self, tool: str, tinput: dict, cwd: str | None = None):
        return run("pre-tool", {"session_id": self.sid, "tool_name": tool,
                                "tool_input": tinput, "cwd": cwd or os.getcwd()}, self.state, cwd)

    def read_rules(self, title="AI協働共通ルール_20261027-2038.md"):
        run("post-tool", {"session_id": self.sid,
                          "tool_name": "mcp__Google_Drive__read_file_content",
                          "tool_input": {"fileId": "x" * 30},
                          "tool_response": {"fileContent": "...", "title": title}}, self.state)

    # --- session start / prompt
    def test_session_start_injects_rules(self):
        out = run("session-start", {"session_id": self.sid, "source": "startup"}, self.state)
        text = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("AI協働共通ルール", text)
        self.assertIn("予定", text)
        self.assertIn("JST", text)

    def test_prompt_reports_time_and_unread(self):
        out = run("prompt", {"session_id": self.sid, "prompt": "hi"}, self.state)
        text = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("JST", text)
        self.assertIn("未読", text)

    # --- gate before rules are read
    def test_edit_denied_until_rules_read(self):
        self.assertEqual(decision(self.pre("Edit", {"file_path": "a"})), "deny")
        self.read_rules()
        self.assertIsNone(decision(self.pre("Edit", {"file_path": "a"})))

    def test_draft_rules_do_not_count(self):
        self.read_rules("AI協働共通ルール_第8版_改定案_v0.2_20261231-1800.md")
        self.assertEqual(decision(self.pre("Write", {"file_path": "a"})), "deny")
        self.read_rules("参考メモ_20270101-0020_AI協働共通ルール第8版.md")
        self.assertEqual(decision(self.pre("Write", {"file_path": "a"})), "deny")

    def test_uuid_named_drive_connector(self):
        uuid = "4271f9c6-7613-43e8-8667-41135e3ec19e"
        self.assertEqual(decision(self.pre("Write", {"file_path": "a"})), "deny")
        run("post-tool", {"session_id": self.sid, "tool_name": f"mcp__{uuid}__read_file_content",
                          "tool_input": {"fileId": "x" * 30},
                          "tool_response": {"title": "AI協働共通ルール_20261027-2038.md"}}, self.state)
        self.assertIsNone(decision(self.pre("Write", {"file_path": "a"})))
        self.assertEqual(decision(self.pre(f"mcp__{uuid}__trash_file", {"fileId": "x"})), "deny")
        self.assertEqual(decision(self.pre(f"mcp__{uuid}__create_file",
                                           {"title": "x.md", "parentId": FOLDER})), "deny")
        # A same-named tool on another connector is not treated as Drive.
        self.assertIsNone(decision(self.pre("mcp__Dropbox__create_file", {"path": "/x"})))

    def test_reads_are_not_gated(self):
        self.assertIsNone(decision(self.pre("Bash", {"command": "git status"})))
        self.assertIsNone(decision(self.pre("mcp__Google_Drive__search_files", {"query": "x"})))

    def test_git_commit_gated(self):
        self.assertEqual(decision(self.pre("Bash", {"command": "git commit -m x"})), "deny")

    # --- Drive
    def test_drive_overwrite_delete_share_denied(self):
        self.read_rules()
        for tool in ("mcp__Google_Drive__update_file", "mcp__Google_Drive__trash_file",
                     "mcp__Google_Drive__share_file"):
            self.assertEqual(decision(self.pre(tool, {"fileId": "x"})), "deny", tool)

    def test_drive_create_checks(self):
        self.read_rules()
        good = {"parentId": FOLDER, "title": f"{stamp()}_code-to-ai_proj_件名.md",
                "textContent": "本文", "contentMimeType": "text/markdown"}
        create = "mcp__Google_Drive__create_file"
        self.assertIsNone(decision(self.pre(create, good)))
        bad = [
            {**good, "parentId": ""},
            {**good, "title": "報告.md"},
            {**good, "title": f"{stamp(-90)}_code-to-ai_x.md"},
            {**good, "title": f"{stamp()}_claude-to-ai_x.md"},
            {**good, "title": f"{stamp()}_code-to-chatgpt_x.md"},
            {**good, "textContent": "token ghp_" + "a" * 30},
        ]
        for tinput in bad:
            self.assertEqual(decision(self.pre(create, tinput)), "deny", tinput["title"])
        self.assertIsNone(decision(self.pre(create, {**good, "title": f"{stamp()}_current-state_proj.md"})))

    def pre_env(self, tool, tinput, env_extra):
        return run("pre-tool", {"session_id": self.sid, "tool_name": tool, "tool_input": tinput,
                                "cwd": os.getcwd()}, self.state, None, env_extra)

    def test_drive_parent_must_be_this_projects_folder(self):
        # Requested in the PR #34 review (2027-01-01) after reports were saved
        # to another project's contact folder.
        self.read_rules()
        good = {"parentId": FOLDER, "title": f"{stamp()}_code-to-ai_proj_件名.md",
                "textContent": "本文", "contentMimeType": "text/markdown"}
        uuid = "4271f9c6-7613-43e8-8667-41135e3ec19e"
        for tool in ("mcp__Google_Drive__create_file", f"mcp__{uuid}__create_file"):
            with self.subTest(tool=tool):
                self.assertIsNone(decision(self.pre(tool, good)))
                self.assertEqual(decision(self.pre(tool, {**good, "parentId": OTHER_FOLDER})), "deny")
                self.assertEqual(decision(self.pre(tool, {**good, "parentId": ""})), "deny")
                # Not configured at all: fail closed.
                self.assertEqual(decision(self.pre_env(tool, good, {"AI_RULES_DRIVE_PARENT_IDS": ""})), "deny")
                # Folder creation is checked too.
                folder = {"parentId": OTHER_FOLDER, "title": "x",
                          "contentMimeType": "application/vnd.google-apps.folder"}
                self.assertEqual(decision(self.pre(tool, folder)), "deny")

    def test_drive_parent_from_local_config_file(self):
        self.read_rules()
        local = Path(self.state) / "ai_rules.local.json"
        local.write_text(json.dumps({"drive_parent_ids": [OTHER_FOLDER]}), encoding="utf-8")
        env = {"AI_RULES_DRIVE_PARENT_IDS": "", "AI_RULES_LOCAL_CONFIG": str(local)}
        good = {"parentId": OTHER_FOLDER, "title": f"{stamp()}_code-to-ai_proj_件名.md",
                "textContent": "本文", "contentMimeType": "text/markdown"}
        self.assertIsNone(decision(self.pre_env("mcp__Google_Drive__create_file", good, env)))
        self.assertEqual(decision(self.pre_env("mcp__Google_Drive__create_file",
                                               {**good, "parentId": FOLDER}, env)), "deny")

    def test_local_config_is_git_ignored(self):
        repo = Path(__file__).resolve().parents[2]
        out = subprocess.run(["git", "check-ignore", "-q", ".claude/hooks/ai_rules.local.json"],
                             cwd=repo, capture_output=True)
        self.assertEqual(out.returncode, 0)

    # --- git history rules
    def test_git_rewrite_denied_even_after_rules(self):
        self.read_rules()
        for cmd in ("git push --force origin x", "git push -f origin x",
                    "git push --force-with-lease origin x", "git push origin +x",
                    "git rebase main", "git commit --amend -m y",
                    "git push origin main", "git push -u origin HEAD:main",
                    "git push origin --delete feature", "git filter-branch",
                    "git -C /tmp/x push --force origin y", "git --no-pager push -f origin y",
                    "cd repo && git push origin main", "git -c core.x=1 rebase main"):
            self.assertEqual(decision(self.pre("Bash", {"command": cmd})), "deny", cmd)

    def test_allowed_git(self):
        self.read_rules()
        for cmd in ("git push -u origin claude/laughing-newton-ki6ofc", "git rebase --abort",
                    "git push origin feature/main-fix",
                    "python3 - <<'EOF'\ntests = ['git push --force origin x']\nEOF"):
            self.assertIsNone(decision(self.pre("Bash", {"command": cmd})), cmd)

    def test_merge_release_tag_ask(self):
        self.read_rules()
        for cmd in ("gh api -X PUT repos/o/r/pulls/5/merge", "git push origin v2.4.0",
                    "gh api -X POST repos/o/r/releases -f tag_name=v1"):
            self.assertEqual(decision(self.pre("Bash", {"command": cmd})), "ask", cmd)
        self.assertEqual(decision(self.pre("mcp__github__merge_pull_request", {})), "ask")

    def test_commit_scans_staged_lines(self):
        self.read_rules()
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
            git("init", "-q")
            Path(repo, "a.md").write_text("連絡先は Foo_AI連絡 フォルダ\n", encoding="utf-8")
            git("add", "a.md")
            self.assertEqual(decision(self.pre("Bash", {"command": "git commit -m x"}, cwd=repo)), "deny")
            Path(repo, "a.md").write_text("普通の文\n", encoding="utf-8")
            git("add", "a.md")
            self.assertIsNone(decision(self.pre("Bash", {"command": "git commit -m x"}, cwd=repo)))
            self.assertIsNone(decision(self.pre(
                "Bash", {"command": f"cd {repo} && git commit -qm a && cd /home/user/x"}, cwd=repo)))
            self.assertEqual(decision(self.pre(
                "Bash", {"command": "git commit -m 'see C:\\Users\\Someone\\x'"}, cwd=repo)), "deny")
            self.assertEqual(decision(self.pre(
                "Bash", {"command": "git commit -F - <<'EOF'\nsee Foo_AI連絡\nEOF"}, cwd=repo)), "deny")
            Path(repo, "b.md").write_text("Bar_Claude連絡\n", encoding="utf-8")
            git("add", "b.md")
            self.assertEqual(decision(self.pre(
                "Bash", {"command": f"git -C {repo} commit -m x"}, cwd=os.getcwd())), "deny")

    def make_repo(self, root: str, branch: str = "main") -> str:
        def git(*args, cwd):
            subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)
        remote, work = os.path.join(root, "r.git"), os.path.join(root, "w")
        git("init", "-q", "--bare", remote, cwd=root)
        git("init", "-q", work, cwd=root)
        git("config", "user.email", "t@example.invalid", cwd=work)
        git("config", "user.name", "t", cwd=work)
        Path(work, "a").write_text("a\n", encoding="utf-8")
        git("add", "a", cwd=work)
        git("commit", "-qm", "a", cwd=work)
        git("branch", "-M", branch, cwd=work)
        git("remote", "add", "origin", remote, cwd=work)
        git("push", "-q", "-u", "origin", branch, cwd=work)
        return work

    def test_implicit_push_on_main_denied(self):  # Codex review, PR #34
        self.read_rules()
        with tempfile.TemporaryDirectory() as root:
            work = self.make_repo(root, "main")
            for cmd in ("git push", "git push origin", "git push origin HEAD", "git push -u origin"):
                self.assertEqual(decision(self.pre("Bash", {"command": cmd}, cwd=work)), "deny", cmd)
            self.assertIsNone(decision(self.pre("Bash", {"command": "git push origin HEAD:feature"}, cwd=work)))
        with tempfile.TemporaryDirectory() as root:
            work = self.make_repo(root, "feature")
            self.assertIsNone(decision(self.pre("Bash", {"command": "git push"}, cwd=work)))

    def test_commit_all_and_add_then_commit_scan_pending_content(self):  # Codex review, PR #34
        self.read_rules()
        with tempfile.TemporaryDirectory() as root:
            work = self.make_repo(root, "feature")
            Path(work, "a").write_text("a\nFoo_AI連絡\n", encoding="utf-8")
            for cmd in ("git commit -am update", "git commit --all -m update",
                        "git add a && git commit -m update"):
                self.assertEqual(decision(self.pre("Bash", {"command": cmd}, cwd=work)), "deny", cmd)
            self.assertIsNone(decision(self.pre("Bash", {"command": "git commit -m update"}, cwd=work)))
            Path(work, "a").write_text("a\n", encoding="utf-8")
            Path(work, "new.md").write_text("see C:\\Users\\Someone\\x\n", encoding="utf-8")
            self.assertEqual(decision(self.pre(
                "Bash", {"command": "git add . && git commit -m add"}, cwd=work)), "deny")

    def test_ask_only_after_mandatory_checks(self):  # Codex review, PR #34
        body = {"body": "token ghp_" + "a" * 30}
        self.assertEqual(decision(self.pre("mcp__github__create_release", {"body": "ok"})), "deny")
        self.read_rules()
        self.assertEqual(decision(self.pre("mcp__github__create_release", body)), "deny")
        self.assertEqual(decision(self.pre("mcp__github__create_release", {"body": "ok"})), "ask")

    # --- stop
    def test_stop_failed_create_does_not_count(self):  # Codex review, PR #34
        run("prompt", {"session_id": self.sid, "prompt": "x"}, self.state)
        entries = [self.user("報告"), self.tool("Bash"), self.result(),
                   self.tool("mcp__Google_Drive__create_file"), self.result()]
        self.assertEqual(self.stop(entries)["decision"], "block")

    def write_transcript(self, entries: list[dict]) -> str:
        path = Path(self.state) / "t.jsonl"
        path.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries), encoding="utf-8")
        return str(path)

    def user(self, text):
        return {"type": "user", "message": {"role": "user", "content": text}}

    def tool(self, name, tinput=None):
        return {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "t", "name": name, "input": tinput or {}}]}}

    def result(self):
        return {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t", "content": "ok"}]}}

    def stop(self, entries, active=False):
        return run("stop", {"session_id": self.sid, "stop_hook_active": active,
                            "transcript_path": self.write_transcript(entries)}, self.state)

    def test_stop_blocks_work_without_report(self):
        out = self.stop([self.user("確認して"), self.tool("Bash"), self.result()])
        self.assertEqual(out["decision"], "block")

    def test_stop_allows_no_tool_turn_and_loop_guard(self):
        self.assertIsNone(self.stop([self.user("やあ")]))
        self.assertIsNone(self.stop([self.user("確認"), self.tool("Bash"), self.result()], active=True))

    def test_stop_previous_turn_tools_do_not_count(self):
        self.assertIsNone(self.stop([self.user("a"), self.tool("Bash"), self.result(),
                                     self.user("b")]))

    def test_stop_requires_read_back(self):
        run("prompt", {"session_id": self.sid, "prompt": "x"}, self.state)
        run("post-tool", {"session_id": self.sid, "tool_name": "mcp__Google_Drive__create_file",
                          "tool_input": {"title": "r.md"},
                          "tool_response": {"id": "F" * 33, "title": "r.md"}}, self.state)
        entries = [self.user("報告"), self.tool("Bash"), self.result(),
                   self.tool("mcp__Google_Drive__create_file"), self.result()]
        self.assertEqual(self.stop(entries)["decision"], "block")
        run("post-tool", {"session_id": self.sid,
                          "tool_name": "mcp__Google_Drive__download_file_content",
                          "tool_input": {"fileId": "F" * 33},
                          "tool_response": {"id": "F" * 33, "title": "r.md"}}, self.state)
        self.assertIsNone(self.stop(entries))

    def test_broken_input_does_not_block(self):
        env = dict(os.environ, AI_RULES_STATE_DIR=self.state)
        proc = subprocess.run([sys.executable, str(HOOK), "pre-tool"], input="not json",
                              capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(proc.returncode, 0)


class PortedFromPR33Tests(unittest.TestCase):
    """Items A-E ported from PR #33 (approved 2027-01-01)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = self.tmp.name
        self.sid = "test-session"

    def tearDown(self):
        self.tmp.cleanup()

    def read_rules(self, env_extra=None):
        run("post-tool", {"session_id": self.sid,
                          "tool_name": "mcp__Google_Drive__read_file_content",
                          "tool_input": {"fileId": "x" * 30},
                          "tool_response": {"title": "AI協働共通ルール_20261027-2038.md"}},
            self.state, None, env_extra)

    # --- A: launcher that finds python3, python or py (Windows Git Bash)
    def launcher(self, event: str, bin_links: dict, payload: dict | None = None):
        bindir = Path(tempfile.mkdtemp(prefix="bin-", dir=self.state))
        for name, target in bin_links.items():
            link = bindir / name
            if isinstance(target, str) and target.startswith("#!"):
                link.write_text(target, encoding="utf-8")
                link.chmod(0o755)
            else:
                link.symlink_to(target)
        env = dict(os.environ, PATH=str(bindir), AI_RULES_STATE_DIR=self.state,
                   AI_RULES_DRIVE_PARENT_IDS=FOLDER,
                   AI_RULES_LOCAL_CONFIG=os.path.join(self.state, "none.json"))
        sh = shutil.which("sh")
        return subprocess.run([sh, str(HOOK.parent / "run.sh"), event],
                              input=json.dumps(payload or {"session_id": self.sid}),
                              capture_output=True, text=True, env=env, timeout=60)

    def test_launcher_uses_python_when_python3_is_a_broken_stub(self):
        # The Microsoft Store "python3" alias exists on PATH but does not run scripts.
        proc = self.launcher("session-start", {
            "dirname": shutil.which("dirname"),
            "python3": "#!/bin/sh\necho 'Python was not found' >&2\nexit 9009\n",
            "python": sys.executable,
        })
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("AI協働共通ルール", json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"])

    def test_launcher_uses_py_launcher(self):
        proc = self.launcher("session-start", {"dirname": shutil.which("dirname"), "py": sys.executable})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("additionalContext", proc.stdout)

    def test_launcher_without_python_blocks_only_tool_checks(self):
        links = {"dirname": shutil.which("dirname")}
        pre = self.launcher("pre-tool", links, {"session_id": self.sid, "tool_name": "Bash",
                                                "tool_input": {"command": "git push"}})
        self.assertEqual(pre.returncode, 2)  # blocks the tool: fail closed
        self.assertIn("Python", pre.stderr)
        for event in ("stop", "session-start", "prompt", "post-tool"):
            with self.subTest(event=event):
                # Never exit 2 here: a blocked Stop would loop forever.
                self.assertEqual(self.launcher(event, links).returncode, 0)

    def test_settings_call_the_launcher(self):
        settings = json.loads((HOOK.parent.parent / "settings.json").read_text(encoding="utf-8"))
        commands = [h["command"] for groups in settings["hooks"].values() for g in groups for h in g["hooks"]]
        self.assertTrue(commands)
        for command in commands:
            self.assertIn(".claude/hooks/run.sh", command)
            self.assertTrue(command.startswith("sh "), command)

    # --- B: plugin checks skip .claude
    def test_plugin_checks_exclude_claude_dir(self):
        import importlib.util
        root = HOOK.parents[2]
        for name, attr in (("static_check", "EXCLUDED_TOP_LEVEL"), ("qt6_autofixer", "EXCLUDED"),
                           ("build_plugin_zip", "EXCLUDED_TOP_LEVEL")):
            with self.subTest(script=name):
                spec = importlib.util.spec_from_file_location(name, root / "scripts" / f"{name}.py")
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                self.assertIn(".claude", getattr(module, attr))

    # --- C: checks before push
    def push_repo(self, check_exit: int | None):
        repo = Path(self.state, "repo")
        subprocess.run(["git", "init", "-q", "-b", "feature", str(repo)], check=True)
        if check_exit is not None:
            (repo / "scripts").mkdir()
            (repo / "scripts" / "check.py").write_text(
                f"import sys\nprint('check output')\nsys.exit({check_exit})\n", encoding="utf-8")
        config = json.loads((HOOK.parent / "ai_rules_config.json").read_text(encoding="utf-8"))
        config["pre_push_checks"] = [["{python}", "scripts/check.py"]]
        cfg = Path(self.state, "config.json")
        cfg.write_text(json.dumps(config), encoding="utf-8")
        return repo, {"AI_RULES_CONFIG": str(cfg)}

    def push(self, repo, env, command="git push origin feature"):
        self.read_rules(env)
        return run("pre-tool", {"session_id": self.sid, "tool_name": "Bash",
                                "tool_input": {"command": command}, "cwd": str(repo)},
                   self.state, str(repo), env)

    def test_push_denied_when_pre_push_check_fails(self):
        repo, env = self.push_repo(1)
        out = self.push(repo, env)
        self.assertEqual(decision(out), "deny")
        self.assertIn("scripts/check.py", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertEqual(decision(self.push(repo, env, f"git -C {repo} push -u origin feature")), "deny")

    def test_push_allowed_when_pre_push_check_passes(self):
        repo, env = self.push_repo(0)
        self.assertIsNone(decision(self.push(repo, env)))

    def test_pre_push_check_skipped_when_script_absent(self):
        # e.g. pushing another repository that has no such script
        repo, env = self.push_repo(None)
        self.assertIsNone(decision(self.push(repo, env)))

    def test_non_push_commands_do_not_run_checks(self):
        repo, env = self.push_repo(1)
        self.assertIsNone(decision(self.push(repo, env, "git status")))
        self.assertIsNone(decision(self.push(repo, env, "echo git push is documented here")))

    def test_repository_config_runs_static_check(self):
        config = json.loads((HOOK.parent / "ai_rules_config.json").read_text(encoding="utf-8"))
        self.assertIn(["{python}", "scripts/static_check.py"], config["pre_push_checks"])

    # --- D: start documents and wording rules
    def test_session_start_lists_start_documents(self):
        out = run("session-start", {"session_id": self.sid, "source": "startup"}, self.state)
        text = out["hookSpecificOutput"]["additionalContext"]
        for word in ("00_はじめに", "INDEX_ハブ全体一覧", "AI協働共通ルール"):
            self.assertIn(word, text)

    def test_prompt_includes_wording_rules(self):
        out = run("prompt", {"session_id": self.sid, "prompt": "了解"}, self.state)
        text = out["hookSpecificOutput"]["additionalContext"]
        for word in ("完了", "承認", "了解", "実行して", "次へ", "停止"):
            self.assertIn(word, text)

    # --- E: the record in OPEN_ISSUES
    def test_open_issues_records_o39(self):
        text = (HOOK.parents[2] / "docs" / "OPEN_ISSUES.md").read_text(encoding="utf-8")
        self.assertIn("O-39", text)
        self.assertIn("第4回", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
