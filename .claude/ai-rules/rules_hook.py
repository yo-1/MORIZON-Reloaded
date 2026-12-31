#!/usr/bin/env python3
"""Claude Code hooks that apply the AI協働共通ルール mechanically.

The single source of this file is yo-1/ai-dev-policy (claude-code/ai-rules/).
It is copied into each repository's .claude/ai-rules/ (or ~/.claude/ai-rules/)
by claude-code/install.py. Do not edit installed copies; edit the source and
re-install.

Usage (registered in settings.json by install.py):
    sh run.sh session-start | user-prompt | pre-drive | pre-bash
              | post-drive-write

Configuration:
- common_rules.json (next to this file): rule sources on Drive, official
  names, wording rules, shared policy. Same for every repository.
- project.json: per-repository values (Drive contact folder, pre-push
  checks). Looked up at $CLAUDE_PROJECT_DIR/.claude/ai-rules/project.json,
  then next to this file. Missing project.json is allowed: Drive writes are
  then denied because no contact folder is known (rule 2-3).

Design notes:
- Hooks cannot read Drive (credentials live in the MCP connector), so
  session-start injects the reading checklist; the model performs the reads.
- Only mechanically decidable checks are enforced (Drive parent folder,
  contact-file naming, destructive git, protected-branch push, pre-push
  checks). Wording rules can only be reminded.
- Standard library only. Guards fail closed (ask) on internal errors.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMON_PATH = HERE / "common_rules.json"
JST = dt.timezone(dt.timedelta(hours=9))

READ_ONLY_PREFIXES = ("search_", "read_", "get_", "list_", "download_")


def project_dir() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


def load_config() -> dict:
    with COMMON_PATH.open(encoding="utf-8") as handle:
        config = json.load(handle)
    config["project"] = {}
    for candidate in (project_dir() / ".claude" / "ai-rules" / "project.json",
                      HERE / "project.json"):
        if candidate.is_file():
            with candidate.open(encoding="utf-8") as handle:
                config["project"] = json.load(handle)
            break
    return config


def read_event() -> dict:
    raw = sys.stdin.read()
    return json.loads(raw) if raw.strip() else {}


def emit(event_name: str, **fields) -> None:
    payload = {"hookSpecificOutput": {"hookEventName": event_name, **fields}}
    print(json.dumps(payload, ensure_ascii=False))


def now_jst() -> dt.datetime:
    return dt.datetime.now(JST)


def writable_parent_ids(config: dict) -> list[str]:
    folder = config["project"].get("drive_contact_folder") or {}
    return [folder["id"]] if folder.get("id") else []


# --- session-start -------------------------------------------------------


def git_summary(root: Path) -> str:
    def run(*args: str) -> str:
        try:
            result = subprocess.run(
                ["git", *args], cwd=root, capture_output=True, text=True,
                timeout=30, check=False,
            )
            return (result.stdout or result.stderr).strip()
        except (OSError, subprocess.SubprocessError) as exc:
            return f"(git {' '.join(args)} 失敗: {exc})"

    if not (root / ".git").exists():
        return "(git リポジトリではない)"
    default = run("symbolic-ref", "--short", "refs/remotes/origin/HEAD") or "origin/main"
    fetch = run("fetch", "--all", "--prune", "--quiet")
    lines = [
        "現在のブランチ: " + run("rev-parse", "--abbrev-ref", "HEAD"),
        "HEAD: " + run("log", "--oneline", "-1"),
        f"{default}: " + run("log", "--oneline", "-1", default),
        f"{default} との差（behind ahead）: "
        + run("rev-list", "--left-right", "--count", f"{default}...HEAD"),
        "リモートブランチ:\n" + run("branch", "-r"),
    ]
    if fetch:
        lines.insert(0, "git fetch の出力: " + fetch)
    return "\n".join(lines)


def session_start(config: dict) -> None:
    drive = config["drive"]
    common = f"{drive['common_folder']['name']}（ID {drive['common_folder']['id']}）"
    docs = "\n".join(
        f"  - {doc['name']}（ID {doc['id']}）" for doc in drive["start_documents"]
    )
    folder = config["project"].get("drive_contact_folder")
    if folder:
        folder_line = (f"  - 事業フォルダ {folder['name']}（ID {folder['id']}）の"
                       "README と最新の連絡ファイル")
    else:
        folder_line = ("  - 事業フォルダ: このリポジトリの project.json が未設定。"
                       "台帳（INDEX）で該当の AI連絡フォルダを探す")
    text = f"""[AI協働共通ルール：作業開始時の必須手順（hook 注入）]
