"""The process name (/proc/PID/comm) of the desktop's own Python programs.

A script's process is named after its interpreter ("python3") on current
kernels, so earlyoom's --avoid list (kite-system:
earlyoom.service.d/kite.conf), Task Manager and `pgrep -x` could not tell the
shell, the lock screen, the login screen or the safety screen from any other
Python program. Each sets its own name first thing:

    from kiteshell import procname; procname.set_name("kite-shell")

The command line (/proc/PID/cmdline, what `pgrep -f` and kite-hang read) is
left as it is. Imports nothing heavy (ctypes only if writing
/proc/self/comm fails); costs one system call.
"""
import os

MAX = 15                                # the kernel keeps 15 bytes (TASK_COMM_LEN - 1)
PR_SET_NAME = 15


def set_name(name):
    """Name the calling thread (at start: the main thread, so the process)
    NAME, cut to 15 bytes. True when it took."""
    raw = name.encode("utf-8", "replace")[:MAX]
    try:
        with open("/proc/self/comm", "wb") as f:
            f.write(raw)
        return True
    except OSError:
        pass
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.prctl(PR_SET_NAME, ctypes.c_char_p(raw), 0, 0, 0) == 0
    except (OSError, AttributeError):
        return False


def name(pid="self", proc="/proc"):
    """The name of process PID, or None."""
    try:
        with open(os.path.join(proc, str(pid), "comm")) as f:
            return f.read().strip()
    except OSError:
        return None
