"""Evidence for an SK01-only rotation. Never treat history tokens as numeric IDs."""
import re
import time

from src.domain.role_identity import validate_query_id_evidence
from src.services.jx3.indicator_utils import parse_3v3_indicator


def _success(raw):
    return (isinstance(raw, dict) and type(raw.get("code")) is int and raw["code"] == 0
            and not raw.get("error") and raw.get("status_code") in (None, 0, 200))


def _consistent(row, expected, *keys):
    return all(str(row[key]) == expected for key in keys if key in row)


def rotation_target(role, raw):
    """Only the current, fully populated locator may suggest a new token."""
    if not _success(raw) or not isinstance(raw.get("data"), dict):
        return None
    info = raw["data"].get("role_info")
    if not isinstance(info, dict):
        return None
    gid, rid = role.get("global_id"), role.get("game_role_id")
    old, new = role.get("global_role_id"), info.get("global_role_id")
    if (not role.get("_id") or role.get("identity_level") != "global_id"
            or not all(isinstance(v, str) and re.fullmatch("[1-9][0-9]*", v) for v in (gid, rid))
            or role.get("identity_key") != "global_id:" + gid or role.get("role_id") != rid
            or not all(isinstance(v, str) and re.fullmatch("SK01-[A-Z0-9]{6}-[A-Z0-9]{26}", v)
                       for v in (old, new)) or old == new
            or any(not role.get(k) or info.get(k) != role[k] for k in ("name", "zone", "server"))
            or str(info.get("role_id")) != rid
            or not _consistent(info, rid, "roleId", "game_role_id", "gameRoleId")
            or not _consistent(info, gid, "global_id", "globalId")
            or not _consistent(info, new, "globalRoleId")
            or not _consistent(info, role["name"], "role_name", "roleName")
            or parse_3v3_indicator(raw).get("error")):
        return None
    return new


def _head(raw, season, role):
    rows = raw.get("data") if _success(raw) else None
    if not isinstance(rows, list) or len(rows) < 3:
        return None
    head = []
    for row in rows[:3]:
        if (not isinstance(row, dict)
                or any(type(row.get(k)) is not int for k in
                       ("match_id", "total_mmr", "start_time", "pvp_type"))
                or row["match_id"] <= 0 or row["total_mmr"] < 0 or row["pvp_type"] != 3
                or not season <= row["start_time"] <= time.time()
                or any(row.get(k) not in (None, "", role[k]) for k in ("zone", "server"))):
            return None
        head.append((row["match_id"], row["total_mmr"], row["start_time"]))
    if len({x[0] for x in head}) != 3 or not head[0][2] >= head[1][2] >= head[2][2]:
        return None
    return head


async def prove_rotation(role, target, season, call, history, replay, indicator, local_replay):
    first = _head(await call(history, global_role_id=role["global_role_id"]), season, role)
    if not first or first != _head(await call(history, global_role_id=target), season, role):
        return None
    mid, score, _ = first[0]
    # Synced matches retain the original upstream replay. Revalidate it against
    # both current histories. Only a miss can fall back to the live endpoint.
    raw = await local_replay(mid) if local_replay else None
    if raw is None:
        raw = await call(replay, match_id=mid)
    data = raw.get("data") if _success(raw) else None
    if not isinstance(data, dict) or str(data.get("match_id")) != str(mid):
        return None
    players = data.get("players")
    if (not isinstance(players, list) or len(players) != 6
            or not all(isinstance(p, dict) for p in players)):
        return None
    matches = [p for p in players if str(p.get("global_role_id")) == role["global_id"]
               or str(p.get("role_id")) == role["role_id"]]
    if len(matches) != 1:
        return None
    player = matches[0]
    if (not _consistent(player, role["global_id"], "global_id", "globalRoleId")
            or not _consistent(player, role["role_id"], "roleId", "game_role_id")
            or any(player.get(k) not in (None, "", role[k]) for k in ("zone", "server", "name"))
            or player.get("role_name") not in (role["name"], role["name"] + "·" + role["server"])
            or player.get("total_mmr", score) != score):
        return None
    final = await call(indicator, role_id=role["role_id"], server=role["server"], zone=role["zone"])
    if rotation_target(role, final) != target or not validate_query_id_evidence(
            dict(role, global_role_id=target), request_zone=role["zone"],
            request_server=role["server"], request_role_id=role["role_id"],
            indicator_data=final, replay_data=raw):
        return None
    return mid, final
