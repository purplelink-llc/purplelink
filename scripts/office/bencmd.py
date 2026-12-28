"""Commands a worker asks Ben to run, run from the office page (Ben 2026-12-14: "I want to be able to run those
commands from the office"). Only Ben's tap on the page runs one, after a confirm sheet that shows it verbatim; only a
command stored with that ask (in its own fenced block) can run, never text from the request; some are refused even
then, and Ben runs those in Terminal himself.

Pure checks here; office.py runs the command (/bin/zsh -c in $HOME, 120 s, its whole process group stopped on timeout).
"""
import hashlib
import os
import re
import shlex

MAX_LEN = 500
TIMEOUT_S = 120
CHECK_TIMEOUT_S = 30

# command words refused wherever they appear in a chain or pipe (compared by basename, so /usr/bin/ssh counts too)
NEVER = {"sudo": "it uses sudo", "doas": "it uses doas", "launchctl": "it uses launchctl", "osascript": "it uses osascript",
         "security": "it uses the security tool", "ssh": "it uses ssh", "scp": "it uses scp", "sftp": "it uses sftp",
         "netlify": "it calls netlify", "eval": "it uses eval", "source": "it sources a script", ".": "it sources a script",
         "sh": "it runs a nested shell", "bash": "it runs a nested shell", "zsh": "it runs a nested shell",
         "dash": "it runs a nested shell", "ksh": "it runs a nested shell", "fish": "it runs a nested shell",
         "xargs": "it uses xargs", "crontab": "it edits cron"}
WRAPPERS = {"command", "exec", "nohup", "time", "env", "nice", "caffeinate"}
READONLY = {"grep", "egrep", "fgrep", "test", "[", "ls", "cat", "stat", "head", "tail", "wc", "shasum", "md5", "diff",
            "cmp", "file"}
_SPLIT = re.compile(r"\|\||&&|[;|\n&]")


def sha(cmd):
    return hashlib.sha256(cmd.encode()).hexdigest()[:16]


def resolve(p, home=None):
    """A path as the command will see it: ~ and $HOME expanded, relative paths from $HOME (its working folder)."""
    home = home or os.path.expanduser("~")
    p = re.sub(r"^(?:\$HOME|\$\{HOME\})(?=/|$)", home, str(p))
    p = os.path.expanduser(p)
    return os.path.normpath(p if os.path.isabs(p) else os.path.join(home, p))


def segments(cmd):
    """The simple commands of a chain or pipe, each as words (quotes respected); None when it cannot be read."""
    out = []
    for part in _SPLIT.split(cmd):
        part = part.strip().lstrip("(").rstrip(")").strip()
        if not part:
            continue
        try:
            words = shlex.split(part)
        except ValueError:
            return None
        while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
            words = words[1:]                       # VAR=value before the command
        while words and os.path.basename(words[0]) in WRAPPERS:
            words = [w for w in words[1:] if not w.startswith("-")] if os.path.basename(words[0]) == "env" else words[1:]
            while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
                words = words[1:]
        if words:
            out.append(words)
    return out


def _cp_mv(words, home=None):
    """-> (verb, [sources], dest) for a cp or mv segment, else None."""
    if not words or os.path.basename(words[0]) not in ("cp", "mv"):
        return None
    args = [a for a in words[1:] if not a.startswith("-")]
    if len(args) < 2:
        return None
    return os.path.basename(words[0]), args[:-1], args[-1]


def _target(cm, home=None):
    verb, srcs, dest = cm
    d = resolve(dest, home)
    if os.path.isdir(d) and len(srcs) == 1:
        d = os.path.join(d, os.path.basename(resolve(srcs[0], home)))
    return d


def _is_bak(cm, home=None):
    """cp X X.bak, or a dated or labelled copy such as X.bak-2026-12-14 / X.bak.1 (the backup step itself)."""
    if cm[0] != "cp" or len(cm[1]) != 1:
        return False
    src, dest = resolve(cm[1][0], home), resolve(cm[2], home)
    return dest == src + ".bak" or (dest.startswith(src + ".bak") and dest[len(src) + 4] in "-._")


