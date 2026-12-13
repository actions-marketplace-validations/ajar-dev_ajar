"""Local files of `apply`: the undo record and the suggested workflow patch.

They live outside any repository, under $XDG_STATE_HOME/ajar (default ~/.local/state/ajar), or under
AJAR_STATE_DIR when set (the tests use a temporary one). Files are readable only by their owner.
"""
from __future__ import annotations

import json
import os
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path

STATE_DIR_ENV = "AJAR_STATE_DIR"


def state_dir() -> Path:
    explicit = os.environ.get(STATE_DIR_ENV)
    if explicit:
        return Path(explicit)
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "ajar"


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")


class UnsafeStateDir(OSError):
    """The folder for Ajar's local files can be changed by someone else."""


def _check_private(folder: Path) -> None:
    """Refuse a folder that another user could write to or that belongs to another user (POSIX only)."""
    if os.name == "nt":
        return
    info = folder.stat()
    if not stat.S_ISDIR(info.st_mode):
        raise UnsafeStateDir(f"{folder} is not a folder")
    if info.st_uid != os.getuid():
        raise UnsafeStateDir(f"{folder} belongs to another user; Ajar will not keep its files there")
    if info.st_mode & 0o022:
        raise UnsafeStateDir(f"{folder} can be written by other users; run: chmod 700 {folder}")


def new_path(kind: str, repo: str, suffix: str) -> Path:
    """A file name that names the repository and the time, and never overwrites an older one."""
    folder = state_dir() / kind
    state_dir().parent.mkdir(parents=True, exist_ok=True)
    for made in (state_dir(), folder):  # each one created by Ajar is 0700 whatever the umask says
        made.mkdir(exist_ok=True, mode=0o700)
    _check_private(state_dir())
    _check_private(folder)
    base = f"{repo.replace('/', '-')}-{_stamp()}"
    path = folder / f"{base}{suffix}"
    count = 1
    while path.exists():
        count += 1
        path = folder / f"{base}-{count}{suffix}"
    return path


def _write_private(path: Path, text: str) -> None:
    # A temporary file with an unpredictable name, created new (O_EXCL: never an existing file or a symlink) with
    # mode 0600, then moved over the target: nobody can aim the write at another file or lend it a wider mode.
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(name, path)
    except BaseException:
        try:
            os.unlink(name)
        except OSError:
            pass
        raise


class UndoFile:
    """Writes the record again after every change, so it always matches what was done."""

    def __init__(self, path: Path):
        self.path = Path(path)

    @classmethod
    def new(cls, repo: str) -> "UndoFile":
        return cls(new_path("undo", repo, ".json"))

    def save(self, record: dict) -> None:
        _write_private(self.path, json.dumps(record, indent=2) + "\n")

    def load(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))


def save_patch(repo: str, text: str) -> Path:
    path = new_path("patches", repo, ".patch")
    _write_private(path, text)
    return path


def display(path: Path) -> str:
    """The path with the home folder written as ~, for the terminal."""
    home = str(Path.home())
    text = str(path)
    return "~" + text[len(home):] if text == home or text.startswith(home + os.sep) else text
