"use client";

import React, { useRef, useState, useMemo } from "react";
import { TimelineItem } from "../../types/job";
import { usePlayer } from "../../context/PlayerContext";
import { useJob } from "../../context/JobContext";
import { TimelineTrack } from "./TimelineTrack";
import { TimelinePlayhead } from "./TimelinePlayhead";
import { formatTime } from "../../lib/formatters";
import {
  ShieldAlert,
  Sparkles,
  BookmarkPlus,
  ZoomIn,
  ZoomOut,
  Plus,
} from "lucide-react";
import { Button } from "../common/Button";

export const Timeline: React.FC = () => {
  const { currentTimeMs, durationMs, seekTo } = usePlayer();
  const {
    timeline,
    selectedItem,
    selectTimelineItem,
    setManualSelectionRange,
    setShowManualModal,
  } = useJob();

  const timelineContainerRef = useRef<HTMLDivElement | null>(null);
  const [zoomLevel, setZoomLevel] = useState<number>(1); // 1x to 3x

  // Partition timeline items by track
  const detectionItems = useMemo(
    () => timeline.filter((i) => i.type === "DETECTION"),
    [timeline]
  );
  const adaptationItems = useMemo(
    () =>
      timeline.filter(
        (i) =>
          i.type === "ADAPTATION" ||
          i.type === "EXECUTION" ||
          i.type === "REVIEW_REQUIRED" ||
          i.type === "RENDER_SEGMENT"
      ),
    [timeline]
  );
  const manualItems = useMemo(
    () => timeline.filter((i) => i.type === "MANUAL_DETECTION"),
    [timeline]
  );

  const handleTrackClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!timelineContainerRef.current) return;
    const rect = timelineContainerRef.current.getBoundingClientRect();
    const clientX = e.clientX;
    const relativeX = Math.max(0, Math.min(rect.width, clientX - rect.left));
    const fraction = relativeX / rect.width;
    const targetMs = Math.round(fraction * durationMs);
    seekTo(targetMs);
  };

  const handleOpenManualMarkerAtCurrentTime = () => {
    const startMs = currentTimeMs;
    const endMs = Math.min(durationMs, startMs + 3000);
    setManualSelectionRange({ startMs, endMs });
    setShowManualModal(true);
  };

  // Generate 8-10 time markers for ruler
  const rulerTicks = useMemo(() => {
    const ticks = [];
    const stepMs = durationMs > 60000 ? 10000 : durationMs > 20000 ? 5000 : 2000;
    for (let ms = 0; ms <= durationMs; ms += stepMs) {
      ticks.push(ms);
    }
    return ticks;
  }, [durationMs]);

  return (
    <div className="flex flex-col bg-zinc-950 border-t border-zinc-800 select-none">
      {/* Timeline Toolbar */}
      <div className="px-4 py-2 bg-zinc-900/80 border-b border-zinc-800 flex items-center justify-between text-xs text-zinc-400">
        <div className="flex items-center gap-3">
          <span className="font-semibold text-zinc-200">Timeline</span>
          <span className="text-zinc-500">|</span>
          <span className="font-mono text-zinc-300">
            {formatTime(currentTimeMs, true)}
          </span>
          <span className="text-zinc-600">/</span>
          <span className="font-mono text-zinc-500">
            {formatTime(durationMs, true)}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="subtle"
            onClick={handleOpenManualMarkerAtCurrentTime}
            className="text-xs h-7 py-0"
          >
            <Plus className="w-3.5 h-3.5 text-cyan-400" />
            <span>Mark Missed Moment</span>
          </Button>
        </div>
      </div>

      {/* Main Track Grid Area */}
      <div className="relative overflow-x-auto">
        <div
          ref={timelineContainerRef}
          onClick={handleTrackClick}
          className="relative min-w-[700px] w-full"
        >
          {/* Time Ruler */}
          <div className="flex items-center h-6 bg-zinc-900/50 border-b border-zinc-800/80 text-[10px] text-zinc-500 font-mono">
            <div className="w-28 sm:w-36 flex-shrink-0 px-3 border-r border-zinc-800/80 text-zinc-600 font-sans">
              TIME
            </div>
            <div className="relative flex-1 h-full">
              {rulerTicks.map((tickMs) => {
                const leftPercent = (tickMs / durationMs) * 100;
                return (
                  <div
                    key={tickMs}
                    style={{ left: `${leftPercent}%` }}
                    className="absolute top-0 bottom-0 flex flex-col justify-between -translate-x-1/2 pointer-events-none"
                  >
                    <span className="leading-none pt-1">
                      {formatTime(tickMs, false)}
                    </span>
                    <div className="w-[1px] h-1.5 bg-zinc-700" />
                  </div>
                );
              })}
            </div>
          </div>

          {/* Track 1: Detections */}
          <TimelineTrack
            name="Detections"
            items={detectionItems}
            videoDurationMs={durationMs}
            selectedItemId={selectedItem?.id || null}
            onSelectItem={(item) => {
              seekTo(item.start_ms);
              selectTimelineItem(item);
            }}
            icon={<ShieldAlert className="w-3.5 h-3.5 text-red-400" />}
          />

          {/* Track 2: Adaptations */}
          <TimelineTrack
            name="Adaptations"
            items={adaptationItems}
            videoDurationMs={durationMs}
            selectedItemId={selectedItem?.id || null}
            onSelectItem={(item) => {
              seekTo(item.start_ms);
              selectTimelineItem(item);
            }}
            icon={<Sparkles className="w-3.5 h-3.5 text-emerald-400" />}
          />

          {/* Track 3: Manual Marks */}
          <TimelineTrack
            name="Manual Marks"
            items={manualItems}
            videoDurationMs={durationMs}
            selectedItemId={selectedItem?.id || null}
            onSelectItem={(item) => {
              seekTo(item.start_ms);
              selectTimelineItem(item);
            }}
            icon={<BookmarkPlus className="w-3.5 h-3.5 text-cyan-400" />}
          />

          {/* Synchronized Playhead (Overlayed across all tracks) */}
          <div className="absolute top-6 bottom-0 left-28 sm:left-36 right-0 pointer-events-none">
            <div className="relative w-full h-full">
              <TimelinePlayhead
                currentTimeMs={currentTimeMs}
                durationMs={durationMs}
                onSeek={seekTo}
                timelineContainerRef={timelineContainerRef}
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
