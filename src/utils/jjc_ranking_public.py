"""Bounded public historical evidence shared by all ranking readers."""
import math
from copy import deepcopy


_EQUIPMENT_PACKET_FIELDS = ("source", "match_id", "match_time", "self_kungfu_id", "self_icon_id",
    "team_ready", "equipment_state", "weapon_name", "weapon_quality", "weapon_icon")
_EQUIPMENT_MATE_FIELDS = ("role_name", "server", "kungfu_id", "icon_id", "equipment_state",
    "weapon_name", "weapon_quality", "weapon_icon")
PUBLIC_EQUIPMENT_MEMBER_FIELDS = ("rank", "name", "server", "score", "kungfu", "kungfu_id", "lane",
    "found", "binding_revision", "kungfu_source", "kungfu_freshness", "kungfu_acquisition", "kungfu_fallback_reason")


def _scalars(value, fields):
    if not isinstance(value, dict):
        return {}
    return {key: (int(value[key]) if isinstance(value[key], int) and not isinstance(value[key], bool)
                  else deepcopy(value[key])) for key in fields if key in value
            and (value[key] is None or isinstance(value[key], (str, int, float, bool)))
            and (not isinstance(value[key], float) or math.isfinite(value[key]))}


def public_local_win_packet(packet, *, personal=False):
    """Shared V1/V2 nested boundary; personal packets never expose a team."""
    if not isinstance(packet, dict):
        return None
    result = _scalars(packet, _EQUIPMENT_PACKET_FIELDS)
    if positive_int(packet.get("match_id")) is not None:
        result["match_id"] = str(packet["match_id"])
    result["missing_reasons"] = _scalars(packet.get("missing_reasons") or {},
        ("weapon", "icon", "teammate_kungfu", "binding"))
    if personal or packet.get("source") == "personal_history_v1":
        result.update(team_ready=False, teammates=[])
        if packet.get("equipment_state") not in ("legendary", "purple"):
            result.update(weapon_name=None, weapon_quality=None, weapon_icon=None)
    else:
        mates = packet.get("teammates")
        result["teammates"] = [_scalars(mate, _EQUIPMENT_MATE_FIELDS)
            for mate in (mates if isinstance(mates, list) else []) if isinstance(mate, dict)]
    return result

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


def partial_roster_metadata(value):
    """Return one validated V2 metadata group, or None without fabricating facts."""
    if (not isinstance(value, dict) or value.get("algorithm") != "recent_wins_v2"
            or type(value.get("algorithm_version")) is not int or value["algorithm_version"] != 2):
        return None
    samples, count = value.get("sample_count"), value.get("partial_roster_count")
    match_ids, partial_ids = value.get("match_ids"), value.get("partial_roster_match_ids")
    if (type(samples) is not int or not 0 <= samples <= 10
            or type(count) is not int or not 0 <= count <= samples
            or not isinstance(match_ids, list) or len(match_ids) != samples
            or not isinstance(partial_ids, list) or len(partial_ids) != count):
        return None
    parsed = [positive_int(item) for item in match_ids]
    partial = [positive_int(item) for item in partial_ids]
    if (any(item is None for item in parsed + partial)
            or len(set(parsed)) != samples or len(set(partial)) != count
            or not set(partial).issubset(parsed)):
        return None
    return {"partial_roster_count": count,
            "partial_roster_match_ids": [str(item) for item in partial]}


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
    partial = partial_roster_metadata(value)
    if partial is not None:
        result.update(partial)
    return result

