"use client";

import React, { useRef, useState, useEffect } from "react";
import { usePlayer } from "../../context/PlayerContext";
import { useJob } from "../../context/JobContext";
import { api } from "../../lib/api";
import { PlayerControls } from "./PlayerControls";
import { SafeCutVideoFrame } from "./SafeCutVideoFrame";
import { Film, Sparkles, AlertCircle, Loader2, RotateCcw } from "lucide-react";
import { cn } from "../../lib/utils";

interface VideoPlayerProps {
  hasSafecutRender?: boolean;
}

export const VideoPlayer: React.FC<VideoPlayerProps> = ({ hasSafecutRender = false }) => {
  const {
    activeVideoUrl,
    originalVideoUrl,
    safecutVideoUrl,
    sourceVideoUrl,
    playbackMode,
    backendSourceReady,
    sourceVideoStatus,
    playerMediaReady,
    hasMediaError,
    playerReloadKey,
    setPlayerMediaReady,
    setHasMediaError,
    retryPlayer,
    currentTimeMs,
    setCurrentTimeMs,
    setDurationMs,
    videoRef,
    comparisonVideoRef,
    fitMode,
    resolveOriginalVideoUrl,
    resolveSafecutVideoUrl,
    isPlaying,
  } = usePlayer();

  const { job, video } = useJob();

  const [aspectRatio, setAspectRatio] = useState<number>(16 / 9);
  const [retryCount, setRetryCount] = useState<number>(0);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const [isSourceMediaUnavailable, setIsSourceMediaUnavailable] = useState<boolean>(false);

  const handleDimensionsLoaded = (w: number, h: number) => {
    if (w && h) {
      setAspectRatio(w / h);
    }
  };

  const containerRef = useRef<HTMLDivElement | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);

  const toggleFullscreen = () => {
    if (!containerRef.current) return;
    if (!document.fullscreenElement) {
      containerRef.current.requestFullscreen().catch(() => {});
      setIsFullscreen(true);
    } else {
      document.exitFullscreen().catch(() => {});
      setIsFullscreen(false);
    }
  };

  const handleTimeUpdate = (e: React.SyntheticEvent<HTMLVideoElement>) => {
    const timeSecs = e.currentTarget.currentTime;
    setCurrentTimeMs(Math.round(timeSecs * 1000));
  };

  const handleLoadedMetadata = (e: React.SyntheticEvent<HTMLVideoElement>) => {
    const durationSecs = e.currentTarget.duration;
    if (durationSecs && !isNaN(durationSecs) && durationSecs > 0) {
      setDurationMs(Math.round(durationSecs * 1000));
    }
    setPlayerMediaReady(true);
    setHasMediaError(false);
  };

  const handleCanPlay = () => {
    setPlayerMediaReady(true);
    setHasMediaError(false);
  };

  const refreshMediaUrlsAndRetry = async (isManualClick: boolean = false) => {
    const targetVideoId = job?.video_id || video?.video_id || video?.id;
    if (!targetVideoId) return;

    if (isRefreshing) return;

    if (!isManualClick && retryCount >= 3) {
      console.warn("[SafeCut VideoPlayer] Max auto-retry count (3) exceeded. Stopping automatic URL refreshes to prevent loops.");
      setIsSourceMediaUnavailable(true);
      return;
    }

    setIsRefreshing(true);
    setIsSourceMediaUnavailable(false);

    try {
      console.log(`[SafeCut VideoPlayer] Error/stale state detected. Resolving fresh signed URLs via cache force (Attempt ${retryCount + 1})...`);
      const savedTime = currentTimeMs;
      const wasPlaying = isPlaying;
      
      await resolveOriginalVideoUrl(targetVideoId, true);

      if (job?.final_render_id) {
        await resolveSafecutVideoUrl(job.final_render_id, true);
      }

      setHasMediaError(false);
      if (!isManualClick) {
        setRetryCount((prev) => prev + 1);
      } else {
        setRetryCount(0); // reset on manual retry click
      }

      retryPlayer();

      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.currentTime = savedTime / 1000;
          if (wasPlaying) {
            videoRef.current.play().catch(() => {});
          }
        }
      }, 500);

    } catch (err) {
      console.error("[SafeCut VideoPlayer] Failed to resolve fresh signed URLs on error:", err);
      setIsSourceMediaUnavailable(true);
      setHasMediaError(true);
      if (!isManualClick) {
        setRetryCount((prev) => prev + 1);
      }
    } finally {
      setIsRefreshing(false);
    }
  };

  const handleError = () => {
    setHasMediaError(true);
    setPlayerMediaReady(false);
    refreshMediaUrlsAndRetry(false);
  };

  const effectiveSafecutUrl =
    safecutVideoUrl ||
    (job?.final_render_id
      ? `${process.env.NEXT_PUBLIC_API_URL || ""}/api/visual-renders/${job.final_render_id}/output`
      : null) ||
    job?.final_output_url ||
    null;

  const currentDisplayUrl =
    playbackMode === "safecut"
      ? (effectiveSafecutUrl || activeVideoUrl)
      : activeVideoUrl;

  return (
    <div
      ref={containerRef}
      className="relative w-full h-full min-h-[300px] sm:min-h-[420px] bg-black flex flex-col justify-between overflow-hidden group select-none"
    >
      {/* Top Overlay Badge */}
      <div className="absolute top-3 left-3 z-20 flex items-center gap-2 pointer-events-none">
        {playbackMode === "safecut" && (
          <div className="px-2.5 py-1 rounded-md bg-red-600/90 backdrop-blur-md text-white text-xs font-semibold flex items-center gap-1.5 shadow-lg">
            <Sparkles className="w-3.5 h-3.5" />
            <span>SafeCut Adapted Version</span>
          </div>
        )}
        {playbackMode === "original" && (
          <div className="px-2.5 py-1 rounded-md bg-zinc-900/90 backdrop-blur-md border border-zinc-700/80 text-zinc-300 text-xs font-medium flex items-center gap-1.5 shadow-lg">
            <Film className="w-3.5 h-3.5 text-zinc-400" />
            <span>Original Source Footage</span>
          </div>
        )}
        {playbackMode === "side_by_side" && (
          <div className="px-2.5 py-1 rounded-md bg-zinc-900/90 backdrop-blur-md border border-zinc-700/80 text-zinc-200 text-xs font-medium flex items-center gap-1.5 shadow-lg">
            <span>Side-by-Side Comparison</span>
          </div>
        )}
      </div>

      {/* Main Video Canvas Area */}
      <div className="relative flex-1 flex items-center justify-center w-full h-full overflow-hidden">
        {!backendSourceReady || sourceVideoStatus === "LOADING" ? (
          // 1. Backend is still caching/importing source media
          <div className="flex flex-col items-center justify-center p-8 text-center text-zinc-500 space-y-3">
            <Loader2 className="w-8 h-8 animate-spin text-red-500" />
            <div className="text-sm font-medium text-zinc-300">
              Importing and preparing source footage…
            </div>
            <div className="text-xs text-zinc-500 max-w-sm">
              SafeCut is caching and synchronizing high-fidelity video frames from YouTube. Please wait.
            </div>
          </div>
        ) : playbackMode === "side_by_side" && originalVideoUrl && effectiveSafecutUrl ? (
          // Side-by-Side Dual View
          <div className="w-full h-full flex items-center justify-center bg-black p-2 min-h-0">
            <div
              className="grid grid-cols-2 divide-x divide-zinc-800 w-full max-w-full max-h-full"
              style={{
                aspectRatio: `${aspectRatio * 2}`,
                maxHeight: "100%",
                maxWidth: "100%"
              }}
            >
              <SafeCutVideoFrame
                key={`orig_${playerReloadKey}`}
                videoRef={videoRef}
                src={originalVideoUrl}
                onTimeUpdate={handleTimeUpdate}
                onLoadedMetadata={handleLoadedMetadata}
                onCanPlay={handleCanPlay}
                onError={handleError}
                onDimensionsLoaded={handleDimensionsLoaded}
                label="Original"
                fitMode="fit"
              />

              <SafeCutVideoFrame
                key={`comp_${playerReloadKey}`}
                videoRef={comparisonVideoRef}
                src={effectiveSafecutUrl}
                onDimensionsLoaded={handleDimensionsLoaded}
                label="SafeCut"
                labelClassName="text-red-300 bg-red-950/85 border border-red-500/30"
                fitMode="fit"
                muted
              />
            </div>
          </div>
        ) : !currentDisplayUrl ? (
          // 2. Backend ready but resolving URL
          <div className="flex flex-col items-center justify-center p-8 text-center text-zinc-500 space-y-3">
            <Loader2 className="w-8 h-8 animate-spin text-zinc-400" />
            <div className="text-sm font-medium text-zinc-400">
              Resolving source video…
            </div>
            <div className="text-xs text-zinc-600 max-w-sm">
              Connecting to cached video stream.
            </div>
          </div>
        ) : (
          // 3. Source ready and URL available -> Render playable video element
          <div className="relative w-full h-full flex items-center justify-center">
            <SafeCutVideoFrame
              key={`${currentDisplayUrl}_${playerReloadKey}`}
              videoRef={videoRef}
              src={currentDisplayUrl}
              onTimeUpdate={handleTimeUpdate}
              onLoadedMetadata={handleLoadedMetadata}
              onCanPlay={handleCanPlay}
              onError={handleError}
              onDimensionsLoaded={handleDimensionsLoaded}
              fitMode={fitMode}
            />

            {/* Subtitle / Non-blocking media buffer spinner */}
            {!playerMediaReady && !hasMediaError && (
              <div className="absolute inset-0 bg-black/40 backdrop-blur-xs flex items-center justify-center pointer-events-none">
                <Loader2 className="w-6 h-6 animate-spin text-white/80" />
              </div>
            )}
          </div>
        )}

        {/* Error State with Player Retry */}
        {hasMediaError && backendSourceReady && sourceVideoStatus !== "LOADING" && (
          <div className="absolute inset-0 bg-black/85 backdrop-blur-sm flex flex-col items-center justify-center p-6 text-center z-30 space-y-3">
            <div className="p-3 rounded-full bg-red-950/60 border border-red-500/40 text-red-400">
              <AlertCircle className="w-6 h-6" />
            </div>
            <div>
              <h4 className="text-sm font-semibold text-zinc-100">
                {isSourceMediaUnavailable ? "Couldn't prepare secure video playback." : "Couldn't load the source video"}
              </h4>
              <p className="text-xs text-zinc-400 mt-1 max-w-sm">
                {isSourceMediaUnavailable 
                  ? "The media signed access could not be generated or has expired." 
                  : "The media stream could not be loaded by your browser."}
              </p>
            </div>
            <button
              type="button"
              onClick={() => refreshMediaUrlsAndRetry(true)}
              className="mt-2 px-4 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-semibold text-zinc-200 transition flex items-center gap-2 cursor-pointer shadow-md"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Retry Player</span>
            </button>
          </div>
        )}
      </div>

      {/* Bottom Floating Controls */}
      <div className="relative z-20 w-full">
        <PlayerControls
          onToggleFullscreen={toggleFullscreen}
          hasSafecutRender={hasSafecutRender}
        />
      </div>
    </div>
  );
};

