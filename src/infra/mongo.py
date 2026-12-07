from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional, Tuple

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from nonebot import logger

_client: Optional[AsyncIOMotorClient] = None
_db: Optional[AsyncIOMotorDatabase] = None

EQUIPMENT_READ_V1_INDEXES: Tuple[Tuple[str, List[Tuple[str, int]]], ...] = (
    (
        "idx_equipment_winner_latest_v1",
        [
            ("equipment_winner_gids_v1", 1),
            ("equipment_read_time_v1", -1),
            ("equipment_match_id_v1", -1),
            ("_id", 1),
        ],
    ),
    (
        "idx_equipment_team1_state_time_source_v1",
        [
            ("data.detail.team1.players_info.global_id", 1),
            ("equipment_read_valid_v1", 1),
            ("equipment_read_time_v1", 1),
            ("_id", 1),
        ],
    ),
    (
        "idx_equipment_team2_state_time_source_v1",
        [
            ("data.detail.team2.players_info.global_id", 1),
            ("equipment_read_valid_v1", 1),
            ("equipment_read_time_v1", 1),
            ("_id", 1),
        ],
    ),
)


async def init_mongo(uri: str) -> AsyncIOMotorDatabase:
    global _client, _db
    logger.info("正在连接 MongoDB...")
    _client = AsyncIOMotorClient(uri, maxPoolSize=10, serverSelectionTimeoutMS=5000)
    # 触发连接验证
    await _client.admin.command("ping")
    db_name = uri.rsplit("/", 1)[-1].split("?")[0]
    _db = _client[db_name]
    await _ensure_indexes(_db)
    logger.info("MongoDB 连接成功，数据库: {}", db_name)
    return _db


def get_db() -> AsyncIOMotorDatabase:
    if _db is None:
        raise RuntimeError("MongoDB 未初始化，请先调用 init_mongo()")
    return _db


async def close_mongo() -> None:
    global _client, _db
    if _client is not None:
        _client.close()
        _client = None
        _db = None


async def health_check() -> dict:
    """用于验证 MongoDB 连通性的诊断接口。"""
    import time

    import pymongo

    result = {
        "motor_installed": True,
        "pymongo_version": pymongo.__version__,
        "connected": False,
        "ping_ms": None,
        "collections": [],
        "error": None,
    }

    if _db is None:
        result["error"] = "MongoDB 未初始化"
        return result

    try:
        start = time.monotonic()
        await _db.command("ping")
        elapsed_ms = round((time.monotonic() - start) * 1000, 2)
        result["connected"] = True
        result["ping_ms"] = elapsed_ms
        result["collections"] = await _db.list_collection_names()
    except Exception as exc:
        result["error"] = str(exc)

    return result


async def _safe_create_index(
    db: AsyncIOMotorDatabase,
    collection_name: str,
    keys: Any,
    *,
    name: str,
    **kwargs: Any,
) -> None:
    from pymongo.errors import DuplicateKeyError, OperationFailure

    col = db[collection_name]
    try:
        indexes = await col.index_information()
        existing = indexes.get(name)
        if existing is not None:
            desired_keys = keys if isinstance(keys, list) else [(keys, 1)]
            desired_unique = bool(kwargs.get("unique", False))
            desired_expire = kwargs.get("expireAfterSeconds")
            desired_partial = kwargs.get("partialFilterExpression")
            existing_keys = list(existing.get("key") or [])
            existing_unique = bool(existing.get("unique", False))
            existing_expire = existing.get("expireAfterSeconds")
            existing_partial = existing.get("partialFilterExpression")
            if (
                existing_keys != desired_keys
                or existing_unique != desired_unique
                or existing_expire != desired_expire
                or existing_partial != desired_partial
            ):
                if existing_unique or desired_unique:
                    logger.error(
                        "唯一索引定义不一致，禁止自动删除重建: collection={} index={} old_keys={} new_keys={} old_unique={} new_unique={} old_expire={} new_expire={} old_partial={} new_partial={}",
                        collection_name,
                        name,
                        existing.get("key"),
                        desired_keys,
                        existing_unique,
                        desired_unique,
                        existing_expire,
                        desired_expire,
                        existing_partial,
                        desired_partial,
                    )
                    return
                logger.warning(
                    "索引定义变更，准备重建: collection={} index={} old_keys={} new_keys={} old_unique={} new_unique={} old_expire={} new_expire={} old_partial={} new_partial={}",
                    collection_name,
                    name,
                    existing.get("key"),
                    desired_keys,
                    existing_unique,
                    desired_unique,
                    existing_expire,
                    desired_expire,
                    existing_partial,
                    desired_partial,
                )
                await col.drop_index(name)
        await col.create_index(keys, name=name, **kwargs)
    except DuplicateKeyError:
        logger.warning(f"索引创建跳过(数据冲突): collection={collection_name} index={name}")
    except OperationFailure as exc:
        if "already exists" in str(exc).lower() or exc.code == 85:
            return  # 索引已存在，正常
        logger.warning(f"索引创建失败: collection={collection_name} index={name} error={exc}")


