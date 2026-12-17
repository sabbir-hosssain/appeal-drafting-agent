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

MERGE = "merge only with: uv run python scripts/merge_pr.py <number>"
MAIN = "no force pushes, deletes or pushes to main"
HOOKS = "hooks stay on"
LABEL = "only the architect uses that label"
OWNER = "repository settings and credentials are the architect's"
KEYS = "agents never touch the key, denylist or holdout-key files; live runs go through scripts/live.py"
SEAL = "the test split is sealed by the architect"
PLAIN = "this hides what will run; write the command out plainly"
KEY_FILES = (".env", ".redaction-denylist", ".appeal-holdout-key")
GAP = "\0"  # stands for text the guard cannot work out
KEY = "\1"  # stands for the API key, where the shell would put its value
SHELLS = ("sh", "bash", "zsh", "dash", "ksh", "fish")
PYTHON = re.compile(r"python[\d.]*$")


class Unreadable(Exception):
    pass


# ------------------------------------------------------------ reading a command


def closing(text: str, start: int) -> int:
    """The index of the `)` that closes the `(` just before `start`."""
    depth, i = 1, start
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 1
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


class Reader:
    """Splits a command line into simple commands: lists of words, plus the files each one writes to."""

    def __init__(self, text: str, names: dict[str, str], pinned: dict[str, str]) -> None:
        self.text, self.names, self.i = text, {**names, **pinned}, 0
        self.pinned = pinned  # a loop variable held at one of its values
        self.loops: dict[str, list[str]] = {}
        self.commands: list[tuple[list[str], list[str], bool]] = []  # words, written files, fed by a pipe
        self.nested: list[str] = []
        self.words: list[str] = []
        self.writes: list[str] = []
        self.word: str | None = None
        self.target = ""  # what the next word is: "" a word, "w" a file written, "r" a file read
        self.piped = False

    def add(self, text: str) -> None:
        self.word = (self.word or "") + text

    def end_word(self) -> None:
        if self.word is not None:
            if self.target == "w":
                self.writes.append(self.word)
            else:
                self.words.append(self.word)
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
        for w in list(self.words):  # NAME=value with no command after it sets a variable for the rest of the line
            m = re.match(r"([A-Za-z_]\w*)=(.*)$", w, re.S)
            if not m or len([x for x in self.words if not re.match(r"[A-Za-z_]\w*=", x)]):
                break
            self.names[m[1]] = m[2]
        if self.words or self.writes:
            self.commands.append((self.words, self.writes, self.piped))
        self.words, self.writes, self.piped = [], [], pipe

    def dollar(self) -> None:
        t, i = self.text, self.i
        if t.startswith("$((", i):
            end = t.find("))", i)
            self.i = len(t) if end < 0 else end + 2
            self.add(GAP)
        elif t.startswith("$(", i):
            end = closing(t, i + 2)
            self.nested.append(t[i + 2:end])
            self.i = end + 1
            self.add(GAP)
        elif t.startswith("${", i):
            end = t.find("}", i)
            if end < 0:
                raise Unreadable("an unclosed ${")
            m = re.match(r"(\w+)(?::?[-=](.*))?$", t[i + 2:end], re.S)
            name, default = (m[1], m[2]) if m else ("", None)
            self.i = end + 1
            self.add(self.names.get(name, KEY if name == "ANTHROPIC_API_KEY" else GAP if default is None else default))
        else:
            m = re.match(r"\$(\w+|[@*#?$!-])", t[i:])
            self.i += len(m[0]) if m else 1
            self.add(self.names.get(m[1], KEY if m[1] == "ANTHROPIC_API_KEY" else GAP) if m else "$")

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
                self.dollar()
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
        self.target = "w" if ">" in m[0] else "r"


# ------------------------------------------------------------ judging a command


