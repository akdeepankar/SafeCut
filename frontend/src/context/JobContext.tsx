"use client";

import React, { createContext, useContext, useState, useEffect, useCallback, useRef } from "react";
import {
  SafeCutJob,
  JobSnapshot,
  TimelineItem,
  ReviewItem,
  JobStageState,
  JobStatus,
  PipelineStage,
  StageStatus,
  ReviewActionRequest,
  ManualDetectionCreateRequest,
} from "../types/job";
import { SafeCutJobEvent } from "../types/events";
import { MarketPolicy } from "../types/policy";
import { api } from "../lib/api";
import { useSafeCutJobEvents, SSEConnectionStatus } from "../hooks/useSafeCutJobEvents";
import { usePlayer } from "./PlayerContext";

interface JobContextType {
  jobId: string;
  job: SafeCutJob | null;
  video: Record<string, any> | null;
  stages: JobStageState[];
  timeline: TimelineItem[];
  reviewItems: ReviewItem[];
  events: SafeCutJobEvent[];
  selectedItem: TimelineItem | null;
  selectedItemDetail: Record<string, any> | null;
  marketPolicy: MarketPolicy | null;
  isLoading: boolean;
  isInitialHydrated: boolean;
  isStalled: boolean;
  error: string | null;
  sseStatus: SSEConnectionStatus;
  
  // Review Mode Dedicated States
  reviewPanelOpen: boolean;
  activeReviewItem: ReviewItem | null;
  reviewLoading: boolean;
  reviewError: string | null;
  reviewDetails: Record<string, any> | null;
  isRegenerating: boolean;
  pendingReviewCount: number;
  reviewQueueIndex: number;

  // UI states
  manualSelectionRange: { startMs: number; endMs: number } | null;
  showTechnicalDrawer: boolean;
  showManualModal: boolean;
  showModelSelectorModal: boolean;
  showScanAgainModal: boolean;
  
  // Media & Player Readiness
  sourceVideoStatus: "LOADING" | "READY" | "ERROR";
  sourceMediaStatus: "LOADING" | "READY" | "ERROR";
  backendSourceReady: boolean;
  sourceVideoUrl: string | null;
  safeCutVideoUrl: string | null;
  activeVideoVersion: "ORIGINAL" | "SAFECUT";
  showSafecutReadyBanner: boolean;
  
  // Actions
  setActiveVideoVersion: (version: "ORIGINAL" | "SAFECUT") => void;
  dismissSafecutReadyBanner: () => void;
  selectTimelineItem: (item: TimelineItem | null) => void;
  setManualSelectionRange: (range: { startMs: number; endMs: number } | null) => void;
  setShowTechnicalDrawer: (val: boolean) => void;
  setShowManualModal: (val: boolean) => void;
  setShowModelSelectorModal: (val: boolean) => void;
  setShowScanAgainModal: (val: boolean) => void;
  
  // Dedicated Review Actions
  openReview: (target?: TimelineItem | ReviewItem | string | null) => Promise<void>;
  closeReview: () => void;
  nextReviewItem: () => void;
  prevReviewItem: () => void;
  loadReviewDetails: (reviewId: string) => Promise<void>;
  
  resolveReview: (reviewId: string, actionReq: ReviewActionRequest) => Promise<void>;
  regenerateAdaptation: (
    planId: string,
    params: {
      provider?: string;
      model?: string;
      instruction?: string;
      duration_sec?: number;
      trim_start_ms?: number;
      trim_end_ms?: number;
      selected_insert_duration_ms?: number;
      keep_original_timing?: boolean;
      approve_and_activate?: boolean;
      restore_original?: boolean;
    }
  ) => Promise<void>;
  addManualDetection: (req: ManualDetectionCreateRequest) => Promise<void>;
  removeManualDetection: (detectionId: string) => Promise<void>;
  retryStage: (stage?: string, planId?: string, detectionConfig?: import("../types/job").DetectionConfig) => Promise<void>;
  retryDeeperScan: (detectionConfig: import("../types/job").DetectionConfig) => Promise<void>;
  cancelCurrentJob: () => Promise<void>;
  refreshSnapshot: () => Promise<void>;
}

const JobContext = createContext<JobContextType | null>(null);

