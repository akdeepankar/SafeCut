import asyncio
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from clickhouse_connect.driver.client import Client as ClickHouseClient

from app.models.detection import ContentDetection, DetectionSummaryResponse
from app.models.enums import ContentCategory, ContentSeverity, PolicyAction
from app.repositories.interfaces.clickhouse_detection_repository import IClickHouseContentDetectionIndexRepository
from app.db.clickhouse import get_clickhouse_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class ClickHouseContentDetectionIndexRepository(IClickHouseContentDetectionIndexRepository):
    """ClickHouse repository for analytical content detection indexing and memory."""

    def __init__(self, client: Optional[ClickHouseClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> ClickHouseClient:
        if self._client is None:
            self._client = get_clickhouse_client()
        return self._client

    def _insert_sync(self, video_id: str, detections: List[ContentDetection]) -> int:
        if not detections:
            return 0

        columns = [
            "video_id",
            "detection_id",
            "scene_id",
            "category",
            "subtype",
            "start_ms",
            "end_ms",
            "severity",
            "policy_action",
            "description",
            "reason",
            "confidence",
            "audience_profile_id",
            "created_at",
        ]

        data = []
        for d in detections:
            cat_val = d.category.value if hasattr(d.category, "value") else str(d.category)
            sub_val = d.subtype.value if hasattr(d.subtype, "value") else (str(d.subtype) if d.subtype else None)
            sev_val = d.severity.value if hasattr(d.severity, "value") else str(d.severity)
            act_val = d.policy_action.value if hasattr(d.policy_action, "value") else str(d.policy_action)

            created = d.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)

            data.append([
                d.video_id,
                d.detection_id,
                d.scene_id,
                cat_val,
                sub_val,
                d.start_ms,
                d.end_ms,
                sev_val,
                act_val,
                d.description,
                d.reason,
                float(d.confidence),
                d.audience_profile_id,
                created,
            ])

        self.client.insert(
            table="safecut_content_detections",
            data=data,
            column_names=columns,
        )
        logger.info(f"[ClickHouse] Indexed {len(data)} detections for video '{video_id}'")
        return len(data)

    async def insert_detections(self, video_id: str, detections: List[ContentDetection]) -> int:
        return await asyncio.to_thread(self._insert_sync, video_id, detections)

    def _delete_sync(self, video_id: str) -> None:
        logger.info(f"[ClickHouse] Deleting content detections for video '{video_id}'")
        query = "ALTER TABLE safecut_content_detections DELETE WHERE video_id = %(video_id)s"
        try:
            self.client.command(query, parameters={"video_id": video_id})
        except Exception as e:
            logger.warning(f"Lightweight delete failed on ClickHouse, trying DELETE FROM: {e}")
            self.client.command("DELETE FROM safecut_content_detections WHERE video_id = %(video_id)s", parameters={"video_id": video_id})

    async def delete_by_video_id(self, video_id: str) -> None:
        await asyncio.to_thread(self._delete_sync, video_id)

    def _get_detections_sync(
        self,
        video_id: str,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        action: Optional[str] = None,
        scene_id: Optional[str] = None,
    ) -> List[ContentDetection]:
        clauses = ["video_id = %(video_id)s"]
        params: Dict[str, Any] = {"video_id": video_id}

        if category:
            clauses.append("lower(category) = lower(%(category)s)")
            params["category"] = category
        if subtype:
            clauses.append("lower(subtype) = lower(%(subtype)s)")
            params["subtype"] = subtype
        if action:
            clauses.append("upper(policy_action) = upper(%(action)s)")
            params["action"] = action
        if scene_id:
            clauses.append("scene_id = %(scene_id)s")
            params["scene_id"] = scene_id

        where_clause = " AND ".join(clauses)
        query = f"""
            SELECT
                video_id, detection_id, scene_id, category, subtype,
                start_ms, end_ms, severity, policy_action, description,
                reason, confidence, audience_profile_id, created_at
            FROM safecut_content_detections
            WHERE {where_clause}
            ORDER BY start_ms ASC, end_ms ASC, detection_id ASC
        """
        result = self.client.query(query, parameters=params)
        detections = []
        for row in result.result_set:
            (
                vid, det_id, sc_id, cat, sub,
                s_ms, e_ms, sev, act, desc,
                rsn, conf, aud_id, cr_at
            ) = row
            detections.append(
                ContentDetection(
                    video_id=vid,
                    detection_id=det_id,
                    scene_id=sc_id,
                    category=ContentCategory(cat) if cat in [c.value for c in ContentCategory] else ContentCategory.LANGUAGE,
                    subtype=sub,
                    start_ms=int(s_ms),
                    end_ms=int(e_ms),
                    severity=ContentSeverity(sev) if sev in [s.value for s in ContentSeverity] else ContentSeverity.LOW,
                    policy_action=PolicyAction(act) if act in [a.value for a in PolicyAction] else PolicyAction.FLAG,
                    description=desc,
                    reason=rsn,
                    confidence=float(conf),
                    requires_action=(act != PolicyAction.ALLOW.value),
                    audience_profile_id=aud_id,
                    created_at=cr_at if isinstance(cr_at, datetime) else datetime.now(timezone.utc),
                )
            )
        return detections

    async def get_detections(
        self,
        video_id: str,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        action: Optional[str] = None,
        scene_id: Optional[str] = None,
    ) -> List[ContentDetection]:
        return await asyncio.to_thread(
            self._get_detections_sync, video_id, category, subtype, action, scene_id
        )

    def _get_summary_sync(self, video_id: str) -> DetectionSummaryResponse:
        detections = self._get_detections_sync(video_id)
        by_category: Dict[str, int] = {}
        by_subtype: Dict[str, int] = {}
        by_action: Dict[str, int] = {}

        for det in detections:
            cat_val = det.category.value if hasattr(det.category, "value") else str(det.category)
            by_category[cat_val] = by_category.get(cat_val, 0) + 1

            if det.subtype:
                sub_val = det.subtype.value if hasattr(det.subtype, "value") else str(det.subtype)
                by_subtype[sub_val] = by_subtype.get(sub_val, 0) + 1

            act_val = det.policy_action.value if hasattr(det.policy_action, "value") else str(det.policy_action)
            by_action[act_val] = by_action.get(act_val, 0) + 1

        return DetectionSummaryResponse(
            video_id=video_id,
            total=len(detections),
            by_category=by_category,
            by_subtype=by_subtype,
            by_action=by_action,
        )

    async def get_summary(self, video_id: str) -> DetectionSummaryResponse:
        return await asyncio.to_thread(self._get_summary_sync, video_id)

    def _count_sync(self, video_id: str) -> int:
        res = self.client.query(
            "SELECT count() FROM safecut_content_detections WHERE video_id = %(video_id)s",
            parameters={"video_id": video_id},
        )
        return int(res.result_set[0][0])

    async def count_by_video_id(self, video_id: str) -> int:
        return await asyncio.to_thread(self._count_sync, video_id)
