"""One-rename writes for files the studio dashboard may be serving."""
import os
from pathlib import Path


class atomic:
    """Write a file the dashboard may be serving: the writer gets a temp path in the same folder with the same suffix
    (so ffmpeg picks the format), and on success it replaces the real file in one rename. A reader sees the old file or
    the new one, never half of one. 2026-12-05: the owner played a mix.wav while `mix` was writing it and got a black
    frame and "out/mix.wav is 41.0 s, not the 597.417 s that mix wrote". On an error the temp file is removed."""

    def __init__(self, path):
        self.path = Path(path)
        self.tmp = self.path.with_name(f".{self.path.stem}.part-{os.getpid()}{self.path.suffix}")

    def __enter__(self):
        return self.tmp

    def __exit__(self, kind, err, tb):
        if kind is None and self.tmp.exists():
            os.replace(self.tmp, self.path)
        elif self.tmp.exists():
            self.tmp.unlink()
        return False
