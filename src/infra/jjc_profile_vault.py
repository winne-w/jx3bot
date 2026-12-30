"""Authenticated encryption of per-account profiles. One private persistent directory."""
import json
import os
import stat
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / ".jjc-private"


def _key(create):
    if create:
        ROOT.mkdir(mode=0o700, exist_ok=True)
    directory = os.open(ROOT, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("unsafe directory")
        if create:
            try:
                fd = os.open("master.key", os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                             0o600, dir_fd=directory)
            except FileExistsError:
                pass
            else:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(os.urandom(32))
                    stream.flush()
                    os.fsync(stream.fileno())
                os.fsync(directory)
        fd = os.open("master.key", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_mode & 0o077 or info.st_nlink != 1):
                raise ValueError("unsafe key")
            key = os.read(fd, 33)
            if len(key) != 32:
                raise ValueError("invalid key")
            return key
        finally:
            os.close(fd)
    finally:
        os.close(directory)


def _context(account, version):
    return f"jjc-profile-v1/{account}/{version}".encode("ascii")


def seal(roster, account, version, fields):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    cipher = AESGCM(_key(not roster.get("sealed")))
    nonce = os.urandom(12)
    return nonce + cipher.encrypt(nonce, json.dumps(fields).encode(), _context(account, version))


def open_profile(roster, account):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        blob = roster["sealed"][account]
        context = _context(account, roster["profiles"][account])
        return json.loads(AESGCM(_key(False)).decrypt(blob[:12], blob[12:], context))
    except Exception:
        raise ValueError("protected profile unavailable") from None
