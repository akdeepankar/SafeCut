import asyncio
from typing import List, Optional, Dict, Any
from google.cloud.firestore_v1.client import Client as FirestoreClient
from google.cloud.firestore_v1.base_query import FieldFilter

from app.models.detection import (
    ContentDetection,
    SensitiveMoment,
    ContentAnalysisRun,
    VideoUnderstandingAnalysis,
    DetectionSummaryResponse,
)
from app.repositories.interfaces.content_detection_repository import IContentDetectionRepository
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreContentDetectionRepository(IContentDetectionRepository):
    """
    Firestore persistent repository for Content Detections, Sensitive Moments, and Video Analyses.
    Collections:
      videos/{video_id}/content_detections/{detection_id}
      videos/{video_id}/video_analyses/{analysis_id}
      videos/{video_id}/content_analysis_runs/{run_id}
    """

    def __init__(self, client: Optional[FirestoreClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> FirestoreClient:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _save_sync(
        self,
        video_id: str,
        detections: List[Any],
        run: Optional[Any] = None,
    ) -> List[Any]:
        video_ref = self.client.collection("videos").document(video_id)
        det_collection = video_ref.collection("content_detections")

        # Save run / analysis metadata if provided
        if run:
            if isinstance(run, VideoUnderstandingAnalysis):
                analysis_ref = video_ref.collection("video_analyses").document(run.analysis_id)
                analysis_ref.set(run.model_dump(mode="json"))
            else:
                run_ref = video_ref.collection("content_analysis_runs").document(run.run_id)
                run_ref.set(run.model_dump(mode="json"))

        # Batch write detections (up to 500 per batch)
        if detections:
            batch = self.client.batch()
            for det in detections:
                det_id = getattr(det, "detection_id", None)
                if not det_id:
                    continue
                doc_ref = det_collection.document(det_id)
                dumped = det.model_dump(mode="json") if hasattr(det, "model_dump") else det
                batch.set(doc_ref, dumped)
            batch.commit()

        run_id = getattr(run, "analysis_id", getattr(run, "run_id", "none")) if run else "none"
        logger.info(
            f"[Firestore] Persisted {len(detections)} detections for video '{video_id}' "
            f"(run_id={run_id})"
        )
        return detections

    async def save_detections(
        self,
        video_id: str,
        detections: List[Any],
        run: Optional[Any] = None,
    ) -> List[Any]:
        """Persists detections and run metadata into Firestore."""
        return await asyncio.to_thread(self._save_sync, video_id, detections, run)

    def _save_analysis_sync(
        self,
        video_id: str,
        analysis: VideoUnderstandingAnalysis,
    ) -> VideoUnderstandingAnalysis:
        video_ref = self.client.collection("videos").document(video_id)
        analysis_ref = video_ref.collection("video_analyses").document(analysis.analysis_id)
        analysis_ref.set(analysis.model_dump(mode="json"))
        return analysis

    async def save_analysis(
        self,
        video_id: str,
        analysis: VideoUnderstandingAnalysis,
    ) -> VideoUnderstandingAnalysis:
        """Saves a structured Agentic Video Understanding analysis record."""
        return await asyncio.to_thread(self._save_analysis_sync, video_id, analysis)

    def _get_latest_analysis_sync(
        self, video_id: str, audience_profile_id: Optional[str] = None
    ) -> Optional[VideoUnderstandingAnalysis]:
        analyses_collection = (
            self.client.collection("videos")
            .document(video_id)
            .collection("video_analyses")
        )
        query = analyses_collection
        if audience_profile_id:
            query = query.where(filter=FieldFilter("audience_profile_id", "==", audience_profile_id))

        docs = list(query.stream())
        if not docs:
            return None
        analyses = [VideoUnderstandingAnalysis.model_validate(doc.to_dict()) for doc in docs]
        analyses.sort(key=lambda a: a.started_at, reverse=True)
        return analyses[0]

    async def get_latest_analysis(
        self, video_id: str, audience_profile_id: Optional[str] = None
    ) -> Optional[VideoUnderstandingAnalysis]:
        """Retrieves the latest Agentic Video Understanding analysis record for a video."""
        return await asyncio.to_thread(self._get_latest_analysis_sync, video_id, audience_profile_id)

    def _get_detections_sync(
        self,
        video_id: str,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        action: Optional[str] = None,
        scene_id: Optional[str] = None,
    ) -> List[ContentDetection]:
        det_collection = (
            self.client.collection("videos")
            .document(video_id)
            .collection("content_detections")
        )

        query = det_collection
        if category:
            query = query.where(filter=FieldFilter("category", "==", category.lower()))
        if subtype:
            query = query.where(filter=FieldFilter("subtype", "==", subtype.lower()))
        if action:
            query = query.where(filter=FieldFilter("policy_action", "==", action.upper()))
        if scene_id:
            query = query.where(filter=FieldFilter("scene_id", "==", scene_id))

        docs = list(query.stream())
        detections = [ContentDetection.model_validate(doc.to_dict()) for doc in docs]
        # Guarantee ordering by start_ms
        detections.sort(key=lambda d: (d.start_ms, d.end_ms, d.detection_id))
        return detections

    async def get_detections(
        self,
        video_id: str,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        action: Optional[str] = None,
        scene_id: Optional[str] = None,
    ) -> List[ContentDetection]:
        """Retrieves detections ordered by start_ms with optional filters."""
        return await asyncio.to_thread(
            self._get_detections_sync, video_id, category, subtype, action, scene_id
        )

    def _get_latest_run_sync(
        self, video_id: str, audience_profile_id: Optional[str] = None
    ) -> Optional[ContentAnalysisRun]:
        runs_collection = (
            self.client.collection("videos")
            .document(video_id)
            .collection("content_analysis_runs")
        )
        query = runs_collection
        if audience_profile_id:
            query = query.where(filter=FieldFilter("audience_profile_id", "==", audience_profile_id))

        docs = list(query.stream())
        if not docs:
            return None
        runs = [ContentAnalysisRun.model_validate(doc.to_dict()) for doc in docs]
        runs.sort(key=lambda r: r.started_at, reverse=True)
        return runs[0]

    async def get_latest_run(
        self, video_id: str, audience_profile_id: Optional[str] = None
    ) -> Optional[ContentAnalysisRun]:
        """Retrieves the latest analysis run metadata for a video."""
        return await asyncio.to_thread(self._get_latest_run_sync, video_id, audience_profile_id)

    async def get_summary(self, video_id: str) -> DetectionSummaryResponse:
        """Computes summary metrics for a video's detections."""
        detections = await self.get_detections(video_id)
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
