"use client";

import React, { use, useEffect } from "react";
import { useParams } from "next/navigation";
import { JobProvider, useJob } from "../../../context/JobContext";
import { PlayerProvider, usePlayer } from "../../../context/PlayerContext";
import { api } from "../../../lib/api";
import { EditorHeader } from "../../../components/layout/EditorHeader";
import { ReviewBanner } from "../../../components/review/ReviewBanner";
import { PipelineProgress } from "../../../components/pipeline/PipelineProgress";
import { VideoPlayer } from "../../../components/player/VideoPlayer";
import { Timeline } from "../../../components/timeline/Timeline";
import { Inspector } from "../../../components/inspector/Inspector";
import { ReviewQueue } from "../../../components/review/ReviewQueue";
import { ActivityFeed } from "../../../components/activity/ActivityFeed";
import { TechnicalDrawer } from "../../../components/activity/TechnicalDrawer";
import { ManualDetectionModal } from "../../../components/inspector/ManualDetectionModal";
import { ScanAgainModal } from "../../../components/common/ScanAgainModal";
import { CompletionScreen } from "../../../components/completion/CompletionScreen";
import { Loader2 } from "lucide-react";

function EditorContent() {
  const {
    job,
    video,
    isLoading,
    isInitialHydrated,
    error,
    manualSelectionRange,
    showManualModal,
    setShowManualModal,
    showScanAgainModal,
    setShowScanAgainModal,
    addManualDetection,
    retryDeeperScan,
  } = useJob();

  const {
    safecutVideoUrl,
    resolveOriginalVideoUrl,
    resolveSafecutVideoUrl,
    setSourceVideoStatus,
    setDurationMs,
  } = usePlayer();

  const targetVideoId = job?.video_id || video?.video_id || video?.id;
  const isReady = Boolean(
    video?.source_media_ready ||
    video?.source_cached ||
    video?.local_video_path ||
    (job?.stages || []).some((s: any) => s.stage === "SOURCE_MEDIA" && s.status === "COMPLETED")
  );
  const finalRenderTarget = job?.final_render_id || (job as any)?.final_render?.render_id || job?.final_output_url;

  // Synchronize video sources into PlayerContext (stable dependencies)
  useEffect(() => {
    if (!targetVideoId || !isReady) return;

    let isSubscribed = true;

    const loadMediaUrls = async () => {
      try {
        console.log(`[SafeCut Player] Resolving signed URLs once via cache for video '${targetVideoId}'...`);
        await resolveOriginalVideoUrl(targetVideoId);
      } catch (err) {
        console.error("Failed to retrieve signed source video URL:", err);
      }

      if (finalRenderTarget) {
        try {
          console.log(`[SafeCut Player] Resolving signed URL once via cache for final render '${finalRenderTarget}'...`);
          await resolveSafecutVideoUrl(finalRenderTarget);
        } catch (err) {
          console.error("Failed to retrieve signed render video URL:", err);
        }
      }
    };

    loadMediaUrls();

    if (isSubscribed) {
      setSourceVideoStatus("READY");
    }
    if (video?.duration_ms && isSubscribed) {
      setDurationMs(video.duration_ms);
    }
    return () => {
      isSubscribed = false;
    };
  }, [targetVideoId, isReady, finalRenderTarget, resolveOriginalVideoUrl, resolveSafecutVideoUrl, setSourceVideoStatus, setDurationMs, video?.duration_ms]);

  if (isLoading && !isInitialHydrated) {
    return (
      <div className="h-screen w-screen flex flex-col items-center justify-center bg-zinc-950 text-zinc-400 space-y-4">
        <Loader2 className="w-8 h-8 animate-spin text-red-500" />
        <div className="text-sm font-medium text-zinc-300">
          Loading SafeCut Adaptation Session…
        </div>
      </div>
    );
  }

  if (error && !job) {
    return (
      <div className="h-screen w-screen flex flex-col items-center justify-center bg-zinc-950 text-red-400 p-6 text-center space-y-3">
        <div className="text-base font-bold text-red-300">Failed to load video job</div>
        <p className="text-xs text-zinc-400 max-w-sm">{error}</p>
      </div>
    );
  }

  const hasSafecutRender = Boolean(
    job?.final_output_url ||
    job?.final_render_id ||
    safecutVideoUrl ||
    job?.status === "COMPLETED" ||
    (job?.stages || []).some((s: any) => s.stage === "FINAL_RENDER" && s.status === "COMPLETED")
  );

  return (
    <div className="flex flex-col h-screen w-screen bg-zinc-950 text-zinc-100 overflow-hidden select-none">
      {/* 1. Top Editor Header */}
      <EditorHeader />

      {/* 2. Review Banner Alert (if review items need decision) */}
      <ReviewBanner />

      {/* 3. Pipeline Stepper Progress */}
      <PipelineProgress />

      {/* 4. Main Editor Workspace (2-Column Grid) */}
      <div className="flex-1 flex flex-col lg:flex-row overflow-hidden">
        {/* Left / Center: Video Player + Timeline */}
        <div className="flex-1 flex flex-col border-b lg:border-b-0 lg:border-r border-zinc-800 min-w-0 overflow-hidden">
          {/* Top Video Canvas */}
          <div className="flex-1 relative bg-black overflow-hidden">
            <VideoPlayer hasSafecutRender={hasSafecutRender} />
          </div>

          {/* Bottom Timeline Controls */}
          <div className="flex-shrink-0">
            <Timeline />
          </div>
        </div>

        {/* Right: Inspector / Context / Activity Drawer */}
        <div className="w-full lg:w-[420px] xl:w-[460px] flex-shrink-0 flex flex-col bg-zinc-950 overflow-hidden divide-y divide-zinc-800/80">
          <div className="flex-1 overflow-y-auto">
            <Inspector />
          </div>

          <div className="h-56 flex-shrink-0 overflow-y-auto">
            <ActivityFeed />
          </div>
        </div>
      </div>

      {/* 5. Modals & Drawers */}
      <TechnicalDrawer />

      {showManualModal && manualSelectionRange && (
        <ManualDetectionModal
          isOpen={showManualModal}
          onClose={() => setShowManualModal(false)}
          startMs={manualSelectionRange.startMs}
          endMs={manualSelectionRange.endMs}
          onCreate={addManualDetection}
        />
      )}

      {showScanAgainModal && (
        <ScanAgainModal
          isOpen={showScanAgainModal}
          onClose={() => setShowScanAgainModal(false)}
          job={job}
          onConfirm={async (config) => {
            await retryDeeperScan(config);
          }}
        />
      )}
    </div>
  );
}

export default function JobEditorPage() {
  const params = useParams();
  const jobId = typeof params?.job_id === "string" ? params.job_id : Array.isArray(params?.job_id) ? params.job_id[0] : "";

  return (
    <PlayerProvider>
      <JobProvider jobId={jobId}>
        <EditorContent />
      </JobProvider>
    </PlayerProvider>
  );
}
