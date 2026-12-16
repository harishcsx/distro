"""Return freed heap memory to the OS after large PyTorch workloads.

glibc keeps freed arenas mapped, so a node that trained once can sit on
gigabytes it no longer uses. Hospitals often run nodes on modest hardware.
"""

from __future__ import annotations

import ctypes
import gc


def release() -> None:
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except OSError:  # non-glibc platforms
        pass
