"""The one in-sandbox guardrail: a Claude Code PreToolUse hook that blocks destructive `git push`.

Why only this: the ruleset protects the default branch, but `contents: write` still lets the token
force-push over or delete any *other* branch. That is the one destructive thing GitHub permits that
nobody wants. Everything else is either refused by GitHub itself (protected default branch, no
`workflows` permission) or can't be stopped by matching strings (e.g. `curl`-ing $GH_TOKEN out).

It is a nudge against the agent's own bad decisions, not a boundary against an attacker: it only
string-matches the Bash command, so an alias, a shell function, `G=push; git $G --force`, a script
file, or calling git-receive-pack directly all walk straight past it.

Verified on Claude Code 2.1.333: the hook fires under --dangerously-skip-permissions and exit 2
blocks the command before it runs. If a later version stops honouring it, the documented fallback
is a narrow `permissions.deny` rule (deny rules apply even in bypassPermissions mode).

The hook source is a string (not a file read at runtime) so it always ships with the function.
"""

HOOK_PATH = "/home/user/.claude/hooks/push_guard.py"

# Merged into the sandbox user's ~/.claude/settings.json under the "hooks" key only.
HOOK_SETTINGS = {
    "PreToolUse": [
        {"matcher": "Bash", "hooks": [{"type": "command", "command": f"python3 {HOOK_PATH}"}]},
    ],
}

HOOK_SOURCE = r'''"""Block destructive `git push` (force, delete, mirror, prune). Defeatable; see bot/push_guard.py.

Reads the PreToolUse payload as JSON on stdin. Exit 2 blocks the call and shows stderr to the model.
"""
import json
import re
import shlex
import sys

MESSAGE = "Force-push and branch deletion are disabled. Push a new branch and open a PR instead."
# Options of `git` itself / of `git push` that take the next token as their value.
GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
PUSH_OPTS_WITH_VALUE = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
DESTRUCTIVE_LONG = {"--force", "--force-with-lease", "--delete", "--mirror", "--prune"}
DESTRUCTIVE_SHORT = {"f", "d"}
FALLBACK_RE = re.compile(
    r"\bgit\b[^;&|\n]*\bpush\b[^;&|\n]*\s(-[A-Za-z]*[fd]|--force|--delete|--mirror|--prune|\+|:)"
)


def is_separator(tok):
    return bool(tok) and set(tok) <= set("();<>|&")


def destructive_push(args):
    positional = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            positional.extend(args[i + 1:])
            break
        if a in PUSH_OPTS_WITH_VALUE:
            i += 2
            continue
        if a.startswith("--"):
            if a.split("=", 1)[0] in DESTRUCTIVE_LONG:
                return True
        elif a.startswith("-") and len(a) > 1:
            flags, has_o, value = a[1:].partition("o")  # anything after -o is its value
            if DESTRUCTIVE_SHORT & set(flags):
                return True
            if has_o and not value:
                i += 1
        else:
            positional.append(a)
        i += 1
    # `+src:dst` forces; `:dst` (empty source) deletes the remote ref.
    return any(p.startswith(("+", ":")) for p in positional)


def blocked(command):
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    tokens = list(lexer)
    for i, tok in enumerate(tokens):
        if tok != "git" and not tok.endswith("/git"):
            continue
        j = i + 1
        while j < len(tokens) and tokens[j].startswith("-"):
            j += 2 if tokens[j] in GIT_OPTS_WITH_VALUE else 1
        if j < len(tokens) and tokens[j] == "push":
            args = []
            for t in tokens[j + 1:]:
                if is_separator(t):
                    break
                args.append(t)
            if destructive_push(args):
                return True
    return False


def main():
    try:
        command = (json.load(sys.stdin).get("tool_input") or {}).get("command") or ""
    except Exception:
        return 0  # not a payload we understand; this guard is a nudge, don't break Bash over it
    try:
        hit = blocked(command)
    except ValueError:  # unbalanced quotes etc.: fall back to a coarse match
        hit = bool(FALLBACK_RE.search(command))
    if hit:
        print(MESSAGE, file=sys.stderr)
        return 2
    return 0


sys.exit(main())
'''
