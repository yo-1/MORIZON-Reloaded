#!/bin/sh
# Launch rules_hook.py with whichever Python is available.
# Windows (Git Bash) often has `python` or `py` but no `python3`.
# `exec` keeps the hook's exit code and stdout unchanged, so a guard is
# never run twice and a deny is never turned into a fallback attempt.
dir=$(dirname "$0")
for candidate in python3 python py; do
    if command -v "$candidate" >/dev/null 2>&1; then
        exec "$candidate" "$dir/rules_hook.py" "$@"
    fi
done
echo "rules_hook: no Python interpreter found (python3/python/py)" >&2
exit 1
