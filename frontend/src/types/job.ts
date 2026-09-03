export type JobStatus =
  | "QUEUED"
  | "INITIALIZING"
  | "RUNNING"
  | "WAITING_FOR_REVIEW"
  | "RENDERING"
  | "COMPLETED"
  | "FAILED"
  | "CANCELLED";

export type PipelineStage =
  | "IMPORT"
  | "SOURCE_MEDIA"
  | "POLICY_RESEARCH"
  | "VIDEO_UNDERSTANDING"
  | "TRANSCRIPTION"
  | "SCENE_ANALYSIS"
  | "INDEXING"
  | "CONTENT_DETECTION"
  | "NARRATIVE_ANALYSIS"
  | "ADAPTATION_PLANNING"
  | "REVIEW"
  | "ADAPTATION_EXECUTION"
  | "VALIDATION"
  | "FINAL_RENDER";

export type StageStatus =
  | "PENDING"
  | "RUNNING"
  | "COMPLETED"
  | "FAILED"
  | "SKIPPED"
  | "WAITING_FOR_REVIEW";

export type TimelineItemType =
  | "DETECTION"
  | "MANUAL_DETECTION"
  | "ADAPTATION"
  | "EXECUTION"
  | "REVIEW_REQUIRED"
  | "RENDER_SEGMENT";

export type TimelineItemStatus =
  | "DETECTED"
  | "PLANNED"
  | "GENERATING"
  | "VALIDATING"
  | "HUMAN_REVIEW"
  | "COMPLETED"
  | "APPROVED"
  | "REJECTED";

export type ReviewActionType =
  | "APPROVE"
  | "REJECT"
  | "OVERRIDE_STRATEGY"
  | "CUSTOM_INSTRUCTION"
  | "REGENERATE"
  | "KEEP_ORIGINAL"
  | "EDIT_INSTRUCTION";

export type ReviewItemStatus =
  | "PENDING"
  | "APPROVED"
  | "REJECTED"
  | "RESOLVED"
  | "SUPERSEDED";

export type DetectionPrecision = "FAST" | "BALANCED" | "THOROUGH" | "CUSTOM";

export interface DetectionConfig {
  precision: DetectionPrecision;
  frame_interval_ms: number;
  boundary_refinement_interval_ms: number;
}

export interface SafeCutJobConfig {
  auto_execute_low_risk: boolean;
  pause_before_generation: boolean;
  visual_provider?: string;
  visual_model?: string;
  require_review_for_visual: boolean;
  policy_id?: string;
  country?: string;
  release_type?: string;
  audience?: string;
  detection_config?: DetectionConfig;
  stage_weights: Record<string, number>;
}

export interface JobStageState {
  stage: PipelineStage;
  status: StageStatus;
  progress_percent: number;
  message?: string;
  started_at?: string;
  completed_at?: string;
  agent?: string;
  error?: string;
}

export interface JobSummary {
  scenes: number;
  detections: number;
  adaptations_planned: number;
  adaptations_completed: number;
  review_items: number;
}

export interface SafeCutJob {
  job_id: string;
  video_id?: string;
  audience_profile_id: string;
  status: JobStatus;
  current_stage?: PipelineStage;
  progress_percent: number;
  created_at: string;
  started_at?: string;
  updated_at: string;
  last_progress_at?: string;
  completed_at?: string;
  stages: JobStageState[];
  detections_count: number;
  adaptations_planned_count: number;
  adaptations_completed_count: number;
  review_items_count: number;
  final_render_id?: string;
  final_output_url?: string;
  no_changes_required?: boolean;
  final_version_type?: string;
  error?: string;
  configuration: SafeCutJobConfig;
  summary: JobSummary;
}

export type MediaStatus = "LOADING" | "READY" | "ERROR";

export interface TimelineItem {
  id: string;
  type: TimelineItemType;
  category?: string;
  subtype?: string;
  start_ms: number;
  end_ms: number;
  start_seconds: number;
  end_seconds: number;
  original_start_ms?: number;
  original_end_ms?: number;
  refined?: boolean;
  adaptation_start_ms?: number;
  adaptation_end_ms?: number;
  severity?: string;
  action?: string;
  status: TimelineItemStatus;
  label?: string;
  description?: string;
  source?: string;
  details: Record<string, any>;
}

export interface TimelineResponse {
  video_id: string;
  job_id: string;
  duration_ms: number;
  items: TimelineItem[];
}

export interface ManualDetection {
  detection_id: string;
  job_id: string;
  video_id: string;
  start_ms: number;
  end_ms: number;
  category: string;
  instruction: string;
  subtype?: string;
  severity?: string;
  requested_action?: string;
  source: string;
  created_at: string;
  updated_at: string;
}

export interface ManualDetectionCreateRequest {
  start_ms: number;
  end_ms: number;
  category: string;
  instruction: string;
  severity?: string;
  requested_action?: string;
  subtype?: string;
}

export interface ManualDetectionUpdateRequest {
  start_ms?: number;
  end_ms?: number;
  category?: string;
  instruction?: string;
  severity?: string;
  requested_action?: string;
  subtype?: string;
}

export interface ReviewItem {
  review_id: string;
  job_id: string;
  video_id: string;
  plan_id?: string;
  execution_id?: string;
  start_ms?: number;
  end_ms?: number;
  source: string;
  reason: string;
  suggested_action?: string;
  status: ReviewItemStatus;
  decision?: ReviewActionType;
  review_note?: string;
  instruction?: string;
  original_preview_url?: string;
  adapted_preview_url?: string;
  created_at: string;
  resolved_at?: string;
  details: Record<string, any>;
}

export interface ReviewActionRequest {
  action: ReviewActionType;
  note?: string;
  instruction?: string;
  override_strategy?: string;
}

export interface JobSnapshot {
  job: SafeCutJob;
  video?: {
    video_id: string;
    external_id?: string;
    source: string;
    source_url?: string;
    title?: string;
    duration_ms?: number;
    thumbnail_url?: string;
    status?: string;
    local_video_path?: string;
  };
  stages: JobStageState[];
  timeline: TimelineItem[];
  detections: any[];
  plans: any[];
  executions: any[];
  review_items: ReviewItem[];
  final_render?: {
    render_id: string;
    output_url?: string;
    output_path?: string;
    status: string;
    final_duration_ms?: number;
  };
}

export interface CreateJobRequest {
  video_id?: string;
  source_url?: string;
  audience_profile_id?: string;
  auto_execute_low_risk?: boolean;
  pause_before_generation?: boolean;
  visual_provider?: string;
  visual_model?: string;
  require_review_for_visual?: boolean;
  detection_config?: DetectionConfig;
}

export interface RetryStageRequest {
  stage?: string;
  plan_id?: string;
  detection_config?: DetectionConfig;
}

export interface CreateJobResponse {
  job_id: string;
  status: JobStatus;
  events_url: string;
}
