"use client";

import React, { useRef, useCallback, useEffect } from "react";
import { formatTime } from "../../lib/formatters";

interface TimelinePlayheadProps {
  currentTimeMs: number;
  durationMs: number;
  onSeek: (ms: number) => void;
  timelineContainerRef: React.RefObject<HTMLDivElement | null>;
}

export const TimelinePlayhead: React.FC<TimelinePlayheadProps> = ({
  currentTimeMs,
  durationMs,
  onSeek,
  timelineContainerRef,
}) => {
  const isDraggingRef = useRef(false);

  const duration = Math.max(durationMs, 1000);
  const positionPercent = Math.max(0, Math.min(100, (currentTimeMs / duration) * 100));

  const handlePointerDown = (e: React.PointerEvent) => {
    isDraggingRef.current = true;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  };

  const handlePointerMove = useCallback(
    (e: PointerEvent) => {
      if (!isDraggingRef.current || !timelineContainerRef.current) return;
      const rect = timelineContainerRef.current.getBoundingClientRect();
      const clientX = e.clientX;
      const relativeX = Math.max(0, Math.min(rect.width, clientX - rect.left));
      const fraction = relativeX / rect.width;
      const targetMs = Math.round(fraction * duration);
      onSeek(targetMs);
    },
    [duration, onSeek, timelineContainerRef]
  );

  const handlePointerUp = (e: React.PointerEvent) => {
    if (isDraggingRef.current) {
      isDraggingRef.current = false;
      try {
        (e.target as HTMLElement).releasePointerCapture(e.pointerId);
      } catch {}
    }
  };

  useEffect(() => {
    const handleGlobalPointerMove = (e: PointerEvent) => {
      if (isDraggingRef.current) {
        handlePointerMove(e);
      }
    };
    const handleGlobalPointerUp = () => {
      isDraggingRef.current = false;
    };

    window.addEventListener("pointermove", handleGlobalPointerMove);
    window.addEventListener("pointerup", handleGlobalPointerUp);
    return () => {
      window.removeEventListener("pointermove", handleGlobalPointerMove);
      window.removeEventListener("pointerup", handleGlobalPointerUp);
    };
  }, [handlePointerMove]);

  return (
    <div
      style={{ left: `${positionPercent}%` }}
      className="absolute top-0 bottom-0 pointer-events-none z-40 transition-none -translate-x-1/2"
    >
      {/* Playhead Line */}
      <div className="w-[2px] h-full bg-red-500 shadow-[0_0_8px_rgba(239,68,68,0.8)]" />

      {/* Draggable Playhead Knob */}
      <div
        onPointerDown={handlePointerDown}
        onPointerUp={handlePointerUp}
        className="pointer-events-auto absolute -top-2.5 left-1/2 -translate-x-1/2 w-3.5 h-3.5 bg-red-500 border-2 border-white rounded-full cursor-ew-resize shadow-md hover:scale-125 transition-transform"
      />

      {/* Floating Time Tag on Knob */}
      <div className="absolute -top-6 left-1/2 -translate-x-1/2 bg-zinc-950 border border-zinc-800 text-white font-mono text-[9px] px-1.5 py-0.5 rounded shadow whitespace-nowrap">
        {formatTime(currentTimeMs, false)}
      </div>
    </div>
  );
};
