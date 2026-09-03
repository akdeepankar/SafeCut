"use client";

import React, { useState } from "react";
import { useJob } from "../../context/JobContext";
import { usePlayer } from "../../context/PlayerContext";
import { DetectionInspector } from "./DetectionInspector";
import { NarrativeInspector } from "./NarrativeInspector";
import { VisualComparison } from "./VisualComparison";
import { AudioComparison } from "./AudioComparison";
import { ModelSelectorModal } from "./ModelSelectorModal";
import { ResearchPolicyInspector } from "./ResearchPolicyInspector";
import { ReviewPanel } from "../review/ReviewPanel";
import { ShieldAlert, BookOpen, Sparkles, Film, Info, AlertTriangle, ArrowRight, ShieldCheck, Globe } from "lucide-react";
import { Button } from "../common/Button";
import { cn } from "../../lib/utils";

export const Inspector: React.FC = () => {
  const {
    job,
    video,
    selectedItem,
    selectedItemDetail,
    marketPolicy,
    resolveReview,
    regenerateAdaptation,
    showModelSelectorModal,
    setShowModelSelectorModal,
    reviewPanelOpen,
    openReview,
    setManualSelectionRange,
    setShowManualModal,
    setShowScanAgainModal,
  } = useJob();
  const { seekTo } = usePlayer();

  const [activeTab, setActiveTab] = useState<"detection" | "narrative" | "adaptation" | "policy">("detection");
  const [showPolicyModalView, setShowPolicyModalView] = useState<boolean>(false);

  // If Review Panel is explicitly opened, render ReviewPanel
  if (reviewPanelOpen) {
    return <ReviewPanel />;
  }

  if (!selectedItem) {
    const isNoChange = Boolean(job?.no_changes_required || (job?.status === "COMPLETED" && job?.detections_count === 0));

    if (showPolicyModalView) {
      return (
        <div className="h-full flex flex-col bg-zinc-950 overflow-hidden">
          <div className="flex items-center justify-between border-b border-zinc-800 bg-zinc-900/60 px-4 py-2.5">
            <div className="flex items-center gap-2">
              <img
                src="https://www.nasdaqprivatemarket.com/wp-content/uploads/2025/09/Parallel_logo.jpg"
                alt="Parallel"
                className="w-4 h-4 rounded-sm object-cover"
              />
              <span className="text-xs font-bold text-white">Market Compliance Policy</span>
            </div>
            <button
              type="button"
              onClick={() => setShowPolicyModalView(false)}
              className="text-xs text-zinc-400 hover:text-white px-2 py-1 rounded bg-zinc-800 hover:bg-zinc-700 cursor-pointer"
            >
              Back to Timeline
            </button>
          </div>
          <div className="flex-1 p-5 overflow-y-auto">
            <ResearchPolicyInspector policy={marketPolicy} />
          </div>
        </div>
      );
    }

    return (
      <div className="h-full flex flex-col items-center justify-center p-8 text-center bg-zinc-950 text-zinc-500 space-y-3 select-none">
        <div className={`w-12 h-12 rounded-full border flex items-center justify-center ${isNoChange ? "bg-emerald-950/40 border-emerald-500/30 text-emerald-400" : "bg-zinc-900 border-zinc-800 text-zinc-400"}`}>
          {isNoChange ? <ShieldCheck className="w-6 h-6" /> : <Film className="w-6 h-6" />}
        </div>
        <div className="text-sm font-semibold text-zinc-300">
          {isNoChange
            ? "No sensitive moments found."
            : "Timeline Moment Inspector"}
        </div>
        <p className="text-xs text-zinc-500 max-w-xs leading-relaxed">
          {isNoChange
            ? `Looks good for ${job?.audience_profile_id || "Family"} viewing. No moments requiring changes were found.`
            : "Click any detected region or adaptation on the timeline to inspect the scene, understand its story context, and preview generated alternatives."}
        </p>

        <div className="pt-2 flex flex-wrap items-center justify-center gap-2">
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setShowPolicyModalView(true)}
            className="text-xs cursor-pointer flex items-center gap-1.5 border-zinc-700 hover:border-zinc-500"
          >
            <img
              src="https://www.nasdaqprivatemarket.com/wp-content/uploads/2025/09/Parallel_logo.jpg"
              alt="Parallel"
              className="w-3.5 h-3.5 rounded-sm object-cover"
            />
            <span>View Parallel Policy</span>
          </Button>

          {isNoChange && (
            <>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  const dur = video?.duration_ms || 30000;
                  setManualSelectionRange({ startMs: 0, endMs: Math.min(dur, 5000) });
                  setShowManualModal(true);
                }}
                className="text-xs cursor-pointer"
              >
                <ShieldCheck className="w-3.5 h-3.5 mr-1 text-zinc-400" />
                <span>Review manually</span>
              </Button>

              <Button
                size="sm"
                variant="primary"
                onClick={() => setShowScanAgainModal(true)}
                className="text-xs cursor-pointer bg-red-600 hover:bg-red-500"
              >
                <Sparkles className="w-3.5 h-3.5 mr-1" />
                <span>Scan Again</span>
              </Button>
            </>
          )}
        </div>
      </div>
    );
  }

  const isReviewNeeded =
    selectedItem.status === "HUMAN_REVIEW" ||
    selectedItem.type === "REVIEW_REQUIRED" ||
    Boolean(selectedItemDetail?.review_item);

  const isDialogue = selectedItem.subtype?.includes("PROFANITY") || selectedItem.category === "PROFANITY";
  const planData = selectedItemDetail?.plan || selectedItemDetail || {};
  const executionData = selectedItemDetail?.execution || {};

  return (
    <div className="h-full flex flex-col bg-zinc-950 overflow-hidden">
      {/* Review Banner if this item needs human review decision */}
      {isReviewNeeded && (
        <div className="bg-purple-950/40 border-b border-purple-500/40 p-3 flex items-center justify-between text-xs text-purple-200 flex-shrink-0">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-purple-400 flex-shrink-0" />
            <span className="font-semibold text-purple-100">SafeCut Review Required</span>
          </div>
          <Button
            size="sm"
            variant="primary"
            onClick={() => openReview(selectedItem)}
            className="text-[11px] h-6 py-0 px-2.5 bg-purple-600 hover:bg-purple-500 text-white cursor-pointer"
          >
            <span>Open Review Mode</span>
            <ArrowRight className="w-3 h-3 ml-1" />
          </Button>
        </div>
      )}

      {/* Inspector Tabs */}
      <div className="flex items-center border-b border-zinc-800 bg-zinc-900/60 px-4 overflow-x-auto">
        <button
          type="button"
          onClick={() => setActiveTab("detection")}
          className={cn(
            "px-3 py-3 text-xs font-semibold border-b-2 transition flex items-center gap-1.5 cursor-pointer flex-shrink-0",
            activeTab === "detection"
              ? "border-red-500 text-white"
              : "border-transparent text-zinc-400 hover:text-zinc-200"
          )}
        >
          <ShieldAlert className="w-3.5 h-3.5" />
          <span>Detection</span>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("narrative")}
          className={cn(
            "px-3 py-3 text-xs font-semibold border-b-2 transition flex items-center gap-1.5 cursor-pointer flex-shrink-0",
            activeTab === "narrative"
              ? "border-indigo-500 text-white"
              : "border-transparent text-zinc-400 hover:text-zinc-200"
          )}
        >
          <BookOpen className="w-3.5 h-3.5" />
          <span>Story Context</span>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("adaptation")}
          className={cn(
            "px-3 py-3 text-xs font-semibold border-b-2 transition flex items-center gap-1.5 cursor-pointer flex-shrink-0",
            activeTab === "adaptation"
              ? "border-emerald-500 text-white"
              : "border-transparent text-zinc-400 hover:text-zinc-200"
          )}
        >
          <Sparkles className="w-3.5 h-3.5" />
          <span>Safe Alternative</span>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("policy")}
          className={cn(
            "px-3 py-3 text-xs font-semibold border-b-2 transition flex items-center gap-1.5 cursor-pointer flex-shrink-0",
            activeTab === "policy"
              ? "border-emerald-500 text-white"
              : "border-transparent text-zinc-400 hover:text-zinc-200"
          )}
        >
          <img
            src="https://www.nasdaqprivatemarket.com/wp-content/uploads/2025/09/Parallel_logo.jpg"
            alt="Parallel"
            className="w-3.5 h-3.5 rounded-sm object-cover"
          />
          <span>Parallel Policy</span>
        </button>
      </div>

      {/* Tab Content Body */}
      <div className="flex-1 p-5 overflow-y-auto">
        {activeTab === "detection" && (
          <DetectionInspector
            item={selectedItem}
            detail={selectedItemDetail}
            onPlayMoment={(ms) => seekTo(ms)}
            onViewPlan={() => setActiveTab("adaptation")}
          />
        )}

        {activeTab === "narrative" && (
          <NarrativeInspector
            narrativeData={selectedItemDetail?.narrative_analysis || selectedItemDetail?.narrative || null}
          />
        )}

        {activeTab === "adaptation" && (
          isDialogue ? (
            <AudioComparison
              planData={planData}
              executionData={executionData}
              onApprove={() => {
                if (selectedItemDetail?.review_item?.review_id) {
                  resolveReview(selectedItemDetail.review_item.review_id, { action: "APPROVE" });
                }
              }}
              onRegenerate={() => setShowModelSelectorModal(true)}
            />
          ) : (
            <VisualComparison
              planData={planData}
              executionData={executionData}
              onApprove={() => {
                if (selectedItemDetail?.review_item?.review_id) {
                  resolveReview(selectedItemDetail.review_item.review_id, { action: "APPROVE", note: "Approved via Inspector" });
                }
              }}
              onRegenerate={() => setShowModelSelectorModal(true)}
              onKeepOriginal={() => {
                if (selectedItemDetail?.review_item?.review_id) {
                  resolveReview(selectedItemDetail.review_item.review_id, { action: "KEEP_ORIGINAL" });
                }
              }}
              onChangeModel={() => setShowModelSelectorModal(true)}
            />
          )
        )}

        {activeTab === "policy" && (
          <ResearchPolicyInspector policy={marketPolicy} />
        )}
      </div>

      {/* Model Selection Modal */}
      <ModelSelectorModal
        isOpen={showModelSelectorModal}
        onClose={() => setShowModelSelectorModal(false)}
        planId={planData?.plan_id}
        onRegenerate={async (params) => {
          if (planData?.plan_id) {
            await regenerateAdaptation(planData.plan_id, params);
          }
        }}
      />
    </div>
  );
};
