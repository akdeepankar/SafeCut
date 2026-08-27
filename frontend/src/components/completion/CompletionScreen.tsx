"use client";

import React from "react";
import { useJob } from "../../context/JobContext";
import { usePlayer } from "../../context/PlayerContext";
import { Sparkles, CheckCircle2, ShieldCheck, Download, Columns2, ArrowLeft } from "lucide-react";
import { Button } from "../common/Button";
import { DownloadButton } from "./DownloadButton";
import Link from "next/link";

export const CompletionScreen: React.FC = () => {
  const {
    job,
    video,
    timeline,
    reviewItems,
    setManualSelectionRange,
    setShowManualModal,
    setShowScanAgainModal,
  } = useJob();
  const { setPlaybackMode } = usePlayer();

  if (job?.status !== "COMPLETED") return null;

  const detectionsCount = job.detections_count ?? job.summary?.detections ?? 0;
  const adaptationsCount = job.adaptations_completed_count ?? job.summary?.adaptations_completed ?? 0;
  const isNoChange = Boolean(job.no_changes_required || (detectionsCount === 0 && adaptationsCount === 0));

  return (
    <div className="p-6 bg-zinc-900/90 border border-zinc-800 rounded-2xl shadow-2xl max-w-2xl mx-auto space-y-6 text-center animate-in zoom-in-95 duration-150">
      {/* Success Badge */}
      <div className="w-14 h-14 rounded-full bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center text-emerald-400 mx-auto">
        {isNoChange ? <ShieldCheck className="w-7 h-7" /> : <Sparkles className="w-7 h-7" />}
      </div>

      <div className="space-y-1">
        <h2 className="text-2xl font-bold text-white tracking-tight">
          {isNoChange
            ? `Looks Good for ${job.audience_profile_id} Viewing`
            : "Your SafeCut Video is Ready"}
        </h2>
        <p className="text-sm text-zinc-400">
          {isNoChange
            ? "No moments requiring adaptation were found. Your original footage is fully suitable."
            : `Adapted for the ${job.audience_profile_id} audience while preserving complete narrative continuity.`}
        </p>
      </div>

      {/* Transformation Highlights */}
      <div className="grid grid-cols-3 gap-3 text-left">
        <div className="p-3.5 rounded-xl bg-zinc-950 border border-zinc-800 space-y-1">
          <span className="text-[10px] uppercase font-mono text-zinc-500">Sensitive Moments</span>
          <div className={`text-xl font-bold ${isNoChange ? "text-emerald-400" : "text-red-400"}`}>
            {detectionsCount} Detected
          </div>
        </div>

        <div className="p-3.5 rounded-xl bg-zinc-950 border border-zinc-800 space-y-1">
          <span className="text-[10px] uppercase font-mono text-zinc-500">Story Alternatives</span>
          <div className="text-xl font-bold text-emerald-400">
            {isNoChange ? "0 Needed" : `${adaptationsCount} Applied`}
          </div>
        </div>

        <div className="p-3.5 rounded-xl bg-zinc-950 border border-zinc-800 space-y-1">
          <span className="text-[10px] uppercase font-mono text-zinc-500">Story Integrity</span>
          <div className="text-xl font-bold text-zinc-200">
            {isNoChange ? "100% Original" : "100% Preserved"}
          </div>
        </div>
      </div>

      {/* Action Buttons */}
      <div className="pt-2 flex flex-col sm:flex-row items-center justify-center gap-3">
        {isNoChange ? (
          <>
            <Button
              size="md"
              variant="secondary"
              onClick={() => {
                const dur = video?.duration_ms || 30000;
                setManualSelectionRange({ startMs: 0, endMs: Math.min(dur, 5000) });
                setShowManualModal(true);
              }}
              className="w-full sm:w-auto cursor-pointer"
            >
              <ShieldCheck className="w-4 h-4 mr-1.5 text-zinc-400" />
              <span>Review Manually</span>
            </Button>

            <Button
              size="md"
              variant="primary"
              onClick={() => setShowScanAgainModal(true)}
              className="w-full sm:w-auto cursor-pointer bg-red-600 hover:bg-red-500"
            >
              <Sparkles className="w-4 h-4 mr-1.5" />
              <span>Scan Again</span>
            </Button>

            <DownloadButton
              renderId={job.final_render_id}
              outputUrl={job.final_output_url}
              className="w-full sm:w-auto cursor-pointer"
            />
          </>
        ) : (
          <>
            <Button
              size="md"
              variant="secondary"
              onClick={() => setPlaybackMode("side_by_side")}
              className="w-full sm:w-auto cursor-pointer"
            >
              <Columns2 className="w-4 h-4" />
              <span>Compare Side-by-Side</span>
            </Button>

            <DownloadButton
              renderId={job.final_render_id}
              outputUrl={job.final_output_url}
              className="w-full sm:w-auto cursor-pointer"
            />
          </>
        )}
      </div>

      <div className="pt-4 border-t border-zinc-800/80">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs text-zinc-400 hover:text-white transition"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Adapt Another Video</span>
        </Link>
      </div>
    </div>
  );
};
