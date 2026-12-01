"""Bounded, explicit repair of a frozen V2 ranking snapshot.

This module never resolves roles, queries upstream, selects equipment, enqueues
work or opens a database. Callers supply already verified replacement members
and an explicit collection. Ordinary ranking publication is deliberately separate.
"""
import asyncio
from copy import deepcopy
import hashlib
import math
import time
from typing import Any, Dict, Iterable, Mapping, Optional

from bson import BSON

from src.domain.jjc_personal_history import (
    is_personal_history_member, personal_binding_revision,
    ranking_personal_provenance, source_member, positive,
)
from src.domain.kungfu_catalog import KUNGFU_BY_ID
from src.domain.role_name import strip_server_suffix
from src.services.jx3.jjc_ranking_equipment import (
    aggregate_equipment_view, equipment_view_statistics,
)
from src.storage.mongo_repos.jjc_ranking_stats_repo import JjcRankingStatsRepo
from src.utils.jjc_equipment_schema import (
    MAX_SNAPSHOT_BSON_BYTES, content_revision, ranking_member_revision,
)

# Leave room for the driver's session and database fields as well as framing.
MAX_REPAIR_COMMAND_BYTES = 16 * 1024 * 1024 - 64 * 1024
_IMMUTABLE_HEADERS = (
    "_id", "timestamp", "generated_at", "ranking_cache_time", "default_week",
    "current_season", "week_info", "ranking_display_kind", "kungfu_cache_scope",
    "schema_version", "equipment_source", "equipment_complete",
)
_NUMERIC_BSON_TYPES = {1: "double", 16: "int", 18: "long", 19: "decimal"}
_NO_AUTHORITY = ("identity_id", "display_identity_id", "display_locator", "display_packet", "display_attempt")


class SnapshotRepairError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _bytes(value: Dict[str, Any]) -> bytes:
    try:
        return BSON.encode(value)
    except Exception as exc:
        raise SnapshotRepairError("invalid_bson") from exc


def snapshot_digest(document: Dict[str, Any]) -> str:
    """Hash the actual BSON representation, including order and numeric types."""
    return hashlib.sha256(_bytes(document)).hexdigest()


def _same(left: Any, right: Any) -> bool:
    return _bytes({"v": left}) == _bytes({"v": right})


