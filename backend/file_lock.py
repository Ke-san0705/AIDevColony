"""Exclusive locks released by closing the owning descriptor."""

import errno
import os
import stat
import sys
from time import sleep


def exclusive(file, *, blocking=False):
    fd = file if isinstance(file, int) else file.fileno()
    if sys.platform != "win32":
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        return

    import msvcrt
    os.lseek(fd, 0, os.SEEK_SET)
    while True:
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            if not blocking:
                raise BlockingIOError from error
            sleep(0.05)


def open_regular(path, *, create=False, writable=False):
    if sys.platform != "win32":
        return os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)

    # Reject reparse points and verify the opened identity before reading.
    flags = os.O_RDWR if writable or create else os.O_RDONLY
    try:
        before = path.lstat()
    except FileNotFoundError:
        if not create:
            raise
        flags |= os.O_CREAT | os.O_EXCL
        before = None
    if before and (not stat.S_ISREG(before.st_mode)
                   or before.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise OSError("expected regular file")
    try:
        fd = os.open(path, flags | os.O_BINARY, 0o600)
    except FileExistsError:
        # Another worker created the sentinel between lstat and O_EXCL.
        return open_regular(path, create=False, writable=True)
    try:
        if not os.path.samestat(before or path.lstat(), os.fstat(fd)):
            raise OSError("file changed during open")
        return fd
    except BaseException:
        os.close(fd)
        raise


def directory_lock_fd(pool):
    if sys.platform != "win32":
        return os.open(pool, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    if pool.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("invalid lock directory")
    return open_regular(pool / ".candidate.lock", create=True)
