"""One Keychain item. Secrets never appear in process arguments or files."""
import ctypes as c
import fcntl
import json
import os
from contextlib import contextmanager
from pathlib import Path

SERVICE = b"FreshBooks MCP Read Only"
ACCOUNT = b"local-oauth"
NOT_FOUND = -25300


class VaultError(Exception):
    pass


@contextmanager
def exclusive():
    # FreshBooks rotates refresh tokens. Serialize across all local MCP processes.
    directory = Path.home() / "Library" / "Application Support" / "FreshBooks MCP Read Only"
    directory.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if os.fstat(fd).st_uid != os.getuid() or os.fstat(fd).st_mode & 0o077:
            raise VaultError
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _item(value=None, *, service=SERVICE):
    sec = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    cf = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    ptr, size, string = c.c_void_p, c.c_uint32, c.c_char_p
    cf.CFRelease.argtypes = [ptr]
    cf.CFRelease.restype = None
    common = [ptr, size, string, size, string]
    sec.SecKeychainFindGenericPassword.argtypes = common + [
        c.POINTER(size), c.POINTER(ptr), c.POINTER(ptr)]
    sec.SecKeychainAddGenericPassword.argtypes = common + [size, string, ptr]
    sec.SecKeychainItemModifyAttributesAndData.argtypes = [ptr, ptr, size, string]
    sec.SecKeychainItemFreeContent.argtypes = [ptr, ptr]
    key = (None, len(service), service, len(ACCOUNT), ACCOUNT)
    n, data, item = size(), ptr(), ptr()
    status = sec.SecKeychainFindGenericPassword(*key, c.byref(n), c.byref(data), c.byref(item))
    try:
        if status not in (0, NOT_FOUND):
            raise VaultError
        if value is None:
            if status == NOT_FOUND:
                return None
            return json.loads(c.string_at(data, n.value))
        raw = json.dumps(value, separators=(",", ":")).encode()
        if status == NOT_FOUND:
            status = sec.SecKeychainAddGenericPassword(*key, len(raw), raw, None)
        else:
            status = sec.SecKeychainItemModifyAttributesAndData(item, None, len(raw), raw)
        if status:
            raise VaultError
    finally:
        if data:
            sec.SecKeychainItemFreeContent(None, data)
        if item:
            cf.CFRelease(item)


def load():
    return _item()


def save(value):
    _item(value)
