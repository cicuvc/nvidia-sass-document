"""Linux memory files for the optional in-place CLI transport."""

import errno
import os
import sys


def create():
    """Return a private, initially empty, sealable file, or raise OSError."""
    if not sys.platform.startswith("linux"):
        raise OSError(errno.ENOSYS, "memfd_create requires Linux")
    # Linux UAPI linux/memfd.h. Python built with an older sysroot may
    # lack both the function and its constants even on a recent host.
    flags = getattr(os, "MFD_CLOEXEC", 1) | getattr(os, "MFD_ALLOW_SEALING", 2)
    if hasattr(os, "memfd_create"):
        fd = os.memfd_create("semu-global", flags)
    else:
        import ctypes

        libc = ctypes.CDLL(None, use_errno=True)
        if not hasattr(libc, "memfd_create"):
            raise OSError(errno.ENOSYS, "libc lacks memfd_create")
        libc.memfd_create.argtypes = ctypes.c_char_p, ctypes.c_uint
        libc.memfd_create.restype = ctypes.c_int
        fd = libc.memfd_create(b"semu-global", flags)
        if fd < 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))
    return os.fdopen(fd, "w+b")


def seal_extent(image):
    """Fix the length before mapping, while leaving the contents writable."""
    import fcntl

    image.flush()
    # linux/fcntl.h defines F_ADD_SEALS as F_LINUX_SPECIFIC_BASE + 9.
    add = getattr(fcntl, "F_ADD_SEALS", 1024 + 9)
    fixed = getattr(fcntl, "F_SEAL_SHRINK", 2) | getattr(fcntl, "F_SEAL_GROW", 4)
    fcntl.fcntl(image.fileno(), add, fixed)
