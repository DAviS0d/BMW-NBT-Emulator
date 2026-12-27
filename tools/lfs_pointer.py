"""Recognize Git LFS pointer files left in place of the real download."""
from pathlib import Path

SIGNATURE = b'version https://git-lfs.github.com/spec/'


def is_pointer(path):
    """True when path holds only the small LFS text pointer, not the real content."""
    try:
        with Path(path).open('rb') as stream:
            return stream.read(len(SIGNATURE)) == SIGNATURE
    except OSError:
        return False


def is_downloaded(path):
    """True when path is a real file rather than a missing one or a pointer."""
    return Path(path).is_file() and not is_pointer(path)
