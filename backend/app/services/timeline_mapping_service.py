from typing import List, Dict, Any, Optional
from app.config.logging import get_logger

logger = get_logger(__name__)


class TimelineMappingService:
    """
    Computes dynamic timeline mapping offsets between Source Timeline and SafeCut Timeline.
    Enables non-destructive trimming, custom insertion durations, and downstream ripple offsets.
    """

    @staticmethod
    def calculate_mappings(
        video_id: str,
        plans: List[Any],
        executions: List[Any],
    ) -> Dict[str, Dict[str, Any]]:
        """
        Sorts active adaptations and calculates cumulative duration deltas.
        Returns a dictionary mapping plan_id to timeline mapping fields:
        {
            "plan_id": {
                "source_start_ms": int,
                "source_end_ms": int,
                "safe_cut_start_ms": int,
                "safe_cut_end_ms": int,
                "source_duration_ms": int,
                "insert_duration_ms": int,
                "timeline_delta_ms": int,
                "cumulative_delta_before_ms": int,
            }
        }
        """
        # 1. Filter out plans that aren't active or don't have visual/audio strategies
        # Sort plans by source_start_ms
        sorted_plans = []
        for p in plans:
            # Determine source start and end
            start_ms = getattr(p, "refined_start_ms", None)
            if start_ms is None:
                start_ms = getattr(p, "original_start_ms", 0)
            
            end_ms = getattr(p, "refined_end_ms", None)
            if end_ms is None:
                end_ms = getattr(p, "original_end_ms", 0)

            sorted_plans.append({
                "plan": p,
                "plan_id": p.plan_id,
                "start_ms": start_ms,
                "end_ms": end_ms,
                "duration_ms": end_ms - start_ms,
            })

        sorted_plans.sort(key=lambda x: x["start_ms"])

        # Map executions by plan_id
        # We want to find the execution with `is_active=True`. If none is marked, find the latest created_at.
        execs_by_plan: Dict[str, List[Any]] = {}
        for ex in executions:
            plan_id = ex.plan_id
            if plan_id not in execs_by_plan:
                execs_by_plan[plan_id] = []
            execs_by_plan[plan_id].append(ex)

        mappings: Dict[str, Dict[str, Any]] = {}
        cumulative_delta = 0

        for item in sorted_plans:
            p = item["plan"]
            plan_id = item["plan_id"]
            source_start = item["start_ms"]
            source_end = item["end_ms"]
            source_duration = item["duration_ms"]

            # Find active execution
            plan_execs = execs_by_plan.get(plan_id, [])
            active_exec = None
            if plan_execs:
                # First check for is_active
                active_exec = next((ex for ex in plan_execs if getattr(ex, "is_active", False)), None)
                if not active_exec:
                    # Fallback to sorting by created_at desc
                    plan_execs_sorted = sorted(
                        plan_execs,
                        key=lambda ex: ex.created_at.timestamp() if getattr(ex, "created_at", None) else 0,
                        reverse=True
                    )
                    active_exec = plan_execs_sorted[0]

            # Determine insertion duration
            insert_duration = source_duration
            if active_exec:
                keep_timing = getattr(active_exec, "keep_original_timing", True)
                if not keep_timing:
                    # If Keep original timing is OFF, check selected_insert_duration_ms or trimmed duration
                    if getattr(active_exec, "selected_insert_duration_ms", None) is not None:
                        insert_duration = active_exec.selected_insert_duration_ms
                    elif getattr(active_exec, "trim_start_ms", None) is not None and getattr(active_exec, "trim_end_ms", None) is not None:
                        insert_duration = active_exec.trim_end_ms - active_exec.trim_start_ms
                    elif getattr(active_exec, "selected_output_duration_ms", None) is not None:
                        insert_duration = active_exec.selected_output_duration_ms
                    elif getattr(active_exec, "generated_duration_ms", None) is not None:
                        insert_duration = active_exec.generated_duration_ms
                else:
                    # timing locked
                    insert_duration = source_duration

            # Calculate offsets
            timeline_delta = insert_duration - source_duration
            safe_cut_start = source_start + cumulative_delta
            safe_cut_end = safe_cut_start + insert_duration

            mappings[plan_id] = {
                "source_start_ms": source_start,
                "source_end_ms": source_end,
                "safe_cut_start_ms": safe_cut_start,
                "safe_cut_end_ms": safe_cut_end,
                "source_duration_ms": source_duration,
                "insert_duration_ms": insert_duration,
                "timeline_delta_ms": timeline_delta,
                "cumulative_delta_before_ms": cumulative_delta,
            }

            # Accumulate delta for subsequent elements
            cumulative_delta += timeline_delta

        return mappings

    @staticmethod
    def map_source_to_safecut(source_time_ms: int, mappings: Dict[str, Dict[str, Any]]) -> int:
        """
        Maps a source video timestamp to the shifted SafeCut timeline timestamp.
        """
        # Find all mappings that occur before this source timestamp
        cumulative_delta = 0
        sorted_mappings = sorted(mappings.values(), key=lambda m: m["source_start_ms"])

        for m in sorted_mappings:
            if source_time_ms <= m["source_start_ms"]:
                # The timestamp is before this edit, so only apply delta from previous edits
                return source_time_ms + cumulative_delta
            elif source_time_ms < m["source_end_ms"]:
                # The timestamp is INSIDE this edit
                # Scale linearly within the edited interval
                orig_progress = (source_time_ms - m["source_start_ms"]) / m["source_duration_ms"] if m["source_duration_ms"] > 0 else 0
                return m["safe_cut_start_ms"] + int(orig_progress * m["insert_duration_ms"])
            
            # Timestamp is past this edit, accumulate its full delta
            cumulative_delta += m["timeline_delta_ms"]

        return source_time_ms + cumulative_delta

    @staticmethod
    def map_safecut_to_source(safecut_time_ms: int, mappings: Dict[str, Dict[str, Any]]) -> int:
        """
        Maps a SafeCut shifted timestamp back to the original source timeline timestamp.
        """
        cumulative_delta = 0
        sorted_mappings = sorted(mappings.values(), key=lambda m: m["safe_cut_start_ms"])

        for m in sorted_mappings:
            if safecut_time_ms <= m["safe_cut_start_ms"]:
                return safecut_time_ms - cumulative_delta
            elif safecut_time_ms < m["safe_cut_end_ms"]:
                # Inside this edit
                sc_progress = (safecut_time_ms - m["safe_cut_start_ms"]) / m["insert_duration_ms"] if m["insert_duration_ms"] > 0 else 0
                return m["source_start_ms"] + int(sc_progress * m["source_duration_ms"])
            
            cumulative_delta += m["timeline_delta_ms"]

        return safecut_time_ms - cumulative_delta
