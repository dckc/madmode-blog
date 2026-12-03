#!/usr/bin/env python3
"""Upload photos dropped into a folder to archive.org.

Each subfolder of the inbox becomes an archive.org item named
PREFIX-<folder>; loose files at the top go into PREFIX-photos-YYYY-MM.
Once an item's upload succeeds, its files move to the done folder,
in a subfolder named for the item.

Usage: ia_drop.py INBOX DONE NOTICES [--prefix dckc] [--settle 30]

Uploading runs the `ia` command (from the internetarchive package),
so `ia configure` must have been run once.

Notices for the desktop are appended to the NOTICES file, for
something outside the sandbox to show (ia-drop-notify).
"""

import logging
import re
from html import escape
from shutil import copyfileobj

import yaml

LICENSE = "https://creativecommons.org/licenses/by/4.0/"


def item_id(prefix, name):
    """archive.org identifier for a folder name.

    Identifiers allow letters, digits, `.`, `_`, `-`; up to 100 chars.

    >>> item_id("dckc", "pdtv26 build 1")
    'dckc-pdtv26-build-1'
    >>> item_id("dckc", "TV: Box/Back!")
    'dckc-tv-box-back'
    """
    slug = re.sub(r"[^a-z0-9._-]+", "-", name.lower()).strip("-.")
    return f"{prefix}-{slug}"[:100]


ABOUT = "about-ia-drop.md"


def not_for_upload(rel):
    """Hidden files, and the note at the top that says what the inbox is.

    >>> [not_for_upload(r) for r in [".directory", ABOUT, "a.jpg", "d/" + ABOUT]]
    [True, True, False, False]
    """
    return hidden(rel.rpartition("/")[2]) or rel == ABOUT


def hidden(name):
    """Hidden files and folders are not for upload.

    >>> [hidden(n) for n in [".directory", "a.jpg"]]
    [True, False]
    """
    return name.startswith(".")


def partial(name):
    """Partly written files mean a copy is still arriving.

    >>> [partial(n) for n in ["b.jpg.part", "c.crdownload", "a.jpg"]]
    [True, True, False]
    """
    return name.endswith((".part", ".crdownload", "~"))


def plan(entries, prefix, today):
    """Group relative file paths into items.

    >>> from datetime import date
    >>> plan(["a.jpg", "pdtv26 build/b.jpg", "pdtv26 build/sub/c.jpg"],
    ...      "dckc", date(2026, 12, 2))
    {'dckc-photos-2026-12': ['a.jpg'], 'dckc-pdtv26-build': ['pdtv26 build/b.jpg', 'pdtv26 build/sub/c.jpg']}
    """
    items = {}
    for rel in sorted(entries):
        top, sep, _ = rel.partition("/")
        ident = item_id(prefix, top) if sep else f"{prefix}-photos-{today:%Y-%m}"
        items.setdefault(ident, []).append(rel)
    return items


def default_title(base, today):
    """The folder name as typed, not the item id, which lost its case.

    >>> from datetime import date
    >>> default_title("Ultimate DIY TV remote", date(2026, 12, 2))
    'Ultimate DIY TV remote'
    >>> default_title("", date(2026, 12, 2))
    'photos 2026-12'
    """
    return base or f"photos {today:%Y-%m}"


def base_and_names(files):
    """Where to upload from, so remote names leave out the item's folder.

    >>> base_and_names(["pdtv26 build/b.jpg", "pdtv26 build/sub/c.jpg"])
    ('pdtv26 build', ['b.jpg', 'sub/c.jpg'])
    >>> base_and_names(["a.jpg", "b.jpg"])
    ('', ['a.jpg', 'b.jpg'])
    """
    if "/" not in files[0]:
        return "", files
    return files[0].partition("/")[0], [f.partition("/")[2] for f in files]


INFO = "info.md"

DEFAULTS = {
    "mediatype": "image",
    "collection": "opensource_image",
    "licenseurl": LICENSE,
}


