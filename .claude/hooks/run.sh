#!/bin/sh
# Start ai_rules.py with the first Python 3.8+ that actually runs.
#
# Windows (Git Bash) often has `python` or `py` but no working `python3`:
# the Microsoft Store alias named python3 is on PATH yet only prints
# "Python was not found". So each candidate is test-run before use.
# `exec` keeps the hook's exit code and output unchanged.
#
# With no usable Python, only the PreToolUse check fails closed (exit 2
# blocks the tool). Other events exit 0: a blocked Stop would loop forever,
# and the session must still be able to start and report the problem.
dir=$(dirname "$0")
for candidate in python3 python py; do
    if command -v "$candidate" >/dev/null 2>&1 \
        && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
        exec "$candidate" "$dir/ai_rules.py" "$@"
    fi
done
echo "ai_rules: no usable Python 3.8+ found (tried python3, python, py). The rule checks cannot run." >&2
if [ "$1" = "pre-tool" ]; then
    echo "Blocking this tool call until Python is available (fail closed)." >&2
    exit 2
fi
exit 0
