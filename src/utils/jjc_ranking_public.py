"""Bounded public historical evidence shared by all ranking readers."""
import math

def positive_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 < value <= 9223372036854775807 else None
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 19:
        result = int(value)
        return result if 0 < result <= 9223372036854775807 else None
    return None


def finite_time(value):
    if isinstance(value, bool):
        return None
    try:
        stamp = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return stamp if math.isfinite(stamp) and stamp > 0 else None


def public_history_evidence(value):
    """Keep only finite, bounded display evidence; identity proofs stay private."""
    if not isinstance(value, dict):
        return None
    result = {}
    for key in ("algorithm", "algorithm_version"):
        item = value.get(key)
        if ((isinstance(item, str) and 0 < len(item) <= 64)
                or (isinstance(item, int) and not isinstance(item, bool) and 0 < item <= 1000)):
            result[key] = item
    for key in ("window_start", "window_end", "observed_at"):
        stamp = finite_time(value.get(key))
        if stamp is not None:
            result[key] = stamp
    for key in ("sample_count", "winning_count"):
        count = value.get(key)
        if isinstance(count, int) and not isinstance(count, bool) and 0 <= count <= 10:
            result[key] = int(count)
    match_ids = value.get("match_ids")
    if isinstance(match_ids, list) and len(match_ids) <= 10:
        parsed = [positive_int(item) for item in match_ids]
        if all(item is not None for item in parsed) and len(set(parsed)) == len(parsed):
            result["match_ids"] = [str(item) for item in parsed]
    return result

