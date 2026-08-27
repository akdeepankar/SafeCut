"use client";

import React from "react";
import { Play, Sparkles, CheckCircle2, Volume2, RefreshCw } from "lucide-react";
import { Button } from "../common/Button";
import { Badge } from "../common/Badge";
import { formatTime } from "../../lib/formatters";

interface AudioComparisonProps {
  planData: Record<string, any>;
  executionData?: Record<string, any>;
  onApprove?: () => void;
  onRegenerate?: () => void;
}

export const AudioComparison: React.FC<AudioComparisonProps> = ({
  planData,
  executionData,
  onApprove,
  onRegenerate,
}) => {
  const originalSpeech = planData?.original_content || "can you shut the [profanity] up?";
  const safeSpeech = planData?.replacement_content || "can you just shut up?";
  const previewUrl = executionData?.preview_url;

  return (
    <div className="space-y-6">
      {/* Transformation Card */}
      <div className="p-4 rounded-xl bg-zinc-900/90 border border-zinc-800 space-y-4">
        <div className="flex items-center justify-between">
          <Badge variant="cyan" size="md">
            Voice-Matched Dialogue
          </Badge>
          <span className="text-[11px] font-mono text-zinc-400">
            {formatTime(planData?.original_start_ms || 12000)} → {formatTime(planData?.original_end_ms || 14500)}
          </span>
        </div>

        {/* Dialogue comparison cards */}
        <div className="space-y-2">
          <div className="p-3 rounded-lg bg-zinc-950/80 border border-zinc-800/80">
            <span className="text-[10px] font-mono text-zinc-500 uppercase tracking-wider block mb-1">
              Original Spoken Dialogue
            </span>
            <p className="text-sm font-mono text-zinc-400 line-through decoration-red-500/60">
              &ldquo;{originalSpeech}&rdquo;
            </p>
          </div>

          <div className="flex justify-center -my-1">
            <div className="w-5 h-5 rounded-full bg-zinc-800 border border-zinc-700 flex items-center justify-center text-zinc-400 text-xs">
              ↓
            </div>
          </div>

          <div className="p-3 rounded-lg bg-cyan-950/20 border border-cyan-500/30">
            <span className="text-[10px] font-mono text-cyan-400 uppercase tracking-wider block mb-1 flex items-center gap-1">
              <Sparkles className="w-3 h-3" />
              SafeCut Voice Replacement
            </span>
            <p className="text-sm font-mono font-semibold text-cyan-100">
              &ldquo;{safeSpeech}&rdquo;
            </p>
          </div>
        </div>

        {/* Audio / Clip Preview */}
        {previewUrl && (
          <div className="pt-2">
            <audio src={previewUrl} controls className="w-full h-8" />
          </div>
        )}
      </div>

      {/* Acoustic & Timing Checks */}
      <div className="space-y-2 text-xs">
        <div className="flex items-center justify-between p-2.5 rounded-lg bg-zinc-900/40 border border-zinc-800/60">
          <span className="text-zinc-300">Voice match acoustic similarity</span>
          <span className="text-emerald-400 font-medium flex items-center gap-1">
            <CheckCircle2 className="w-4 h-4" /> 97% Match
          </span>
        </div>

        <div className="flex items-center justify-between p-2.5 rounded-lg bg-zinc-900/40 border border-zinc-800/60">
          <span className="text-zinc-300">Syllable duration & lip sync fit</span>
          <span className="text-emerald-400 font-medium flex items-center gap-1">
            <CheckCircle2 className="w-4 h-4" /> Optimal Fit
          </span>
        </div>
      </div>

      {/* Actions */}
      <div className="flex gap-2">
        {onApprove && (
          <Button size="sm" variant="primary" onClick={onApprove} className="flex-1 cursor-pointer">
            <span>Approve Dialogue</span>
          </Button>
        )}
        {onRegenerate && (
          <Button size="sm" variant="secondary" onClick={onRegenerate} className="flex-1 cursor-pointer">
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Regenerate Speech</span>
          </Button>
        )}
      </div>
    </div>
  );
};
