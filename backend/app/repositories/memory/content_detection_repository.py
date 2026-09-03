from typing import Dict, List, Optional, Any, Union
from app.models.detection import (
    ContentDetection,
    SensitiveMoment,
    ContentAnalysisRun,
    VideoUnderstandingAnalysis,
    DetectionSummaryResponse,
)
from app.repositories.interfaces.content_detection_repository import IContentDetectionRepository


class InMemoryContentDetectionRepository(IContentDetectionRepository):
    """In-memory implementation of IContentDetectionRepository for testing."""

    def __init__(self) -> None:
        self._detections: Dict[str, Dict[str, Any]] = {}  # video_id -> {detection_id -> ContentDetection/SensitiveMoment}
        self._runs: Dict[str, List[ContentAnalysisRun]] = {}  # video_id -> [ContentAnalysisRun]
        self._analyses: Dict[str, List[VideoUnderstandingAnalysis]] = {}  # video_id -> [VideoUnderstandingAnalysis]

    async def save_detections(
        self,
        video_id: str,
        detections: List[Any],
        run: Optional[Any] = None,
    ) -> List[Any]:
        if video_id not in self._detections:
            self._detections[video_id] = {}
        for det in detections:
            det_id = getattr(det, "detection_id", None)
            if det_id:
                self._detections[video_id][det_id] = det.model_copy(deep=True) if hasattr(det, "model_copy") else det

        if run:
            if isinstance(run, VideoUnderstandingAnalysis):
                if video_id not in self._analyses:
                    self._analyses[video_id] = []
                self._analyses[video_id].append(run.model_copy(deep=True))
            elif isinstance(run, ContentAnalysisRun):
                if video_id not in self._runs:
                    self._runs[video_id] = []
                self._runs[video_id].append(run.model_copy(deep=True))

        return [d.model_copy(deep=True) if hasattr(d, "model_copy") else d for d in detections]

    async def save_analysis(
        self,
        video_id: str,
        analysis: VideoUnderstandingAnalysis,
    ) -> VideoUnderstandingAnalysis:
        if video_id not in self._analyses:
            self._analyses[video_id] = []
        self._analyses[video_id].append(analysis.model_copy(deep=True))
        return analysis

    async def get_latest_analysis(
        self, video_id: str, audience_profile_id: Optional[str] = None
    ) -> Optional[VideoUnderstandingAnalysis]:
        if video_id not in self._analyses or not self._analyses[video_id]:
            return None
        analyses = self._analyses[video_id]
        if audience_profile_id:
            filtered = [a for a in analyses if a.audience_profile_id == audience_profile_id]
            if not filtered:
                return None
            return sorted(filtered, key=lambda a: a.started_at, reverse=True)[0].model_copy(deep=True)
        return sorted(analyses, key=lambda a: a.started_at, reverse=True)[0].model_copy(deep=True)

    async def get_detections(
        self,
        video_id: str,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        action: Optional[str] = None,
        scene_id: Optional[str] = None,
    ) -> List[ContentDetection]:
        if video_id not in self._detections:
            return []
        
        results = list(self._detections[video_id].values())
        if category:
            results = [d for d in results if (d.category.value if hasattr(d.category, "value") else str(d.category)).lower() == category.lower()]
        if subtype:
            results = [d for d in results if d.subtype and (d.subtype.value if hasattr(d.subtype, "value") else str(d.subtype)).lower() == subtype.lower()]
        if action:
            results = [d for d in results if (d.policy_action.value if hasattr(d.policy_action, "value") else str(d.policy_action)).upper() == action.upper()]
        if scene_id:
            results = [d for d in results if getattr(d, "scene_id", None) == scene_id]

        results.sort(key=lambda d: (d.start_ms, d.end_ms, getattr(d, "detection_id", "")))
        return [d.model_copy(deep=True) if hasattr(d, "model_copy") else d for d in results]

    async def get_latest_run(
        self, video_id: str, audience_profile_id: Optional[str] = None
    ) -> Optional[ContentAnalysisRun]:
        if video_id not in self._runs or not self._runs[video_id]:
            return None
        runs = self._runs[video_id]
        if audience_profile_id:
            filtered = [r for r in runs if r.audience_profile_id == audience_profile_id]
            if not filtered:
                return None
            return sorted(filtered, key=lambda r: r.started_at, reverse=True)[0].model_copy(deep=True)
        return sorted(runs, key=lambda r: r.started_at, reverse=True)[0].model_copy(deep=True)

    async def get_summary(self, video_id: str) -> DetectionSummaryResponse:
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