class Guard:
    def __init__(self, patterns: list[str], root: str, cwd: str) -> None:
        self.patterns = [p.lower() for p in patterns]
        self.root, self.cwd = os.path.realpath(root), cwd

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
        options = [word]
        if re.search(r"[*?\[]", word) and GAP not in word:
            options += glob.glob(os.path.join(self.cwd, word))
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
        for start in starts:
            for folder, inside, files in os.walk(os.path.join(self.cwd, os.path.expanduser(start))):
                inside[:] = [d for d in inside if d not in (".git", ".venv", "node_modules", "worktrees")]
                out += [p for p in (os.path.join(folder, f) for f in files if fnmatch.fnmatch(f, name)) if self.protected(p, False)]
        return out

    def patch(self, files: list[str]) -> str | None:
        """Files a patch writes, read from the patch."""
        if not files:
            return "give the patch as a file: git apply <file>"
        for f in files:
            try:
                text = Path(self.cwd, os.path.expanduser(f)).read_text(errors="replace")
            except (OSError, ValueError):
                return "the guard can't read that patch; make it first, then apply it in its own command"
            why = self.write(re.findall(r"^(?:\+\+\+|---|rename to|rename from) (?:[ab]/)?([^\t\n]+)", text, re.M), holding=False)
            if why:
                return why
        return None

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
            return f"the guard can't read this command ({exc}); simplify it"
        for inner in reader.nested:
            why = self.line(inner, depth + 1, reader.names)
            if why:
                return why
        for words, writes, piped in reader.commands:
            if any(self.key_file(w) for w in writes):
                return KEYS
            why = self.write(writes, holding=False) or self.command(words, piped, depth, reader.names)
            if why:
                return why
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
            if words[0].startswith("ANTHROPIC_API_KEY="):
                return KEYS
            words = words[1:]
        if not words:
            return None
        name, args = words[0].split("/")[-1], words[1:]
        if GAP in words[0]:  # an unknown program: judge it as if it were gh or git
            return None if any(GAP in a for a in args[:2]) else self.gh(args) or self.git(args)
        if name in ("command", "builtin", "exec", "nohup", "sudo", "doas", "time", "nice", "stdbuf", "caffeinate", "timeout", "xargs", "env", "uv", "uvx"):
            return self.wrapper(name, args, piped, depth, names)
        if name in SHELLS or name == "eval":
            return self.shell(name, args, piped, depth, names)
        if name == "cd":
            if args and GAP not in args[0]:
                self.cwd = os.path.join(self.cwd, os.path.expanduser(args[0]))
            return None
        if name in ("printenv", "security") or name in ("set", "declare", "export", "typeset") and args in ([], ["-p"], ["-x"]):
            return KEYS
        looked_at = self.without_text(name, args)
        if any(self.key_file(a) for a in looked_at) or any(KEY in a for a in args):
            return KEYS
        if any(a.split("/")[-1] == "holdout.py" for a in words) and "seal" in args:
            return SEAL
        if name == "claude" and args and not args[0].startswith("--version"):
            return "start no other Claude session"
        if name in ("curl", "wget") and any("api.github.com" in a for a in args):
            return "use gh for GitHub"
        if name == "gh":
            return self.gh(args)
        if name == "git":
            return self.git(args)
        if PYTHON.match(name) or name in ("node", "perl", "ruby", "osascript"):
            return self.program(name, args, piped)
        return self.files(name, args, depth, names)

    @staticmethod
    def without_text(name: str, args: list[str]) -> list[str]:
        """The arguments that can name a file: not a message, a comment body, a search pattern or code."""
        text = {"gh": ("-b", "--body", "-t", "--title", "-q", "--jq", "-f", "--raw-field"), "git": ("-m", "--message", "--grep", "-S", "-G")}.get(name, ())
        out, skip = [], False
        for a in args:
            if not skip and not any(a.startswith(t + "=") for t in text if t.startswith("--")):
                out.append(a)
            skip = a in text
        if name in ("grep", "egrep", "rg", "sed", "awk", "jq", "echo", "printf"):
            if name in ("echo", "printf"):
                return []
            plain = [i for i, a in enumerate(out) if not a.startswith("-")]
            if plain and "-e" not in out and "-f" not in out:
                out.pop(plain[0])
            elif "-e" in out:
                out.pop(out.index("-e") + 1)
        if PYTHON.match(name) and "-c" in out:
            del out[out.index("-c") + 1:out.index("-c") + 2]
        return out

    def wrapper(self, name: str, args: list[str], piped: bool, depth: int, names: dict[str, str]) -> str | None:
        """`env X=1 cmd`, `timeout 60 cmd`, `uv run cmd`: judge cmd."""
        valued = {"env": ("-u", "-C", "-S"), "xargs": ("-I", "-n", "-P", "-L", "-d", "-s", "-E"), "nice": ("-n",), "sudo": ("-u", "-g"), "timeout": ("-s", "-k"),
                  "uv": ("--project", "--directory", "--python", "-p", "--with", "--env-file", "--extra", "--group", "-m", "--module"), "caffeinate": ("-t", "-w")}.get(name, ())
        if any(self.key_file(a) for a in args):
            return KEYS
        if name == "uv":
            if args[:1] != ["run"]:
                return None
            args = args[1:]
        module: list[str] = []
        while args and (args[0].startswith("-") or name == "env" and re.match(r"\w+=", args[0])):
            if args[0].startswith("ANTHROPIC_API_KEY="):
                return KEYS
            if args[0] in ("-m", "--module") and name == "uv":
                module = ["python", "-m"]
                args = args[1:]
                break
            args = args[2 if args[0] in valued else 1:]
        if name == "timeout" and args:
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
        if any(self.key_file(t) for t in texts if " " not in t):
            return KEYS
        if re.search(r"write_text|write_bytes|unlink|rename|os\.replace|rmtree|shutil|open\([^)]*['\"][wax]", code):
            why = self.write([t for t in texts if re.fullmatch(r"[\w./~-]*[./][\w./-]+", t)], holding=False)
            if why:
                return why
        if re.search(r"subprocess|os\.system|popen|exec[lv]|child_process", code, re.I):
            flat = re.sub(r"[\"'\[\](),]+", " ", joined)
            for m in re.finditer(r"\b(gh|git)\s+[^\n;]*", flat):
                words = m[0].split()
                why = self.gh(words[1:]) if words[0] == "gh" else self.git(words[1:])
                if why:
                    return why
        return None

    def files(self, name: str, args: list[str], depth: int, names: dict[str, str]) -> str | None:
        plain = [a for a in args if not a.startswith("-")]
        if name in ("rm", "mv", "unlink", "shred", "truncate", "tee", "chmod", "touch", "rmdir"):
            return self.write(plain)
        if name in ("cp", "ln", "install", "rsync"):
            into = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-t", "--target-directory")] or plain[-1:]
            names_in = [os.path.join(into[0], s.split("/")[-1]) for s in plain[:-1]] if into and GAP not in into[0] else []
            return self.write(into + names_in, holding=False)
        if name == "dd":
            return self.write([a[3:] for a in args if a.startswith("of=")])
        if name == "tar" and any(re.match(r"-?\w*x", a) for a in args[:1]):
            return self.write(plain, holding=False)
        if name == "patch":
            return self.patch(plain[-1:])
        if name == "sed" and any(re.match(r"-[a-zA-Z]*i|--in-place", a) for a in args):
            return self.write(plain, holding=False)
        if name == "ruff" and (args[:1] == ["format"] or "--fix" in args) and not {"--diff", "--check"} & set(args):
            why = self.write(plain[1:] or ["."])
            return "this would reformat protected files; name only your own files" if why else None
        if name == "find":
            starts = args[:next((i for i, a in enumerate(args) if a.startswith("-")), len(args))] or ["."]
            found = self.found(starts, args[args.index("-name") + 1] if "-name" in args[:-1] else "*")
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
                  "-X", "--method", "-f", "--raw-field", "--field", "--input", "--header", "-L", "--limit", "-s", "--state")  # fmt: skip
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
        if GAP in group or group != "api" and GAP in verb:
            return PLAIN
        labels = [v for k, v in options if k in ("--add-label", "--label", "-l")
                  or k in ("-f", "-F", "--field", "--raw-field") and re.match(r"(?:labels?(?:\[\])?|name)=", v)]
        if any("architect-approved" in v.lower() for v in labels):
            return LABEL
        if any(GAP in v for v in labels):
            return PLAIN
        if group == "pr" and verb == "merge":
            return MERGE
        if group in ("alias", "extension", "extensions", "ext") and verb not in ("", "list", "ls"):
            return MERGE
        if group == "repo" and verb in ("edit", "delete", "rename", "archive", "unarchive", "create", "sync", "deploy-key"):
            return OWNER
        if group in ("secret", "variable", "ssh-key", "gpg-key", "auth") and verb not in ("list", "status"):
            return OWNER
        if group == "workflow" and verb == "disable":
            return OWNER
        return self.api(verb, options) if group == "api" else None

    @staticmethod
    def api(path: str, options: list[tuple[str, ...]]) -> str | None:
        fields = [v for k, v in options if k in ("-f", "-F", "--field", "--raw-field")]
        files = [v for k, v in options if k == "--input"]
        method = next((v.upper() for k, v in reversed(options) if k in ("-X", "--method")), "POST" if fields or files else "GET")
        path = path.split("?")[0].strip("/").lower()
        if path == "graphql":
            query = " ".join(fields)
            if files or GAP in query or any(v.split("=", 1)[-1].startswith("@") for v in fields):
                return PLAIN
            if re.search(r"merge|autoMerge", query) and "mutation" in query:
                return MERGE
            return OWNER if "mutation" in query and re.search(r"Ref\b|createCommit|BranchProtection|updateRepository|Ruleset", query) else None
        if method == "GET":
            return None
        if re.search(r"/(?:merge|merges|auto-merge|merge-upstream)$", path):
            return MERGE
        if re.search(r"/git/|/contents(?:/|$)", path):
            return MAIN
        if re.search(r"/protection|/rulesets|/actions/(?:secrets|permissions|variables)|/keys|/collaborators|/hooks|/environments", path):
            return OWNER
        if re.fullmatch(r"repos/[^/]+/[^/]+", path):
            return OWNER
        if files and path.endswith("/labels"):
            return "name the label on the command line"
        last = path.split("/")[-2:]
        if GAP in path and (GAP in last[-1] and last[0] not in ("issues", "comments", "labels", "milestones", "runs", "pulls") or GAP in path.split("/")[0]):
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

    def subcommand(self, sub: str, rest: list[str]) -> str | None:
        def long(*full: str) -> bool:
            """git accepts any prefix of a long option."""
            names = [a[2:].split("=")[0] for a in rest if a.startswith("--") and len(a) > 2]
            return any(f.startswith(n) for n in names for f in full)

        def short(letters: str, stop: str = "") -> bool:
            for a in rest:
                if re.match(r"-[A-Za-z]", a):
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
            for ref in plain[1:]:
                to = re.sub(r"^refs/heads/", "", ref.split(":")[-1])
                if ref.startswith(("+", ":")) or "*" in ref or to.lower() == "main":
                    return MAIN
            return None
        if sub in ("commit", "merge", "rebase", "am", "cherry-pick", "revert", "pull"):
            return HOOKS if long("no-verify") or sub == "commit" and short("n", "mFCct") else None
        if sub == "config":
            reading = {"--get", "--list", "-l", "--get-all", "--get-regexp", "list", "get"} & set(rest)
            keys = [a for a in plain if "." in a or GAP in a][:1]
            return None if reading or len(plain) < 2 and "--unset" not in rest else next(filter(None, map(self.setting, keys)), None)
        if sub == "branch":
            return MAIN if any(re.fullmatch(r"(?:-u|--set-upstream-to=?)?(?:origin/|refs/remotes/origin/)main", a) for a in rest) and (short("u") or long("set-upstream-to")) else None
        if sub in ("update-ref", "symbolic-ref", "filter-branch", "replace"):
            return MAIN
        if sub == "remote":
            return OWNER if plain[:1] and plain[0] not in ("show", "update", "get-url", "prune") else None
        if sub == "clean":
            return "git clean -x deletes ignored files such as the denylist" if short("xX", "e") else None
        if sub in ("rm", "mv"):
            return self.write(plain)
        if sub == "apply" and not {"--check", "--stat", "--numstat"} & set(rest):
            return self.patch(plain)
        if sub in ("checkout", "restore"):  # undoing your own change to a protected file is fine; another version is not
            source = next((a.split("=", 1)[1] for a in rest if a.startswith("--source=")), None)
            if source is None and "-s" in rest and sub == "restore":
                source = (rest[rest.index("-s") + 1:] or [""])[0]
            if sub == "checkout" and "--" in rest:
                source = next((a for a in rest[:rest.index("--")] if not a.startswith("-")), None)
            elif sub == "checkout" and not short("bB"):
                source = plain[0] if len(plain) > 1 else None
            return None if source in (None, "HEAD", "origin/main") else self.write([a for a in plain if a != source])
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
    why = verdict(command, [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")], root, payload.get("cwd"))
    if why:
        print(f"BLOCKED: {why}. Don't work around this; report it in the PR.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
