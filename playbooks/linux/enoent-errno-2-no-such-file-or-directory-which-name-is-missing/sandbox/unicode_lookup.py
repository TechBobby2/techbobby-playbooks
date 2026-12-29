"""Open a file by its NFC name without assuming the disk stores NFC."""
from __future__ import annotations

import errno
import os
import unicodedata


def open_by_nfc_name(folder: str, wanted: str):
    """Open the on-disk entry whose name matches wanted once both are in NFC."""
    target = unicodedata.normalize("NFC", wanted)
    entries = [entry for entry in os.listdir(folder)
               if unicodedata.normalize("NFC", entry) == target]
    if not entries:
        raise FileNotFoundError(
            errno.ENOENT, os.strerror(errno.ENOENT),
            os.path.join(folder, wanted))
    return open(os.path.join(folder, entries[0]), encoding="utf-8")
