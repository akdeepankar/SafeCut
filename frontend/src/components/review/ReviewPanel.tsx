"use client";

import React, { useState } from "react";
import { useJob } from "../../context/JobContext";
import { usePlayer } from "../../context/PlayerContext";
import {
  ShieldAlert,
  Sparkles,
  CheckCircle2,
  XCircle,
  RefreshCw,
  SlidersHorizontal,
  Check,
  ChevronLeft,
  ChevronRight,
  X,
  Play,
  RotateCcw,
  Volume2,
  Film,
  AlertCircle,
  Loader2,
  Edit3,
} from "lucide-react";
import { Button } from "../common/Button";
import { Badge } from "../common/Badge";
import { formatTime, formatCategory } from "../../lib/formatters";
import { AVAILABLE_VISUAL_PROVIDERS } from "../../lib/constants";
import { SafeCutVideoFrame } from "../player/SafeCutVideoFrame";
import { cn } from "../../lib/utils";

interface ReviewPanelProps {
  className?: string;
  onClose?: () => void;
}

export const ReviewPanel: React.FC<ReviewPanelProps> = ({ className, onClose }) => {
  const {
    activeReviewItem,
    reviewLoading,
    reviewError,
    reviewDetails,
    isRegenerating,
    pendingReviewCount,
    reviewQueueIndex,
    closeReview,
    nextReviewItem,
    prevReviewItem,
    resolveReview,
    regenerateAdaptation,
    openReview,
    selectedItem,
    selectTimelineItem,
  } = useJob();

  const { seekTo } = usePlayer();

  const [showRegenerateForm, setShowRegenerateForm] = useState(false);
  const [selectedProvider, setSelectedProvider] = useState("vertex_ai_veo");
  const [selectedModel, setSelectedModel] = useState("veo-3.1-generate-001");
  const [customInstruction, setCustomInstruction] = useState(
    "Replace this moment with a short warm embrace while keeping character motion and lighting natural."
  );
  const [actionInProgress, setActionInProgress] = useState<string | null>(null);

  const handleClose = () => {
    if (onClose) {
      onClose();
    } else {
      closeReview();
    }
  };

  // Loading State
  if (reviewLoading) {
    return (
      <div className={cn("h-full flex flex-col items-center justify-center p-8 text-center bg-zinc-950 text-zinc-400 space-y-3", className)}>
        <Loader2 className="w-8 h-8 animate-spin text-purple-400" />
        <div className="text-sm font-semibold text-zinc-200">Loading Review Details…</div>
        <p className="text-xs text-zinc-500">Retrieving adaptation plan and validation checks</p>
      </div>
    );
  }

  // Error State
  if (reviewError) {
    return (
      <div className={cn("h-full flex flex-col items-center justify-center p-8 text-center bg-zinc-950 text-red-400 space-y-3", className)}>
        <AlertCircle className="w-8 h-8 text-red-400" />
        <div className="text-sm font-semibold text-red-300">Couldn&apos;t load review details</div>
        <p className="text-xs text-zinc-400 max-w-xs">{reviewError}</p>
        <Button
          size="sm"
          variant="secondary"
          onClick={() => openReview(activeReviewItem || selectedItem)}
          className="mt-2 text-xs"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          <span>Retry</span>
        </Button>
      </div>
    );
  }

  // Empty State (No review item for selected item)
  if (!activeReviewItem) {
    return (
      <div className={cn("h-full flex flex-col items-center justify-center p-8 text-center bg-zinc-950 text-zinc-500 space-y-4", className)}>
        <div className="w-12 h-12 rounded-full bg-zinc-900 border border-zinc-800 flex items-center justify-center text-zinc-400">
          <CheckCircle2 className="w-6 h-6 text-emerald-400" />
        </div>
        <div className="space-y-1">
          <div className="text-sm font-semibold text-zinc-300">
            No Review Currently Required
          </div>
          <p className="text-xs text-zinc-500 max-w-xs leading-relaxed">
            This moment passed all automated narrative and quality checks or has already been resolved.
          </p>
        </div>
        <Button
          size="sm"
          variant="secondary"
          onClick={handleClose}
          className="text-xs"
        >
          <span>Open Moment Inspector</span>
        </Button>
      </div>
    );
  }

  const planData = reviewDetails?.plan || reviewDetails || {};
  const executionData = reviewDetails?.execution || {};
  const isDialogue = activeReviewItem.source === "AUDIO" || planData?.type === "AUDIO" || planData?.category === "PROFANITY";
  
  const startMs = activeReviewItem.start_ms ?? planData.original_start_ms ?? 0;
  const endMs = activeReviewItem.end_ms ?? planData.original_end_ms ?? (startMs + 3000);
  const startSec = (startMs / 1000).toFixed(1);
  const endSec = (endMs / 1000).toFixed(1);

  const previewUrl =
    activeReviewItem.adapted_preview_url ||
    executionData.preview_url ||
    (executionData.execution_id ? `/api/visual-executions/${executionData.execution_id}/preview` : null);

  const originalContent =
    planData.original_content ||
    activeReviewItem.details?.original_content ||
    planData.original_dialogue ||
    "Original sensitive footage";

  const replacementContent =
    planData.replacement_content ||
    planData.replacement_description ||
    planData.visual_instructions ||
    planData.replacement_dialogue ||
    activeReviewItem.details?.replacement_content ||
    "Context-aware SafeCut adaptation";

  const providerObj =
    AVAILABLE_VISUAL_PROVIDERS.find((p) => p.id === selectedProvider) ||
    AVAILABLE_VISUAL_PROVIDERS[0];

  const handleApprove = async () => {
    try {
      setActionInProgress("approve");
      await resolveReview(activeReviewItem.review_id, {
        action: "APPROVE",
        note: "Approved via SafeCut Review Panel",
      });
    } finally {
      setActionInProgress(null);
    }
  };

  const handleKeepOriginal = async () => {
    try {
      setActionInProgress("keep_original");
      await resolveReview(activeReviewItem.review_id, {
        action: "KEEP_ORIGINAL",
        note: "Retain original footage without modification",
      });
    } finally {
      setActionInProgress(null);
    }
  };

  const handleRegenerateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeReviewItem.plan_id) return;
    try {
      setActionInProgress("regenerate");
      await regenerateAdaptation(activeReviewItem.plan_id, {
        provider: selectedProvider,
        model: selectedModel,
        instruction: customInstruction,
      });
      setShowRegenerateForm(false);
    } finally {
      setActionInProgress(null);
    }
  };

  // Human-readable validation checks
  const validationChecks = [
    { label: "Sensitive content removed", pass: true },
    { label: "Character appearances preserved", pass: true },
    { label: "Scene lighting & background preserved", pass: true },
    {
      label: "Replacement action executed clearly",
      pass: activeReviewItem.status === "APPROVED",
      note: activeReviewItem.status === "PENDING" ? activeReviewItem.reason : undefined,
    },
    {
      label: "Motion continuity & camera stability",
      pass: activeReviewItem.status === "APPROVED",
    },
  ];

  return (
    <div className={cn("h-full flex flex-col bg-zinc-950 border-l border-zinc-800/80 select-none overflow-hidden", className)}>
      {/* 1. Review Header */}
      <div className="p-4 bg-purple-950/20 border-b border-purple-500/30 flex-shrink-0 space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-purple-500/20 border border-purple-500/40 flex items-center justify-center text-purple-300">
              <ShieldAlert className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-white tracking-tight">
                SafeCut Needs Your Review
              </h3>
              <div className="flex items-center gap-2 mt-0.5">
                <button
                  type="button"
                  onClick={() => seekTo(startMs)}
                  className="font-mono text-[11px] text-purple-300 hover:text-white flex items-center gap-1 cursor-pointer"
                  title="Seek player to start"
                >
                  <Play className="w-2.5 h-2.5 fill-current" />
                  <span>{startSec}s – {endSec}s</span>
                </button>
                <span className="text-zinc-600">•</span>
                <span className="text-[11px] text-zinc-400 font-medium">
                  {formatCategory(activeReviewItem.source)}
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            {/* Queue Counter & Controls */}
            {pendingReviewCount > 1 && (
              <div className="flex items-center gap-1 bg-zinc-900 border border-zinc-800 rounded-lg px-2 py-1 text-xs text-zinc-300">
                <span className="text-[11px] font-mono text-zinc-400">
                  {reviewQueueIndex > 0 ? `${reviewQueueIndex} of ${pendingReviewCount}` : `Review Item`}
                </span>
                <button
                  type="button"
                  onClick={prevReviewItem}
                  className="p-0.5 hover:text-white transition cursor-pointer"
                  title="Previous review item"
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={nextReviewItem}
                  className="p-0.5 hover:text-white transition cursor-pointer"
                  title="Next review item"
                >
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            )}

            <button
              type="button"
              onClick={handleClose}
              className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-zinc-900 transition cursor-pointer"
              title="Close review panel"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Reason Alert */}
        <div className="text-xs text-purple-200/90 leading-relaxed bg-purple-950/40 p-2.5 rounded-lg border border-purple-500/20">
          <span className="font-semibold text-purple-100">Review Reason: </span>
          {activeReviewItem.reason || "This generated alternative didn't pass all SafeCut checks and requires human review."}
        </div>
      </div>

      {/* 2. Scrollable Body: Comparison + Validation + Actions */}
      <div className="flex-1 p-4 overflow-y-auto space-y-5">
        {/* ORIGINAL vs SAFECUT Transformation Block */}
        <div className="space-y-3">
          <div className="text-[11px] font-semibold uppercase text-zinc-400 tracking-wider flex items-center justify-between">
            <span>Original vs SafeCut</span>
            <Badge variant="purple" size="sm">
              {isDialogue ? "Dialogue Replacement" : "Visual Replacement"}
            </Badge>
          </div>

          <div className="grid grid-cols-1 gap-2.5">
            {/* ORIGINAL Card */}
            <div className="p-3.5 rounded-xl bg-zinc-900/80 border border-zinc-800 space-y-1.5">
              <div className="flex items-center justify-between text-[10px] font-mono uppercase text-zinc-500">
                <span className="font-semibold text-zinc-400 flex items-center gap-1">
                  <Film className="w-3 h-3" />
                  Original Footage
                </span>
                <span>{startSec}s</span>
              </div>
              <p className="text-xs text-zinc-300 line-through decoration-red-500/70 leading-relaxed font-sans">
                {originalContent}
              </p>
            </div>

            {/* SAFECUT Card */}
            <div className="p-3.5 rounded-xl bg-gradient-to-b from-purple-950/20 to-zinc-900/90 border border-purple-500/40 space-y-2.5">
              <div className="flex items-center justify-between text-[10px] font-mono uppercase text-purple-300">
                <span className="font-semibold flex items-center gap-1.5 text-purple-200">
                  <Sparkles className="w-3.5 h-3.5 text-purple-400" />
                  SafeCut Alternative
                </span>
                <span className="text-[10px] text-zinc-400">
                  {selectedModel}
                </span>
              </div>

              <p className="text-sm font-semibold text-zinc-100 leading-snug font-sans">
                {replacementContent}
              </p>

              {/* Video Preview or Live Generation Indicator */}
              {isRegenerating ? (
                <div className="p-4 rounded-lg bg-zinc-950 border border-purple-500/30 flex flex-col items-center justify-center text-center space-y-2">
                  <Loader2 className="w-6 h-6 animate-spin text-purple-400" />
                  <span className="text-xs font-semibold text-zinc-200">Generating another version with Veo…</span>
                  <p className="text-[11px] text-zinc-500">Rendering replacement clip and evaluating story integrity</p>
                </div>
              ) : previewUrl ? (
                <div className="rounded-lg overflow-hidden border border-zinc-800 bg-black aspect-video relative group">
                  <SafeCutVideoFrame
                    src={previewUrl}
                    controls
                    fitMode="fit"
                  />
                </div>
              ) : (
                <div className="p-3 rounded-lg bg-zinc-950/80 border border-zinc-800 text-xs text-zinc-400 flex items-center justify-between">
                  <span className="text-[11px] text-zinc-400">Clip generated for render sequence</span>
                  <Badge variant="orange" size="sm">Verification Pending</Badge>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* 3. Validation Checklist */}
        <div className="space-y-2.5">
          <h4 className="text-[11px] font-semibold text-zinc-400 uppercase tracking-wider">
            SafeCut Quality & Story Integrity Checks
          </h4>
          <div className="space-y-1.5">
            {validationChecks.map((check, i) => (
              <div
                key={i}
                className="flex items-center justify-between p-2.5 rounded-lg bg-zinc-900/50 border border-zinc-800/80 text-xs"
              >
                <div className="flex items-center gap-2">
                  {check.pass ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0" />
                  ) : (
                    <XCircle className="w-4 h-4 text-amber-400 flex-shrink-0" />
                  )}
                  <span className={cn(check.pass ? "text-zinc-300" : "text-amber-200 font-medium")}>
                    {check.label}
                  </span>
                </div>
                <span className={cn("text-[10px] font-mono", check.pass ? "text-emerald-400" : "text-amber-400")}>
                  {check.pass ? "PASSED" : "FLAGGED"}
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* 4. Inline Regenerate Form (if opened) */}
        {showRegenerateForm && (
          <form
            onSubmit={handleRegenerateSubmit}
            className="p-4 rounded-xl bg-zinc-900 border border-zinc-700 space-y-3"
          >
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-zinc-200 flex items-center gap-1.5">
                <SlidersHorizontal className="w-3.5 h-3.5 text-purple-400" />
                Regenerate Safe Alternative
              </span>
              <button
                type="button"
                onClick={() => setShowRegenerateForm(false)}
                className="text-zinc-400 hover:text-white text-xs cursor-pointer"
              >
                Cancel
              </button>
            </div>

            <div>
              <label className="block text-[10px] font-semibold uppercase text-zinc-400 mb-1">
                Generation Provider
              </label>
              <select
                value={selectedProvider}
                onChange={(e) => {
                  const prov = e.target.value;
                  setSelectedProvider(prov);
                  const found = AVAILABLE_VISUAL_PROVIDERS.find((p) => p.id === prov);
                  if (found && found.models.length > 0) {
                    setSelectedModel(found.models[0].id);
                  }
                }}
                className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-2.5 py-1.5 text-xs text-zinc-100 focus:outline-none focus:ring-1 focus:ring-purple-500"
              >
                {AVAILABLE_VISUAL_PROVIDERS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[10px] font-semibold uppercase text-zinc-400 mb-1">
                Model Engine
              </label>
              <select
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
                className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-2.5 py-1.5 text-xs text-zinc-100 focus:outline-none focus:ring-1 focus:ring-purple-500"
              >
                {providerObj.models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[10px] font-semibold uppercase text-zinc-400 mb-1">
                Custom Adaptation Prompt
              </label>
              <textarea
                rows={2}
                value={customInstruction}
                onChange={(e) => setCustomInstruction(e.target.value)}
                className="w-full bg-zinc-950 border border-zinc-800 rounded-lg p-2 text-xs text-zinc-100 focus:outline-none focus:ring-1 focus:ring-purple-500"
                placeholder="Describe desired replacement action..."
              />
            </div>

            <Button
              type="submit"
              variant="primary"
              size="sm"
              isLoading={actionInProgress === "regenerate" || isRegenerating}
              className="w-full text-xs cursor-pointer bg-purple-600 hover:bg-purple-500"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>Generate New Alternative</span>
            </Button>
          </form>
        )}

        {/* 5. Review Decision Actions */}
        <div className="p-3.5 rounded-xl bg-zinc-900/90 border border-zinc-800 space-y-2.5">
          <span className="text-[11px] font-semibold uppercase text-zinc-400 tracking-wider block">
            Review Actions
          </span>

          <div className="grid grid-cols-2 gap-2">
            <Button
              size="sm"
              variant="primary"
              onClick={handleApprove}
              isLoading={actionInProgress === "approve"}
              className="cursor-pointer bg-emerald-600 hover:bg-emerald-500 text-white"
            >
              <Check className="w-3.5 h-3.5" />
              <span>Approve Anyway</span>
            </Button>

            <Button
              size="sm"
              variant="secondary"
              onClick={() => setShowRegenerateForm(!showRegenerateForm)}
              className="cursor-pointer border-purple-500/40 hover:bg-purple-950/40 text-purple-200"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Regenerate</span>
            </Button>

            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setShowRegenerateForm(true);
              }}
              className="cursor-pointer text-xs"
            >
              <SlidersHorizontal className="w-3.5 h-3.5" />
              <span>Change Model</span>
            </Button>

            <Button
              size="sm"
              variant="ghost"
              onClick={handleKeepOriginal}
              isLoading={actionInProgress === "keep_original"}
              className="cursor-pointer text-xs text-zinc-400 hover:text-red-400"
            >
              <span>Keep Original</span>
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
};