async def ensure_equipment_read_indexes(db: AsyncIOMotorDatabase) -> None:
    """幂等创建 jjc_match_detail 本地最新胜场装备读索引（v1）。"""
    for index_name, keys in EQUIPMENT_READ_V1_INDEXES:
        await _safe_create_index(db, "jjc_match_detail", keys, name=index_name)


async def verify_equipment_read_indexes(db: AsyncIOMotorDatabase) -> Dict[str, Any]:
    """只读校验 jjc_match_detail 本地最新胜场装备读索引是否就绪。"""
    indexes = await db["jjc_match_detail"].index_information()
    missing: List[str] = []
    mismatched: List[Dict[str, Any]] = []
    for index_name, desired_keys in EQUIPMENT_READ_V1_INDEXES:
        existing = indexes.get(index_name)
        if existing is None:
            missing.append(index_name)
            continue
        existing_keys = list(existing.get("key") or [])
        existing_unique = bool(existing.get("unique", False))
        existing_expire = existing.get("expireAfterSeconds")
        existing_partial = existing.get("partialFilterExpression")
        if (
            existing_keys != desired_keys
            or existing_unique
            or existing_expire is not None
            or existing_partial is not None
        ):
            mismatched.append(
                {
                    "name": index_name,
                    "expected_key": list(desired_keys),
                    "actual_key": existing_keys,
                    "unique": existing_unique,
                    "expireAfterSeconds": existing_expire,
                    "partialFilterExpression": existing_partial,
                }
            )
    return {
        "ready": not missing and not mismatched,
        "missing": missing,
        "mismatched": mismatched,
    }


