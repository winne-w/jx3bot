"""Pure equipment-view integrity and BSON equality primitives (no clients)."""
from collections import OrderedDict
from copy import deepcopy
import hashlib
import json
import math
import time
from typing import Any, Dict
from urllib.parse import urlsplit

from bson import BSON
from src.utils.jjc_equipment_work import BoundedEquipmentWork
from src.utils.jjc_ranking_public import partial_roster_metadata
from src.domain.jjc_personal_history import is_personal_history_member, validate_personal_member, personal_binding_revision

SOURCE = "local_win_v2"
MAX_SNAPSHOT_BSON_BYTES = 8 * 1024 * 1024
RANGES = {"top_50": 50, "top_100": 100, "top_200": 200, "top_1000": 1000}


class ValidatedEquipmentViewCache:
    """Bounded memo of stored V2 views that already passed full validation.

    Entries are keyed by the stored document identity (timestamp, _id, claimed
    view revision and member revision). A hit is only ever combined with a
    fresh lightweight read of the same document, whose small metadata fields
    are re-bound to the cached view on every use; the large view body is the
    only thing not re-read or re-validated. Content with the same revision is
    the same content by construction of ``equipment_view_revision``.
    """

    def __init__(self, max_entries=4, *, ttl=60, monotonic=time.monotonic):
        if type(max_entries) is not int or max_entries <= 0:
            raise ValueError("invalid_cache_size")
        if not 0 < ttl <= 60:
            raise ValueError("invalid_cache_ttl")
        self.ttl, self.monotonic = ttl, monotonic
        self.max_entries = max_entries
        self._entries = OrderedDict()
        self.work = BoundedEquipmentWork(max_pending=32)

    @staticmethod
    def key(document):
        if not isinstance(document, dict) or "_id" not in document:
            return None
        # Keep BSON identity types distinct, and include the non-content view
        # metadata (timestamps are deliberately excluded from content revision).
        view = document.get("equipment_view") or {}
        return (BSON.encode({"_id": document["_id"]}), document.get("timestamp"),
                document.get("equipment_view_revision"), document.get("member_revision"),
                content_revision({k: v for k, v in view.items() if k not in ("members", "ranges")}))

    def get(self, document):
        """Return the cached validated view (shared; callers must not mutate)."""
        key = self.key(document)
        if key is None or key not in self._entries:
            return None
        created, view = self._entries[key]
        if self.monotonic() - created >= self.ttl:
            self._entries.pop(key, None)
            return None
        self._entries.move_to_end(key)
        return view

    def put(self, document, view):
        key = self.key(document)
        if key is None:
            return
        self._entries[key] = (self.monotonic(), view)
        self._entries.move_to_end(key)
        while len(self._entries) > self.max_entries:
            self._entries.popitem(last=False)

    def clear(self):
        self._entries.clear()


def content_revision(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False, default=str).encode()).hexdigest()


RANKING_CLASSIFICATION_FIELDS = (
    "classification_metadata_version", "kungfu_source", "kungfu_freshness",
    "kungfu_acquisition", "kungfu_fallback_reason", "ranking_identity_evidence",
    "kungfu_history_evidence",
    "ranking_personal_history_evidence",
)
_RANKING_MEMBER_REVISION_FIELDS = (
    "rank", "name", "server", "score", "kungfu", "kungfu_id", "lane", "global_id",
    "display_identity_id", "identity_id", "display_locator",
)


def _has_classification_metadata(member):
    return (member.get("classification_metadata_version") == 1
            or member.get("kungfu_freshness") in ("local_history", "personal_history")
            or any(key in member for key in ("ranking_identity_evidence",
                       "kungfu_history_evidence", "kungfu_fallback_reason", "ranking_personal_history_evidence")))