def parse_info(text):
    """An item's metadata from its info.md: YAML front matter, with
    archive.org field names (title, creator, date, language, subject,
    ...), then the description as the body.

    >>> parse_info('''---
    ... title: Ultimate DIY TV remote
    ... creator: Dan Connolly
    ... date: 2026-11-21
    ... language: eng
    ... subject: [tv, diy, raspberry pi pico]
    ... ---
    ... A Pi Pico as an IR remote.
    ...
    ... More soon.
    ... ''')
    {'title': 'Ultimate DIY TV remote', 'creator': 'Dan Connolly', 'date': '2026-11-21', 'language': 'eng', 'subject': ['tv', 'diy', 'raspberry pi pico'], 'description': 'A Pi Pico as an IR remote.\\n\\nMore soon.'}

    Without front matter, it's all description:

    >>> parse_info("just words")
    {'description': 'just words'}

    The template, as is, has nothing to upload: blank fields and
    <!-- comments --> drop out.

    >>> parse_info('''---
    ... date:
    ... subject: []
    ... ---
    ... <!-- What these photos show -->
    ... ''')
    {'subject': []}
    """
    head, body = {}, text
    if text.startswith("---\n"):
        fm, sep, rest = text[4:].partition("\n---\n")
        if sep:
            head, body = yaml.safe_load(fm) or {}, rest
    meta = {k: _text(v) for k, v in head.items() if v is not None}
    body = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL).strip()
    if body:
        meta["description"] = body
    return meta


def _text(v):
    """YAML values as archive.org metadata: text, or lists of text.

    >>> from datetime import date
    >>> [_text(date(2026, 11, 21)), _text(["a", 1])]
    ['2026-11-21', ['a', '1']]
    """
    return [str(x) for x in v] if isinstance(v, list) else str(v)


def info_lacks(meta):
    """What archive.org's web uploader asks for that info.md lacks.

    >>> info_lacks({})
    ['a description', 'subject (tags)']
    >>> info_lacks({"description": "x", "subject": "y"})
    []
    """
    want = [("description", "a description"), ("subject", "subject (tags)")]
    return [what for k, what in want if not meta.get(k)]


def as_html(description):
    """archive.org descriptions are HTML, and a header value can't hold
    newlines.

    >>> as_html("one\\ntwo\\n\\nthree & <four>")
    '<p>one two</p><p>three &amp; &lt;four&gt;</p>'
    """
    paras = [" ".join(p.split("\n")) for p in description.split("\n\n")]
    return "".join(f"<p>{escape(p.strip(), quote=False)}</p>" for p in paras)


def upload_args(ident, names, meta):
    """Arguments to `ia upload` to upload names to item ident.

    --checksum skips files already there, so a retry after a partial
    failure doesn't send them twice. A list (subject, creator, ...)
    becomes one --metadata per value.

    >>> upload_args("dckc-x", ["a.jpg"], {"subject": ["t1", "t2"]})
    ['dckc-x', 'a.jpg', '--checksum', '--retries', '10', '--metadata', 'subject:t1', '--metadata', 'subject:t2']
    >>> upload_args("dckc-x", [], {"description": "a\\nb"})[-1]
    'description:<p>a b</p>'
    """
    args = [ident, *names, "--checksum", "--retries", "10"]
    for k, v in meta.items():
        for x in v if isinstance(v, list) else [v]:
            args += ["--metadata", f"{k}:{as_html(x) if k == 'description' else x}"]
    return args


def settled(snapshot, sleep, quiet_s):
    """Wait until nothing in the inbox changes for quiet_s seconds.

    Returns the ready files, or [] while any are still arriving.

    >>> snaps = iter([{"a": 1}, {"a": 2}, {"a": 2}])
    >>> settled(lambda: next(snaps), lambda s: None, 30)
    ['a']
    >>> settled(lambda: {"a": 1, "b.part": None}, lambda s: None, 30)
    []
    """
    before = snapshot()
    while True:
        sleep(quiet_s)
        now = snapshot()
        if now == before:
            if any(v is None for v in now.values()):
                return []
            return list(now)
        before = now


def prune_order(files):
    """Folders holding files, and their ancestors, each once, deepest
    first: the order to remove them in once emptied.

    Two files in one folder name it once (removing it twice crashed):

    >>> prune_order(["d/info.md", "d/p1.jpg", "d/sub/c.jpg", "top.jpg"])
    ['d/sub', 'd']
    """
    dirs = set()
    for rel in files:
        parts = rel.split("/")[:-1]
        dirs |= {"/".join(parts[:i]) for i in range(1, len(parts) + 1)}
    return sorted(dirs, key=lambda d: (-d.count("/"), d))


