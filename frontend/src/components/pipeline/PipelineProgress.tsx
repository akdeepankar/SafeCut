"use client";

import React, { useState } from "react";
import { useJob } from "../../context/JobContext";
import { STAGE_DISPLAY_NAMES, STAGE_DESCRIPTIONS } from "../../lib/constants";
import { PipelineStage, StageStatus } from "../../types/job";
import { CheckCircle2, Circle, Loader2, AlertCircle, ChevronDown, ChevronUp } from "lucide-react";
import { cn } from "../../lib/utils";

const ORDERED_STAGES: PipelineStage[] = [
  "IMPORT",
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

export const PipelineProgress: React.FC = () => {
  const { job, stages, isStalled, refreshSnapshot } = useJob();
  const [isExpanded, setIsExpanded] = useState(false);

  const overallProgress = job?.progress_percent || 0;
  const currentStage = job?.current_stage || "IMPORT";

  const getStageStatus = (stageName: PipelineStage): StageStatus => {
    const found = stages.find((s) => s.stage === stageName);
    if (found) return found.status;
    return "PENDING";
  };

  return (
    <div className="bg-zinc-950 border-b border-zinc-800">
      {/* Compact Progress Header */}
      <div className="px-4 py-2.5 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-zinc-200">
            {job?.status === "RUNNING" || job?.status === "INITIALIZING" ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-red-500" />
            ) : job?.status === "COMPLETED" ? (
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
            ) : (
              <Circle className="w-3.5 h-3.5 text-amber-500" />
            )}
            <span>
              {job?.status === "COMPLETED"
                ? job?.no_changes_required || job?.detections_count === 0
                  ? `Looks good for ${job?.audience_profile_id || "Family"} viewing`
                  : "Adaptation Complete"
                : job?.status === "WAITING_FOR_REVIEW"
                ? "Awaiting Review Decision"
                : job?.status === "FAILED"
                ? `Pipeline Failed - ${STAGE_DISPLAY_NAMES[currentStage] || "Analysis"}`
                : STAGE_DISPLAY_NAMES[currentStage] || "Processing"}
            </span>
          </div>

          {isStalled && (
            <div className="flex items-center gap-1.5 px-2 py-0.5 rounded bg-amber-950/60 border border-amber-800 text-[11px] text-amber-300 font-medium">
              <AlertCircle className="w-3 h-3 text-amber-400" />
              <span>Processing appears stalled</span>
              <button
                type="button"
                onClick={() => refreshSnapshot()}
                className="underline hover:text-white cursor-pointer ml-1"
              >
                Refresh
              </button>
            </div>
          )}

          <span className="text-zinc-600 hidden sm:inline">|</span>

          {/* Progress Bar */}
          <div className="hidden sm:flex items-center gap-2">
            <div className="w-32 h-1.5 bg-zinc-800 rounded-full overflow-hidden">
              <div
                style={{ width: `${overallProgress}%` }}
                className="h-full bg-gradient-to-r from-red-600 to-rose-400 transition-all duration-300"
              />
            </div>
            <span className="font-mono text-xs text-zinc-400 font-semibold">{overallProgress}%</span>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setIsExpanded(!isExpanded)}
          className="text-xs text-zinc-400 hover:text-zinc-200 flex items-center gap-1 cursor-pointer transition"
        >
          <span>{isExpanded ? "Hide Pipeline" : "View Pipeline Stages"}</span>
          {isExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
        </button>
      </div>

      {/* Expanded Stages Grid */}
      {isExpanded && (
        <div className="px-4 py-3 border-t border-zinc-800/80 grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2 bg-zinc-900/30">
          {ORDERED_STAGES.map((st) => {
            const status = getStageStatus(st);
            const isCurrent = currentStage === st && status === "RUNNING";

            return (
              <div
                key={st}
                className={cn(
                  "p-2 rounded-lg border text-xs flex flex-col justify-between transition",
                  status === "COMPLETED"
                    ? "bg-zinc-900/40 border-zinc-800 text-zinc-300"
                    : status === "SKIPPED"
                    ? "bg-zinc-950/40 border-zinc-800/60 text-zinc-500"
                    : isCurrent
                    ? "bg-red-950/30 border-red-500/50 text-white"
                    : "bg-zinc-950/60 border-zinc-900 text-zinc-500"
                )}
              >
                <div className="flex items-center justify-between mb-1">
                  <span className="text-[10px] font-mono uppercase text-zinc-500">
                    {st}
                  </span>
                  {status === "COMPLETED" ? (
                    <CheckCircle2 className="w-3 h-3 text-emerald-500" />
                  ) : status === "SKIPPED" ? (
                    <span className="text-[9px] font-mono uppercase text-zinc-500 px-1 py-0.2 rounded bg-zinc-800/60">
                      Skipped
                    </span>
                  ) : isCurrent ? (
                    <Loader2 className="w-3 h-3 animate-spin text-red-500" />
                  ) : (
                    <Circle className="w-3 h-3 text-zinc-700" />
                  )}
                </div>
                <div className="font-medium text-[11px] truncate">
                  {st === "SOURCE_MEDIA" && status === "COMPLETED"
                    ? "Source Video Ready"
                    : st === "IMPORT" && status === "COMPLETED"
                    ? "Video Imported"
                    : STAGE_DISPLAY_NAMES[st]}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
