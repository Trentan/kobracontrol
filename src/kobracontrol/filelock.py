"""One lock for every OrcaSlicer window or process that uses the same storage folder: an exclusive lock on a sidecar
"<file>.lock", opened by path (OrcaSlicer's audit hook prompts for a file object on a bare descriptor). Read-modify-
write of a shared file (settings, the print ledger, the bridge key) runs under it, so a second window never
overwrites what the first one just saved. Also the unique temporary name each writer uses."""

import contextlib
import os
import threading
import time

try:
    import fcntl
except ImportError:   # Windows
    fcntl = None
    import msvcrt

WAIT_S = 5.0   # ponytail: past this the write goes ahead unlocked; a hung window never blocks saving for good


def tmp_name(path):
    """A temporary name next to `path` that no other process or thread uses at the same time."""
    return "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())


def _try(f):
    try:
        if fcntl is not None:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    except OSError:
        return False


def _release(f):
    try:
        if fcntl is not None:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        else:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass


@contextlib.contextmanager
def locked(path, wait=WAIT_S):
    """Hold "<path>.lock" while the block runs. True is yielded when the lock is held; False when the lock file can't
    be opened or another process kept it past `wait` (the block still runs)."""
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        f = open(path + ".lock", "a+b")
    except OSError:
        yield False
        return
    with f:
        deadline = time.monotonic() + wait
        held = _try(f)
        while not held and time.monotonic() < deadline:
            time.sleep(0.02)
            held = _try(f)
        try:
            yield held
        finally:
            if held:
                _release(f)