class Inbox:
    """The drop folder: see what has arrived; hand files on once uploaded."""

    def __init__(self, root):
        self.__root = root

    def snapshot(self):
        """{relative path: (size, mtime)}, or None for a partial file."""
        out = {}
        todo = [self.__root]
        while todo:
            for p in todo.pop().iterdir():
                if not_for_upload(p.relative_to(self.__root).as_posix()):
                    continue
                if p.is_dir():
                    todo.append(p)
                    continue
                rel = p.relative_to(self.__root).as_posix()
                st = p.stat()
                out[rel] = None if partial(p.name) else (st.st_size, st.st_mtime_ns)
        return out

    def folder(self, base):
        return self.__root / base

    def info(self, base):
        """Text of base/info.md, or None."""
        p = self.__root / base / INFO
        return p.read_text(encoding="utf-8") if p.is_file() else None

    def hand_on(self, files, dest):
        """Move files to dest, then prune emptied folders.

        Copy, then unlink, rather than rename: in the sandbox, inbox and
        done are separate bind mounts, and rename across them fails (EXDEV).
        """
        for rel in files:
            src = self.__root / rel
            to = dest / (rel.partition("/")[2] or rel)
            to.parent.mkdir(parents=True, exist_ok=True)
            with src.open("rb") as i, to.open("wb") as o:
                copyfileobj(i, o)
            src.unlink()
        for rel in prune_order(files):
            d = self.__root / rel
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()


class Command:
    """One program, with its leading arguments fixed.

    >>> echo = Command(lambda cmd, cwd: cmd, "ia", "upload")
    >>> echo("x", cwd=None)
    ['ia', 'upload', 'x']
    """

    def __init__(self, run, *leading):
        self.__run = run
        self.__leading = leading

    def __call__(self, *args, cwd):
        return self.__run([*self.__leading, *args], cwd=cwd)


class Uploader:
    """Uploads to archive.org, given `ia upload` and nothing more."""

    def __init__(self, ia_upload):
        self.__ia_upload = ia_upload

    def upload(self, cwd, ident, names, meta):
        logging.info("uploading %d file(s) to %s", len(names), ident)
        result = self.__ia_upload(*upload_args(ident, names, meta), cwd=cwd)
        if result.returncode != 0:
            logging.error("upload FAILED (%d): %s", result.returncode, ident)
        return result.returncode == 0


class Notices:
    """Lines for the desktop, appended to one file."""

    def __init__(self, path):
        self.__path = path

    def add(self, msg):
        logging.info("%s", msg)
        with self.__path.open("a") as f:
            f.write(msg + "\n")


def drain(inbox, done, uploader, notices, prefix, quiet_s, sleep, today):
    """Upload whatever has settled in the inbox until nothing is left.

    An item waits in the inbox until its info.md gives a description and
    subject. After a failed upload, stop: archive.org may be refusing
    (spam flag, overload), and more requests won't help.
    """
    waiting = set()
    while True:
        ready = settled(inbox.snapshot, sleep, quiet_s)
        items = {k: v for k, v in plan(ready, prefix, today()).items() if k not in waiting}
        if not items:
            return True
        for ident, files in items.items():
            base, names = base_and_names(files)
            text = inbox.info(base)
            meta = parse_info(text) if text is not None else {}
            lacks = info_lacks(meta)
            if lacks:
                waiting.add(ident)
                where = f"{base or 'the inbox'}/{INFO}"
                notices.add(f"{ident} waits for {where} with {' and '.join(lacks)}")
                continue
            meta = {"title": default_title(base, today()), **DEFAULTS, **meta}
            photos = [n for n in names if n != INFO]
            if not uploader.upload(inbox.folder(base), ident, photos, meta):
                notices.add(f"upload FAILED: {ident}; see journalctl --user -u ia-drop")
                return False
            inbox.hand_on(files, done / ident)
            notices.add(f"{len(photos)} photo(s) → https://archive.org/details/{ident}")


def main(argv, cwd, run, sleep, today):
    args = argv[1:]
    opts = {"--prefix": "dckc", "--settle": "30"}
    pos = []
    while args:
        a = args.pop(0)
        if a in opts:
            opts[a] = args.pop(0)
        else:
            pos.append(a)
    inbox, done, notices = (cwd / p for p in pos)

    ok = drain(
        Inbox(inbox), done, Uploader(Command(run, "ia", "upload")), Notices(notices),
        opts["--prefix"], float(opts["--settle"]), sleep, today,
    )  # fmt: skip
    return 0 if ok else 1


if __name__ == "__main__":

    def _script_io():
        from datetime import date
        from pathlib import Path
        from subprocess import run
        from sys import argv
        from time import sleep

        logging.basicConfig(level=logging.INFO, format="%(message)s")
        return main(
            argv=list(argv),
            cwd=Path.cwd(),
            run=run,
            sleep=sleep,
            today=date.today,
        )

    raise SystemExit(_script_io())
