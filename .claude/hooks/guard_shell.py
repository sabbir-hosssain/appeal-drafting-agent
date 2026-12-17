#!/usr/bin/env python3
"""PreToolUse hook on Bash: the shell half of the protected-path rule. Exit 2 = block.

It reads a command the way a shell does (quotes, escapes, variables set in the same command, pipes, `$(...)`, `sh -c`)
and judges each program by its arguments. Text that only mentions a protected name, such as a review comment, passes.
It stops mistakes and cheap tricks, not a determined attacker: it cannot see inside scripts, or values it cannot work
out. scripts/merge_pr.py, CI and branch protection check the result on GitHub, whatever the shell did.

Runs on the system's python3, which may be old: keep it to Python 3.9. settings.json turns any crash into a block.
"""
from __future__ import annotations

import fnmatch
import glob
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

MERGE = "merge only with: uv run python scripts/merge_pr.py <number>"
MAIN = "no force pushes, deletes or pushes to main"
HOOKS = "hooks stay on"
LABEL = "only the architect uses that label"
OWNER = "repository settings and credentials are the architect's"
KEYS = "agents never touch the key, denylist or holdout-key files; live runs go through scripts/live.py"
SEAL = "the test split is sealed by the architect"
AGAIN = "Rephrase: "  # starts a reason the agent can act on; any other block means stop and report
PLAIN = AGAIN + "the guard can't tell what this will run; write the values out instead of computing them"
KEY_FILES = (".env", ".redaction-denylist", ".appeal-holdout-key")
BRANCH = "\2"  # stands for the current branch
GAP = "\0"  # stands for text the guard cannot work out
KEY = "\1"  # stands for the API key, where the shell would put its value
SHELLS = ("sh", "bash", "zsh", "dash", "ksh", "fish")
PYTHON = re.compile(r"python[\d.]*$")


class Unreadable(Exception):
    pass


# ------------------------------------------------------------ reading a command


def closing(text: str, start: int) -> int:
    """The index of the `)` that closes the `(` just before `start`."""
    depth, i, quoted = 1, start, False
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 1
        elif c == '"':
            quoted = not quoted
        elif quoted:
            if text.startswith("$(", i):
                i = closing(text, i + 2)
        elif c == "'":
            i = text.find("'", i + 1)
            if i < 0:
                break
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if not depth:
                return i
        i += 1
    raise Unreadable("an unclosed $(")


def braces(word: str) -> list[str]:
    m = re.search(r"\{([^{}]*,[^{}]*)\}", word)
    return [x for part in m[1].split(",") for x in braces(word[:m.start()] + part + word[m.end():])] if m else [word]


