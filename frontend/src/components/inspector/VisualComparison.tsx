"use client";

import React, { useState, useEffect } from "react";
import { Play, Sparkles, CheckCircle, XCircle, RefreshCw, SlidersHorizontal, Check, ShieldAlert, Video, Trash2, Clock, Scissors, Info, Layers } from "lucide-react";
import { Button } from "../common/Button";
import { Badge } from "../common/Badge";
import { formatTime } from "../../lib/formatters";
import { SafeCutVideoFrame } from "../player/SafeCutVideoFrame";
import { useJob } from "../../context/JobContext";
import { api } from "../../lib/api";

interface VisualComparisonProps {
  planData: Record<string, any>;
  executionData?: Record<string, any>;
  onApprove?: () => void;
  onRegenerate?: () => void;
  onKeepOriginal?: () => void;
  onChangeModel?: () => void;
}

export const VisualComparison: React.FC<VisualComparisonProps> = ({
  planData,
  executionData,
  onApprove,
  onRegenerate,
  onKeepOriginal,
  onChangeModel,
}) => {
  const { job, regenerateAdaptation } = useJob();
  const planId = planData?.plan_id;

  // Local state for versions, loading, and editing
  const [versions, setVersions] = useState<any[]>([]);
  const [selectedVersion, setSelectedVersion] = useState<any | null>(null);
  const [isLoadingVersions, setIsLoadingVersions] = useState(false);
  const [isUpdating, setIsUpdating] = useState(false);
  const [updateError, setUpdateError] = useState<string | null>(null);

  // Advanced re-editing parameters
  const [instruction, setInstruction] = useState(executionData?.generation_prompt || planData?.visual_instructions || "");
  const [provider, setProvider] = useState(executionData?.provider || "vertex_ai_veo");
  const [model, setModel] = useState(executionData?.model || "veo-3.1-generate-001");
  const [durationSec, setDurationSec] = useState<number>(4);
  const [keepOriginalTiming, setKeepOriginalTiming] = useState<boolean>(
    executionData?.keep_original_timing !== undefined ? executionData.keep_original_timing : true
  );

  // Trimming parameters (in milliseconds)
  const [trimStartMs, setTrimStartMs] = useState<number>(executionData?.trim_start_ms || 0);
  const [trimEndMs, setTrimEndMs] = useState<number>(executionData?.trim_end_ms || 4000);
  const [selectedInsertDurationMs, setSelectedInsertDurationMs] = useState<number>(
    executionData?.selected_insert_duration_ms || 4000
  );

  // Load execution versions for this plan
  const loadVersions = async () => {
    if (!planId) return;
    try {
      setIsLoadingVersions(true);
      const res = await api.listVisualExecutionsForPlan(planId);
      setVersions(res || []);
      
      // Select the active execution or fallback to the latest
      const active = res.find((v: any) => v.is_active) || res[0];
      if (active) {
        setSelectedVersion(active);
        // Sync values
        setInstruction(active.generation_prompt || "");
        setProvider(active.provider || "vertex_ai_veo");
        setModel(active.model || "veo-3.1-generate-001");
        setKeepOriginalTiming(active.keep_original_timing !== undefined ? active.keep_original_timing : true);
        setTrimStartMs(active.trim_start_ms || 0);
        setTrimEndMs(active.trim_end_ms || (active.provider_generated_duration_ms || 4000));
        setSelectedInsertDurationMs(active.selected_insert_duration_ms || (active.provider_generated_duration_ms || 4000));
        setDurationSec(Math.round((active.provider_requested_duration_ms || 4000) / 1000));
      }
    } catch (e) {
      console.error("Error loading execution versions:", e);
    } finally {
      setIsLoadingVersions(false);
    }
  };

  useEffect(() => {
    loadVersions();
  }, [planId, executionData?.execution_id]);

  const originalContent = planData?.original_content || "Sensitive interaction";
  const replacementContent = selectedVersion?.generation_prompt || planData?.replacement_content || planData?.replacement_description || "Safe representation";
  const previewUrl = selectedVersion?.preview_url || (selectedVersion?.execution_id ? `/api/visual-executions/${selectedVersion.execution_id}/preview` : null);
  
  // Dual timeline variables to display
  const timelineItem = (job as any)?.timeline?.items?.find((it: any) => it.id === planId) || planData;
  const isMappingAvailable = timelineItem?.safe_cut_start_ms !== undefined;
  
  const sourceStart = timelineItem?.source_start_ms ?? timelineItem?.original_start_ms ?? 28700;
  const sourceEnd = timelineItem?.source_end_ms ?? timelineItem?.original_end_ms ?? 30400;
  const sourceDuration = timelineItem?.source_duration_ms ?? (sourceEnd - sourceStart);
  
  const safeCutStart = timelineItem?.safe_cut_start_ms ?? sourceStart;
  const safeCutEnd = timelineItem?.safe_cut_end_ms ?? sourceEnd;
  const insertDuration = timelineItem?.insert_duration_ms ?? sourceDuration;
  const rippleDelta = timelineItem?.timeline_delta_ms ?? 0;

  // Post-completion re-edit handlers
  const handleActivateVersion = async (vId: string) => {
    if (!planId) return;
    try {
      setIsUpdating(true);
      setUpdateError(null);
      await regenerateAdaptation(planId, {
        provider: selectedVersion?.provider,
        model: selectedVersion?.model,
        instruction: selectedVersion?.generation_prompt,
        duration_sec: Math.round((selectedVersion?.provider_requested_duration_ms || 4000) / 1000),
        trim_start_ms: trimStartMs,
        trim_end_ms: trimEndMs,
        selected_insert_duration_ms: selectedInsertDurationMs,
        keep_original_timing: keepOriginalTiming,
        approve_and_activate: true,
      });
      await loadVersions();
    } catch (e: any) {
      setUpdateError(e.message || "Failed to approve version");
    } finally {
      setIsUpdating(false);
    }
  };

  const handleApplyTrim = async () => {
    if (!planId || !selectedVersion) return;
    try {
      setIsUpdating(true);
      setUpdateError(null);
      await regenerateAdaptation(planId, {
        provider: selectedVersion.provider,
        model: selectedVersion.model,
        instruction: selectedVersion.generation_prompt,
        duration_sec: durationSec,
        trim_start_ms: trimStartMs,
        trim_end_ms: trimEndMs,
        selected_insert_duration_ms: keepOriginalTiming ? sourceDuration : selectedInsertDurationMs,
        keep_original_timing: keepOriginalTiming,
        approve_and_activate: true,
      });
      await loadVersions();
    } catch (e: any) {
      setUpdateError(e.message || "Failed to apply trimming configuration");
    } finally {
      setIsUpdating(false);
    }
  };

  const handleCreateNewDraft = async () => {
    if (!planId) return;
    try {
      setIsUpdating(true);
      setUpdateError(null);
      await regenerateAdaptation(planId, {
        provider,
        model,
        instruction,
        duration_sec: durationSec,
        trim_start_ms: trimStartMs,
        trim_end_ms: trimEndMs,
        selected_insert_duration_ms: keepOriginalTiming ? sourceDuration : selectedInsertDurationMs,
        keep_original_timing: keepOriginalTiming,
        approve_and_activate: false, // Save as draft version first
      });
      await loadVersions();
    } catch (e: any) {
      setUpdateError(e.message || "Failed to create new draft version");
    } finally {
      setIsUpdating(false);
    }
  };

  const handleRestoreOriginal = async () => {
    if (!planId) return;
    try {
      setIsUpdating(true);
      setUpdateError(null);
      await regenerateAdaptation(planId, {
        restore_original: true,
      });
      await loadVersions();
    } catch (e: any) {
      setUpdateError(e.message || "Failed to restore original footage");
    } finally {
      setIsUpdating(false);
    }
  };

  // Safe suggestion calculation for auto-trimming
  const handleSuggestAutoTrim = () => {
    // Quality scoring simulation suggests trimming to remove transition handles
    const generatedLength = (selectedVersion?.provider_generated_duration_ms || 4000);
    const suggestedStart = Math.min(500, generatedLength * 0.1);
    const suggestedEnd = Math.max(generatedLength - 500, generatedLength * 0.9);
    setTrimStartMs(Math.round(suggestedStart));
    setTrimEndMs(Math.round(suggestedEnd));
    setSelectedInsertDurationMs(Math.round(suggestedEnd - suggestedStart));
  };

  return (
    <div className="space-y-6">
      {/* Dynamic Offsets Information Card */}
      <div className="p-4 rounded-xl bg-zinc-900/90 border border-zinc-800 space-y-3">
        <div className="flex items-center justify-between">
          <Badge variant="purple" size="md">
            Dual Timeline Coordinates
          </Badge>
          <span className="text-[11px] font-mono text-emerald-400">
            {isMappingAvailable ? "Synchronized Map" : "Direct Map"}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-3 text-xs pt-1">
          <div className="space-y-1 p-2.5 rounded-lg bg-zinc-950/80 border border-zinc-800/60">
            <span className="text-zinc-500 font-mono text-[10px] uppercase block">Source Footage</span>
            <div className="font-semibold text-zinc-300">
              {formatTime(sourceStart)} – {formatTime(sourceEnd)}
            </div>
            <div className="text-[10px] text-zinc-500 font-mono">
              Duration: {(sourceDuration / 1000).toFixed(2)}s
            </div>
          </div>

          <div className="space-y-1 p-2.5 rounded-lg bg-red-950/10 border border-red-500/20">
            <span className="text-red-400 font-mono text-[10px] uppercase block">SafeCut Timeline</span>
            <div className="font-semibold text-red-300">
              {formatTime(safeCutStart)} – {formatTime(safeCutEnd)}
            </div>
            <div className="text-[10px] text-zinc-500 font-mono flex items-center justify-between">
              <span>Duration: {(insertDuration / 1000).toFixed(2)}s</span>
              {rippleDelta !== 0 && (
                <span className={rippleDelta > 0 ? "text-amber-400" : "text-emerald-400"}>
                  {rippleDelta > 0 ? `+${(rippleDelta / 1000).toFixed(1)}s` : `${(rippleDelta / 1000).toFixed(1)}s`}
                </span>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Version Management (Drafts vs Active) */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h4 className="text-xs font-semibold text-zinc-400 uppercase tracking-wider flex items-center gap-1">
            <Layers className="w-3.5 h-3.5 text-purple-400" />
            <span>Generation Versions ({versions.length})</span>
          </h4>
          <span className="text-[10px] text-zinc-500">Post-Completion Interactive</span>
        </div>

        <div className="flex gap-2 overflow-x-auto pb-1 max-w-full">
          {versions.map((v, i) => (
            <button
              key={v.execution_id}
              type="button"
              onClick={() => {
                setSelectedVersion(v);
                setInstruction(v.generation_prompt || "");
                setKeepOriginalTiming(v.keep_original_timing !== undefined ? v.keep_original_timing : true);
                setTrimStartMs(v.trim_start_ms || 0);
                setTrimEndMs(v.trim_end_ms || (v.provider_generated_duration_ms || 4000));
                setSelectedInsertDurationMs(v.selected_insert_duration_ms || (v.provider_generated_duration_ms || 4000));
              }}
              className={`flex-shrink-0 px-3 py-2 rounded-lg border text-left text-xs transition min-w-[110px] cursor-pointer ${
                selectedVersion?.execution_id === v.execution_id
                  ? "bg-red-500/10 border-red-500/50 text-red-200"
                  : "bg-zinc-900/60 border-zinc-800 text-zinc-400 hover:text-zinc-200"
              }`}
            >
              <div className="font-semibold flex items-center justify-between">
                <span>Version {versions.length - i}</span>
                {v.is_active && (
                  <span className="w-2 h-2 rounded-full bg-emerald-500" title="Active in final video" />
                )}
              </div>
              <span className="text-[10px] opacity-75 font-mono">
                {v.is_active ? "Active Render" : "Draft Option"}
              </span>
            </button>
          ))}
        </div>

        {selectedVersion && (
          <div className="p-3.5 rounded-xl border border-zinc-800 bg-zinc-900/30 space-y-4">
            {/* Side-by-side or Preview video player */}
            {previewUrl ? (
              <div className="rounded-lg overflow-hidden border border-zinc-800 bg-black aspect-video relative">
                <SafeCutVideoFrame src={previewUrl} controls fitMode="fit" />
              </div>
            ) : (
              <div className="h-28 flex items-center justify-center rounded-lg border border-zinc-800 bg-black text-xs text-zinc-500 font-mono">
                No video preview available
              </div>
            )}

            <div className="space-y-1">
              <div className="text-[10px] text-zinc-500 font-mono uppercase tracking-wider">
                Current Replacement Action
              </div>
              <p className="text-xs text-zinc-200 font-semibold italic bg-zinc-950/60 p-2 rounded border border-zinc-800/50">
                "{replacementContent}"
              </p>
            </div>

            {/* Version control actions */}
            <div className="flex gap-2">
              {!selectedVersion.is_active ? (
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => handleActivateVersion(selectedVersion.execution_id)}
                  disabled={isUpdating}
                  className="flex-1 cursor-pointer bg-emerald-600 hover:bg-emerald-500"
                >
                  <Check className="w-3.5 h-3.5" />
                  <span>Activate & Rerender</span>
                </Button>
              ) : (
                <div className="flex-1 flex items-center gap-1.5 justify-center py-1.5 px-3 rounded bg-emerald-950/30 border border-emerald-500/20 text-emerald-400 text-xs font-semibold">
                  <CheckCircle className="w-4 h-4" />
                  <span>Currently Spliced & Active</span>
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Non-Destructive Trimming & Ripple Panel */}
      <div className="p-4 rounded-xl bg-zinc-900/90 border border-zinc-800 space-y-4">
        <h4 className="text-xs font-semibold text-zinc-400 uppercase tracking-wider flex items-center gap-1.5">
          <Scissors className="w-3.5 h-3.5 text-zinc-400" />
          <span>Non-Destructive Trimming & Ripple</span>
        </h4>

        {/* Timing Modes Toggle */}
        <div className="flex items-center justify-between p-2.5 rounded-lg bg-zinc-950 border border-zinc-800">
          <div className="space-y-0.5">
            <span className="text-xs font-semibold text-zinc-200">Keep original timing safety lock</span>
            <p className="text-[10px] text-zinc-500">Forces replacement duration to match original interval exactly</p>
          </div>
          <input
            type="checkbox"
            checked={keepOriginalTiming}
            onChange={(e) => {
              const checked = e.target.checked;
              setKeepOriginalTiming(checked);
              if (checked) {
                setSelectedInsertDurationMs(sourceDuration);
              }
            }}
            className="w-4 h-4 text-red-500 border-zinc-700 bg-zinc-900 rounded focus:ring-0 cursor-pointer"
          />
        </div>

        {/* Trimming segment configuration inputs */}
        <div className="space-y-3 pt-1">
          <div className="grid grid-cols-2 gap-2 text-xs">
            <div>
              <label className="block text-zinc-500 text-[10px] uppercase mb-1">Trim Start (ms)</label>
              <input
                type="number"
                value={trimStartMs}
                onChange={(e) => setTrimStartMs(Number(e.target.value))}
                className="w-full bg-zinc-950 border border-zinc-800 rounded px-2.5 py-1.5 font-mono text-zinc-200"
              />
            </div>
            <div>
              <label className="block text-zinc-500 text-[10px] uppercase mb-1">Trim End (ms)</label>
              <input
                type="number"
                value={trimEndMs}
                onChange={(e) => setTrimEndMs(Number(e.target.value))}
                className="w-full bg-zinc-950 border border-zinc-800 rounded px-2.5 py-1.5 font-mono text-zinc-200"
              />
            </div>
          </div>

          {!keepOriginalTiming && (
            <div>
              <label className="block text-zinc-500 text-[10px] uppercase mb-1">Selected Insert Duration (ms)</label>
              <input
                type="number"
                value={selectedInsertDurationMs}
                onChange={(e) => setSelectedInsertDurationMs(Number(e.target.value))}
                className="w-full bg-zinc-950 border border-zinc-800 rounded px-2.5 py-1.5 font-mono text-zinc-200"
              />
            </div>
          )}

          <div className="flex gap-2 pt-1 text-xs">
            <Button
              size="sm"
              variant="outline"
              type="button"
              onClick={handleSuggestAutoTrim}
              className="flex-1 cursor-pointer text-zinc-300"
            >
              <Sparkles className="w-3.5 h-3.5 text-amber-400 mr-1" />
              <span>Auto Segment Suggestion</span>
            </Button>

            <Button
              size="sm"
              variant="secondary"
              type="button"
              onClick={handleApplyTrim}
              disabled={isUpdating}
              className="flex-1 cursor-pointer bg-zinc-800 hover:bg-zinc-700 text-white"
            >
              <span>Apply Trim Segment</span>
            </Button>
          </div>
        </div>
      </div>

      {/* Advanced Re-Generation Dialog panel */}
      <div className="p-4 rounded-xl bg-zinc-900/90 border border-zinc-800 space-y-4">
        <h4 className="text-xs font-semibold text-zinc-400 uppercase tracking-wider flex items-center gap-1.5">
          <Clock className="w-3.5 h-3.5 text-zinc-400" />
          <span>Deep Re-Generation Settings</span>
        </h4>

        <div className="space-y-3 text-xs">
          <div>
            <label className="block text-zinc-500 text-[10px] uppercase mb-1">Provider Capabilities</label>
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              className="w-full bg-zinc-950 border border-zinc-800 rounded px-2 py-1.5 text-zinc-300 focus:outline-none"
            >
              <option value="vertex_ai_veo">Google Cloud Vertex AI (Veo)</option>
              <option value="synthetic">Synthetic Adaptations Engine</option>
            </select>
          </div>

          <div>
            <label className="block text-zinc-500 text-[10px] uppercase mb-1">Model Engine</label>
            <select
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="w-full bg-zinc-950 border border-zinc-800 rounded px-2 py-1.5 text-zinc-300 focus:outline-none"
            >
              <option value="veo-3.1-generate-001">veo-3.1-generate-001 (Recommended)</option>
              <option value="veo-3.0-prod">veo-3.0-prod</option>
              <option value="veo-2.0-flash">veo-2.0-flash</option>
            </select>
          </div>

          <div>
            <label className="block text-zinc-500 text-[10px] uppercase mb-1">Requested Duration (Seconds)</label>
            <select
              value={durationSec}
              onChange={(e) => setDurationSec(Number(e.target.value))}
              className="w-full bg-zinc-950 border border-zinc-800 rounded px-2 py-1.5 text-zinc-300 focus:outline-none"
            >
              <option value={4}>4s Generation</option>
              <option value={6}>6s Generation</option>
              <option value={8}>8s Generation</option>
            </select>
          </div>

          <div>
            <label className="block text-zinc-500 text-[10px] uppercase mb-1">Dynamic Adaptation Instructions</label>
            <textarea
              rows={3}
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              className="w-full bg-zinc-950 border border-zinc-800 rounded p-2 text-zinc-200 focus:outline-none focus:ring-1 focus:ring-red-500"
              placeholder="Give detailed actions, e.g. Hug warmly and smile..."
            />
          </div>

          <Button
            size="sm"
            variant="primary"
            onClick={handleCreateNewDraft}
            disabled={isUpdating}
            className="w-full cursor-pointer bg-red-600 hover:bg-red-500 text-white"
          >
            <Sparkles className="w-3.5 h-3.5 mr-1" />
            <span>Generate New Alternative Version</span>
          </Button>
        </div>
      </div>

      {/* Restore Original / Disable Option */}
      <div className="flex gap-2">
        <Button
          size="sm"
          variant="outline"
          onClick={handleRestoreOriginal}
          disabled={isUpdating}
          className="flex-1 cursor-pointer border-zinc-800 hover:bg-zinc-900 text-zinc-400 hover:text-red-400"
        >
          <Trash2 className="w-3.5 h-3.5 mr-1" />
          <span>Restore Original Footage</span>
        </Button>
      </div>

      {updateError && (
        <div className="p-2.5 rounded bg-red-950/40 border border-red-500/30 text-xs text-red-300">
          {updateError}
        </div>
      )}
    </div>
  );
};