async def _ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    """幂等创建所有集合的索引。已存在的索引会被跳过，数据冲突仅警告不阻塞。"""
    import config as cfg

    async def _safe_index(collection_name: str, keys, *, name: str, **kwargs):
        await _safe_create_index(db, collection_name, keys, name=name, **kwargs)

    # This optional queue has strict index contracts. Its runtime validates them
    # again before consuming, so a failure must not disable existing features.
    from src.storage.mongo_repos.jjc_kungfu_refresh_repo import JjcKungfuRefreshRepo
    try:
        await JjcKungfuRefreshRepo(db=db).ensure_indexes()
    except Exception:
        logger.exception("心法刷新队列索引未就绪，新刷新功能将保持停用")

    # server_master_cache
    await _safe_index("server_master_cache", "key", name="idx_key", unique=True)
    await _safe_index("server_master_cache", "cached_at", name="idx_cached_at")
    await _safe_index(
        "server_master_cache", "expires_at_dt", name="idx_expires_at_dt", expireAfterSeconds=0
    )

    # status_cache
    await _safe_index("status_cache", "cache_name", name="idx_cache_name", unique=True)

    # jjc_role_recent
    await _safe_index(
        "jjc_role_recent", [("server", 1), ("name", 1)], name="idx_server_name", unique=True
    )
    await _safe_index("jjc_role_recent", "cached_at", name="idx_cached_at")
    await _safe_index(
        "jjc_role_recent", "expires_at_dt", name="idx_expires_at_dt", expireAfterSeconds=0
    )

    # jjc_match_detail
    await _safe_index("jjc_match_detail", "match_id", name="idx_match_id", unique=True)
    await _safe_index(
        "jjc_match_detail", "data.detail.match_time", name="idx_detail_match_time"
    )
    await _safe_index(
        "jjc_match_detail",
        [("data.detail.team1.players_info.server", 1), ("data.detail.team1.players_info.role_name", 1)],
        name="idx_detail_team1_server_role_name",
    )
    await _safe_index(
        "jjc_match_detail",
        [("data.detail.team2.players_info.server", 1), ("data.detail.team2.players_info.role_name", 1)],
        name="idx_detail_team2_server_role_name",
    )
    await _safe_index(
        "jjc_match_detail",
        "data.detail.team1.players_info.global_id",
        name="idx_detail_team1_player_global_id",
    )
    await _safe_index(
        "jjc_match_detail",
        "data.detail.team2.players_info.global_id",
        name="idx_detail_team2_player_global_id",
    )
    await _safe_index(
        "jjc_match_detail", "data.replay.data.players.role_id", name="idx_replay_player_role_id"
    )
    await _safe_index(
        "jjc_match_detail", "data.replay.data.players.global_role_id", name="idx_replay_player_global_role_id"
    )
    if int(getattr(cfg, "JJC_RANKING_LOCAL_WIN_EQUIPMENT_ENABLED", 0) or 0) == 1:
        await ensure_equipment_read_indexes(db)

    # jjc_match_facts
    await _safe_index("jjc_match_facts", "match_id", name="idx_match_id", unique=True)
    await _safe_index(
        "jjc_match_facts",
        [("any_team_combo_keys", 1), ("match_time", -1), ("match_id", -1)],
        name="idx_active_combo_time",
        partialFilterExpression={"active": True},
    )
    await _safe_index(
        "jjc_match_facts",
        [("match_time", -1), ("match_id", -1)],
        name="idx_active_time",
        partialFilterExpression={"active": True},
    )

    # jjc_match_participants
    await _safe_index(
        "jjc_match_participants",
        [("match_id", 1), ("global_id", 1)],
        name="idx_match_global_id",
        unique=True,
    )
    await _safe_index(
        "jjc_match_participants",
        [("global_id", 1), ("match_type", 1), ("detail_available", 1), ("match_time", -1), ("match_id", -1)],
        name="idx_global_available_time",
    )
    await _safe_index(
        "jjc_match_participants",
        [
            ("global_id", 1),
            ("season_id", 1),
            ("match_type", 1),
            ("detail_available", 1),
            ("match_time", -1),
            ("match_id", -1),
        ],
        name="idx_global_season_available_time",
    )
    await _safe_index(
        "jjc_match_participants",
        [("match_type", 1), ("detail_available", 1), ("match_time", 1), ("tuilan_score", -1)],
        name="idx_available_time_tuilan_score",
    )
    await _safe_index(
        "jjc_match_participants",
        [("match_type", 1), ("detail_available", 1), ("match_time", 1), ("game_score", -1)],
        name="idx_available_time_game_score",
    )

    # jjc_ranking_cache
    await _safe_index("jjc_ranking_cache", "cache_key", name="idx_cache_key", unique=True)
    await _safe_index("jjc_ranking_cache", "created_at", name="idx_created_at", expireAfterSeconds=7200)

    # reminders
    await _safe_index("reminders", "reminder_id", name="idx_reminder_id", unique=True)
    await _safe_index(
        "reminders", [("group_id", 1), ("status", 1)], name="idx_group_status"
    )
    await _safe_index(
        "reminders", [("status", 1), ("remind_at", 1)], name="idx_status_remind_at"
    )

    # wanbaolou_subscriptions
    await _safe_index(
        "wanbaolou_subscriptions",
        [("user_id", 1), ("item_name", 1)],
        name="idx_user_item",
        unique=True,
    )

    # group_configs
    await _safe_index("group_configs", "group_id", name="idx_group_id", unique=True)

    # role_identities
    await _safe_index("role_identities", "identity_key", name="idx_identity_key", unique=True)
    await _safe_index(
        "role_identities", "global_id", name="idx_global_id", unique=True,
        partialFilterExpression={"global_id": {"$type": "string"}},
    )
    await _safe_index("role_identities", "global_role_id", name="idx_global_role_id")
    await _safe_index(
        "role_identities", [("zone", 1), ("game_role_id", 1)],
        name="idx_zone_game_role_id",
    )
    await _safe_index(
        "role_identities", [("zone", 1), ("role_id", 1)],
        name="idx_zone_role_id",
    )
    await _safe_index(
        "role_identities", [("normalized_server", 1), ("normalized_name", 1)],
        name="idx_normalized_server_name",
    )
    # Every branch of the ranking resolver OR needs an index, including legacy raw names.
    await _safe_index("role_identities", [("server", 1), ("name", 1)], name="idx_server_name")
    await _safe_index("role_identities", "normalized_name", name="idx_normalized_name")
    await _safe_index("role_identities", "last_seen_at", name="idx_last_seen_at")

    # role_identities_history
    await _safe_index("role_identities_history", "identity_key", name="idx_identity_key")
    await _safe_index("role_identities_history", "global_role_id", name="idx_global_role_id")
    await _safe_index("role_identities_history", "archived_at", name="idx_archived_at")

    # jjc_equipment_snapshot
    await _safe_index("jjc_equipment_snapshot", "snapshot_hash", name="idx_snapshot_hash", unique=True)
    await _safe_index("jjc_equipment_snapshot", "last_seen_at", name="idx_last_seen_at")

    # jjc_talent_snapshot
    await _safe_index("jjc_talent_snapshot", "snapshot_hash", name="idx_snapshot_hash", unique=True)
    await _safe_index("jjc_talent_snapshot", "last_seen_at", name="idx_last_seen_at")

    # role_jjc_cache
    await _safe_index("role_jjc_cache", "identity_key", name="idx_identity_key", unique=True)
    await _safe_index(
        "role_jjc_cache",
        "identity_id",
        name="idx_identity_id",
        partialFilterExpression={"identity_id": {"$exists": True}},
    )
    await _safe_index("role_jjc_cache", "global_id", name="idx_global_id")
    await _safe_index("role_jjc_cache", "global_role_id", name="idx_global_role_id")
    await _safe_index(
        "role_jjc_cache", [("zone", 1), ("game_role_id", 1)],
        name="idx_zone_game_role_id",
    )
    await _safe_index(
        "role_jjc_cache", [("normalized_server", 1), ("normalized_name", 1)],
        name="idx_normalized_server_name",
    )
    await _safe_index("role_jjc_cache", "checked_at", name="idx_checked_at", expireAfterSeconds=604800)

    # jjc_sync_role_queue（旧队列仅在启动时保留迁移幂等唯一索引，其余历史索引不重复声明、不主动删除）
    await _safe_index("jjc_sync_role_queue", "identity_key", name="idx_identity_key", unique=True)

    # jjc_sync_identity_queue
    await _safe_index(
        "jjc_sync_identity_queue",
        [("status", 1), ("queue_front_order", -1), ("queue_front_rank", 1),
         ("priority", -1), ("queued_at", 1), ("identity_key", 1), ("_id", 1)],
        name="idx_status_ranking_front",
    )
    await _safe_index("jjc_sync_identity_queue", "identity_id", name="idx_identity_id", unique=True)
    await _safe_index("jjc_sync_identity_queue", "identity_key", name="idx_identity_key")
    await _safe_index(
        "jjc_sync_identity_queue",
        [("status", 1), ("priority", 1), ("next_sync_after", 1)],
        name="idx_status_priority_next_sync_after",
    )
    await _safe_index(
        "jjc_sync_identity_queue",
        [("status", 1), ("priority", -1), ("queued_at", 1)],
        name="idx_status_priority_queued_at",
    )
    await _safe_index(
        "jjc_sync_identity_queue",
        [("normalized_server", 1), ("normalized_name", 1)],
        name="idx_normalized_server_name",
    )
    await _safe_index("jjc_sync_identity_queue", "global_id", name="idx_global_id")
    await _safe_index("jjc_sync_identity_queue", "global_role_id", name="idx_global_role_id")
    await _safe_index("jjc_sync_identity_queue", "lease_expires_at", name="idx_lease_expires_at")

    # jjc_sync_match_seen
    await _safe_index("jjc_sync_match_seen", "match_id", name="idx_match_id", unique=True)
    await _safe_index(
        "jjc_sync_match_seen",
        [("status", 1), ("match_time", 1)],
        name="idx_status_match_time",
    )
    await _safe_index("jjc_sync_match_seen", "source_identity_key", name="idx_source_identity_key")
    await _safe_index("jjc_sync_match_seen", "source_identity_id", name="idx_source_identity_id")
    await _safe_index("jjc_sync_match_seen", "lease_expires_at", name="idx_lease_expires_at")

    # jjc_sync_state
    await _safe_index("jjc_sync_state", "key", name="idx_key", unique=True)

    # jjc_sync_workers
    await _safe_index("jjc_sync_workers", "worker_id", name="idx_worker_id", unique=True)
    await _safe_index("jjc_sync_workers", "heartbeat_at", name="idx_heartbeat_at")
    await _safe_index(
        "jjc_sync_workers",
        [("status", 1), ("heartbeat_at", -1)],
        name="idx_status_heartbeat_at",
    )

    # announcements
    await _safe_index("announcements", "announcement_id", name="idx_announcement_id", unique=True)
    await _safe_index(
        "announcements", [("date", -1), ("created_at", -1)], name="idx_date_created_at"
    )

    # jjc_role_indicator
    await _safe_index("jjc_role_indicator", "cache_key", name="idx_cache_key", unique=True)
    await _safe_index(
        "jjc_role_indicator",
        "identity_id",
        name="idx_identity_id",
        partialFilterExpression={"identity_id": {"$exists": True}},
    )
    await _safe_index("jjc_role_indicator", "cached_at", name="idx_cached_at")

    # jjc_ranking_stat_summaries
    await _safe_index("jjc_ranking_stat_summaries", "timestamp", name="idx_timestamp", unique=True)
    await _safe_index(
        "jjc_ranking_stat_summaries", [("generated_at", -1)], name="idx_generated_at"
    )
    await _safe_index(
        "jjc_ranking_stat_summaries",
        [("ranking_cache_time", -1)],
        name="idx_ranking_cache_time",
    )
    await _safe_index(
        "jjc_ranking_stat_summaries",
        [("current_season", 1), ("default_week", 1)],
        name="idx_current_season_default_week",
    )
    await _safe_index(
        "jjc_ranking_stat_summaries",
        [("schema_version", 1), ("current_season", 1), ("timestamp", -1)],
        name="idx_schema_version_season_timestamp",
    )
    await _safe_index(
        "jjc_ranking_stat_summaries",
        [("current_season", 1), ("timestamp", -1)],
        name="idx_current_season_timestamp",
    )

    # jjc_ranking_stat_details
    await _safe_index(
        "jjc_ranking_stat_details",
        [("timestamp", 1), ("range", 1), ("lane", 1), ("kungfu", 1)],
        name="idx_timestamp_range_lane_kungfu",
        unique=True,
    )

    # jjc_peak_score_rankings
    await _safe_index(
        "jjc_peak_score_rankings",
        [("anchor_timestamp", 1), ("score_type", 1), ("version", 1)],
        name="idx_anchor_score_type_version",
        unique=True,
    )
    await _safe_index(
        "jjc_peak_score_rankings",
        [("anchor_timestamp", -1), ("score_type", 1), ("status", 1)],
        name="idx_anchor_score_type_status",
    )

    # role_identity_changes
    await _safe_index(
        "role_identity_changes",
        [("global_id", 1), ("observed_at", -1)],
        name="idx_global_id_observed_at",
    )
    await _safe_index(
        "role_identity_changes",
        [("before.server", 1), ("before.name", 1)],
        name="idx_before_server_name",
    )

    logger.info("MongoDB 索引初始化完成")