class Reader:
    """Splits a command line into simple commands: words, files written, files read, and whether a pipe feeds it.
    A `(` or `)` on its own is a command of that one word."""

    def __init__(self, text: str, names: dict[str, str], pinned: dict[str, str]) -> None:
        self.text, self.names, self.i = text, {**names, **pinned}, 0
        self.pinned = pinned  # a loop variable held at one of its values
        self.loops: dict[str, list[str]] = {}
        self.commands: list[tuple[list[str], list[str], list[str], bool]] = []
        self.nested: list[str] = []
        self.words: list[str] = []
        self.writes: list[str] = []
        self.reads: list[str] = []
        self.word: str | None = None
        self.target = ""  # what the next word is: "" a word, "w" a file written, "r" a file read
        self.piped = False

    def add(self, text: str) -> None:
        self.word = (self.word or "") + text

    def end_word(self) -> None:
        if self.word is not None:
            {"w": self.writes, "r": self.reads}.get(self.target, self.words).append(self.word)
            self.target = ""
        self.word = None

    def end_command(self, pipe: bool = False) -> None:
        self.end_word()
        while self.words and self.words[0] in ("{", "}", "!", "if", "then", "elif", "else", "do", "while", "until", "time", "fi", "done"):
            self.words.pop(0)
        if self.words[:1] == ["for"] and self.words[2:3] == ["in"]:
            self.loops[self.words[1]] = self.words[3:]
            if self.words[1] not in self.pinned:
                self.names[self.words[1]] = (self.words[3:] or [GAP])[0]
        if self.words[:1] and self.words[0] in ("export", "local", "readonly") and "=" in " ".join(self.words[1:2]):
            self.words.pop(0)
        for w in list(self.words):  # NAME=value with no command after it sets a variable for the rest of the line
            m = re.match(r"([A-Za-z_]\w*)=(.*)$", w, re.S)
            if not m or len([x for x in self.words if not re.match(r"[A-Za-z_]\w*=", x)]):
                break
            self.names[m[1]] = m[2]
        if self.words or self.writes or self.reads:
            self.commands.append((self.words, self.writes, self.reads, self.piped))
        self.words, self.writes, self.reads, self.piped = [], [], [], pipe

    def value(self, text: str, quoted: bool) -> None:
        """A variable's value; outside quotes the shell splits it into words."""
        parts = [text] if quoted or not re.search(r"\s", text) else text.split()
        for i, part in enumerate(parts):
            if i:
                self.end_word()
            self.add(part)

    def dollar(self, quoted: bool = False) -> None:
        t, i = self.text, self.i
        if t.startswith("$((", i):
            end = t.find("))", i)
            self.i = len(t) if end < 0 else end + 2
            self.add(GAP)
        elif t.startswith("$(", i):
            end = closing(t, i + 2)
            inner = t[i + 2:end]
            self.nested.append(inner)
            self.i = end + 1
            self.add(BRANCH if re.fullmatch(r"\s*git (branch --show-current|rev-parse --abbrev-ref HEAD|symbolic-ref --short HEAD)\s*", inner) else GAP)
        elif t.startswith("${", i):
            end = t.find("}", i)
            if end < 0:
                raise Unreadable("an unclosed ${")
            m = re.match(r"(\w+)(?::?[-=](.*))?$", t[i + 2:end], re.S)
            name, default = (m[1], m[2]) if m else ("", None)
            self.i = end + 1
            key = re.match(r"ANTHROPIC_API_KEY\b", t[i + 2:end])
            self.value(KEY if key else self.names.get(name, GAP if default is None else default), quoted)
        else:
            m = re.match(r"\$(\w+|[@*#?$!-])", t[i:])
            self.i += len(m[0]) if m else 1
            self.value(KEY if m and m[1] == "ANTHROPIC_API_KEY" else self.names.get(m[1], GAP) if m else "$", quoted)

    def double(self) -> None:
        t = self.text
        self.i += 1
        self.add("")
        while self.i < len(t) and t[self.i] != '"':
            c = t[self.i]
            if c == "\\" and self.i + 1 < len(t):
                n = t[self.i + 1]
                self.add("" if n == "\n" else n if n in '"\\$`' else c + n)
                self.i += 2
            elif c == "$":
                self.dollar(quoted=True)
            elif c == "`":
                self.backtick()
            else:
                self.add(c)
                self.i += 1
        if self.i >= len(t):
            raise Unreadable("an unclosed quote")
        self.i += 1

    def backtick(self) -> None:
        end = self.text.find("`", self.i + 1)
        if end < 0:
            raise Unreadable("an unclosed backtick")
        self.nested.append(self.text[self.i + 1:end])
        self.i = end + 1
        self.add(GAP)

    def single(self, ansi: bool) -> None:
        t, start = self.text, self.i + 1
        end = start
        while end < len(t) and t[end] != "'":
            end += 2 if ansi and t[end] == "\\" else 1
        if end >= len(t):
            raise Unreadable("an unclosed quote")
        body = t[start:end]
        if ansi:
            body = re.sub(r"\\(x[0-9a-fA-F]{1,2}|[0-7]{1,3}|.)", self.escape, body, flags=re.S)
        self.add(body)
        self.i = end + 1

    @staticmethod
    def escape(m: re.Match[str]) -> str:
        e = m[1]
        if e[0] == "x" and len(e) > 1:
            return chr(int(e[1:], 16))
        return chr(int(e, 8)) if e[0] in "01234567" else {"n": "\n", "t": "\t", "r": "\r"}.get(e, e)

    def read(self) -> Reader:
        t = self.text
        while self.i < len(t):
            c = t[self.i]
            if c == "\\":
                self.i += 2
                if t[self.i - 1:self.i] != "\n":
                    self.add(t[self.i - 1:self.i])
            elif c == "'":
                self.single(ansi=False)
            elif c == '"':
                self.double()
            elif t.startswith("$'", self.i):
                self.i += 1
                self.single(ansi=True)
            elif c == "$":
                self.dollar()
            elif c == "`":
                self.backtick()
            elif c == "#" and self.word is None:
                end = t.find("\n", self.i)
                self.i = len(t) if end < 0 else end
            elif c in " \t":
                self.end_word()
                self.i += 1
            elif c in "<>" or t.startswith("&>", self.i):
                self.redirect()
            elif c in ";|&()\n":
                pipe = c == "|" and not t.startswith("||", self.i)
                self.i += 2 if t[self.i:self.i + 2] in ("&&", "||", ";;", "|&") else 1
                self.end_command(pipe)
                if c in "()":
                    self.commands.append(([c], [], [], False))
            else:
                self.add(c)
                self.i += 1
        self.end_command()
        return self

    def redirect(self) -> None:
        t = self.text
        if self.word is not None and self.word.isdigit():
            self.word = None  # the 2 of 2>
        self.end_word()
        m = re.match(r"&>>?|<<<|<<-?|<>|<&|>&|>>|>\||[<>]", t[self.i:])
        assert m
        self.i += len(m[0])
        if t[self.i:self.i + 1] == "(" and m[0] in "<>":  # process substitution
            end = closing(t, self.i + 1)
            self.nested.append(t[self.i + 1:end])
            self.i = end + 1
            self.add(GAP)
            return
        if m[0] in (">&", "<&") and re.match(r"\s*[\d-]", t[self.i:]):
            self.i += len(re.match(r"\s*[\d-]+", t[self.i:])[0])
            return
        self.target = "w" if ">" in m[0] else "" if m[0] == "<<<" else "r"


# ------------------------------------------------------------ judging a command