def ranking_member_revision(scope, members):
    """Bind new classification evidence without changing legacy fingerprints.

    Earlier documents already carried source/freshness fields which were not
    included in their member revision. Only an explicit version or new evidence
    opts a row into the extended contract; missing fields are never added as null.
    """
    rows = []
    for member in members:
        row = {key: member.get(key) for key in _RANKING_MEMBER_REVISION_FIELDS}
        if _has_classification_metadata(member):
            row.update({key: deepcopy(member[key]) for key in RANKING_CLASSIFICATION_FIELDS if key in member})
        rows.append(row)
    return content_revision({"scope": scope, "members": rows})


def equipment_view_revision(view):
    rows = [{k: v for k, v in m.items() if k not in
             ("weapon_name", "weapon_quality", "weapon_icon", "teammates")}
            for m in view["members"]]
    return content_revision({"timestamp": view["timestamp"], "source": view["source"],
        "scope": view["scope"], "member_revision": view["member_revision"],
        "equipment_policy_revision": view.get("equipment_policy_revision"),
        "members": rows, "ranges": view["ranges"]})


def _positive(value):
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= 9223372036854775807


def _time(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def _history_match_id(value):
    if _positive(value):
        return int(value)
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 19:
        integer = int(value)
        return integer if _positive(integer) else None
    return None


def _validate_classification_metadata(row, scope, completed_at):
    if "classification_metadata_version" in row and (
            type(row["classification_metadata_version"]) is not int or row["classification_metadata_version"] != 1):
        raise ValueError("invalid_classification_version")
    if is_personal_history_member(row):
        validate_personal_member(row, scope, completed_at)
        if row.get("binding_revision") != personal_binding_revision(row, scope):
            raise ValueError("invalid_personal_binding_revision")
        return
    if row.get("kungfu_freshness") != "local_history":
        return
    from src.domain.kungfu_catalog import KUNGFU_BY_ID

    kungfu_id = row.get("kungfu_id")
    spec = KUNGFU_BY_ID.get(kungfu_id) if _positive(kungfu_id) else None
    evidence = row.get("kungfu_history_evidence")
    if (row.get("found") is not True or spec is None or row.get("kungfu") != spec.name
            or row.get("lane") != spec.category or row.get("kungfu_source") != "local_match_history"
            or row.get("kungfu_acquisition") != "local" or row.get("kungfu_verified_at") is not None
            or row.get("kungfu_publish_version") is not None or not isinstance(evidence, dict)):
        raise ValueError("invalid_local_history_classification")
    algorithm, version = evidence.get("algorithm"), evidence.get("algorithm_version")
    # V1 readers historically allowed the version to be absent. Keep those
    # saved documents readable, but reject an explicitly mismatched version.
    if algorithm == "recent_wins_v1":
        valid_version = ("algorithm_version" not in evidence or type(version) is int and version == 1)
    elif algorithm == "recent_wins_v2":
        valid_version = type(version) is int and version == 2
    else:
        valid_version = False
    if not valid_version or evidence.get("scope") != scope:
        raise ValueError("invalid_local_history_scope")
    times = [evidence.get(key) for key in ("window_start", "window_end", "observed_at")]
    if (not all(_time(value) for value in times)
            or not scope["season_start"] <= times[0] <= times[2] <= times[1] <= completed_at):
        raise ValueError("invalid_local_history_time")
    samples, winning = evidence.get("sample_count"), evidence.get("winning_count")
    if (type(samples) is not int or type(winning) is not int
            or not 3 <= winning <= samples <= 10 or winning * 2 <= samples):
        raise ValueError("invalid_local_history_samples")
    match_ids = evidence.get("match_ids")
    if not isinstance(match_ids, list) or len(match_ids) != samples:
        raise ValueError("invalid_local_history_samples")
    parsed = [_history_match_id(value) for value in match_ids]
    if any(value is None for value in parsed) or len(set(parsed)) != len(parsed):
        raise ValueError("invalid_local_history_samples")
    if algorithm == "recent_wins_v2" and partial_roster_metadata(evidence) is None:
        raise ValueError("invalid_local_history_partial_roster")
    for proof in (evidence, row.get("ranking_identity_evidence")):
        if isinstance(proof, dict) and proof.get("global_id") is not None:
            if str(proof["global_id"]) != str(row.get("global_id")):
                raise ValueError("invalid_local_history_identity")


def _text(value, maximum=256):
    return isinstance(value, str) and 0 < len(value) <= maximum


def _field_limits(row):
    for key in ("name", "server", "role_name", "person_name", "weapon_name"):
        if row.get(key) is not None and not _text(row[key]):
            raise ValueError("invalid_equipment_text")
    for key in ("weapon_icon",):
        value = row.get(key)
        if value is not None:
            if not _text(value, 2048):
                raise ValueError("invalid_equipment_icon")
            parsed = urlsplit(value)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError("invalid_equipment_icon")


def _metrics(rows):
    states = [(row.get("local_win_packet") or {}).get("equipment_state") for row in rows]
    n, l, p = len(rows), states.count("legendary"), states.count("purple")
    return {"N": n, "L": l, "P": p, "U": n-l-p,
            "legendary_ratio": l/n if n else None,
            "equipment_coverage": (l+p)/n if n else None,
            "purple_ranks": [row["rank"] for row in rows
                             if (row.get("local_win_packet") or {}).get("equipment_state") == "purple"]}


def validate_equipment_view(view):
    """Validate the internal stored view; public projections retain its evidence ID.

    This function does not reinterpret an already stripped public projection as
    the original internal content. It validates schema and aggregation integrity,
    not upstream facts or role identity ownership.
    """
    if (not isinstance(view, dict) or type(view.get("schema_version")) is not int
            or view["schema_version"] != 2 or view.get("source") != SOURCE
            or not _positive(view.get("timestamp")) or not _text(view.get("member_revision"), 256)
            or not _time(view.get("checked_at")) or not _time(view.get("completed_at"))
            or view["checked_at"] > view["completed_at"]):
        raise ValueError("invalid_equipment_view")
    scope = view.get("scope")
    if (not isinstance(scope, dict) or not _text(scope.get("season_id"))
            or not _positive(scope.get("season_start")) or type(scope.get("pvp_type")) is not int
            or scope["pvp_type"] != 3 or not _positive(scope.get("algorithm_version"))
            or scope["season_start"] > view["checked_at"]):
        raise ValueError("invalid_equipment_scope")
    rows = view.get("members")
    if not isinstance(rows, list) or len(rows) > 1000:
        raise ValueError("invalid_equipment_members")
    ranks = []
    for row in rows:
        if not isinstance(row, dict) or not _positive(row.get("rank")) or row["rank"] > 1000:
            raise ValueError("invalid_equipment_member")
        ranks.append(row["rank"])
        _field_limits(row)
        _validate_classification_metadata(row, scope, view["completed_at"])
        packet = row.get("local_win_packet")
        if packet is None:
            continue
        if (not isinstance(packet, dict) or packet.get("source") not in (SOURCE, "personal_history_v1")
                or packet.get("equipment_state") not in ("legendary", "purple", "unknown")):
            raise ValueError("invalid_equipment_packet")
        if packet.get("source") == "personal_history_v1" and not is_personal_history_member(row):
            raise ValueError("invalid_personal_equipment_member")
        _field_limits(packet)
        if packet["equipment_state"] != "unknown":
            quality = packet.get("weapon_quality")
            if (not _text(packet.get("weapon_name")) or type(quality) is not int
                    or quality not in (1, 2, 3, 4, 5)):
                raise ValueError("invalid_equipment_weapon")
        for key, predicate in (("match_id", _positive), ("match_time", _time)):
            if packet.get(key) is not None and not predicate(packet[key]):
                raise ValueError("invalid_equipment_match")
        if packet.get("match_time") is not None and not scope["season_start"] <= packet["match_time"] <= view["checked_at"]:
            raise ValueError("invalid_equipment_match")
        mates = packet.get("teammates", [])
        if not isinstance(mates, list) or len(mates) > 2:
            raise ValueError("invalid_equipment_teammates")
        for mate in mates:
            if not isinstance(mate, dict):
                raise ValueError("invalid_equipment_teammate")
            _field_limits(mate)
    if len(set(ranks)) != len(ranks) or ranks != sorted(ranks):
        raise ValueError("invalid_equipment_ranks")
    if (any(_has_classification_metadata(row) for row in rows)
            and view["member_revision"] != ranking_member_revision(scope, rows)):
        raise ValueError("invalid_classification_revision")
    expected_ranges = {}
    for key, ceiling in RANGES.items():
        selected = [row for row in rows if row["rank"] <= ceiling]
        stats = _metrics(selected)
        groups = {}
        for row in selected:
            lane, name = row.get("lane") or "unknown", row.get("kungfu") or "未知"
            if not isinstance(lane, str) or not isinstance(name, str):
                raise ValueError("invalid_equipment_group")
            groups.setdefault(lane, {}).setdefault(name, []).append(row)
        stats["groups"] = {lane: {name: _metrics(group) for name, group in entries.items()}
                           for lane, entries in groups.items()}
        expected_ranges[key] = stats
    if view.get("ranges") != expected_ranges:
        raise ValueError("invalid_equipment_aggregation")
    if view.get("equipment_view_revision") != equipment_view_revision(view):
        raise ValueError("invalid_equipment_revision")
    return view


_BSON_TYPES = {1: "double", 2: "string", 3: "object", 4: "array", 5: "binData",
               7: "objectId", 8: "bool", 9: "date", 10: "null", 11: "regex",
               13: "javascript", 15: "javascriptWithScope", 16: "int", 17: "timestamp",
               18: "long", 19: "decimal", 127: "maxKey", 255: "minKey"}


def _exact_node(expression, value, depth=0):
    """Mongo4.4 aggregation equality with existence, literal values and types.

    Query equality's array membership and null/missing coercions are unsuitable.
    Each nested object/array node is typed as well, so int -> long changes inside
    an array cannot evade the original-document compare-and-swap.
    """
    if depth > 60:
        raise ValueError("legacy_document_too_deep")
    kind = _BSON_TYPES[BSON.encode({"v": value})[4]]
    variable = "e%d" % depth
    reference = "$$" + variable
    conditions = [{"$eq": [{"$type": reference}, kind]},
                  {"$eq": [reference, {"$literal": deepcopy(value)}]}]
    if isinstance(value, dict):
        entries = {"$cond": [{"$eq": [{"$type": reference}, "object"]},
                              {"$objectToArray": reference}, []]}
        keys = {"$map": {"input": entries, "as": "entry", "in": "$$entry.k"}}
        conditions.append({"$setEquals": [keys, {"$literal": list(value)}]})
        for key, item in value.items():
            values = {"$map": {"input": {"$filter": {"input": entries, "as": "field",
                       "cond": {"$eq": ["$$field.k", {"$literal": key}]}}},
                       "as": "field", "in": "$$field.v"}}
            conditions.append(_exact_node({"$arrayElemAt": [values, 0]}, item, depth+1))
    elif isinstance(value, list):
        array = {"$cond": [{"$isArray": reference}, reference, []]}
        conditions.append({"$eq": [{"$size": array}, len(value)]})
        conditions.extend(_exact_node({"$arrayElemAt": [array, index]}, item, depth+1)
                          for index, item in enumerate(value))
    return {"$let": {"vars": {variable: expression}, "in": {"$and": conditions}}}


def exact_legacy_guard(document):
    if not isinstance(document, dict) or "_id" not in document:
        raise ValueError("legacy_document_requires_id")
    # Root $objectToArray is legitimate; the root itself is not compared to a
    # giant literal. Recursion compares its explicit fields individually.
    entries = {"$objectToArray": "$$ROOT"}
    conditions = [{"$setEquals": [{"$map": {"input": entries, "as": "entry", "in": "$$entry.k"}},
                                    {"$literal": list(document)}]}]
    conditions.extend(_exact_node("$" + key, value) for key, value in document.items())
    return {"_id": document["_id"], "$expr": {"$and": conditions}}
