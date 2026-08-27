/**
 * Format milliseconds into MM:SS.ms or MM:SS
 */
export function formatTime(ms: number, includeMs: boolean = true): string {
  if (isNaN(ms) || ms < 0) ms = 0;
  const totalSeconds = ms / 1000;
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = Math.floor(totalSeconds % 60);
  const milliseconds = Math.floor((ms % 1000) / 10);

  const mStr = minutes.toString().padStart(2, "0");
  const sStr = seconds.toString().padStart(2, "0");
  const msStr = milliseconds.toString().padStart(2, "0");

  return includeMs ? `${mStr}:${sStr}.${msStr}` : `${mStr}:${sStr}`;
}

/**
 * Format seconds into human readable duration e.g. "32s" or "2m 14s"
 */
export function formatDuration(ms: number): string {
  const totalSecs = Math.round(ms / 1000);
  if (totalSecs < 60) return `${totalSecs}s`;
  const mins = Math.floor(totalSecs / 60);
  const secs = totalSecs % 60;
  return secs > 0 ? `${mins}m ${secs}s` : `${mins}m`;
}

/**
 * Format confidence ratio to percentage
 */
export function formatConfidence(score?: number): string {
  if (score === undefined || score === null) return "95%";
  const pct = score > 1 ? score : Math.round(score * 100);
  return `${pct}%`;
}

/**
 * Clean user-facing category name
 */
export function formatCategory(cat?: string): string {
  if (!cat) return "Sensitive Moment";
  const normalized = cat.toUpperCase();
  switch (normalized) {
    case "INTIMACY":
      return "Intimacy & Romance";
    case "VIOLENCE":
      return "Violence & Action";
    case "PROFANITY":
      return "Language & Profanity";
    case "SUBSTANCE":
    case "SUBSTANCE_USE":
      return "Substance & Alcohol";
    case "FRIGHTENING":
    case "HORROR":
      return "Frightening & Intensity";
    default:
      return cat.charAt(0).toUpperCase() + cat.slice(1).toLowerCase();
  }
}

import { SafeCutJobEvent } from "../types/events";

/**
 * Clean user-facing strategy label
 */
export function formatStrategy(strategy?: string): string {
  if (!strategy) return "Contextual Adaptation";
  const normalized = strategy.toUpperCase();
  switch (normalized) {
    case "VISUAL_REPLACEMENT":
      return "Visual Replacement";
    case "DIALOGUE_REPLACEMENT":
      return "Voice-Matched Dialogue";
    case "IMPLIED_ACTION":
      return "Implied Action Cutaway";
    case "CUTAWAY":
      return "Seamless Scene Cutaway";
    case "AUDIO_MUTE":
      return "Audio Mute & Ambient Bed";
    case "KEEP_ORIGINAL":
      return "Keep Original Moment";
    default:
      return strategy.replace(/_/g, " ");
  }
}

/**
 * Converts raw SafeCut pipeline events into user-friendly activity strings
 */
