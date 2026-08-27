"use client";

import React from "react";
import { TimelineItem } from "../../types/job";
import { formatTime, formatCategory, formatConfidence } from "../../lib/formatters";
import { SEMANTIC_COLORS } from "../../lib/constants";
import { Play, Sparkles, AlertTriangle, ShieldCheck, HelpCircle } from "lucide-react";
import { Button } from "../common/Button";
import { Badge } from "../common/Badge";

interface DetectionInspectorProps {
  item: TimelineItem;
  detail: Record<string, any> | null;
  onPlayMoment: (startMs: number) => void;
  onViewPlan?: () => void;
}

export const DetectionInspector: React.FC<DetectionInspectorProps> = ({
  item,
  detail,
  onPlayMoment,
  onViewPlan,
}) => {
  const category = item.category || detail?.category || "INTIMACY";
  const subtype = item.subtype || detail?.subtype;
  const severity = item.severity || detail?.severity || "HIGH";
  const confidence = detail?.confidence_score || 0.98;
  const description = item.description || detail?.description || detail?.reason;

  const isRefined = item.refined || Boolean(item.original_start_ms !== undefined && (item.original_start_ms !== item.start_ms || item.original_end_ms !== item.end_ms));

  return (
    <div className="space-y-6">
      {/* Category & Status Header */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5">
            <Badge variant="red" size="md">
              {formatCategory(category)}
            </Badge>
            {isRefined && (
              <Badge variant="green" size="sm">
                Refined
              </Badge>
            )}
          </div>
          <span className="font-mono text-xs text-zinc-400">
            {formatTime(item.start_ms, true)} — {formatTime(item.end_ms, true)}
          </span>
        </div>

        <h3 className="text-lg font-bold text-white tracking-tight">
          {subtype ? subtype.replace(/_/g, " ") : formatCategory(category)}
        </h3>

        {/* Refined Interval Breakdown Box */}
        {isRefined && (
          <div className="p-3 rounded-lg bg-emerald-950/30 border border-emerald-500/30 text-xs space-y-1.5">
            <div className="flex items-center justify-between text-emerald-300 font-medium">
              <span>Exact sensitive moment:</span>
              <span className="font-mono font-semibold">
                {formatTime(item.start_ms, true)} – {formatTime(item.end_ms, true)}
              </span>
            </div>
            {item.original_start_ms !== undefined && item.original_end_ms !== undefined && (
              <div className="flex items-center justify-between text-zinc-400">
                <span>Candidate scene:</span>
                <span className="font-mono">
                  {formatTime(item.original_start_ms, true)} – {formatTime(item.original_end_ms, true)}
                </span>
              </div>
            )}
            {item.adaptation_start_ms !== undefined && item.adaptation_end_ms !== undefined && (
              <div className="flex items-center justify-between text-indigo-300">
                <span>Generation window:</span>
                <span className="font-mono">
                  {formatTime(item.adaptation_start_ms, true)} – {formatTime(item.adaptation_end_ms, true)}
                </span>
              </div>
            )}
          </div>
        )}

        {description && (
          <p className="text-sm text-zinc-300 leading-relaxed bg-zinc-900/60 p-3 rounded-lg border border-zinc-800/80">
            {description}
          </p>
        )}
      </div>

      {/* Quick Metrics Grid */}
      <div className="grid grid-cols-2 gap-3 text-xs">
        <div className="p-3 rounded-lg bg-zinc-900/80 border border-zinc-800">
          <span className="text-zinc-500 block mb-1">Recommended Action</span>
          <span className="font-semibold text-red-400 flex items-center gap-1.5">
            <Sparkles className="w-3.5 h-3.5" />
            <span>Adapt Moment</span>
          </span>
        </div>

        <div className="p-3 rounded-lg bg-zinc-900/80 border border-zinc-800">
          <span className="text-zinc-500 block mb-1">AI Confidence</span>
          <span className="font-semibold text-zinc-200">
            {formatConfidence(confidence)}
          </span>
        </div>
      </div>

      {/* Why was this flagged */}
      <div className="space-y-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-zinc-400 uppercase tracking-wider">
          <HelpCircle className="w-3.5 h-3.5 text-zinc-400" />
          <span>Audience Policy Context</span>
        </div>
        <div className="p-3 rounded-lg bg-zinc-900/40 border border-zinc-800 text-xs text-zinc-400 leading-relaxed">
          {detail?.flag_reason ||
            "This scene was detected as containing physical intimacy that exceeds the threshold for your chosen audience profile."}
        </div>
      </div>

      {/* Action Buttons */}
      <div className="pt-2 flex flex-col sm:flex-row gap-2">
        <Button
          size="md"
          variant="secondary"
          onClick={() => onPlayMoment(item.start_ms)}
          className="flex-1 cursor-pointer"
        >
          <Play className="w-4 h-4 fill-current ml-0.5" />
          <span>Play Moment</span>
        </Button>

        {onViewPlan && (
          <Button
            size="md"
            variant="primary"
            onClick={onViewPlan}
            className="flex-1 cursor-pointer"
          >
            <Sparkles className="w-4 h-4" />
            <span>View Safe Alternative</span>
          </Button>
        )}
      </div>
    </div>
  );
};
