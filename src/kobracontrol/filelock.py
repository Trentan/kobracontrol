"""One lock for every OrcaSlicer window or process that uses the same storage folder: an exclusive lock on a sidecar
"<file>.lock", opened by path (OrcaSlicer's audit hook prompts for a file object on a bare descriptor). Read-modify-
write of a shared file (settings, the print ledger, the bridge key) runs under it, so a second window never
overwrites what the first one just saved. Also the unique temporary name each writer uses.

Nothing is written without the lock: when another window holds it past WAIT_S (a window hung mid-save; a window that
quit or crashed has let go, flock and msvcrt locks end with the process) or the lock file can't be made, locked()
raises Busy, an OSError, and the caller reports a failed save."""

import contextlib
import os
import threading
import time

from i18n import tr

try:
    import fcntl
except ImportError:   # Windows
    fcntl = None
    import msvcrt

WAIT_S = 5.0   # s another window may hold the lock before a save here fails (Busy)


class Busy(OSError):
    """The lock was not had: nothing was written."""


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
def locked(path, wait=None):
    """Hold "<path>.lock" while the block runs (True is yielded). Raises Busy, before the block runs, when the lock
    file can't be made or another process kept the lock past `wait`."""
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        f = open(path + ".lock", "a+b")
    except OSError as e:
        raise Busy(tr("%s could not be locked (%s); nothing was saved") % (os.path.basename(path), e)) from None
    with f:
        deadline = time.monotonic() + (WAIT_S if wait is None else wait)   # WAIT_S read now: tests lower it
        held = _try(f)
        while not held and time.monotonic() < deadline:
            time.sleep(0.02)
            held = _try(f)
        if not held:
            raise Busy(tr("another OrcaSlicer window is saving %s; nothing was saved, try again") % os.path.basename(path))
        try:
            yield True
        finally:
            _release(f)