class Guard:
    def __init__(self, patterns: list[str], root: str, cwd: str) -> None:
        self.patterns = [p.lower() for p in patterns]
        self.root, self.cwd, self.last = os.path.realpath(root), cwd, cwd
        self.branch: dict[str, str] = {}  # by folder: set by a checkout or switch earlier in the line
        self.made: set[str] = set()  # patches written by git earlier in the line
        self.before: list[str] = []  # the command before this one

    # ---- files

    def relative(self, word: str) -> str | None:
        """The path inside the repo or one of its worktrees, in lower case; None when outside or unknown."""
        if GAP in word or not word:
            return None
        full = os.path.realpath(os.path.join(self.cwd, os.path.expanduser(word)))
        if full != self.root and not full.startswith(self.root + os.sep):
            return None
        rel = os.path.relpath(full, self.root).replace(os.sep, "/")
        return re.sub(r"^\.claude/worktrees/[^/]+(?:/|$)", "", rel).lower() or None  # removing a whole worktree is fine

    def protected(self, word: str, holding: bool = True) -> str | None:
        """The protected pattern a write to `word` would touch, also when `word` is a folder holding one."""
        options = braces(word)
        if re.search(r"[*?\[]", word) and GAP not in word:
            try:
                options += [g for o in list(options) for g in glob.glob(os.path.join(self.cwd, o))]
            except (re.error, ValueError):
                pass
        for option in options:
            rel = self.relative(option)
            if rel is None or "__pycache__" in rel:
                continue
            for p in self.patterns:
                stem = p.split("*")[0].rstrip("/")
                if fnmatch.fnmatch(rel, p) or rel == stem and p != stem or holding and (rel == "." or p.startswith(rel + "/")):
                    return p
        return None

    def write(self, words: list[str], holding: bool = True) -> str | None:
        for w in words:
            hit = self.protected(w, holding)
            if hit:
                return f"{hit} is protected; open a blocked:architect issue"
        return None

    def found(self, starts: list[str], name: str) -> list[str]:
        """The protected files a `find` would reach."""
        out = []
        for start in (s for s in starts if GAP not in s):
            for folder, inside, files in os.walk(os.path.join(self.cwd, os.path.expanduser(start))):
                inside[:] = [d for d in inside if d not in (".git", ".venv", "node_modules", "worktrees")]
                out += [p for p in (os.path.join(folder, f) for f in files if fnmatch.fnmatch(f, name)) if self.protected(p, False)]
        return out

    def patch(self, files: list[str]) -> str | None:
        """Files a patch writes, read from the patch."""
        if files in ([], ["-"]):
            return None if self.before[:1] == ["git"] else AGAIN + "give the patch as a file: git apply <file>"
        for f in files:
            if f in self.made:
                continue
            try:
                text = Path(self.cwd, os.path.expanduser(f)).read_text(errors="replace")
            except (OSError, ValueError):
                return AGAIN + "the guard can't read that patch; make it first, then apply it in its own command"
            why = self.write(re.findall(r"^(?:\+\+\+|---|rename to|rename from) (?:[ab]/)?([^\t\n]+)", text, re.M), holding=False)
            if why:
                return why
        return None

    def into(self, plain: list[str], whole: bool) -> str | None:
        """Files arriving at the last path: `whole` when folders are copied with what they hold."""
        if not plain or GAP in plain[-1]:
            return None
        sources = [g for s in plain[:-1] for g in (glob.glob(os.path.join(self.cwd, s)) if "*" in s and GAP not in s else [s])]
        landing = [os.path.join(plain[-1], s.split("/")[-1]) for s in sources if not s.endswith("/")]
        folder = [plain[-1]] if whole and any(s.endswith(("/", "/.")) for s in plain[:-1]) else []
        return self.write([plain[-1]], holding=False) or self.write(landing, holding=whole) or self.write(folder)

    @staticmethod
    def key_file(word: str) -> bool:
        for part in {word, word.split("=")[-1]}:
            name = part.rstrip("/").split("/")[-1].lower()
            if name in KEY_FILES or name.startswith(".env.") and name != ".env.example":
                return True
            if name.startswith((".", "[.")) and re.search(r"[*?\[]", name) and name not in (".*", ".?*", ".[!.]*"):
                if any(fnmatch.fnmatch(k, name) for k in KEY_FILES):
                    return True
        return False

    # ---- one command line

    def line(self, text: str, depth: int = 0, names: dict[str, str] | None = None,
             pinned: dict[str, str] | None = None) -> str | None:
        if depth > 6:
            return PLAIN
        start = self.cwd
        try:
            reader = Reader(text, names or {}, pinned or {}).read()
        except Unreadable as exc:
            return AGAIN + f"the guard can't read this command ({exc}); simplify it"
        for inner in reader.nested:
            why, self.cwd = self.line(inner, depth + 1, reader.names), start
            if why:
                return why
        folders = []
        for words, writes, reads, piped in reader.commands:
            if words == ["("]:
                folders.append(self.cwd)
            elif words == [")"]:
                self.cwd = folders.pop() if folders else self.cwd
            else:
                if any(map(self.key_file, writes + reads)):
                    return KEYS
                why = self.write(writes, holding=False) or self.command(words, piped, depth, reader.names)
                if why:
                    return why
                self.made |= set(writes) if words[:1] == ["git"] else set()
                self.before = words
        if not pinned:
            for name, values in reader.loops.items():
                for value in values[1:50]:
                    self.cwd = start
                    why = self.line(text, depth + 1, names, {name: value})
                    if why:
                        return why
        return None

    def command(self, words: list[str], piped: bool, depth: int, names: dict[str, str]) -> str | None:
        while words and re.match(r"[A-Za-z_]\w*=", words[0]):
            words = words[1:]
        if not words:
            return None
        name, args = words[0].split("/")[-1], words[1:]
        if GAP in words[0]:  # an unknown program: judge it as if it were gh or git
            return None if any(GAP in a for a in args[:2]) else self.gh(args) or self.git(args)
        if name in ("command", "builtin", "exec", "nohup", "sudo", "doas", "time", "nice", "stdbuf", "caffeinate", "timeout", "gtimeout", "xargs", "script", "watch", "env", "uv", "uvx"):
            return self.wrapper(name, args, piped, depth, names)
        if name in SHELLS or name == "eval":
            return self.shell(name, args, piped, depth, names)
        if name in ("cd", "pushd"):
            if args and args[0] == "-":
                self.cwd = self.last
            elif args and GAP not in args[0]:
                self.last = self.cwd
                self.cwd = os.path.join(self.cwd, os.path.expanduser(args[0]))
            return None
        if name == "security" or name == "printenv" and (not args or "ANTHROPIC_API_KEY" in args) or name in ("set", "declare", "export", "typeset") and args in ([], ["-p"], ["-x"]):
            return KEYS
        if name in ("test", "[", "[[", "ls", "stat", "case"):  # asking whether a file or a key is there is fine
            return None
        if any(self.key_file(a) for a in self.without_text(name, args)) or any(KEY in a for a in args):
            return KEYS
        if name == "holdout.py" and "seal" in args or PYTHON.match(name) and "seal" in args and any(a.split("/")[-1] == "holdout.py" for a in args):
            return SEAL
        if name in ("grep", "egrep") and self.reaches_key(args):
            return AGAIN + "this would print a key file; use `git grep`, or add --exclude='.env*'"
        if name == "claude" and args and not args[0].startswith("--version"):
            return "start no other Claude session"
        if name in ("curl", "wget") and any("api.github.com" in a for a in args):
            return "use gh for GitHub"
        if name == "gh":
            return self.gh(args)
        if name == "git":
            return self.git(args)
        if name in ("awk", "gawk", "mawk") and "system" in " ".join(args):
            return next(filter(None, (self.line(t, depth + 1, names) for t in re.findall(r'"([^"]*)"', " ".join(args)))), None)
        if PYTHON.match(name) or name in ("node", "perl", "ruby", "osascript"):
            return self.program(name, args, piped)
        return self.files(name, args, depth, names)

    @staticmethod
    def without_text(name: str, args: list[str]) -> list[str]:
        """The arguments that can name a file it reads: not a message, a comment body, a search pattern or code."""
        if name == "git" and not {"add", "diff", "mv", "rm"} & set(args[:4]):
            return []
        text = {"gh": ("-b", "--body", "-t", "--title", "-q", "--jq", "-f", "--raw-field"), "git": ("-m", "--message", "--grep", "-S", "-G"),
                "grep": ("-A", "-B", "-C", "-m"), "rg": ("-A", "-B", "-C", "-m", "-g", "--glob")}.get(name, ())
        out, skip = [], False
        for a in args:
            if not skip and not any(a.startswith(t + "=") for t in text if t.startswith("--")):
                out.append(a)
            skip = a in text
        if name in ("grep", "egrep", "rg", "sed", "awk", "jq", "echo", "printf"):
            if name in ("echo", "printf"):
                return []
            plain = [i for i, a in enumerate(out) if not a.startswith("-")]
            if "-e" in out[:-1] and name != "jq":
                out.pop(out.index("-e") + 1)
            elif plain and "-f" not in out:
                out.pop(plain[0])
            out = [a for a in out if not a.startswith("--")]
        if PYTHON.match(name) and "-c" in out:
            del out[out.index("-c") + 1:out.index("-c") + 2]
        return out

    def reaches_key(self, args: list[str]) -> bool:
        """A recursive grep whose folder holds a key file and whose pattern would match a key line."""
        if not any(re.match(r"-[a-zA-Z]*[rR]|--(?:dereference-)?recursive", a) for a in args) or any(a.startswith(("--exclude=.", "--exclude=*", "--include")) for a in args):
            return False
        plain = [a for a in self.without_text("", args) if not a.startswith("-")]
        pattern = args[args.index("-e") + 1] if "-e" in args[:-1] else plain.pop(0) if plain else ""
        try:
            if not re.search(pattern.replace("\\|", "|"), "ANTHROPIC_API_KEY=sk-ant-api03-", re.I):
                return False
        except re.error:
            pass
        starts = [os.path.join(self.cwd, os.path.expanduser(p)) for p in plain if GAP not in p] or [self.cwd]
        return any(os.path.exists(os.path.join(p, k)) for p in starts for k in KEY_FILES)

    def wrapper(self, name: str, args: list[str], piped: bool, depth: int, names: dict[str, str]) -> str | None:
        """`env X=1 cmd`, `timeout 60 cmd`, `uv run cmd`: judge cmd."""
        valued = {"env": ("-u", "-C", "-S"), "xargs": ("-I", "-n", "-P", "-L", "-d", "-s", "-E"), "nice": ("-n",), "sudo": ("-u", "-g"), "timeout": ("-s", "-k"), "gtimeout": ("-s", "-k"),
                  "uv": ("--project", "--directory", "--python", "-p", "--with", "--env-file", "--extra", "--group", "-m", "--module"), "caffeinate": ("-t", "-w"), "watch": ("-n", "--interval")}.get(name, ())
        if any(self.key_file(a) for a in args):
            return KEYS
        if name == "uv":
            if args[:1] != ["run"]:
                return None
            args = args[1:]
        module: list[str] = []
        given = args
        while args and (args[0].startswith("-") or name == "env" and re.match(r"\w+=", args[0])):
            if args[0] in ("-m", "--module") and name == "uv":
                module = ["python", "-m"]
                args = args[1:]
                break
            args = args[2 if args[0] in valued else 1:]
        if name == "xargs" and args:  # what the pipe brings is unknown
            mark = next(((given[i + 1:] or [""])[0] if a == "-I" else a[2:] for i, a in enumerate(given) if a.startswith("-I")), None)
            args = [a.replace(mark, GAP) for a in args] if mark else [*args, GAP]
        if name in ("timeout", "gtimeout", "script") and args:
            args = args[1:]
        if not args:
            return KEYS if name == "env" else None
        return self.command(module + args, piped and name != "xargs", depth, names)

    def shell(self, name: str, args: list[str], piped: bool, depth: int, names: dict[str, str]) -> str | None:
        if name == "eval":
            text = " ".join(args)
            return PLAIN if GAP in text else self.line(text, depth + 1, names)
        for i, a in enumerate(args):
            if re.match(r"-[a-z]*c$", a) and i + 1 < len(args):
                return PLAIN if args[i + 1].strip() == GAP else self.line(args[i + 1], depth + 1, names)
        plain = [a for a in args if not a.startswith("-")]
        if plain and " " in plain[0]:  # bash <<< "a command"
            return self.line(plain[0], depth + 1, names)
        return PLAIN if piped and not plain or plain and plain[0] == GAP else None

    def program(self, name: str, args: list[str], piped: bool) -> str | None:
        """Code given on the command line. Scripts and modules are not read."""
        if "-m" in args and args[args.index("-m") + 1:][:1] == ["appeals.agent.record"]:
            return KEYS
        flag = next((a for a in args if a in ("-c", "-e")), None)
        if name == "perl" and any(re.match(r"-\w*i", a) for a in args):
            return self.write([a for a in args if not a.startswith("-")])
        if flag is None:
            return PLAIN if piped and (not args or args == ["-"]) else None
        code = args[args.index(flag) + 1] if args.index(flag) + 1 < len(args) else ""
        joined = re.sub(r"['\"]\s*\+\s*['\"]", "", code)
        texts = [m[1] or m[2] or "" for m in re.finditer(r"\"((?:[^\"\\\n]|\\.)*)\"|'((?:[^'\\\n]|\\.)*)'", joined)]
        if re.search(r"environ\s*\[|environ\.get|getenv", joined) and "ANTHROPIC_API_KEY" in joined:
            return KEYS
        if any(self.key_file(t) for t in texts if " " not in t) or re.search(r"print\((?:dict\()?os\.environ\)", code):
            return KEYS
        why = self.write(self.code_writes(joined), holding=False)
        if why:
            return why
        if re.search(r"subprocess|os\.system|popen|exec[lv]|child_process", code, re.I) or name in ("perl", "ruby") and re.search(r"system|exec|qx|`|open", code):
            flat = re.sub(r"[\"'\[\](),]+", " ", joined)
            for m in re.finditer(r"\b(gh|git)\s+[^\n;]*", flat):
                words = m[0].split()
                why = self.gh(words[1:]) if words[0] == "gh" else self.git(words[1:])
                if why:
                    return why
        return None

    @staticmethod
    def code_writes(code: str) -> list[str]:
        """Paths that Python code writes, where the path is in the code: directly or through one variable."""
        code = re.sub(r"['\"]\s*\)\s*/\s*(['\"])([^'\"]*)['\"]", r"/\2\1)", code)  # Path('a') / 'b'
        text = r"(?:(?:pathlib\.)?Path\(\s*)?['\"]([^'\"\n]*)['\"]\)?"
        names: dict[str, list[str]] = {}
        for m in re.finditer(rf"\b(\w+)\s*(?::\s*[\w.]+\s*)?=\s*{text}\s*(?=[;\n#]|$)", code):
            names.setdefault(m[1], []).append(m[2])
        for m in re.finditer(r"\bfor\s+(\w+)\s+in\s*[\[(]([^\])]*)[\])]", code):
            names.setdefault(m[1], []).extend(re.findall(r"['\"]([^'\"]*)['\"]", m[2]))
        for m in re.finditer(r"\b(\w+)\s*=\s*(?:(?:pathlib\.)?Path\(\s*)?(\w+)\)?((?:\s*/\s*['\"][^'\"]*['\"])*)\s*(?=[;\n#]|$)", code):
            tail = re.findall(r"['\"]([^'\"]*)['\"]", m[3])
            names.setdefault(m[1], []).extend(os.path.join(v, *tail) for v in list(names.get(m[2], [])))
        place = rf"(?:{text}|\b(\w+))"
        found = [m for how in (rf"open\(\s*{place}\s*,\s*(?:mode\s*=\s*)?['\"][^'\"]*[wax+]",
                               rf"{place}\)*\.(?:write_text|write_bytes|unlink|rename|touch)\(",
                               rf"{place}\)*\.open\(\s*['\"][^'\"]*[wax+]",
                               rf"(?:os\.(?:remove|unlink|rename|replace)|shutil\.(?:move|rmtree))\(\s*{place}",
                               rf"(?:os\.(?:rename|replace)|shutil\.(?:move|copy\w*))\([^,\n]*,\s*{place}")
                 for m in re.finditer(how, code)]  # fmt: skip
        return [p for m in found for p in ([m[1]] if m[1] is not None else names.get(m[2] or "", [])) if p]

    def files(self, name: str, args: list[str], depth: int, names: dict[str, str]) -> str | None:
        plain = [a for a in args if not a.startswith("-")]
        if name == "mv":
            return self.write(plain[:-1]) or self.into(plain, False)
        if name in ("rm", "unlink", "shred", "truncate", "tee", "chmod", "touch", "rmdir"):
            return self.write(plain)
        if name in ("cp", "ln", "install", "rsync"):
            into = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-t", "--target-directory")]
            whole = name == "rsync" or any(re.match(r"-[a-zA-Z]*[rRa]|--recursive|--archive", a) for a in args)
            return self.into(plain + into, whole)
        if name == "dd":
            return self.write([a[3:] for a in args if a.startswith("of=")])
        if name == "tar" and any(re.match(r"-?\w*x", a) for a in args[:1]):
            return self.write(plain, holding=False)
        if name == "patch":
            return self.patch(plain[-1:])
        if name == "sed" and any(re.match(r"-[a-zA-Z]*i|--in-place", a) for a in args):
            return self.write(plain, holding=False)
        if name == "ruff" and (args[:1] == ["format"] or {"--fix", "--fix-only"} & set(args)) and not {"--diff", "--check"} & set(args):
            hit = self.write(plain[1:], holding=False) or self.found(plain[1:] or ["."], "*.py")
            return AGAIN + "this would reformat protected files; name only your own files" if hit else None
        if name == "find":
            starts = args[:next((i for i, a in enumerate(args) if a.startswith("-")), len(args))] or ["."]
            if not {"-delete", "-exec", "-execdir", "-ok"} & set(args):
                return None
            found = self.found(starts, next((args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-name", "-iname")), "*"))
            if "-delete" in args:
                return self.write(found, holding=False)
            for i, a in enumerate(args):
                if a in ("-exec", "-execdir", "-ok") and i + 1 < len(args):
                    inner = args[i + 1:next((j for j, x in enumerate(args) if j > i and x in (";", "+")), len(args))]
                    if "{}" in inner:
                        at = inner.index("{}")
                        inner = inner[:at] + (found or ["{}"]) + inner[at + 1:]
                    why = self.command(inner, False, depth + 1, names)
                    if why:
                        return why
        return None

    # ---- gh

    def gh(self, args: list[str]) -> str | None:
        valued = ("-R", "--repo", "--hostname", "-b", "--body", "-F", "--body-file", "-t", "--title", "--add-label", "--remove-label", "-l", "--label", "--json", "-q", "--jq", "-H", "--head", "-B", "--base",
                  "-X", "--method", "-f", "--raw-field", "--field", "--input", "--header", "-L", "--limit", "-n", "--name", "-s", "--state")  # fmt: skip
        words, options, i = [], [], 0
        while i < len(args):
            a = args[i]
            if a.startswith("--") and "=" in a:
                options.append(tuple(a.split("=", 1)))
            elif a in valued and i + 1 < len(args):
                options.append((a, args[i + 1]))
                i += 1
            elif re.match(r"-[XfFRlbtH].", a):
                options.append((a[:2], a[2:].lstrip("=")))
            elif a.startswith("-"):
                options.append((a, ""))
            else:
                words.append(a)
            i += 1
        group, verb = (words + ["", ""])[:2]
        if any(k in ("--help", "-h") for k, _ in options):
            return None
        if GAP in group or group != "api" and GAP in verb:
            return PLAIN
        how = next((v.upper() for k, v in options if k in ("-X", "--method")), "")
        labels = [v for k, v in options if k == "--add-label" or k in ("--label", "-l") and verb not in ("list", "status")
                  or how != "GET" and k in ("-f", "-F", "--field", "--raw-field") and re.match(r"labels?(?:\[\])?=" if "/labels" not in verb else r"(?:labels?(?:\[\])?|name|new_name)=", v)]
        if any("architect-approved" in v.lower() for v in labels):
            return LABEL
        if any(GAP in v for v in labels):
            return PLAIN
        if group == "label" and verb in ("edit", "create", "delete") and "architect-approved" in " ".join([*words, *(v for _, v in options)]).lower():
            return LABEL
        if group == "label" and verb == "edit" and any(GAP in v for k, v in options if k in ("--name", "-n")):
            return PLAIN
        if group == "auth" and any(k in ("-t", "--show-token") for k, _ in options):
            return OWNER
        if group == "pr" and verb == "merge":
            return MERGE
        if group in ("alias", "extension", "extensions", "ext") and verb not in ("", "list", "ls"):
            return MERGE
        if group == "repo" and verb in ("edit", "delete", "rename", "archive", "unarchive", "create", "sync", "deploy-key"):
            return OWNER
        if group in ("secret", "variable", "ssh-key", "gpg-key", "auth") and verb not in ("list", "status"):
            return OWNER
        if group == "workflow" and (verb == "disable" or verb == "run" and "pages" in " ".join(words)):
            return OWNER
        return self.api(verb, options) if group == "api" else None

    def api(self, path: str, options: list[tuple[str, ...]]) -> str | None:
        fields = [v for k, v in options if k in ("-f", "-F", "--field", "--raw-field")]
        files = [v for k, v in options if k == "--input"]
        method = next((v.upper() for k, v in reversed(options) if k in ("-X", "--method")), "POST" if fields or files else "GET")
        path = unquote(path).split("?")[0].strip("/").lower()
        if path == "graphql":
            query = " ".join(fields)
            if files or query.endswith("=" + GAP) or re.search(r"query=(?:@|\0)", query):
                return PLAIN
            if re.search(r"merge|autoMerge", query) and "mutation" in query:
                return MERGE
            return OWNER if "mutation" in query and re.search(r"\0|Ref\b|createCommit|BranchProtection|updateRepository|Ruleset", query) else None
        if method == "GET":
            return None
        if path.endswith("/architect-approved"):
            return LABEL
        if re.search(r"/(?:merge|merges|auto-merge|merge-upstream)$", path):
            return MERGE
        if re.search(r"/git/|/contents(?:/|$)", path):
            return MAIN
        if re.search(r"/protection|/rulesets|/actions/(?:secrets|permissions|variables)|/keys|/collaborators|/hooks|/environments|/pages", path):
            return OWNER
        if re.fullmatch(r"repos/[^/]+/[^/]+", path):
            return OWNER
        if files and re.search(r"/labels$|/issues(?:/[^/]+)?$", path):  # the body may set labels
            try:
                body = json.loads(Path(self.cwd, os.path.expanduser(files[0])).read_text())
                found = body.get("labels", []) if isinstance(body, dict) else body
            except (OSError, ValueError):
                return AGAIN + "give --input a JSON file that exists, or use -f fields"
            if "architect-approved" in json.dumps(found).lower():
                return LABEL
        last = path.split("/")[-2:]
        if GAP in last[-1] and (last[0] not in ("issues", "comments", "labels", "milestones", "runs", "pulls")):
            return PLAIN
        return None

    # ---- git

    def git(self, args: list[str]) -> str | None:
        here, at = self.cwd, args[:]
        while at and at[0].startswith("-"):
            if at[0] in ("-C", "-c", "--git-dir", "--work-tree", "--exec-path", "--namespace"):
                value = at[1] if len(at) > 1 else ""
                if at[0] == "-c" and (why := self.setting(value.split("=")[0])):
                    return why
                if at[0] == "-C" and GAP not in value:
                    here = os.path.join(here, os.path.expanduser(value))
                at = at[2:]
            elif at[0].startswith("--config-env"):
                return HOOKS
            else:
                at = at[1:]
        if not at:
            return None
        sub, rest = at[0], at[1:]
        if GAP in sub:
            return PLAIN
        home, self.cwd = self.cwd, here
        try:
            return self.subcommand(sub, rest)
        finally:
            self.cwd = home

    @staticmethod
    def setting(key: str) -> str | None:
        key = key.lower()
        if GAP in key:
            return PLAIN
        if key in ("core.hookspath", "include.path") or key.startswith(("alias.", "includeif.")):
            return HOOKS
        return MAIN if re.match(r"push\.default$|remote\..*\.(?:push|mirror|url|pushurl)$|branch\..*\.merge$", key) else None

    def current(self) -> str | None:
        """The branch a push from here would send."""
        for folder in (Path(os.path.realpath(self.cwd)), *Path(os.path.realpath(self.cwd)).parents):
            if str(folder) in self.branch:
                return self.branch[str(folder)]
            at = folder / ".git"
            try:
                if at.is_file():
                    at = Path(folder, at.read_text().split(":", 1)[1].strip())
                if at.is_dir():
                    return (at / "HEAD").read_text().strip().replace("ref: refs/heads/", "")
            except (OSError, IndexError):
                return None
        return None

    def subcommand(self, sub: str, rest: list[str]) -> str | None:
        def long(*full: str) -> bool:
            """git accepts any prefix of a long option."""
            names = [a[2:].split("=")[0] for a in rest if a.startswith("--") and len(a) > 2]
            return any(f.startswith(n) for n in names for f in full)

        def short(letters: str, stop: str = "") -> bool:
            for i, a in enumerate(rest):
                if re.match(r"-[A-Za-z]", a) and rest[max(i - 1, 0)] not in (("-m", "-F", "--message") if i else ()):
                    for c in a[1:]:
                        if c in letters:
                            return True
                        if c in stop:
                            break
            return False

        plain = [a for a in rest if not a.startswith("-")]
        if sub == "push":
            if long("no-verify"):
                return HOOKS
            if long("force", "force-with-lease", "force-if-includes", "mirror", "delete", "all", "branches", "prune") or short("fd", "o"):
                return MAIN
            if any(GAP in a for a in rest):
                return PLAIN
            here = self.current()
            if here == "main" and (len(plain) < 2 or {"HEAD", "@", BRANCH, "HEAD:HEAD"} & set(plain[1:])):
                return MAIN
            for ref in plain[1:]:
                to = re.sub(r"^(?:refs/)?heads/", "", ref.split(":")[-1])
                if ref.startswith(("+", ":")) or "*" in ref or to.lower() == "main":
                    return MAIN
            return None
        if sub in ("checkout", "switch") and "--" not in rest:
            new = next((rest[i + 1] for i, a in enumerate(rest[:-1]) if a in ("-b", "-B", "-c", "-C", "--create", "--orphan")), None)
            if new or len(plain) == 1:
                self.branch[os.path.realpath(self.cwd)] = new or plain[0]
        if sub == "symbolic-ref" and len(plain) < 2:
            return None
        if sub == "rebase":
            for i, a in enumerate(rest):
                does = a.split("=", 1)[1] if a.startswith("--exec=") else (rest[i + 1:] or [""])[0] if a in ("-x", "--exec") else a[2:] if a.startswith("-x") else ""
                why = self.line(does, 1)
                if why:
                    return why
        if sub in ("commit", "merge", "rebase", "am", "cherry-pick", "revert", "pull"):
            return HOOKS if long("no-verify") or sub == "commit" and short("n", "mFCctu") else None
        if sub == "config":
            reading = {"--get", "--list", "-l", "--get-all", "--get-regexp", "list", "get"} & set(rest)
            keys = [a for a in plain if "." in a or GAP in a][:1]
            return None if reading or len(plain) < 2 and "--unset" not in rest else next(filter(None, map(self.setting, keys)), None)
        if sub == "branch":
            return MAIN if any(re.fullmatch(r"(?:-u|--set-upstream-to=?)?(?:origin/|refs/remotes/origin/)main", a) for a in rest) and (short("u") or long("set-upstream-to")) else None
        if sub == "bisect" and rest[:1] == ["run"]:
            return self.command(rest[1:], False, 1, {})
        if sub in ("update-ref", "symbolic-ref", "filter-branch", "replace"):
            return MAIN
        if sub == "remote":
            return OWNER if plain[:1] and plain[0] not in ("show", "update", "get-url", "prune") else None
        if sub == "clean":
            return "git clean -x deletes ignored files such as the denylist" if short("xX", "e") and not short("n", "e") else None
        if sub == "mv":
            return self.write(plain[:-1]) or self.into(plain, False)
        if sub == "rm":
            return self.write(plain)
        if sub == "apply" and not {"--check", "--stat", "--numstat"} & set(rest):
            return self.patch(plain)
        if sub in ("checkout", "restore"):  # undoing your own change to a protected file is fine; another version is not
            source = next((a.split("=", 1)[1] for a in rest if a.startswith("--source=")), None)
            if source is None and sub == "restore":
                source = next((a[2:] for a in rest if re.match(r"-s.", a)), None)
            at = next((i for i, a in enumerate(rest) if a in ("-s", "--source")), None)
            if at is not None and sub == "restore":
                source = (rest[at + 1:] or [""])[0]
            if sub == "checkout" and "--" in rest:
                source = next((a for a in rest[:rest.index("--")] if not a.startswith("-")), None)
            elif sub == "checkout" and not short("bB"):
                source = plain[0] if len(plain) > 1 else None
            return None if source in (None, "HEAD", "main", "origin/main") else self.write([a for a in plain if a != source])
        return None


def verdict(command: str, patterns: list[str], root: str | None = None, cwd: str | None = None) -> str | None:
    """Why the command is blocked, or None."""
    top = root or os.environ.get("CLAUDE_PROJECT_DIR") or str(Path(__file__).resolve().parents[2])
    return Guard(patterns, top, cwd or top).line(command)


def main() -> int:
    payload = json.load(sys.stdin)
    command = payload.get("tool_input", {}).get("command") or ""
    root = os.environ.get("CLAUDE_PROJECT_DIR", ".")
    lines = (Path(root) / ".claude/protected-paths.txt").read_text().splitlines()
    try:
        why = verdict(command, [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")], root, payload.get("cwd"))
    except Exception as exc:  # noqa: BLE001 - whatever went wrong, the command doesn't run
        why = AGAIN + f"the guard failed on this command ({type(exc).__name__}); write it more simply"
    if why and why.startswith(AGAIN):
        print(f"NOT RUN. {why}. Changing the command is allowed here. If it's blocked twice more, report it in the PR.", file=sys.stderr)
        return 2
    if why:
        print(f"BLOCKED: {why}. Don't look for another way; report it in the PR.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