export function JobProvider({
  jobId,
  children,
}: {
  jobId: string;
  children: React.ReactNode;
}) {
  const {
    seekTo,
    setOriginalVideoUrl,
    setSafecutVideoUrl,
    setSourceVideoStatus: setPlayerSourceVideoStatus,
    activeVideoVersion,
    setActiveVideoVersion,
  } = usePlayer();

  const [job, setJob] = useState<SafeCutJob | null>(null);
  const [video, setVideo] = useState<Record<string, any> | null>(null);
  const [stages, setStages] = useState<JobStageState[]>([]);
  const [timeline, setTimeline] = useState<TimelineItem[]>([]);
  const [reviewItems, setReviewItems] = useState<ReviewItem[]>([]);
  const [events, setEvents] = useState<SafeCutJobEvent[]>([]);
  const [selectedItem, setSelectedItem] = useState<TimelineItem | null>(null);
  const [selectedItemDetail, setSelectedItemDetail] = useState<Record<string, any> | null>(null);
  const [marketPolicy, setMarketPolicy] = useState<MarketPolicy | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isInitialHydrated, setIsInitialHydrated] = useState<boolean>(false);
  const [isStalled, setIsStalled] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [sseStatus, setSseStatus] = useState<SSEConnectionStatus>("connecting");

  // Media States
  const [sourceMediaStatus, setSourceMediaStatus] = useState<"LOADING" | "READY" | "ERROR">("LOADING");
  const [sourceVideoUrl, setSourceVideoUrlState] = useState<string | null>(null);
  const [safeCutVideoUrl, setSafeCutVideoUrlState] = useState<string | null>(null);
  const [showSafecutReadyBanner, setShowSafecutReadyBanner] = useState<boolean>(false);

  // Review Mode Dedicated States
  const [reviewPanelOpen, setReviewPanelOpen] = useState<boolean>(false);
  const [activeReviewItem, setActiveReviewItem] = useState<ReviewItem | null>(null);
  const [reviewLoading, setReviewLoading] = useState<boolean>(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [reviewDetails, setReviewDetails] = useState<Record<string, any> | null>(null);
  const [isRegenerating, setIsRegenerating] = useState<boolean>(false);

  // Modals & UI Controls
  const [manualSelectionRange, setManualSelectionRange] = useState<{ startMs: number; endMs: number } | null>(null);
  const [showTechnicalDrawer, setShowTechnicalDrawer] = useState<boolean>(false);
  const [showManualModal, setShowManualModal] = useState<boolean>(false);
  const [showModelSelectorModal, setShowModelSelectorModal] = useState<boolean>(false);
  const [showScanAgainModal, setShowScanAgainModal] = useState<boolean>(false);

  const sourceVideoStatus = sourceMediaStatus;
  const backendSourceReady = sourceMediaStatus === "READY";

  const dismissSafecutReadyBanner = useCallback(() => {
    setShowSafecutReadyBanner(false);
  }, []);

  // Pending reviews count
  const pendingReviews = reviewItems.filter((r) => r.status === "PENDING");
  const pendingReviewCount = pendingReviews.length;
  const reviewQueueIndex = activeReviewItem
    ? pendingReviews.findIndex((r) => r.review_id === activeReviewItem.review_id) + 1
    : 0;

  // 1. Initial hydration via snapshot & event history
  const fetchSnapshot = useCallback(async () => {
    try {
      setIsLoading(true);
      const [snapshot, eventHistory] = await Promise.all([
        api.getSnapshot(jobId),
        api.getEventHistory(jobId).catch(() => [] as SafeCutJobEvent[]),
      ]);
      setJob(snapshot.job);
      setVideo(snapshot.video || null);
      setStages(snapshot.stages || snapshot.job.stages || []);
      setTimeline(snapshot.timeline || []);
      setReviewItems(snapshot.review_items || []);

      // Compute Source Media URL & Readiness
      const vid: Record<string, any> = (snapshot.video || {}) as Record<string, any>;
      const jobRec = snapshot.job;
      const targetVideoId = jobRec.video_id || vid.video_id || vid.id;
      const computedSourceUrl =
        vid.source_video_url ||
        (targetVideoId ? `/api/videos/${targetVideoId}/source` : null) ||
        (jobRec.job_id ? `/api/jobs/${jobRec.job_id}/source-video` : null);
      
      const isSourceReady = Boolean(
        vid.source_media_ready ||
        (snapshot.stages || []).some((s: any) => s.stage === "SOURCE_MEDIA" && s.status === "COMPLETED") ||
        (snapshot.stages || []).some((s: any) => [
          "TRANSCRIPTION",
          "SCENE_ANALYSIS",
          "INDEXING",
          "CONTENT_DETECTION",
          "NARRATIVE_ANALYSIS",
          "ADAPTATION_PLANNING",
          "ADAPTATION_EXECUTION",
          "VALIDATION",
          "REVIEW",
          "FINAL_RENDER"
        ].includes(s.stage) && s.status !== "PENDING") ||
        vid.local_video_path ||
        vid.source_cached ||
        computedSourceUrl
      );

      if (computedSourceUrl) {
        setSourceVideoUrlState(computedSourceUrl);
      }
      const readinessStatus = isSourceReady ? "READY" : "LOADING";
      setSourceMediaStatus(readinessStatus);
      setPlayerSourceVideoStatus(readinessStatus);

      // Compute SafeCut Final Render URL
      const finalRenderId = jobRec.final_render_id || (snapshot.final_render as any)?.render_id;
      const computedSafeCutUrl = jobRec.final_output_url || (finalRenderId ? `/api/visual-renders/${finalRenderId}/output` : null);
      if (finalRenderId && !jobRec.final_render_id) {
        jobRec.final_render_id = finalRenderId;
      }
      if (computedSafeCutUrl && !jobRec.final_output_url) {
        jobRec.final_output_url = computedSafeCutUrl;
      }
      if (computedSafeCutUrl) {
        setSafeCutVideoUrlState(computedSafeCutUrl);
      }

      if (eventHistory && eventHistory.length > 0) {
        setEvents((prev) => {
          const map = new Map<string, SafeCutJobEvent>();
          // Insert historical events first
          eventHistory.forEach((e) => {
            const key = e.sequence ? `seq_${e.sequence}` : (e.event_id || `time_${e.timestamp}`);
            map.set(key, e);
          });
          // Preserve any live events that already arrived
          prev.forEach((e) => {
            const key = e.sequence ? `seq_${e.sequence}` : (e.event_id || `time_${e.timestamp}`);
            map.set(key, e);
          });
          const merged = Array.from(map.values());
          // Sort reverse-chronological for feed display
          merged.sort((a, b) => (b.sequence || 0) - (a.sequence || 0));
          return merged.slice(0, 150);
        });
      }

      // Load market policy if present in configuration, or auto-fetch policy for project target market
      const policyId = jobRec.configuration?.policy_id;
      if (policyId) {
        api.getPolicy(policyId)
          .then((p) => setMarketPolicy(p))
          .catch((err) => {
            console.warn("[JobContext] Could not load market policy by ID, fetching fresh:", err);
            const country = (jobRec.configuration as any)?.target_country || "India";
            const releaseType = (jobRec.configuration as any)?.target_release || "OTT";
            const audience = (jobRec.configuration as any)?.target_audience || "Family";
            api.researchPolicy({
              country,
              release_type: releaseType,
              audience,
              project_id: (jobRec as any).project_id,
            })
              .then((fresh) => setMarketPolicy(fresh))
              .catch((e) => console.warn("[JobContext] Fallback policy fetch failed:", e));
          });
      } else {
        const country = (jobRec.configuration as any)?.target_country || "India";
        const releaseType = (jobRec.configuration as any)?.target_release || "OTT";
        const audience = (jobRec.configuration as any)?.target_audience || "Family";
        api.researchPolicy({
          country,
          release_type: releaseType,
          audience,
          project_id: (jobRec as any).project_id,
        })
          .then((fresh) => setMarketPolicy(fresh))
          .catch((e) => console.warn("[JobContext] Auto-fetch policy failed:", e));
      }

      setIsInitialHydrated(true);
      setError(null);
    } catch (err: any) {
      console.error("[JobContext] Failed to fetch snapshot:", err);
      setError(err.message || "Failed to load job data");
    } finally {
      setIsLoading(false);
    }
  }, [jobId, setOriginalVideoUrl, setSafecutVideoUrl, setPlayerSourceVideoStatus]);

  // 2. Fetch Item Detail on Selection
  const selectTimelineItem = useCallback(
    async (item: TimelineItem | null) => {
      setSelectedItem(item);
      if (!item) {
        setSelectedItemDetail(null);
        return;
      }
      try {
        const detail = await api.getTimelineItemDetail(jobId, item.id);
        setSelectedItemDetail(detail);
      } catch (err) {
        setSelectedItemDetail(item.details || {});
      }
    },
    [jobId]
  );

  // 3. Handle incoming SSE Events
  const handleIncomingEvent = useCallback(
    (event: SafeCutJobEvent) => {
      setEvents((prev) => {
        const exists = prev.some(
          (e) =>
            (e.sequence && event.sequence && e.sequence === event.sequence) ||
            (e.event_id && event.event_id && e.event_id === event.event_id)
        );
        if (exists) return prev;
        const next = [event, ...prev];
        next.sort((a, b) => (b.sequence || 0) - (a.sequence || 0));
        return next.slice(0, 150);
      });

      // Extract progress if present in payload
      const overallPct =
        event.payload?.overall_progress_percent ??
        event.payload?.job_progress_percent ??
        (event.stage ? undefined : event.payload?.progress_percent);

      if (overallPct !== undefined) {
        setJob((prev) => (prev ? { ...prev, progress_percent: overallPct } : prev));
      }

      if (event.stage) {
        setJob((prev) => (prev ? { ...prev, current_stage: event.stage as PipelineStage } : prev));
      }

      // Update state dynamically based on event type
      switch (event.type) {
        case "JOB_STARTED":
        case "JOB_PAUSED":
        case "JOB_RESUMED":
        case "JOB_COMPLETED":
        case "JOB_FAILED":
        case "JOB_CANCELLED":
          setJob((prev) =>
            prev
              ? {
                  ...prev,
                  status: event.payload?.status || (event.type.replace("JOB_", "") as JobStatus),
                  progress_percent: event.type === "JOB_COMPLETED" ? 100 : prev.progress_percent,
                }
              : prev
          );
          break;

        case "POLICY_RESEARCH_COMPLETED": {
          const pId = event.payload?.policy_id;
          if (pId) {
            api.getPolicy(pId)
              .then((p) => setMarketPolicy(p))
              .catch((err) => console.warn("[JobContext] Could not load market policy from event:", err));
          }
          break;
        }

        case "STAGE_STARTED":
        case "STAGE_PROGRESS":
        case "STAGE_COMPLETED":
        case "STAGE_FAILED":
          if (event.stage) {
            setStages((prev) => {
              const stageMap = new Map<PipelineStage, JobStageState>();
              prev.forEach((s) => stageMap.set(s.stage, s));

              const existing = stageMap.get(event.stage as PipelineStage);
              const stageStatus: StageStatus =
                event.payload?.status ||
                (event.type === "STAGE_COMPLETED"
                  ? "COMPLETED"
                  : event.type === "STAGE_FAILED"
                  ? "FAILED"
                  : existing?.status === "COMPLETED" && event.type === "STAGE_PROGRESS"
                  ? "COMPLETED"
                  : "RUNNING");

              const updatedStage: JobStageState = {
                stage: event.stage as PipelineStage,
                status: stageStatus,
                progress_percent:
                  event.payload?.progress_percent ??
                  (stageStatus === "COMPLETED" ? 100 : existing?.progress_percent ?? 0),
                message: event.payload?.message ?? existing?.message,
                agent: event.payload?.agent ?? existing?.agent,
              };
              stageMap.set(event.stage as PipelineStage, updatedStage);

              // If a stage beyond SOURCE_MEDIA is running/completed, guarantee SOURCE_MEDIA and IMPORT are completed
              const subsequentStages: PipelineStage[] = [
                "TRANSCRIPTION",
                "SCENE_ANALYSIS",
                "INDEXING",
                "CONTENT_DETECTION",
                "NARRATIVE_ANALYSIS",
                "ADAPTATION_PLANNING",
                "ADAPTATION_EXECUTION",
                "VALIDATION",
                "REVIEW",
                "FINAL_RENDER",
              ];
              if (subsequentStages.includes(event.stage as PipelineStage) && stageStatus !== "PENDING") {
                const sm = stageMap.get("SOURCE_MEDIA");
                if (!sm || sm.status !== "COMPLETED") {
                  stageMap.set("SOURCE_MEDIA", {
                    stage: "SOURCE_MEDIA",
                    status: "COMPLETED",
                    progress_percent: 100,
                    message: "Source media cached and verified",
                  });
                }
                const imp = stageMap.get("IMPORT");
                if (!imp || imp.status !== "COMPLETED") {
                  stageMap.set("IMPORT", {
                    stage: "IMPORT",
                    status: "COMPLETED",
                    progress_percent: 100,
                    message: "Video imported",
                  });
                }
              }

              return Array.from(stageMap.values());
            });

            const subsequentStages = [
              "SOURCE_MEDIA",
              "TRANSCRIPTION",
              "SCENE_ANALYSIS",
              "INDEXING",
              "CONTENT_DETECTION",
              "NARRATIVE_ANALYSIS",
              "ADAPTATION_PLANNING",
              "ADAPTATION_EXECUTION",
              "VALIDATION",
              "REVIEW",
              "FINAL_RENDER",
            ];

            if (
              (event.stage === "SOURCE_MEDIA" && (event.type === "STAGE_COMPLETED" || event.payload?.status === "COMPLETED")) ||
              subsequentStages.slice(1).includes(event.stage)
            ) {
              setSourceMediaStatus("READY");
              setPlayerSourceVideoStatus("READY");
              const targetVid = job?.video_id || event.video_id || event.payload?.video_id || video?.video_id || video?.id;
              if (targetVid) {
                const src = `/api/videos/${targetVid}/source`;
                setSourceVideoUrlState(src);
              }
            }
          }
          break;

        case "DETECTION_DISCOVERED":
        case "DETECTION_CREATED":
          if (event.payload?.detection_id) {
            const detId = event.payload.detection_id;
            const startMs = event.payload.start_ms || 0;
            const endMs = event.payload.end_ms || 0;
            const newDetItem: TimelineItem = {
              id: detId,
              type: "DETECTION",
              category: event.payload.category || "OTHER",
              start_ms: startMs,
              end_ms: endMs,
              start_seconds: startMs / 1000,
              end_seconds: endMs / 1000,
              original_start_ms: startMs,
              original_end_ms: endMs,
              refined: false,
              status: "DETECTED",
              severity: event.payload.severity || "MEDIUM",
              action: event.payload.policy_action || "REVIEW",
              description: event.payload.description,
              details: event.payload,
            };
            setTimeline((prev) => {
              const idx = prev.findIndex((i) => i.id === detId);
              if (idx >= 0) {
                const copy = [...prev];
                copy[idx] = { ...copy[idx], ...newDetItem };
                return copy;
              }
              return [...prev, newDetItem].sort((a, b) => a.start_ms - b.start_ms);
            });
          }
          break;

        case "PLAN_GENERATED":
        case "ADAPTATION_PLAN_CREATED":
          if (event.payload?.plan_id) {
            const planId = event.payload.plan_id;
            const startMs = event.payload.target_interval_ms?.[0] || 0;
            const endMs = event.payload.target_interval_ms?.[1] || 0;
            const newPlanItem: TimelineItem = {
              id: planId,
              type: "ADAPTATION",
              category: event.payload.strategy || "CONTEXTUAL_EDIT",
              start_ms: startMs,
              end_ms: endMs,
              start_seconds: startMs / 1000,
              end_seconds: endMs / 1000,
              original_start_ms: startMs,
              original_end_ms: endMs,
              status: "PLANNED",
              action: event.payload.strategy || "REPLACE",
              description: event.payload.visual_instructions || event.payload.replacement_dialogue,
              details: event.payload,
            };
            setTimeline((prev) => {
              const idx = prev.findIndex((i) => i.id === planId);
              if (idx >= 0) {
                const copy = [...prev];
                copy[idx] = { ...copy[idx], ...newPlanItem };
                return copy;
              }
              return [...prev, newPlanItem].sort((a, b) => a.start_ms - b.start_ms);
            });
          }
          break;

        case "TIMELINE_UPDATED": {
          const payload = event.payload || {};
          const timelineItem = payload.timeline_item as TimelineItem | undefined;
          const targetId = timelineItem?.id || payload.detection_id || payload.plan_id || payload.item_id;

          if (targetId) {
            setTimeline((prev) => {
              const idx = prev.findIndex(
                (i) => i.id === targetId || i.details?.detection_id === targetId || i.details?.plan_id === targetId
              );
              if (idx >= 0) {
                const existing = prev[idx];
                const rawStart = payload.raw_action_start_ms !== undefined ? payload.raw_action_start_ms : (timelineItem?.start_ms ?? existing.start_ms);
                const rawEnd = payload.raw_action_end_ms !== undefined ? payload.raw_action_end_ms : (timelineItem?.end_ms ?? existing.end_ms);
                const updated: TimelineItem = {
                  ...existing,
                  ...(timelineItem || {}),
                  start_ms: rawStart,
                  end_ms: rawEnd,
                  start_seconds: rawStart / 1000,
                  end_seconds: rawEnd / 1000,
                  original_start_ms: payload.original_start_ms ?? existing.original_start_ms ?? existing.start_ms,
                  original_end_ms: payload.original_end_ms ?? existing.original_end_ms ?? existing.end_ms,
                  refined: payload.refined ?? true,
                  adaptation_start_ms: payload.refined_start_ms ?? existing.adaptation_start_ms,
                  adaptation_end_ms: payload.refined_end_ms ?? existing.adaptation_end_ms,
                  details: {
                    ...existing.details,
                    ...payload,
                  },
                };
                const copy = [...prev];
                copy[idx] = updated;
                return copy;
              } else if (timelineItem) {
                return [...prev, timelineItem].sort((a, b) => a.start_ms - b.start_ms);
              }
              return prev;
            });
          }

          if (payload.output_url || payload.final_render_id) {
            const outUrl = payload.output_url || `/api/visual-renders/${payload.final_render_id}/output`;
            setSafeCutVideoUrlState(outUrl);
            setSafecutVideoUrl(outUrl);
            setShowSafecutReadyBanner(true);
          }
          break;
        }

        case "HUMAN_REVIEW_REQUIRED": {
          const rItem = (event.payload?.review_item || event.payload) as ReviewItem;
          if (rItem && rItem.review_id) {
            setReviewItems((prev) => {
              const idx = prev.findIndex((r) => r.review_id === rItem.review_id);
              if (idx >= 0) {
                const copy = [...prev];
                copy[idx] = { ...copy[idx], ...rItem };
                return copy;
              }
              return [rItem, ...prev];
            });
            setJob((prev) => (prev ? { ...prev, status: "WAITING_FOR_REVIEW" } : prev));
            
            // Update timeline item status to HUMAN_REVIEW / REVIEW_REQUIRED (purple)
            if (rItem.plan_id || rItem.start_ms !== undefined) {
              setTimeline((prev) =>
                prev.map((item) => {
                  if (
                    item.id === rItem.plan_id ||
                    item.details?.plan_id === rItem.plan_id ||
                    (rItem.start_ms !== undefined && Math.abs(item.start_ms - rItem.start_ms) < 500)
                  ) {
                    return {
                      ...item,
                      status: "HUMAN_REVIEW",
                      type: "REVIEW_REQUIRED",
                      details: { ...(item.details || {}), review_item: rItem, review_id: rItem.review_id },
                    };
                  }
                  return item;
                })
              );
            }
          }
          break;
        }

        case "HUMAN_REVIEW_RESOLVED": {
          const resolvedReviewId = event.payload?.review_id || event.payload?.review_item?.review_id;
          const decision = event.payload?.decision || event.payload?.action || "APPROVE";
          if (resolvedReviewId) {
            setReviewItems((prev) =>
              prev.map((r) =>
                r.review_id === resolvedReviewId
                  ? { ...r, status: "APPROVED", decision }
                  : r
              )
            );
            setActiveReviewItem((prev) =>
              prev?.review_id === resolvedReviewId
                ? ({ ...prev, status: "APPROVED", decision } as ReviewItem)
                : prev
            );
            // Update timeline marker to green (APPROVED)
            setTimeline((prev) =>
              prev.map((item) => {
                if (
                  item.details?.review_id === resolvedReviewId ||
                  item.id === event.payload?.plan_id ||
                  item.details?.plan_id === event.payload?.plan_id
                ) {
                  return {
                    ...item,
                    status: "APPROVED",
                    type: "ADAPTATION",
                  };
                }
                return item;
              })
            );
          }
          break;
        }

        case "GENERATION_ATTEMPT_STARTED": {
          const planId = event.payload?.plan_id;
          if (planId && activeReviewItem?.plan_id === planId) {
            setIsRegenerating(true);
          }
          break;
        }

        case "GENERATION_ATTEMPT_COMPLETED":
        case "VALIDATION_COMPLETED":
        case "VALIDATION_FAILED": {
          setIsRegenerating(false);
          const planId = event.payload?.plan_id;
          if (planId && (activeReviewItem?.plan_id === planId || selectedItem?.id === planId)) {
            api.getTimelineItemDetail(jobId, planId)
              .then((detail: Record<string, any>) => {
                setReviewDetails(detail);
                if (selectedItem?.id === planId) {
                  setSelectedItemDetail(detail);
                }
              })
              .catch(() => {});
          }
          break;
        }

        case "RENDER_STARTED":
        case "RENDER_PROGRESS":
        case "RENDER_COMPLETED":
        case "JOB_COMPLETED":
        case "RERENDER_COMPLETED": {
          const rId = event.payload?.render_id || event.payload?.job?.final_render_id;
          const outUrl = event.payload?.output_url || (rId ? `/api/visual-renders/${rId}/output` : undefined);
          const isDone = ["RENDER_COMPLETED", "JOB_COMPLETED", "RERENDER_COMPLETED"].includes(event.type);
          setJob((prev) => {
            if (!prev) return prev;
            return {
              ...prev,
              final_render_id: rId || prev.final_render_id,
              final_output_url: outUrl || prev.final_output_url,
              status: isDone ? "COMPLETED" : "RENDERING",
            };
          });
          if (outUrl) {
            setSafeCutVideoUrlState(outUrl);
          }
          break;
        }

        default:
          break;
      }
    },
    [jobId, activeReviewItem?.plan_id, activeReviewItem?.review_id, selectedItem?.id]
  );

  // 4. Central SSE Stream connection
  const { status: currentSseStatus } = useSafeCutJobEvents(jobId, {
    onEvent: handleIncomingEvent,
    onStatus: (newStatus) => setSseStatus(newStatus),
    enabled: Boolean(jobId),
  });

  // Initial Snapshot Fetch
  useEffect(() => {
    fetchSnapshot();
  }, [fetchSnapshot]);

  // 5. Fallback polling for active jobs
  useEffect(() => {
    if (!job) return;
    const terminalStates = ["COMPLETED", "FAILED", "CANCELLED"];
    if (terminalStates.includes(job.status)) return;

    const interval = setInterval(async () => {
      try {
        const snapshot = await api.getSnapshot(jobId);
        if (snapshot.job) setJob(snapshot.job);
        if (snapshot.video) setVideo(snapshot.video);
        if (snapshot.timeline) setTimeline(snapshot.timeline);
        if (snapshot.review_items) setReviewItems(snapshot.review_items);

        if (snapshot.stages) {
          setStages((prev) => {
            const stageMap = new Map<PipelineStage, JobStageState>();
            prev.forEach((s) => stageMap.set(s.stage, s));
            snapshot.stages.forEach((s) => {
              const existing = stageMap.get(s.stage);
              // Do not overwrite COMPLETED stage with stale RUNNING
              if (existing?.status === "COMPLETED" && s.status !== "COMPLETED") {
                stageMap.set(s.stage, { ...s, status: "COMPLETED", progress_percent: 100 });
              } else {
                stageMap.set(s.stage, s);
              }
            });
            return Array.from(stageMap.values());
          });
        }

        // Check source readiness from snapshot
        const vid: Record<string, any> = (snapshot.video || {}) as Record<string, any>;
        const jobRec = snapshot.job;
        const targetVideoId = jobRec?.video_id || vid.video_id || vid.id;
        const computedSourceUrl =
          vid.source_video_url ||
          (targetVideoId ? `/api/videos/${targetVideoId}/source` : null) ||
          (jobRec?.job_id ? `/api/jobs/${jobRec.job_id}/source-video` : null);

        const isSourceReady = Boolean(
          vid.source_media_ready ||
          (snapshot.stages || []).some((s: any) => s.stage === "SOURCE_MEDIA" && s.status === "COMPLETED") ||
          (snapshot.stages || []).some((s: any) => [
            "TRANSCRIPTION",
            "SCENE_ANALYSIS",
            "INDEXING",
            "CONTENT_DETECTION",
            "NARRATIVE_ANALYSIS",
            "ADAPTATION_PLANNING",
            "ADAPTATION_EXECUTION",
            "VALIDATION",
            "REVIEW",
            "FINAL_RENDER"
          ].includes(s.stage) && s.status !== "PENDING") ||
          vid.local_video_path ||
          vid.source_cached ||
          computedSourceUrl
        );

        if (isSourceReady) {
          setSourceMediaStatus("READY");
          setPlayerSourceVideoStatus("READY");
          if (computedSourceUrl) {
            setSourceVideoUrlState(computedSourceUrl);
          }
        }

        const safeCutUrl = jobRec?.final_output_url || (jobRec?.final_render_id ? `/api/visual-renders/${jobRec.final_render_id}/output` : null);
        if (safeCutUrl) {
          setSafeCutVideoUrlState(safeCutUrl);
        }
      } catch (err) {
        console.warn("[JobContext] Background snapshot polling error:", err);
      }
    }, 3000);

    return () => clearInterval(interval);
  }, [jobId, job?.status, setOriginalVideoUrl, setSafecutVideoUrl, setPlayerSourceVideoStatus]);

  // 6. Stalled Job Watchdog
  useEffect(() => {
    if (!job) {
      setIsStalled(false);
      return;
    }
    const isRunningState = ["RUNNING", "INITIALIZING", "RENDERING"].includes(job.status);
    if (!isRunningState) {
      setIsStalled(false);
      return;
    }

    const checkStall = () => {
      const lastTime = job.last_progress_at || job.updated_at;
      if (lastTime) {
        const diff = Date.now() - new Date(lastTime).getTime();
        setIsStalled(diff > 45000);
      }
    };

    checkStall();
    const interval = setInterval(checkStall, 5000);
    return () => clearInterval(interval);
  }, [job?.status, job?.last_progress_at, job?.updated_at]);

  // 7. Review Details Loader
  const loadReviewDetails = useCallback(async (reviewId: string) => {
    try {
      setReviewLoading(true);
      setReviewError(null);
      const found = reviewItems.find((r) => r.review_id === reviewId);
      if (found?.plan_id) {
        const detail = await api.getTimelineItemDetail(jobId, found.plan_id);
        setReviewDetails(detail);
      } else if (found?.details) {
        setReviewDetails(found.details);
      }
    } catch (err: any) {
      console.error("[JobContext] Error loading review details:", err);
      setReviewError(err.message || "Couldn't load review details.");
    } finally {
      setReviewLoading(false);
    }
  }, [jobId, reviewItems]);

  // 8. Open Review Action
  const openReview = useCallback(
    async (target?: TimelineItem | ReviewItem | string | null) => {
      console.log("[Review] clicked");
      setReviewPanelOpen(true);
      setReviewLoading(true);
      setReviewError(null);

      try {
        let resolvedItem: ReviewItem | null = null;
        let targetMs: number | null = null;
        let matchingTimelineItem: TimelineItem | null = null;

        // Fetch fresh review items if list is empty
        let currentReviews = reviewItems;
        if (currentReviews.length === 0) {
          try {
            currentReviews = await api.listReviewItems(jobId);
            setReviewItems(currentReviews);
          } catch (e) {
            // fallback
          }
        }

        if (typeof target === "string") {
          // Identifier: review_id, plan_id, or timeline item id
          resolvedItem = currentReviews.find(
            (r) => r.review_id === target || r.plan_id === target || r.execution_id === target
          ) || null;
          matchingTimelineItem = timeline.find(
            (t) => t.id === target || t.details?.plan_id === target || t.details?.review_id === target
          ) || null;
        } else if (target && "review_id" in target) {
          // ReviewItem object
          resolvedItem = target as ReviewItem;
          matchingTimelineItem = timeline.find(
            (t) =>
              t.id === target.plan_id ||
              t.details?.plan_id === target.plan_id ||
              t.details?.review_id === target.review_id ||
              (target.start_ms !== undefined && Math.abs(t.start_ms - target.start_ms) < 500)
          ) || null;
        } else if (target && "id" in target) {
          // TimelineItem object
          matchingTimelineItem = target as TimelineItem;
          const targetId = target.id;
          const targetPlanId = target.details?.plan_id;
          const targetReviewId = target.details?.review_id;
          const targetExecutionId = target.details?.execution_id;

          resolvedItem = currentReviews.find(
            (r) =>
              r.review_id === targetReviewId ||
              r.plan_id === targetPlanId ||
              r.execution_id === targetExecutionId ||
              r.review_id === targetId ||
              r.plan_id === targetId ||
              r.execution_id === targetId ||
              (r.start_ms !== undefined && Math.abs((r.start_ms || 0) - target.start_ms) < 500)
          ) || null;
        } else if (!target && currentReviews.length > 0) {
          resolvedItem = currentReviews.find((r) => r.status === "PENDING") || currentReviews[0];
          if (resolvedItem) {
            matchingTimelineItem = timeline.find(
              (t) => t.id === resolvedItem?.plan_id || (resolvedItem?.start_ms !== undefined && Math.abs(t.start_ms - (resolvedItem.start_ms || 0)) < 500)
            ) || null;
          }
        }

        if (matchingTimelineItem) {
          console.log(`[Review] selected timeline item ${matchingTimelineItem.id}`);
          setSelectedItem(matchingTimelineItem);
          targetMs = matchingTimelineItem.start_ms;
        } else if (resolvedItem?.start_ms !== undefined) {
          targetMs = resolvedItem.start_ms;
        }

        if (targetMs !== null && targetMs !== undefined) {
          seekTo(targetMs);
        }

        if (resolvedItem) {
          console.log(`[Review] resolved review item ${resolvedItem.review_id}`);
          setActiveReviewItem(resolvedItem);

          try {
            if (resolvedItem.plan_id) {
              const detail = await api.getTimelineItemDetail(jobId, resolvedItem.plan_id);
              setReviewDetails(detail);
              if (matchingTimelineItem) {
                setSelectedItemDetail(detail);
              }
            } else if (matchingTimelineItem) {
              const detail = await api.getTimelineItemDetail(jobId, matchingTimelineItem.id);
              setReviewDetails(detail);
              setSelectedItemDetail(detail);
            } else {
              setReviewDetails(resolvedItem.details || {});
            }
          } catch (e) {
            setReviewDetails(resolvedItem.details || {});
          }
        } else {
          console.warn("[Review] no matching review item");
          setActiveReviewItem(null);
          setReviewDetails(matchingTimelineItem?.details || null);
        }

        console.log("[Review] opening panel");
      } catch (err: any) {
        console.error("[Review] Error opening review panel:", err);
        setReviewError(err.message || "Couldn't load review details.");
      } finally {
        setReviewLoading(false);
      }
    },
    [jobId, reviewItems, timeline, seekTo]
  );

  // 9. Close Review Action
  const closeReview = useCallback(() => {
    setReviewPanelOpen(false);
    setActiveReviewItem(null);
    setReviewError(null);
  }, []);

  // 10. Queue Navigation
  const nextReviewItem = useCallback(() => {
    const pending = reviewItems.filter((r) => r.status === "PENDING");
    if (pending.length === 0) return;
    const currentIndex = pending.findIndex((r) => r.review_id === activeReviewItem?.review_id);
    const nextIdx = (currentIndex + 1) % pending.length;
    openReview(pending[nextIdx]);
  }, [reviewItems, activeReviewItem, openReview]);

  const prevReviewItem = useCallback(() => {
    const pending = reviewItems.filter((r) => r.status === "PENDING");
    if (pending.length === 0) return;
    const currentIndex = pending.findIndex((r) => r.review_id === activeReviewItem?.review_id);
    const prevIdx = (currentIndex - 1 + pending.length) % pending.length;
    openReview(pending[prevIdx]);
  }, [reviewItems, activeReviewItem, openReview]);

  // 11. Actions
  const resolveReview = async (reviewId: string, actionReq: ReviewActionRequest) => {
    try {
      setReviewLoading(true);
      const resolved = await api.resolveReviewItem(jobId, reviewId, actionReq);
      
      // Update review items state
      setReviewItems((prev) =>
        prev.map((r) => (r.review_id === reviewId ? resolved : r))
      );

      // Update active review item
      setActiveReviewItem((prev) => (prev?.review_id === reviewId ? resolved : prev));

      // Update timeline marker to approved green
      if (resolved.plan_id || resolved.execution_id || resolved.start_ms !== undefined) {
        setTimeline((prev) =>
          prev.map((item) => {
            if (
              item.id === resolved.plan_id ||
              item.id === resolved.execution_id ||
              item.details?.review_id === resolved.review_id ||
              item.details?.plan_id === resolved.plan_id ||
              (resolved.start_ms !== undefined && Math.abs(item.start_ms - resolved.start_ms) < 500)
            ) {
              return {
                ...item,
                status: resolved.decision === "APPROVE" || resolved.status === "APPROVED" ? "APPROVED" : "COMPLETED",
                type: "ADAPTATION",
              };
            }
            return item;
          })
        );
      }

      // Re-fetch snapshot to get updated pipeline and timeline state
      await fetchSnapshot();

      // Check remaining pending reviews and advance automatically if present
      const remainingPending = reviewItems.filter(
        (r) => r.review_id !== reviewId && r.status === "PENDING"
      );
      if (remainingPending.length > 0) {
        const nextItem = remainingPending[0];
        await openReview(nextItem);
      }
    } catch (err: any) {
      console.error("[JobContext] Error resolving review item:", err);
      setReviewError(err.message || "Failed to resolve review item");
      throw err;
    } finally {
      setReviewLoading(false);
    }
  };

  const regenerateAdaptation = async (
    planId: string,
    params: {
      provider?: string;
      model?: string;
      instruction?: string;
      duration_sec?: number;
      trim_start_ms?: number;
      trim_end_ms?: number;
      selected_insert_duration_ms?: number;
      keep_original_timing?: boolean;
      approve_and_activate?: boolean;
      restore_original?: boolean;
    }
  ) => {
    try {
      setIsRegenerating(true);
      await api.regenerateAdaptation(jobId, planId, params);
      await fetchSnapshot();
      if (selectedItem?.id === planId) {
        // Refresh detail for selected item to reflect new versions/mappings immediately
        try {
          const updatedDetail = await api.getTimelineItemDetail(jobId, planId);
          setSelectedItemDetail(updatedDetail);
        } catch (e) {
          // ignore
        }
      }
      if (activeReviewItem?.plan_id === planId) {
        try {
          const updatedDetail = await api.getTimelineItemDetail(jobId, planId);
          setReviewDetails(updatedDetail);
        } catch (e) {
          // ignore
        }
      }
    } catch (err: any) {
      console.error("[JobContext] Error regenerating adaptation:", err);
      throw err;
    } finally {
      setIsRegenerating(false);
    }
  };

  const addManualDetection = async (req: ManualDetectionCreateRequest) => {
    try {
      await api.createManualDetection(jobId, req);
      setManualSelectionRange(null);
      setShowManualModal(false);
      await fetchSnapshot();
    } catch (err: any) {
      console.error("[JobContext] Error creating manual detection:", err);
      throw err;
    }
  };

  const removeManualDetection = async (detectionId: string) => {
    try {
      await api.deleteManualDetection(jobId, detectionId);
      setTimeline((prev) => prev.filter((i) => i.id !== detectionId));
      if (selectedItem?.id === detectionId) {
        setSelectedItem(null);
      }
      await fetchSnapshot();
    } catch (err: any) {
      console.error("[JobContext] Error deleting manual detection:", err);
      throw err;
    }
  };

  const retryStage = async (stage?: string, planId?: string, detectionConfig?: import("../types/job").DetectionConfig) => {
    try {
      const updatedJob = await api.retryStage(jobId, stage, planId, detectionConfig);
      setJob(updatedJob);
      await fetchSnapshot();
    } catch (err: any) {
      console.error("[JobContext] Error retrying stage:", err);
      throw err;
    }
  };

  const retryDeeperScan = async (detectionConfig: import("../types/job").DetectionConfig) => {
    try {
      const updatedJob = await api.retryStage(jobId, "CONTENT_DETECTION", undefined, detectionConfig);
      setJob(updatedJob);
      await fetchSnapshot();
    } catch (err: any) {
      console.error("[JobContext] Error retrying deeper scan:", err);
      throw err;
    }
  };

  const cancelCurrentJob = async () => {
    const confirmed = window.confirm(
      "Are you sure you want to cancel the video adaptation pipeline? This will stop all active backend processing, including content detection and rendering."
    );
    if (!confirmed) return;

    try {
      const updated = await api.cancelJob(jobId);
      setJob(updated);
    } catch (err: any) {
      console.error("[JobContext] Error cancelling job:", err);
      throw err;
    }
  };

  return (
    <JobContext.Provider
      value={{
        jobId,
        job,
        video,
        stages,
        timeline,
        reviewItems,
        events,
        selectedItem,
        selectedItemDetail,
        marketPolicy,
        isLoading,
        isInitialHydrated,
        isStalled,
        error,
        sseStatus,
        reviewPanelOpen,
        activeReviewItem,
        reviewLoading,
        reviewError,
        reviewDetails,
        isRegenerating,
        pendingReviewCount,
        reviewQueueIndex,
        manualSelectionRange,
        showTechnicalDrawer,
        showManualModal,
        showModelSelectorModal,
        showScanAgainModal,
        sourceVideoStatus,
        sourceMediaStatus,
        backendSourceReady,
        sourceVideoUrl,
        safeCutVideoUrl,
        activeVideoVersion,
        showSafecutReadyBanner,
        setActiveVideoVersion,
        dismissSafecutReadyBanner,
        selectTimelineItem,
        setManualSelectionRange,
        setShowTechnicalDrawer,
        setShowManualModal,
        setShowModelSelectorModal,
        setShowScanAgainModal,
        openReview,
        closeReview,
        nextReviewItem,
        prevReviewItem,
        loadReviewDetails,
        resolveReview,
        regenerateAdaptation,
        addManualDetection,
        removeManualDetection,
        retryStage,
        retryDeeperScan,
        cancelCurrentJob,
        refreshSnapshot: fetchSnapshot,
      }}
    >
      {children}
    </JobContext.Provider>
  );
}

export function useJob() {
  const context = useContext(JobContext);
  if (!context) {
    throw new Error("useJob must be used within a JobProvider");
  }
  return context;
}