あなたは Claude Code、正式名 `{config['self_name']}`。会話の記憶や古い依頼書より、Drive の現行正本を優先する。
1. `TZ=Asia/Tokyo date` で実時刻を取得し、最初の回答の冒頭に「予定：約○分（完了予定 HH:MM JST ごろ）」を示す。
2. 作業の前に、Google Drive で次を読む（ID 指定で read_file_content）。
   より新しい「有効な」版がないかも {common} で確認する:
{docs}
{folder_line}
   Drive に接続できない場合は「未確認」と明記し、推測で補わない。
3. {drive['unapproved_drafts_note']}
4. 最初の回答の冒頭に、確認した文書名と ID を証跡として示す。
5. CLAUDE.md の共通ルール節（ai-rules/CLAUDE_COMMON.md）を守る。

[git の現在地（hook が取得）]
{git_summary(project_dir())}"""
    emit("SessionStart", additionalContext=text)


# --- user-prompt ---------------------------------------------------------


def user_prompt(event: dict, config: dict) -> None:
    prompt = event.get("prompt", "") or ""
    hits = [
        rule["meaning"] for rule in config["wording_rules"]
        if any(word in prompt for word in rule["words"])
    ]
    lines = ["[共通ルールのリマインダ（hook 注入）]"]
    lines.extend(f"- {item}" for item in config["prompt_reminders"])
    if hits:
        lines.append("- この発言に含まれる言葉の意味（和田さんの周知による）:")
        lines.extend(f"  - {meaning}" for meaning in hits)
    emit("UserPromptSubmit", additionalContext="\n".join(lines))


# --- pre-drive -----------------------------------------------------------


def contact_file_name_problem(title: str, config: dict, now: dt.datetime) -> str | None:
    names = "|".join(map(re.escape, config["official_names"]))
    pattern = re.compile(
        rf"^(?P<from>{names})-to-(?P<to>(?:{names})(?:-(?:{names}))*)"
        r"_(?P<stamp>\d{8}-\d{4})_.+\.md$"
    )
    match = pattern.match(title)
    if not match:
        return (
            "連絡ファイル名が共通ルール5節の形式 "
            "`<送信元>-to-<宛先>_YYYYMMDD-HHMM_<件名>.md`（正式名 "
            + "/".join(config["official_names"])
            + "）に合わない"
        )
    if match.group("from") != config["self_name"]:
        return f"送信元が `{config['self_name']}` ではない（Claude Code の正式名は code）"
    try:
        stamp = dt.datetime.strptime(match.group("stamp"), "%Y%m%d-%H%M")
    except ValueError:
        return "日時 YYYYMMDD-HHMM が日付として不正"
    stamp = stamp.replace(tzinfo=JST)
    if abs((now - stamp).total_seconds()) > 60 * 60:
        return (
            "ファイル名の日時が現在の日本時間から60分以上ずれている"
            f"（現在 {now:%Y%m%d-%H%M} JST）。作る前に実時刻を確認する（5節）"
        )
    return None


def drive_decision(tool_name: str, tool_input: dict, config: dict,
                   now: dt.datetime) -> tuple[str, str] | None:
    """Return (decision, reason), or None to leave the normal permission flow."""
    action = tool_name.rsplit("__", 1)[-1]
    if action.startswith(READ_ONLY_PREFIXES):
        return None
    if action != "create_file":
        return ("ask", (
            f"共通ルール6節: Drive の {action} は既存ファイル・共有・配置の変更にあたる。"
            "和田さんの個別の指示があるときだけ実行する。"
        ))
    parent = tool_input.get("parentId")
    if not parent:
        return ("deny", (
            "共通ルール2-3節: 親フォルダIDが未指定。マイドライブ直下に保存されるため禁止。"
            "親フォルダIDが分からないときは保存せず「未保存」と報告する。"
        ))
    allowed = writable_parent_ids(config)
    if parent not in allowed:
        where = (config["project"].get("drive_contact_folder") or {}).get("name")
        return ("deny", (
            f"保存先 {parent} は、このリポジトリの連絡フォルダ"
            f"（{where or 'project.json 未設定'}）ではない。"
            "00_共通運用のルール・台帳の編集は共通ルール6節で禁止。"
        ))
    problem = contact_file_name_problem(tool_input.get("title", ""), config, now)
    if problem:
        return ("deny", "命名規則違反: " + problem)
    if not config["policy"]["drive_new_markdown_delegated"]:
        return ("ask", (
            "条件（保存先・命名）は満たしているが、新規保存の事前委任は未承認"
            "（common_rules.json policy.drive_new_markdown_delegated=false）。"
            "和田さんの指示があるときだけ保存する。"
        ))
    return None


def pre_drive(event: dict, config: dict) -> None:
    result = drive_decision(
        event.get("tool_name", ""), event.get("tool_input") or {}, config, now_jst()
    )
    if result:
        decision, reason = result
        emit("PreToolUse", permissionDecision=decision,
             permissionDecisionReason=reason)


# --- post-drive-write ----------------------------------------------------


def post_drive_write() -> None:
    emit("PostToolUse", additionalContext=(
        "[共通ルール6節] 保存しただけでは完了ではない。get_file_metadata でファイルID・名前・"
        "親フォルダID・サイズを、read_file_content で本文を読み戻して照合し、その証跡を"
        "報告する。保存／相手の受領／着手／完了は別の状態として書く。"
    ))


# --- pre-bash ------------------------------------------------------------

DESTRUCTIVE_GIT = [
    (re.compile(r"\bgit\s+push\b.*(?:\s--force(?:-with-lease)?\b|\s-f\b)"),
     "force push は他セッションの作業を上書きしうる"),
    (re.compile(r"\bgit\s+reset\s+.*--hard\b"), "git reset --hard は未コミットの作業を失う"),
    (re.compile(r"\bgit\s+clean\s+-\w*f"), "git clean -f は未追跡ファイルを削除する"),
    (re.compile(r"\bgit\s+branch\s+.*-D\b"), "git branch -D は未マージのブランチを削除する"),
]


def bash_decision(command: str, config: dict) -> tuple[str, str] | None:
    for pattern, reason in DESTRUCTIVE_GIT:
        if pattern.search(command):
            return ("ask", f"破壊的な git 操作: {reason}。和田さんの確認が必要。")
    if not re.search(r"\bgit\s+push(?:\s|$)", command):
        return None
    protected = config["policy"]["protected_branches"]
    tokens = re.split(r"[\s:]+", command)
    if any(branch in tokens for branch in protected):
        return ("deny", (
            "保護ブランチ（" + ", ".join(protected) + "）への直接 push は禁止。"
            "作業ブランチに push して PR を通す。"
        ))
    for check in config["project"].get("pre_push_checks", []):
        argv = [sys.executable if part == "{python}" else part for part in check]
        result = subprocess.run(
            argv, cwd=project_dir(), capture_output=True, text=True,
            timeout=120, check=False,
        )
        if result.returncode != 0:
            output = (result.stdout + result.stderr).strip()[-1500:]
            return ("deny", f"push 前の検査 {' '.join(check)} が失敗:\n" + output)
    return None


def pre_bash(event: dict, config: dict) -> None:
    command = (event.get("tool_input") or {}).get("command", "") or ""
    result = bash_decision(command, config)
    if result:
        decision, reason = result
        emit("PreToolUse", permissionDecision=decision,
             permissionDecisionReason=reason)


# --- entry point ---------------------------------------------------------


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) > 1 else ""
    try:
        event = read_event()
        config = load_config()
        if mode == "session-start":
            session_start(config)
        elif mode == "user-prompt":
            user_prompt(event, config)
        elif mode == "pre-drive":
            pre_drive(event, config)
        elif mode == "pre-bash":
            pre_bash(event, config)
        elif mode == "post-drive-write":
            post_drive_write()
        else:
            print(f"unknown mode: {mode}", file=sys.stderr)
            return 1
    except Exception as exc:  # noqa: BLE001 - a guard must never fail open
        if mode in ("pre-drive", "pre-bash"):
            emit("PreToolUse", permissionDecision="ask",
                 permissionDecisionReason=f"ルール検査 hook の内部エラー: {exc}")
            return 0
        print(f"rules_hook {mode} error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