export function formatActivityEvent(event: SafeCutJobEvent): string {
  if (event.payload?.message && typeof event.payload.message === "string" && event.payload.message.trim() !== "") {
    return event.payload.message;
  }

  const stage = event.stage;
  const payload = event.payload || {};

  switch (event.type) {
    case "JOB_STARTED":
      return "SafeCut analysis started";

    case "JOB_CREATED":
      return "Job created and queued for processing";

    case "STAGE_STARTED":
      switch (stage) {
        case "IMPORT":
          return "Importing video metadata…";
        case "SOURCE_MEDIA":
          return "Preparing source footage…";
        case "TRANSCRIPTION":
          return "Transcribing video dialogue…";
        case "SCENE_ANALYSIS":
          return "Understanding scenes & cinematic structure…";
        case "INDEXING":
          return "Indexing movie context in analytical memory…";
        case "CONTENT_DETECTION":
          return "Checking sensitive moments against audience profile…";
        case "NARRATIVE_ANALYSIS":
          return "Analyzing story context & emotional intent…";
        case "ADAPTATION_PLANNING":
          return "Planning safe story alternatives…";
        case "ADAPTATION_EXECUTION":
          return "Generating video & dialogue adaptations…";
        case "VALIDATION":
          return "Validating story continuity and safety…";
        case "REVIEW":
          return "Awaiting review verification…";
        case "FINAL_RENDER":
          return "Preparing your SafeCut version…";
        default:
          return `Starting ${stage ? String(stage).replace(/_/g, " ").toLowerCase() : "stage"}…`;
      }

    case "STAGE_PROGRESS": {
      const pct = payload.progress_percent !== undefined ? payload.progress_percent : 0;
      if (payload.completed_units !== undefined && payload.total_units !== undefined && payload.total_units > 0) {
        return `Checking sensitive moments — scene ${payload.completed_units} of ${payload.total_units}`;
      }
      return `Processing ${stage ? String(stage).replace(/_/g, " ").toLowerCase() : "stage"} (${pct}%)…`;
    }

    case "STAGE_COMPLETED":
      switch (stage) {
        case "IMPORT":
          return "Video metadata imported";
        case "SOURCE_MEDIA":
          return "Source video ready";
        case "TRANSCRIPTION":
          return "Transcript ready";
        case "SCENE_ANALYSIS":
          return "Scenes analyzed";
        case "INDEXING":
          return "Movie context indexed";
        case "CONTENT_DETECTION":
          return "Sensitive moment scanning finished";
        case "NARRATIVE_ANALYSIS":
          return "Narrative analysis complete";
        case "ADAPTATION_PLANNING":
          return "Story adaptation plan ready";
        case "ADAPTATION_EXECUTION":
          return "Story alternatives generated";
        case "VALIDATION":
          return "Validation completed";
        case "REVIEW":
          return "Review verification complete";
        case "FINAL_RENDER":
          return "SafeCut video render assembled";
        default:
          return `${stage ? String(stage).replace(/_/g, " ") : "Stage"} completed`;
      }

    case "STAGE_FAILED":
      return `Stage ${stage || "processing"} failed: ${payload.error || "encountered an issue"}`;

    case "SCENE_ANALYZED":
      return `Scene analyzed at ${formatTime(payload.start_ms || 0, false)}`;

    case "DETECTION_DISCOVERED":
    case "DETECTION_CREATED": {
      const cat = formatCategory(payload.category);
      const start = formatTime(payload.start_ms || 0, false);
      const end = payload.end_ms ? `–${formatTime(payload.end_ms, false)}` : "";
      return `${cat} detected at ${start}${end}`;
    }

    case "DETECTION_UPDATED":
      return `Updated detection at ${formatTime(payload.start_ms || 0, false)}`;

    case "NARRATIVE_ANALYSIS_CREATED":
      return `Analyzed story context: ${payload.narrative_purpose || payload.emotional_intent || "story continuity preserved"}`;

    case "PLAN_GENERATED":
    case "ADAPTATION_PLAN_CREATED": {
      const strat = formatStrategy(payload.strategy);
      return `SafeCut planned a ${strat.toLowerCase()}`;
    }

    case "GENERATION_ATTEMPT_STARTED":
      return "Generating a safe alternative…";

    case "GENERATION_ATTEMPT_COMPLETED":
      return "Alternative generation complete";

    case "VALIDATION_FAILED":
      return "Generated alternative needs review";

    case "VALIDATION_COMPLETED":
      return "Story and safety validation completed";

    case "HUMAN_REVIEW_REQUIRED":
      return "Your review is needed";

    case "HUMAN_REVIEW_RESOLVED":
      return `Review decision: ${payload.action || payload.decision || "Approved"}`;

    case "RENDER_STARTED":
      return "Preparing your SafeCut version…";

    case "RENDER_PROGRESS":
      return "Assembling final video timeline…";

    case "RENDER_COMPLETED":
      return "Your SafeCut version is ready";

    case "JOB_COMPLETED":
      return "Your SafeCut version is ready";

    case "JOB_FAILED":
      return "SafeCut couldn't complete this job";

    case "JOB_CANCELLED":
      return "Job was cancelled";

    default:
      return event.type.replace(/_/g, " ").toLowerCase();
  }
}