def writes(cmd, home=None):
    """The paths a command writes to, as far as a plain reading shows (for the confirm sheet and the check rule)."""
    out = []
    for words in segments(cmd) or []:
        cm = _cp_mv(words, home)
        if cm:
            out.append(_target(cm, home))
        elif os.path.basename(words[0]) in ("mkdir", "touch", "chmod", "chown", "ln", "tee", "install") and len(words) > 1:
            out += [resolve(a, home) for a in words[1:] if not a.startswith("-") and not re.fullmatch(r"[+\-=ugoarwxXst0-7,]+", a)]
    out += [resolve(p, home) for p in re.findall(r">>?\s*([^\s;&|]+)", cmd)]
    return list(dict.fromkeys(out))


def refusal(cmd, ran_ok=(), home=None):
    """Why this command must be run by hand in Terminal, or None. ran_ok: the ask's commands that already ran here
    with exit 0 (an overwrite needs its .bak copy among them)."""
    c = str(cmd or "")
    if not c.strip():
        return "it is empty"
    if len(c) > MAX_LEN:
        return f"it is longer than {MAX_LEN} characters"
    if re.search(r"\$\(|`|<\(|>\(", c):
        return "it uses $(...), backticks or process substitution"
    if re.search(r"keychain", c, re.I):
        return "it touches the keychain"
    if re.search(r"(?:^|/)\.purplelink/social/PAUSE\b|social/PAUSE\b", c):
        return "it touches the social PAUSE switch"
    segs = segments(c)
    if segs is None:
        return "its quoting cannot be read"
    for words in segs:
        verb = os.path.basename(words[0])
        if verb in NEVER:
            return NEVER[verb]
        if verb == "rm" and any(w.startswith("-") and not w.startswith("--") and re.search(r"[rR]", w) or w == "--recursive"
                                for w in words[1:]):
            return "it deletes recursively (rm -r)"
        if verb == "git" and "push" in words[1:]:
            return "it pushes with git"
        if verb in ("curl", "wget") and re.search(r"\b(?:curl|wget)\b[^\n]*\|", c):
            return "it pipes a download into another command"
    baks, overwritten = set(), set()
    for prior in ran_ok:
        for words in segments(prior) or []:
            cm = _cp_mv(words, home)
            if cm and not _is_bak(cm, home):
                overwritten.add(_target(cm, home))
    for prior in ran_ok:
        for words in segments(prior) or []:
            cm = _cp_mv(words, home)
            if cm and _is_bak(cm, home):
                baks.add(resolve(cm[1][0], home))
    for words in segs:
        cm = _cp_mv(words, home)
        if cm and _is_bak(cm, home) and resolve(cm[1][0], home) in overwritten:
            # 2026-12-14: running "cp X X.bak" again after "cp new X" had run saved the NEW file over the old one's backup
            return (f"{resolve(cm[1][0], home)} was already replaced by this ask, so a new backup would hold the new "
                    "file, not the old one")
        if cm and not _is_bak(cm, home):
            target = _target(cm, home)
            if os.path.isfile(target) and target not in baks:
                return f"it overwrites {target} and no .bak copy of it has run first (cp {target} {target}.bak)"
    return None


def check_paths(cmd, home=None):
    """The path arguments of a CHECK line (for grep, the arguments after the pattern)."""
    try:
        words = shlex.split(str(cmd or ""))
    except ValueError:
        return None
    args = [a for a in words[1:] if not a.startswith("-")]
    if words and words[0] in ("grep", "egrep", "fgrep") and args:
        args = args[1:]
    if words and words[0] in ("test", "["):
        args = [a for a in args if a != "]"]
    return [resolve(a, home) for a in args]


def readonly_check(cmd, written, home=None):
    """A worker's CHECK line the office may run on its own once all commands ran: one read-only command, no pipes or
    redirects, and every path it reads is one this ask's commands wrote (so it can never read other files)."""
    c = str(cmd or "").strip()
    if not c or len(c) > 400 or re.search(r"[|;&<>\n]|\$\(|`", c):
        return False
    try:
        words = shlex.split(c)
    except ValueError:
        return False
    if not words or words[0] not in READONLY or refusal(c, home=home):
        return False
    paths = check_paths(c, home)
    wrote = {resolve(p, home) for p in written}
    return bool(paths) and all(p in wrote for p in paths)
