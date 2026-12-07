"""Merge split role_identities records caused by server transfer/rename.

Rules (strict, evidence-backed):
1. Find groups in `role_identities` sharing the same `global_role_id` (SK01) with >= 2 docs
   where there is exactly 1 unique numeric `global_id` (primary doc) and >= 1 orphan doc
   missing `global_id`.
2. Cross-verify in `jjc_match_detail`: look up the latest match for that `global_id`, and
   verify that its player entry `(server, role_id)` matches the orphan doc's `(server, role_id)`.
3. In `--apply` mode:
   - Export full JSON backup of all touched `role_identities` and `jjc_kungfu_refresh_queue` docs.
   - Record an immutable transfer/rename audit entry into `role_identity_changes`.
   - Update the primary `global_id` doc in place with the new `(zone, server, name, role_id, game_role_id)`.
   - Delete the orphan doc(s) without `global_id` and clean up any duplicate queue rows.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import pymongo

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import config as cfg
from src.storage.mongo_repos.role_identity_changes_repo import (
    classify_identity_change,
    normalize_identity_snapshot,
)


def _strip_server_suffix(name: Optional[str], server: Optional[str]) -> str:
    text = str(name or "").strip()
    srv = str(server or "").strip()
    if text and srv and text.endswith("·" + srv):
        return text.rsplit("·", 1)[0]
    return text


def _latest_match_evidence(db: Any, global_id: str) -> Optional[Dict[str, Any]]:
    doc = db.jjc_match_detail.find_one(
        {"equipment_winner_gids_v1": global_id},
        {
            "match_id": 1,
            "equipment_read_time_v1": 1,
            "data.detail.team1.players_info": 1,
            "data.detail.team2.players_info": 1,
        },
        sort=[("equipment_read_time_v1", -1)],
    )
    if doc is None:
        for team in ("team1", "team2"):
            cand = db.jjc_match_detail.find_one(
                {f"data.detail.{team}.players_info.global_id": global_id},
                {
                    "match_id": 1,
                    "equipment_read_time_v1": 1,
                    f"data.detail.{team}.players_info": 1,
                },
                sort=[("equipment_read_time_v1", -1)],
            )
            if cand is not None:
                if doc is None or (cand.get("equipment_read_time_v1") or 0) > (doc.get("equipment_read_time_v1") or 0):
                    doc = cand
    if not doc:
        return None
    detail = ((doc.get("data") or {}).get("detail") or {})
    for team_key in ("team1", "team2"):
        for player in (detail.get(team_key) or {}).get("players_info") or []:
            if str(player.get("global_id") or "") == str(global_id):
                server = str(player.get("server") or "").strip()
                name = _strip_server_suffix(player.get("role_name"), server)
                role_id = str(player.get("role_id") or player.get("game_role_id") or "").strip()
                return {
                    "match_id": doc.get("match_id"),
                    "match_time": doc.get("equipment_read_time_v1"),
                    "server": server,
                    "name": name,
                    "role_id": role_id,
                    "zone": str(player.get("zone") or "").strip() or None,
                }
    return None


def plan_merges(db: Any) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    pipeline = [
        {"$match": {"global_role_id": {"$type": "string", "$ne": ""}}},
        {"$group": {"_id": "$global_role_id", "count": {"$sum": 1}, "ids": {"$push": "$_id"}}},
        {"$match": {"count": {"$gt": 1}}},
    ]
    raw_groups = list(db.role_identities.aggregate(pipeline, allowDiskUse=True))
    all_ids = [oid for g in raw_groups for oid in g["ids"]]
    docs_by_id = {}
    for start in range(0, len(all_ids), 500):
        for row in db.role_identities.find({"_id": {"$in": all_ids[start:start + 500]}}):
            docs_by_id[row["_id"]] = row
    groups = [
        {"_id": g["_id"], "docs": [docs_by_id[oid] for oid in g["ids"] if oid in docs_by_id]}
        for g in raw_groups
    ]
    mergeable: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []

    for group in groups:
        sk01 = group["_id"]
        docs = group["docs"]
        with_gid = [d for d in docs if d.get("global_id") not in (None, "")]
        without_gid = [d for d in docs if d.get("global_id") in (None, "")]
        unique_gids = sorted({str(d["global_id"]).strip() for d in with_gid})
        if len(unique_gids) != 1 or len(with_gid) != 1 or not without_gid:
            skipped.append({
                "sk01": sk01,
                "reason": "ambiguous_primary_count",
                "with_gid": len(with_gid),
                "without_gid": len(without_gid),
                "unique_gids": unique_gids,
            })
            continue

        primary = with_gid[0]
        gid = unique_gids[0]
        evidence = _latest_match_evidence(db, gid)
        if not evidence or not evidence.get("server") or not evidence.get("role_id"):
            skipped.append({
                "sk01": sk01,
                "global_id": gid,
                "reason": "no_match_detail_evidence",
                "primary": (primary.get("server"), primary.get("name"), primary.get("role_id")),
                "orphans": [(o.get("server"), o.get("name"), o.get("role_id")) for o in without_gid],
            })
            continue

        matched_orphan = None
        for orphan in without_gid:
            o_srv = str(orphan.get("server") or "").strip()
            o_rid = str(orphan.get("role_id") or orphan.get("game_role_id") or "").strip()
            if o_srv == evidence["server"] and o_rid == evidence["role_id"]:
                matched_orphan = orphan
                break

        if matched_orphan is None:
            # Check if primary itself already matches latest evidence (orphan is stale)
            p_srv = str(primary.get("server") or "").strip()
            p_rid = str(primary.get("role_id") or primary.get("game_role_id") or "").strip()
            if p_srv == evidence["server"] and p_rid == evidence["role_id"]:
                mergeable.append({
                    "mode": "delete_stale_orphans_only",
                    "sk01": sk01,
                    "global_id": gid,
                    "primary": primary,
                    "target_orphan": None,
                    "orphans": without_gid,
                    "evidence": evidence,
                })
            else:
                skipped.append({
                    "sk01": sk01,
                    "global_id": gid,
                    "reason": "evidence_mismatch_with_orphans",
                    "evidence": evidence,
                    "primary": (p_srv, primary.get("name"), p_rid),
                    "orphans": [(o.get("server"), o.get("name"), o.get("role_id")) for o in without_gid],
                })
            continue

        mergeable.append({
            "mode": "migrate_primary_to_orphan",
            "sk01": sk01,
            "global_id": gid,
            "primary": primary,
            "target_orphan": matched_orphan,
            "orphans": without_gid,
            "evidence": evidence,
        })

    return mergeable, skipped


def apply_merges(db: Any, mergeable: List[Dict[str, Any]], backup_path: str) -> Dict[str, int]:
    backup_records: Dict[str, List[Dict[str, Any]]] = {
        "role_identities": [],
        "jjc_kungfu_refresh_queue": [],
    }
    touched_ids = []
    for item in mergeable:
        touched_ids.append(item["primary"]["_id"])
        for orphan in item["orphans"]:
            touched_ids.append(orphan["_id"])

    if touched_ids:
        backup_records["role_identities"] = list(db.role_identities.find({"_id": {"$in": touched_ids}}))
        backup_records["jjc_kungfu_refresh_queue"] = list(
            db.jjc_kungfu_refresh_queue.find({"_id": {"$in": touched_ids}})
        )

    os.makedirs(os.path.dirname(os.path.abspath(backup_path)), exist_ok=True)
    with open(backup_path, "w", encoding="utf-8") as fh:
        json.dump(backup_records, fh, ensure_ascii=False, indent=2, default=str)

    migrated = 0
    orphans_deleted = 0
    changes_recorded = 0

    for item in mergeable:
        primary = item["primary"]
        target = item["target_orphan"]
        orphans = item["orphans"]
        evidence = item["evidence"]
        gid = item["global_id"]

        if item["mode"] == "migrate_primary_to_orphan" and target is not None:
            before_snap = normalize_identity_snapshot(primary)
            new_server = str(target.get("server") or evidence["server"]).strip()
            new_name = str(target.get("name") or evidence["name"]).strip()
            new_role_id = str(target.get("role_id") or target.get("game_role_id") or evidence["role_id"]).strip()
            new_zone = str(target.get("zone") or evidence.get("zone") or primary.get("zone") or "").strip()

            update_fields: Dict[str, Any] = {
                "server": new_server,
                "normalized_server": new_server,
                "name": new_name,
                "normalized_name": new_name.lower(),
                "role_id": new_role_id,
                "game_role_id": new_role_id,
                "zone": new_zone,
                "updated_at": datetime.now(timezone.utc),
            }
            # Preserve newer jjc_kungfu if target has one and primary lacks or is older
            p_kf = primary.get("jjc_kungfu") if isinstance(primary.get("jjc_kungfu"), dict) else None
            t_kf = target.get("jjc_kungfu") if isinstance(target.get("jjc_kungfu"), dict) else None
            if t_kf and (not p_kf or (t_kf.get("verified_at") or 0) > (p_kf.get("verified_at") or 0)):
                merged_kf = dict(t_kf)
                p_ver = int(p_kf.get("publish_version") or 0) if p_kf else 0
                t_ver = int(t_kf.get("publish_version") or 0)
                merged_kf["publish_version"] = max(p_ver, t_ver, 1)
                update_fields["jjc_kungfu"] = merged_kf

            after_snap = normalize_identity_snapshot({**primary, **update_fields})
            change_type = classify_identity_change(before_snap, after_snap)

            # Remove orphans first so unique indexes on (zone, role_id) or (server, name) never collide
            orphan_ids = [o["_id"] for o in orphans]
            res_del = db.role_identities.delete_many({"_id": {"$in": orphan_ids}})
            orphans_deleted += res_del.deleted_count
            db.jjc_kungfu_refresh_queue.delete_many({"_id": {"$in": orphan_ids}})

            db.role_identities.update_one({"_id": primary["_id"]}, {"$set": update_fields})
            migrated += 1

            if change_type:
                change_doc = {
                    "global_id": gid,
                    "change_type": change_type,
                    "before": before_snap,
                    "after": after_snap,
                    "evidence_source": "match_replay_transfer_merge",
                    "evidence_match_id": int(evidence["match_id"]) if evidence.get("match_id") is not None else None,
                    "observed_at": float(evidence["match_time"]) if evidence.get("match_time") is not None else time.time(),
                    "created_at": datetime.now(timezone.utc),
                }
                filt = {
                    "global_id": gid,
                    "change_type": change_type,
                    "evidence_match_id": change_doc["evidence_match_id"],
                }
                db.role_identity_changes.update_one(filt, {"$setOnInsert": change_doc}, upsert=True)
                changes_recorded += 1
        else:
            orphan_ids = [o["_id"] for o in orphans]
            res_del = db.role_identities.delete_many({"_id": {"$in": orphan_ids}})
            orphans_deleted += res_del.deleted_count
            db.jjc_kungfu_refresh_queue.delete_many({"_id": {"$in": orphan_ids}})

    return {
        "migrated": migrated,
        "orphans_deleted": orphans_deleted,
        "changes_recorded": changes_recorded,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge transferred role_identities split records")
    parser.add_argument("--apply", action="store_true", help="Apply merges (default is dry-run)")
    parser.add_argument(
        "--backup",
        default=f"/root/jx3bot-releases/role-identity-merge-backup-{int(time.time())}.json",
        help="Backup JSON path before --apply",
    )
    args = parser.parse_args()

    uri = cfg.MONGO_URI
    db_name = uri.rsplit("/", 1)[-1].split("?")[0]
    db = pymongo.MongoClient(uri, serverSelectionTimeoutMS=5000)[db_name]

    mergeable, skipped = plan_merges(db)
    print(f"mergeable={len(mergeable)} skipped={len(skipped)}")
    for item in mergeable[:25]:
        p = item["primary"]
        ev = item["evidence"]
        print(
            f"  [MERGE:{item['mode']}] gid={item['global_id']} "
            f"{p.get('server')}/{p.get('name')}({p.get('role_id')}) -> "
            f"{ev.get('server')}/{ev.get('name')}({ev.get('role_id')}) "
            f"match={ev.get('match_id')} orphans={len(item['orphans'])}"
        )
    if len(mergeable) > 25:
        print(f"  ... ({len(mergeable) - 25} more mergeable groups)")

    if skipped:
        from collections import Counter
        print("skipped_reasons=", dict(Counter(s["reason"] for s in skipped)))

    if args.apply:
        summary = apply_merges(db, mergeable, args.backup)
        print("APPLIED:", summary, "backup=", args.backup)
    else:
        print("DRY-RUN ONLY (pass --apply to execute)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
