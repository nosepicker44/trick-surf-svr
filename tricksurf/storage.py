"""Atomic file writes, input change detection and exclusive publication."""

import errno
import json
import os
from pathlib import Path
import sys
import tempfile


def save_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    staging = Path(tmp.name)
    try:
        with tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)


def save_json(path, obj):
    save_bytes(path, (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode())


def file_stamp(file):
    try:
        s = file.stat()
        return s.st_size, s.st_mtime_ns
    except OSError:
        return None


def input_stamps(file):
    return (file_stamp(file), file_stamp(Path(str(file) + '.ini')), file_stamp(file.with_name('record.json')))


def publish_new(staging, destination):
    """Publish only if the destination is still free at the instant of publication."""
    if os.name == 'nt':
        staging.rename(destination)  # Windows rename fails on an existing target.
        return
    try:
        os.link(staging, destination)
    except OSError as exc:
        # Removable drives can support atomic rename without hard links.
        if sys.platform != 'linux' or exc.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS):
            raise
        import ctypes

        rename = getattr(ctypes.CDLL(None, use_errno=True), 'renameat2', None)
        if rename is None:
            raise
        at_fdcwd, no_replace = -100, 1
        if rename(at_fdcwd, os.fsencode(staging), at_fdcwd, os.fsencode(destination), no_replace):
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), destination)