def _finite(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _validate_document(document: Dict[str, Any]) -> None:
    if not isinstance(document, dict) or "_id" not in document:
        raise SnapshotRepairError("invalid_snapshot")
    try:
        JjcRankingStatsRepo._validate_equipment_document(document, document.get("timestamp"))
    except Exception as exc:
        raise SnapshotRepairError("invalid_snapshot") from exc
    if not _finite(document.get("ranking_cache_time")) or int(document["ranking_cache_time"]) != document["timestamp"]:
        raise SnapshotRepairError("invalid_anchor")
    if not _finite(document.get("generated_at")) or document["generated_at"] < document["ranking_cache_time"]:
        raise SnapshotRepairError("invalid_generation_time")
    if type(document.get("default_week")) is not int or document["default_week"] <= 0:
        raise SnapshotRepairError("invalid_tag")
    if len(_bytes(document)) > MAX_SNAPSHOT_BSON_BYTES:
        raise SnapshotRepairError("snapshot_too_large")


def _known(member: Dict[str, Any]) -> bool:
    value = member.get("kungfu_id")
    spec = KUNGFU_BY_ID.get(value) if type(value) is int else None
    return bool(member.get("found") is True and spec is not None
                and member.get("kungfu") == spec.name and member.get("lane") == spec.category)


def _summary_statistics(view: Dict[str, Any]) -> Dict[str, Any]:
    # This existing adapter only copies/projects statistics; it does not use self
    # or perform any I/O. Do not call save_ranking_stats for an administrative repair.
    from src.services.jx3.jjc_ranking import JjcRankingService
    return JjcRankingService._build_summary_payload(
        None, {"kungfu_statistics": equipment_view_statistics(view)})["kungfu_statistics"]


def _validate_source_row(raw: Dict[str, Any], member: Dict[str, Any]) -> None:
    try:
        person = raw["personInfo"]
        original = source_member({"rank": raw["rankNum"], "score": raw["score"],
            "name": strip_server_suffix(person["roleName"], person["server"]),
            "server": person["server"], "zone": person["zone"],
            "game_role_id": person.get("gameRoleId")})
        if not _same(original, source_member(member)):
            raise ValueError("source row changed")
    except Exception as exc:
        raise SnapshotRepairError("source_row_conflict") from exc


def _validate_replacement(original: Dict[str, Any], member: Dict[str, Any], *,
                          scope: Dict[str, Any], anchor: float, tag: int,
                          source_rows: Optional[Mapping[int, Dict[str, Any]]], completed_at: float) -> None:
    if not isinstance(member, dict) or not _known(member):
        raise SnapshotRepairError("invalid_replacement")
    try:
        if not _same(source_member(original), source_member(member)):
            raise ValueError("source tuple changed")
    except Exception as exc:
        raise SnapshotRepairError("source_member_conflict") from exc
    if any(member.get(key) not in (None, "") for key in _NO_AUTHORITY):
        raise SnapshotRepairError("replacement_authority_forbidden")
    evidence = member.get("kungfu_history_evidence")
    if (not isinstance(evidence, dict) or not _same(evidence.get("scope"), scope)
            or not _same(evidence.get("window_end"), anchor)
            or evidence.get("window_start") != max(scope["season_start"], anchor - 14 * 86400)):
        raise SnapshotRepairError("replacement_window_conflict")
    packet = member.get("local_win_packet")
    if isinstance(packet, dict) and packet.get("match_time") is not None and not (
            _finite(packet["match_time"]) and packet["match_time"] <= anchor):
        raise SnapshotRepairError("replacement_window_conflict")
    for key in ("observed_from", "observed_to", "evaluated_at"):
        if not _finite(evidence.get(key)):
            raise SnapshotRepairError("invalid_evidence_observation")
    if not evidence["observed_from"] <= evidence["observed_to"] <= evidence["evaluated_at"] <= completed_at:
        raise SnapshotRepairError("invalid_evidence_observation")
    raw = source_rows.get(member["rank"]) if source_rows is not None else None
    if source_rows is not None and raw is None:
        raise SnapshotRepairError("source_row_required")
    if raw is not None:
        _validate_source_row(raw, original)
        raw_gid = (raw.get("personInfo") or {}).get("globalId")
        if raw_gid not in (None, "") and (
                positive(raw_gid) is None or positive(raw_gid) != positive(member.get("global_id"))):
            if not is_personal_history_member(member):
                raise SnapshotRepairError("source_global_id_conflict")
    if is_personal_history_member(member):
        if raw is None:
            raise SnapshotRepairError("personal_source_required")
        if (raw.get("personInfo") or {}).get("globalId") not in (None, ""):
            raise SnapshotRepairError("personal_source_has_numeric_identity")
        try:
            proof = member["ranking_personal_history_evidence"]
            provenance = ranking_personal_provenance(raw, tag)
            if (not _same(proof["anchor"], anchor) or not _same(proof["scope"], scope)
                    or not _same(proof["provenance"], provenance)):
                raise ValueError("personal source changed")
        except Exception as exc:
            raise SnapshotRepairError("personal_source_conflict") from exc
    else:
        proof = member.get("ranking_identity_evidence")
        if (member.get("kungfu_freshness") != "local_history" or not isinstance(proof, dict)
                or proof.get("read_only") is not True or proof.get("canonical_identity_id") not in (None, "")
                or not _same(proof.get("scope"), scope) or not _same(proof.get("anchor"), anchor)):
            raise SnapshotRepairError("invalid_local_proof")
        if member.get("local_win_packet") is not None:
            raise SnapshotRepairError("local_equipment_authority_forbidden")
        if (not all(_finite(proof.get(key)) for key in ("observed_from", "observed_to", "validated_at"))
                or not proof["observed_from"] <= proof["observed_to"] <= proof["validated_at"] <= completed_at):
            raise SnapshotRepairError("invalid_identity_observation")
        expected = source_member(original)
        if expected["game_role_id"] is None:
            raise SnapshotRepairError("local_locator_missing")
        locator = {key: expected[key] for key in ("server", "name", "zone")}
        locator["role_id"] = expected["game_role_id"]
        if not _same(proof.get("source_locator"), locator):
            raise SnapshotRepairError("local_locator_conflict")
        if (original.get("global_id") not in (None, "")
                and str(member.get("global_id")) != str(original["global_id"])):
            raise SnapshotRepairError("local_global_id_conflict")


def build_repaired_snapshot(
    original: Dict[str, Any], replacement_members: Iterable[Dict[str, Any]], *,
    expected_unknown_ranks: Iterable[int], completed_at: float,
    source_rows: Optional[Mapping[int, Dict[str, Any]]] = None,
    source_cache_time: Optional[float] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Pure rebuild: only explicit unknown members may change; no re-selection.

    Personal members require their frozen raw ranking row. The manager must also
    retain/verify the complete raw-board digest; this builder checks its anchor
    and relevant per-role tuples/provenance, not the origin of external evidence.
    """
    _validate_document(original)
    view = original["equipment_view"]
    now = time.time() if now is None else now
    if (not _finite(now) or not _finite(completed_at)
            or not view["completed_at"] <= completed_at <= now):
        raise SnapshotRepairError("invalid_completion_time")
    if source_rows is not None and not _same(source_cache_time, original["ranking_cache_time"]):
        raise SnapshotRepairError("source_anchor_conflict")
    rows = view["members"]
    if [row["rank"] for row in rows] != list(range(1, len(rows) + 1)) or not rows:
        raise SnapshotRepairError("incomplete_ranking")
    expected = list(expected_unknown_ranks)
    if (not expected or any(type(rank) is not int for rank in expected)
            or len(set(expected)) != len(expected)):
        raise SnapshotRepairError("invalid_unknown_ranks")
    unknown = {row["rank"] for row in rows if not _known(row)}
    if set(expected) != unknown:
        raise SnapshotRepairError("unknown_set_changed")
    replacements = list(replacement_members)
    if (any(not isinstance(row, dict) or type(row.get("rank")) is not int for row in replacements)
            or len({row["rank"] for row in replacements}) != len(replacements)
            or {row["rank"] for row in replacements} != unknown):
        raise SnapshotRepairError("replacement_set_conflict")
    indexed = {row["rank"]: deepcopy(row) for row in replacements}
    members = []
    scope, anchor = view["scope"], original["ranking_cache_time"]
    for row in rows:
        if row["rank"] not in indexed:
            members.append(deepcopy(row))
            continue
        replacement = indexed[row["rank"]]
        _validate_replacement(row, replacement, scope=scope, anchor=anchor,
                              tag=original["default_week"], source_rows=source_rows, completed_at=completed_at)
        if is_personal_history_member(replacement):
            replacement["binding_revision"] = personal_binding_revision(replacement, scope)
        else:
            replacement["binding_revision"] = content_revision({key: replacement.get(key) for key in
                ("rank", "global_id", "display_identity_id", "identity_id", "display_locator")})
        members.append(replacement)
    revision = ranking_member_revision(scope, members)
    repaired_view = aggregate_equipment_view(timestamp=original["timestamp"], scope=deepcopy(scope),
        members=members, checked_at=view["checked_at"], completed_at=completed_at,
        member_revision=revision, policy_revision=view["equipment_policy_revision"])
    document = deepcopy(original)
    document.update(equipment_view=repaired_view, member_revision=revision,
                    equipment_view_revision=repaired_view["equipment_view_revision"],
                    kungfu_statistics=_summary_statistics(repaired_view))
    _validate_document(document)
    if not all(_known(row) for row in repaired_view["members"]):
        raise SnapshotRepairError("incomplete_classification")
    for old, new in zip(rows, repaired_view["members"]):
        if old["rank"] not in unknown and not _same(old, new):
            raise SnapshotRepairError("preserved_member_changed")
    return document


def _field(reference: str, key: str) -> Any:
    if key and "." not in key and not key.startswith("$"):
        return reference + "." + key
    entries = {"$cond": [{"$eq": [{"$type": reference}, "object"]},
                           {"$objectToArray": reference}, []]}
    return {"$arrayElemAt": [{"$map": {"input": {"$filter": {"input": entries,
        "as": "field", "cond": {"$eq": ["$$field.k", {"$literal": key}]}}},
        "as": "field", "in": "$$field.v"}}, 0]}


def _numeric_shape(expression: Any, value: Any, depth: int = 0) -> Optional[Dict[str, Any]]:
    """Root literal equality is strict except Mongo numeric coercion.

    Add a compact type tree only for numeric leaves. Unlike a full recursive
    equality guard this does not repeat every large nested subtree as a literal.
    Array operands are guarded because Mongo need not short-circuit $and.
    """
    if depth > 60:
        raise SnapshotRepairError("snapshot_too_deep")
    if isinstance(value, dict) or isinstance(value, list):
        variable, conditions = "repair%d" % depth, []
        reference = "$$" + variable
        if isinstance(value, dict):
            children = ((_field(reference, key), item) for key, item in value.items())
        else:
            array = {"$cond": [{"$isArray": reference}, reference, []]}
            children = (({"$arrayElemAt": [array, index]}, item) for index, item in enumerate(value))
        for child_expression, child in children:
            condition = _numeric_shape(child_expression, child, depth + 1)
            if condition is not None:
                conditions.append(condition)
        if not conditions:
            return None
        return {"$let": {"vars": {variable: expression}, "in": {"$and": conditions}}}
    kind = _bytes({"v": value})[4]
    if kind in _NUMERIC_BSON_TYPES:
        return {"$eq": [{"$type": expression}, _NUMERIC_BSON_TYPES[kind]]}
    return None


def exact_snapshot_guard(document: Dict[str, Any]) -> Dict[str, Any]:
    """Original BSON equality, including numeric types, in a Mongo 4.4 query."""
    if not isinstance(document, dict) or "_id" not in document:
        raise SnapshotRepairError("snapshot_id_required")
    frozen = _bytes(document).decode()
    # Comparing $$ROOT directly to a document literal hits a Mongo 4.4
    # optimizer FieldPath error; ordered key/value entries retain exact content.
    entries = [{"k": key, "v": value} for key, value in frozen.items()]
    conditions = [{"$eq": [{"$objectToArray": "$$ROOT"}, {"$literal": entries}]}]
    types = _numeric_shape("$$ROOT", frozen)
    if types is not None:
        conditions.append(types)
    return {"_id": frozen["_id"], "$expr": {"$and": conditions}}


def _command(expected: Dict[str, Any], replacement: Dict[str, Any], *,
             collection_name: str, max_command_bytes: int) -> Dict[str, Any]:
    if type(max_command_bytes) is not int or not 0 < max_command_bytes <= MAX_REPAIR_COMMAND_BYTES:
        raise SnapshotRepairError("invalid_command_limit")
    guard = exact_snapshot_guard(expected)
    command = {"update": collection_name, "updates": [{"q": guard, "u": replacement,
               "multi": False, "upsert": False}], "ordered": True}
    if len(_bytes(command)) > max_command_bytes:
        raise SnapshotRepairError("repair_command_too_large")
    return guard


def _validate_pair(expected: Dict[str, Any], replacement: Dict[str, Any]) -> None:
    _validate_document(expected)
    _validate_document(replacement)
    for key in _IMMUTABLE_HEADERS:
        if (key in expected) != (key in replacement) or not _same(expected.get(key), replacement.get(key)):
            raise SnapshotRepairError("immutable_header_changed")
    if not _same(replacement.get("kungfu_statistics"), _summary_statistics(replacement["equipment_view"])):
        raise SnapshotRepairError("invalid_summary_statistics")


async def compare_and_swap_snapshot(
    collection: Any, expected: Dict[str, Any], replacement: Dict[str, Any], *,
    timeout_seconds: float = 10, max_command_bytes: int = MAX_REPAIR_COMMAND_BYTES,
) -> Dict[str, Any]:
    """One exact replacement, bounded readback, no upsert or write replay.

    Cancellation propagates. A later explicit invocation can resolve an earlier
    ambiguous result by exact replacement equality before issuing any write.
    An I/O exception is never interpreted as evidence that nothing was written.
    """
    if not _finite(timeout_seconds) or timeout_seconds > 30:
        raise SnapshotRepairError("invalid_timeout")
    expected, replacement = _bytes(expected).decode(), _bytes(replacement).decode()
    _validate_pair(expected, replacement)
    guard = _command(expected, replacement, collection_name=getattr(collection, "name", "jjc_ranking_stat_summaries"),
                     max_command_bytes=max_command_bytes)
    async def read():
        return await asyncio.wait_for(collection.find_one({"_id": expected["_id"]},
                                      max_time_ms=int(timeout_seconds * 1000)), timeout_seconds)
    def answer(status: str, recovered: bool) -> Dict[str, Any]:
        return {"status": status, "recovered": recovered,
                "revision": replacement["equipment_view_revision"],
                "document_sha256": snapshot_digest(replacement)}
    try:
        observed = await read()
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise SnapshotRepairError("read_failed") from exc
    if observed is not None and _same(observed, replacement):
        return answer("already_applied", False)
    if observed is None or not _same(observed, expected):
        raise SnapshotRepairError("conflict")
    uncertain = False
    try:
        result = await asyncio.wait_for(collection.replace_one(guard, replacement, upsert=False), timeout_seconds)
        uncertain = getattr(result, "acknowledged", False) is not True
        matched = None if uncertain else result.matched_count
    except asyncio.CancelledError:
        raise
    except Exception:
        uncertain, matched = True, None
    try:
        observed = await read()
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise SnapshotRepairError("publish_unknown") from exc
    if observed is not None and _same(observed, replacement):
        return answer("published", uncertain or matched != 1)
    if not uncertain and matched == 0:
        raise SnapshotRepairError("conflict")
    raise SnapshotRepairError("publish_unknown")


async def rollback_snapshot(collection: Any, *, applied: Dict[str, Any], backup: Dict[str, Any],
                            timeout_seconds: float = 10,
                            max_command_bytes: int = MAX_REPAIR_COMMAND_BYTES) -> Dict[str, Any]:
    """Restore only the exact applied version; never overwrite a later writer."""
    return await compare_and_swap_snapshot(collection, applied, backup,
        timeout_seconds=timeout_seconds, max_command_bytes=max_command_bytes)


def decode_snapshot_backup(encoded: bytes, *, expected_sha256: str) -> Dict[str, Any]:
    if not isinstance(encoded, bytes) or hashlib.sha256(encoded).hexdigest() != expected_sha256:
        raise SnapshotRepairError("backup_digest_mismatch")
    try:
        document = BSON(encoded).decode()
    except Exception as exc:
        raise SnapshotRepairError("invalid_backup") from exc
    _validate_document(document)
    return document

