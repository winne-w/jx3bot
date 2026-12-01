"""Pure, source-specific contracts for ranking personal histories (no clients)."""
from copy import deepcopy
import hashlib
import json
import math
from urllib.parse import urlsplit

from src.domain.kungfu_catalog import KUNGFU_BY_ID
from src.domain.role_name import strip_server_suffix


SOURCE = "ranking_personal_history"
PACKET_SOURCE = "personal_history_v1"


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False, default=str).encode("utf-8")).hexdigest()


def positive(value):
    if type(value) is int:
        return value if 0 < value <= 9223372036854775807 else None
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 19:
        number = int(value)
        return number if 0 < number <= 9223372036854775807 else None
    return None


def finite_time(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _text(value, maximum=256):
    return (isinstance(value, str) and 0 < len(value) <= maximum and value == value.strip()
            and not any(ord(c) < 32 or ord(c) == 127 for c in value))


def _hash(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def valid_scope(scope):
    return (isinstance(scope, dict)
        and set(scope) == {"season_id", "season_start", "pvp_type", "algorithm_version"}
        and _text(scope["season_id"]) and type(scope["season_start"]) is int
        and scope["season_start"] > 0 and type(scope["pvp_type"]) is int and scope["pvp_type"] == 3
        and type(scope["algorithm_version"]) is int and scope["algorithm_version"] > 0)


def same_scope(left, right):
    return (valid_scope(left) and valid_scope(right) and left == right
            and all(type(left[k]) is type(right[k]) for k in right))


def source_member(member):
    """Normalize only the original ranking locator, never a current profile ID."""
    if not isinstance(member, dict):
        raise ValueError("invalid_personal_member")
    explicit_id = "game_role_id" in member
    raw_id = member.get("game_role_id") if explicit_id else member.get("role_id")
    rid = positive(raw_id)
    # A missing original locator is valid only for the source-bound personal
    # history contract. Never replace it with a current profile's borrowed ID.
    missing_id = explicit_id and raw_id in (None, "")
    rank, score = positive(member.get("rank")), positive(member.get("score"))
    if (rid is None and not missing_id or rank is None or rank > 1000 or score is None
            or not all(_text(member.get(k)) for k in ("name", "server", "zone"))):
        raise ValueError("invalid_personal_member")
    return {"rank": rank, "score": score, "name": member["name"], "server": member["server"],
            "zone": member["zone"], "game_role_id": str(rid) if rid is not None else None}


def validate_provenance(value):
    if (not isinstance(value, dict) or set(value) != {"source", "tag", "rank", "score", "locator",
            "history_sk01", "person_id", "raw_row_fingerprint"} or value["source"] != "arena_ranking"
            or type(value["tag"]) is not int or positive(value["tag"]) is None
            or not _text(value["history_sk01"]) or not value["history_sk01"].startswith("SK01-")
            or not value["history_sk01"].isascii() or any(c.isspace() for c in value["history_sk01"])
            or len(value["history_sk01"]) <= 5
            or (value["person_id"] is not None and not _text(value["person_id"]))
            or not _hash(value["raw_row_fingerprint"]) or not isinstance(value["locator"], dict)
            or set(value["locator"]) != {"name", "server", "zone", "game_role_id"}):
        raise ValueError("invalid_personal_provenance")
    normalized = source_member({**value["locator"], "rank": value["rank"], "score": value["score"]})
    if normalized != {**value["locator"], "rank": value["rank"], "score": value["score"]}:
        raise ValueError("invalid_personal_provenance")


def ranking_personal_provenance(raw_row, tag):
    """Preserve same-row SK01/account fields without granting identity authority."""
    if not isinstance(raw_row, dict) or not isinstance(raw_row.get("personInfo"), dict):
        raise ValueError("invalid_personal_provenance")
    person = raw_row["personInfo"]
    if not all(_text(person.get(k)) for k in ("roleName", "server", "zone")):
        raise ValueError("invalid_personal_provenance")
    nested = person.get("person")
    if nested is not None and not isinstance(nested, dict):
        raise ValueError("invalid_personal_provenance")
    sks = [v for v in (person.get("gameGlobalRoleId"), raw_row.get("globalId")) if v not in (None, "")]
    accounts = [v for v in (raw_row.get("personId"), (nested or {}).get("id")) if v not in (None, "")]
    if (not sks or any(v != sks[0] for v in sks)
            or (accounts and any(v != accounts[0] for v in accounts))
            or ((not accounts or person.get("gameRoleId") in (None, "")) and len(sks) != 2)):
        raise ValueError("personal_provenance_conflict")
    server = person.get("server")
    record = source_member({"rank": raw_row.get("rankNum"), "score": raw_row.get("score"),
        "server": server, "name": strip_server_suffix(person.get("roleName"), server),
        "zone": person.get("zone"), "game_role_id": person.get("gameRoleId")})
    answer = {"source": "arena_ranking", "tag": tag, "rank": record.pop("rank"),
        "score": record.pop("score"), "locator": record, "history_sk01": sks[0],
        "person_id": accounts[0] if accounts else None, "raw_row_fingerprint": digest(raw_row)}
    validate_provenance(answer)
    return answer


def is_personal_history_member(member):
    """Detect malformed claimed personal rows too, so they cannot fall through."""
    return isinstance(member, dict) and (member.get("kungfu_source") == SOURCE
        or member.get("kungfu_freshness") == "personal_history"
        or "ranking_personal_history_evidence" in member
        or isinstance(member.get("local_win_packet"), dict)
        and member["local_win_packet"].get("source") == PACKET_SOURCE)


def requires_personal_head(original, provenance):
    return (provenance["person_id"] is None or original["game_role_id"] is None
            or original["server"] != provenance["locator"]["server"])


def validate_personal_head(head, latest, original, scope, anchor):
    """Separate the original-row locator witness from the winning vote head."""
    start = max(scope["season_start"], anchor - 14 * 86400)
    for record in (head, latest):
        if (not isinstance(record, dict) or set(record) != {"match_id", "match_time", "kungfu_id",
                "server", "zone", "total_mmr", "won"}
                or type(record["match_id"]) is not int or positive(record["match_id"]) is None
                or type(record["kungfu_id"]) is not int or record["kungfu_id"] not in KUNGFU_BY_ID
                or type(record["won"]) is not bool or not finite_time(record["match_time"])
                or not start <= record["match_time"] <= anchor
                or not all(_text(record[k]) for k in ("server", "zone"))
                or type(record["total_mmr"]) is not int or not 0 <= record["total_mmr"] <= 1000000):
            raise ValueError("personal_historical_server_unverified")
    if (latest["won"] is not True or head["server"] != original["server"]
            or head["zone"] != original["zone"] or head["total_mmr"] != original["score"]):
        raise ValueError("personal_historical_server_unverified")
    if head["won"]:
        valid = head == latest
    else:
        valid = (head["match_id"] != latest["match_id"]
                 and (latest["match_time"], latest["match_id"]) < (head["match_time"], head["match_id"]))
    if not valid:
        raise ValueError("personal_historical_server_unverified")


def validate_personal_member(member, scope, completed_at):
    """Validate a frozen personal result and its exact self-only packet; raise."""
    if not is_personal_history_member(member) or not valid_scope(scope) or not finite_time(completed_at):
        raise ValueError("invalid_personal_member")
    spec = KUNGFU_BY_ID.get(member.get("kungfu_id")) if type(member.get("kungfu_id")) is int else None
    if (member.get("found") is not True or spec is None or member.get("kungfu") != spec.name
            or member.get("kungfu_source") != SOURCE or member.get("kungfu_freshness") != "personal_history"
            or member.get("kungfu_acquisition") != "history" or member.get("kungfu_verified_at") is not None
            or member.get("kungfu_publish_version") is not None
            or member.get("lane", spec.category) != spec.category
            or type(member.get("classification_metadata_version")) is not int
            or member["classification_metadata_version"] != 1):
        raise ValueError("invalid_personal_classification")
    for key in ("global_id", "global_role_id", "identity_id", "display_identity_id", "display_locator",
                "display_packet", "display_attempt", "ranking_identity_evidence"):
        if member.get(key) not in (None, ""):
            raise ValueError("personal_identity_authority_forbidden")
    proof, evidence, packet = (member.get(k) for k in
        ("ranking_personal_history_evidence", "kungfu_history_evidence", "local_win_packet"))
    version = proof.get("schema_version") if isinstance(proof, dict) else None
    proof_keys = {"schema_version", "source", "read_only", "scope",
            "anchor", "provenance", "source_member", "observed_from", "observed_to", "evaluated_at",
            "fingerprint", "latest_win", "packet_digest"}
    if version == 2:
        proof_keys.add("latest_record")
    if (not isinstance(proof, dict) or type(version) is not int or version not in (1, 2)
            or set(proof) != proof_keys or proof["source"] != SOURCE or proof["read_only"] is not True
            or not same_scope(proof["scope"], scope) or proof["source_member"] != source_member(member)):
        raise ValueError("invalid_personal_proof")
    validate_provenance(proof["provenance"])
    original = proof["source_member"]
    provenance = proof["provenance"]
    if any(original[k] != ({**provenance["locator"], "rank": provenance["rank"],
            "score": provenance["score"]})[k] for k in original if k != "server"):
        raise ValueError("personal_locator_conflict")
    times = [proof[k] for k in ("anchor", "observed_from", "observed_to", "evaluated_at")]
    if (not all(finite_time(t) for t in times) or not scope["season_start"] <= times[0] <= times[3]
            or not times[1] <= times[2] <= times[3] <= completed_at or not _hash(proof["fingerprint"])):
        raise ValueError("invalid_personal_observation")
    latest = proof["latest_win"]
    if (not isinstance(latest, dict) or set(latest) != {"match_id", "match_time", "kungfu_id", "server",
            "zone", "total_mmr", "won"} or type(latest["match_id"]) is not int
            or positive(latest["match_id"]) is None or type(latest["kungfu_id"]) is not int
            or latest["kungfu_id"] not in KUNGFU_BY_ID or latest["won"] is not True
            or not finite_time(latest["match_time"]) or not _text(latest["server"])
            or not _text(latest["zone"]) or type(latest["total_mmr"]) is not int
            or latest["total_mmr"] < 0):
        raise ValueError("invalid_personal_latest_win")
    accountless = provenance["person_id"] is None
    if version == 2:
        validate_personal_head(proof["latest_record"], latest, original, scope, times[0])
    elif (requires_personal_head(original, provenance)
            and (latest["server"] != original["server"] or latest["zone"] != original["zone"]
                 or latest["total_mmr"] != original["score"])):
        raise ValueError("personal_historical_server_unverified")
    if (not isinstance(evidence, dict) or set(evidence) != {"algorithm", "algorithm_version", "scope",
            "window_start", "window_end", "match_ids", "sample_count", "winning_count", "observed_at",
            "evaluated_at", "observed_from", "observed_to", "fingerprint"}
            or evidence.get("algorithm") != "personal_recent_wins_v1"
            or type(evidence.get("algorithm_version")) is not int or evidence["algorithm_version"] != 1
            or not same_scope(evidence.get("scope"), scope)
            or evidence.get("window_start") != max(scope["season_start"], times[0] - 14 * 86400)
            or evidence.get("window_end") != times[0]
            or any(evidence.get(k) != proof[k] for k in ("observed_from", "observed_to", "evaluated_at", "fingerprint"))):
        raise ValueError("invalid_personal_history")
    ids, n, votes = evidence.get("match_ids"), evidence.get("sample_count"), evidence.get("winning_count")
    if (type(n) is not int or type(votes) is not int or not 3 <= votes <= n <= 10 or votes * 2 <= n
            or not isinstance(ids, list) or len(ids) != n or any(type(i) is not int or positive(i) is None for i in ids)
            or len(set(ids)) != n or ids[0] != latest["match_id"]
            or evidence.get("observed_at") != latest["match_time"]
            or not evidence["window_start"] <= latest["match_time"] <= times[0]):
        raise ValueError("invalid_personal_samples")
    if version == 2 and proof["latest_record"]["won"] is False and proof["latest_record"]["match_id"] in ids:
        raise ValueError("invalid_personal_samples")
    packet_keys = {"source", "match_id", "match_time", "self_kungfu_id", "self_icon_id", "team_ready",
        "teammates", "equipment_state", "weapon_name", "weapon_quality", "weapon_icon", "missing_reasons"}
    if (not isinstance(packet, dict) or set(packet) != packet_keys or packet.get("source") != PACKET_SOURCE
            or packet.get("team_ready") is not False or packet.get("teammates") != []
            or packet.get("match_id") != latest["match_id"] or type(packet.get("match_id")) is not int
            or packet.get("match_time") != latest["match_time"]
            or packet.get("self_kungfu_id") != latest["kungfu_id"]
            or type(packet.get("self_kungfu_id")) is not int or packet.get("self_icon_id") != latest["kungfu_id"]
            or packet.get("equipment_state") not in ("unknown", "legendary", "purple")
            or not isinstance(packet.get("missing_reasons"), dict)
            or not set(packet["missing_reasons"]).issubset({"weapon", "icon"})
            or any(not _text(v) for v in packet["missing_reasons"].values())
            or proof.get("packet_digest") != digest(packet)):
        raise ValueError("invalid_personal_packet")
    if accountless and packet["equipment_state"] != "unknown":
        raise ValueError("invalid_personal_weapon")
    if packet["equipment_state"] == "unknown":
        if any(packet[k] is not None for k in ("weapon_name", "weapon_quality", "weapon_icon")):
            raise ValueError("invalid_personal_weapon")
    elif (not _text(packet.get("weapon_name")) or type(packet.get("weapon_quality")) is not int
            or packet["weapon_quality"] not in (1, 2, 3, 4, 5)):
        raise ValueError("invalid_personal_weapon")
    if packet["weapon_icon"] is not None:
        if not _text(packet["weapon_icon"], 2048):
            raise ValueError("invalid_personal_icon")
        parsed = urlsplit(packet["weapon_icon"])
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("invalid_personal_icon")


def personal_binding_revision(member, scope):
    """Bind this source and frozen packet without claiming a current identity."""
    return digest({"scope": deepcopy(scope), "member": source_member(member),
        "kungfu_id": member.get("kungfu_id"), "kungfu": member.get("kungfu"),
        "proof": member.get("ranking_personal_history_evidence"),
        "history": member.get("kungfu_history_evidence"), "packet": member.get("local_win_packet")})
