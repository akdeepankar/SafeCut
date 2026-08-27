"use client";

import React from "react";
import { TimelineItem } from "../../types/job";
import { SEMANTIC_COLORS } from "../../lib/constants";
import { formatTime, formatCategory } from "../../lib/formatters";
import { cn } from "../../lib/utils";

import { useJob } from "../../context/JobContext";

interface TimelineRegionProps {
  item: TimelineItem;
  videoDurationMs: number;
  isSelected: boolean;
  onSelect: (item: TimelineItem) => void;
}

export const TimelineRegion: React.FC<TimelineRegionProps> = ({
  item,
  videoDurationMs,
  isSelected,
  onSelect,
}) => {
  const { openReview } = useJob();
  const duration = Math.max(videoDurationMs, 1000);
  const leftPercent = Math.max(0, Math.min(100, (item.start_ms / duration) * 100));
  const rawWidthPercent = ((item.end_ms - item.start_ms) / duration) * 100;
  // Ensure a minimum clickable width
  const widthPercent = Math.max(1.2, Math.min(100 - leftPercent, rawWidthPercent));

  const isReviewRequired =
    item.status === "HUMAN_REVIEW" ||
    item.type === "REVIEW_REQUIRED" ||
    Boolean(item.details?.review_item);

  // Determine semantic color style
  const getSemanticStyle = () => {
    if (item.type === "MANUAL_DETECTION") {
      return SEMANTIC_COLORS.MANUAL;
    }
    if (isReviewRequired) {
      return SEMANTIC_COLORS.HUMAN_REVIEW;
    }
    if (item.status === "COMPLETED" || item.status === "APPROVED") {
      return SEMANTIC_COLORS.COMPLETED;
    }
    if (item.action === "ADAPT" || item.type === "ADAPTATION") {
      return SEMANTIC_COLORS.ADAPT;
    }
    if (item.action === "FLAG") {
      return SEMANTIC_COLORS.FLAG;
    }
    return SEMANTIC_COLORS.NEUTRAL;
  };

  const style = getSemanticStyle();

  const isRefined = item.refined || Boolean(item.original_start_ms !== undefined && (item.original_start_ms !== item.start_ms || item.original_end_ms !== item.end_ms));

  return (
    <div
      onClick={(e) => {
        e.stopPropagation();
        onSelect(item);
      }}
      style={{
        left: `${leftPercent}%`,
        width: `${widthPercent}%`,
      }}
      className={cn(
        "absolute top-1 bottom-1 rounded-md cursor-pointer transition-all duration-500 ease-out group border flex items-center justify-between px-1 overflow-hidden",
        style.bg,
        style.border,
        isSelected
          ? "ring-2 ring-white ring-offset-1 ring-offset-zinc-950 z-30 shadow-lg scale-y-105"
          : "hover:brightness-125 z-10"
      )}
    >
      {/* Label inside region */}
      <span className={cn("text-[10px] font-semibold truncate leading-none flex items-center gap-1", style.text)}>
        {item.label || item.category || "Moment"}
        {isRefined && <span className="text-[8px] opacity-75 font-mono">⚡</span>}
      </span>

      {/* Direct Review Button inside region for review items */}
      {isReviewRequired && (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            openReview(item);
          }}
          className="hidden group-hover:flex items-center px-1 py-0.5 rounded bg-purple-600 hover:bg-purple-500 text-[9px] font-bold text-white shadow ml-1 z-40 cursor-pointer"
          title="Open Review Mode"
        >
          Review
        </button>
      )}

      {/* Hover Tooltip */}
      <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 hidden group-hover:flex flex-col items-center pointer-events-none z-50">
        <div className="bg-zinc-950 border border-zinc-800 text-white text-[11px] px-2.5 py-1.5 rounded-lg shadow-2xl whitespace-nowrap">
          <div className="font-semibold text-zinc-100 flex items-center gap-1.5">
            <span className={cn("w-2 h-2 rounded-full", style.indicator)} />
            <span>{formatCategory(item.category)}</span>
            {item.severity && <span className="text-[9px] uppercase text-zinc-400">({item.severity})</span>}
            {isReviewRequired && <span className="text-[9px] font-bold text-purple-400 uppercase">• Review Needed</span>}
            {isRefined && <span className="text-[9px] font-semibold text-emerald-400 uppercase">• Refined</span>}
          </div>
          <div className="text-[10px] font-mono text-zinc-300 mt-0.5">
            {formatTime(item.start_ms, true)} → {formatTime(item.end_ms, true)}
          </div>
          {isRefined && item.original_start_ms !== undefined && item.original_end_ms !== undefined && (
            <div className="text-[9px] font-mono text-zinc-500">
              Broad candidate: {formatTime(item.original_start_ms, true)} → {formatTime(item.original_end_ms, true)}
            </div>
          )}
          {item.adaptation_start_ms !== undefined && item.adaptation_end_ms !== undefined && (
            <div className="text-[9px] font-mono text-indigo-400">
              Generation window: {formatTime(item.adaptation_start_ms, true)} → {formatTime(item.adaptation_end_ms, true)}
            </div>
          )}
          {item.description && (
            <div className="text-[10px] text-zinc-300 max-w-xs truncate mt-0.5">
              {item.description}
            </div>
          )}
        </div>
        <div className="w-2 h-2 bg-zinc-950 border-r border-b border-zinc-800 rotate-45 -mt-1" />
      </div>
    </div>
  );
};
