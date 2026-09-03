import { PipelineStage, StageStatus, TimelineItemType, TimelineItemStatus } from "../types/job";

export const STAGE_DISPLAY_NAMES: Record<PipelineStage, string> = {
  IMPORT: "Importing Video",
  SOURCE_MEDIA: "Preparing Video",
  POLICY_RESEARCH: "Researching Market Policy",
  VIDEO_UNDERSTANDING: "Understanding Video",
  TRANSCRIPTION: "Transcribing Dialogue",
  SCENE_ANALYSIS: "Understanding Scenes",
  INDEXING: "Building Scene Memory",
  CONTENT_DETECTION: "Checking Sensitive Moments",
  NARRATIVE_ANALYSIS: "Understanding the Story",
  ADAPTATION_PLANNING: "Planning Adaptations",
  REVIEW: "Awaiting Review Decision",
  ADAPTATION_EXECUTION: "Generating Alternatives",
  VALIDATION: "Validating Story Integrity",
  FINAL_RENDER: "Rendering Final Video",
};

export const STAGE_DESCRIPTIONS: Record<PipelineStage, string> = {
  IMPORT: "Connecting to video source and fetching streaming metadata.",
  SOURCE_MEDIA: "Caching high-fidelity source video and audio tracks.",
  POLICY_RESEARCH: "Synthesizing authoritative market compliance policy and classification rules via Parallel Search.",
  VIDEO_UNDERSTANDING: "Gemini 3.7 Flash agentic video understanding detecting sensitive moments and narrative preservation constraints.",
  TRANSCRIPTION: "Generating word-level timestamped transcripts with speaker diarization.",
  SCENE_ANALYSIS: "Segmenting visual shots and continuous dramatic narrative beats.",
  INDEXING: "Indexing visual attributes and character appearances for rapid memory retrieval.",
  CONTENT_DETECTION: "Detecting content boundaries needing adaptation for your chosen audience.",
  NARRATIVE_ANALYSIS: "Preserving dramatic intent, emotional stakes, and relationship dynamics.",
  ADAPTATION_PLANNING: "Formulating creative alternatives that maintain narrative coherence.",
  REVIEW: "Flagging generated alternatives that require your creative judgment.",
  ADAPTATION_EXECUTION: "Generating context-aware replacement video with Veo and voice-matched audio.",
  VALIDATION: "Verifying that replacement clips satisfy safety and narrative requirements.",
  FINAL_RENDER: "Assembling the full-length seamless video with adapted intervals.",
};

export const SEMANTIC_COLORS = {
  ADAPT: {
    bg: "bg-red-500/20",
    border: "border-red-500",
    text: "text-red-400",
    fill: "#ef4444",
    indicator: "bg-red-500",
  },
  FLAG: {
    bg: "bg-amber-500/20",
    border: "border-amber-500",
    text: "text-amber-400",
    fill: "#f59e0b",
    indicator: "bg-amber-500",
  },
  HUMAN_REVIEW: {
    bg: "bg-purple-500/20",
    border: "border-purple-500",
    text: "text-purple-400",
    fill: "#a855f7",
    indicator: "bg-purple-500",
  },
  COMPLETED: {
    bg: "bg-emerald-500/20",
    border: "border-emerald-500",
    text: "text-emerald-400",
    fill: "#10b981",
    indicator: "bg-emerald-500",
  },
  MANUAL: {
    bg: "bg-cyan-500/20",
    border: "border-cyan-500",
    text: "text-cyan-400",
    fill: "#06b6d4",
    indicator: "bg-cyan-500",
  },
  NEUTRAL: {
    bg: "bg-zinc-800/40",
    border: "border-zinc-700",
    text: "text-zinc-400",
    fill: "#71717a",
    indicator: "bg-zinc-600",
  },
};

export const AVAILABLE_VISUAL_PROVIDERS = [
  {
    id: "vertex_ai_veo",
    name: "Google Vertex AI (Veo)",
    description: "Production video generation using Veo on Google Cloud Vertex AI (us-central1)",
    models: [
      { id: "veo-3.1-generate-001", name: "Veo 3.1 Production (Default)", recommended: true },
      { id: "veo-3.1-fast-generate-001", name: "Veo 3.1 Fast Generate" },
      { id: "veo-2.0-generate-001", name: "Veo 2.0 Production" },
    ],
  },
  {
    id: "synthetic",
    name: "SafeCut Neural Fallback",
    description: "Instant frame-interpolated fallback renderer",
    models: [
      { id: "synthetic-v1", name: "Synthetic Neural V1" },
    ],
  },
];
