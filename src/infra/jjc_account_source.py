"""Read an operator-managed profile from a private Linux mount. No network I/O."""
import json
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path

SECRET_ROOT = Path("/run/secrets/jjc-accounts")
_MAX_BYTES = 16384


@dataclass(frozen=True)
class AccountProfile:
    account: str
    version: int
    ticket: str = field(repr=False)
    deviceid: str = field(repr=False)
    platform: str = field(repr=False)
    user_agent: str = field(repr=False)


def _unique(pairs):
    keys = dict(pairs)
    if len(keys) != len(pairs):
        raise ValueError("duplicate field")
    return keys


def _secure(st):
    return st.st_uid in (0, os.geteuid()) and not (st.st_mode & 0o077)


def read_profile(account, root=SECRET_ROOT):
    if (os.name != "posix" or not isinstance(account, str)
            or not re.fullmatch("[0-9]{2,32}", account) or not Path(root).is_absolute()):
        raise ValueError("invalid account source")
    try:
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if not _secure(os.fstat(directory)):
                raise ValueError
            fd = os.open(account + ".json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=directory)
        finally:
            os.close(directory)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or not _secure(st) or st.st_nlink != 1:
                raise ValueError
            raw = os.read(fd, _MAX_BYTES + 1)
            if len(raw) > _MAX_BYTES or len(raw) != st.st_size:
                raise ValueError
        finally:
            os.close(fd)
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        if not isinstance(data, dict) or set(data) != set(AccountProfile.__annotations__):
            raise ValueError
        if data["account"] != account or type(data["version"]) is not int or not 0 < data["version"] < 2**63:
            raise ValueError
        for key in ("ticket", "deviceid", "platform", "user_agent"):
            value = data[key]
            if (not isinstance(value, str) or not value or not value.isascii()
                    or not value.isprintable() or value != value.strip()):
                raise ValueError
        return AccountProfile(**data)
    except (OSError, ValueError, RecursionError):
        raise ValueError("account profile unavailable or invalid") from None
