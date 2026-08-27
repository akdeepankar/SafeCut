"use client";

import React, { useState, useEffect } from "react";
import { Modal } from "./Modal";
import { Button } from "./Button";
import { DetectionPrecisionSelector } from "../landing/DetectionPrecisionSelector";
import { DetectionConfig, DetectionPrecision, SafeCutJob } from "../../types/job";
import { Search, Sparkles, RefreshCw, AlertCircle } from "lucide-react";

interface ScanAgainModalProps {
  isOpen: boolean;
  onClose: () => void;
  job: SafeCutJob | null;
  onConfirm: (config: DetectionConfig) => Promise<void>;
}

export const ScanAgainModal: React.FC<ScanAgainModalProps> = ({
  isOpen,
  onClose,
  job,
  onConfirm,
}) => {
  const [detectionConfig, setDetectionConfig] = useState<DetectionConfig>({
    precision: "THOROUGH",
    frame_interval_ms: 250,
    boundary_refinement_interval_ms: 100,
  });
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Compute smart retry suggestion based on prior job configuration
  useEffect(() => {
    if (!isOpen) return;

    const currentConfig = job?.configuration?.detection_config;
    const prevPrecision = currentConfig?.precision || "BALANCED";

    let suggestedPrecision: DetectionPrecision = "THOROUGH";
    let suggestedInterval = 250;

    if (prevPrecision === "FAST") {
      suggestedPrecision = "BALANCED";
      suggestedInterval = 500;
    } else if (prevPrecision === "BALANCED") {
      suggestedPrecision = "THOROUGH";
      suggestedInterval = 250;
    } else if (prevPrecision === "THOROUGH") {
      suggestedPrecision = "CUSTOM";
      suggestedInterval = 100;
    } else if (prevPrecision === "CUSTOM") {
      suggestedPrecision = "CUSTOM";
      suggestedInterval = Math.max(100, Math.floor((currentConfig?.frame_interval_ms || 500) / 2));
    }

    setDetectionConfig({
      precision: suggestedPrecision,
      frame_interval_ms: suggestedInterval,
      boundary_refinement_interval_ms: 100,
    });
    setError(null);
  }, [isOpen, job]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setIsSubmitting(true);
      setError(null);
      await onConfirm(detectionConfig);
      onClose();
    } catch (err: any) {
      console.error("Failed to run deeper scan:", err);
      setError(err.message || "Failed to initiate deeper scan.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const prevInterval = job?.configuration?.detection_config?.frame_interval_ms || 500;
  const isDeeper = detectionConfig.frame_interval_ms < prevInterval;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Scan Again with New Precision"
      maxWidth="lg"
    >
      <form onSubmit={handleSubmit} className="space-y-5">
        <div className="text-xs text-zinc-400 space-y-1">
          <p>
            Re-scan footage with higher visual sampling density. SafeCut will analyze candidate scenes at your chosen interval without re-downloading or re-transcribing the video.
          </p>
          {isDeeper && (
            <div className="flex items-center gap-1.5 text-emerald-400 pt-1 font-medium">
              <Sparkles className="w-3.5 h-3.5" />
              <span>
                Smart recommendation: Previous scan was every {prevInterval}ms. Scanning every {detectionConfig.frame_interval_ms}ms will inspect {((prevInterval / detectionConfig.frame_interval_ms)).toFixed(1)}x more frames.
              </span>
            </div>
          )}
        </div>

        {error && (
          <div className="p-3 bg-red-950/50 border border-red-500/50 rounded-xl text-xs text-red-200 flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-red-400 flex-shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <div className="p-4 bg-zinc-950/60 border border-zinc-800 rounded-xl">
          <DetectionPrecisionSelector
            value={detectionConfig}
            onChange={setDetectionConfig}
            compact
          />
        </div>

        <div className="flex items-center justify-end gap-3 pt-2 border-t border-zinc-800">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={onClose}
            disabled={isSubmitting}
            className="cursor-pointer"
          >
            Cancel
          </Button>

          <Button
            type="submit"
            variant="primary"
            size="sm"
            disabled={isSubmitting}
            className="cursor-pointer bg-red-600 hover:bg-red-500"
          >
            {isSubmitting ? (
              <>
                <RefreshCw className="w-3.5 h-3.5 animate-spin mr-1.5" />
                <span>Starting Scan…</span>
              </>
            ) : (
              <>
                <Search className="w-3.5 h-3.5 mr-1.5" />
                <span>Run Deeper Scan</span>
              </>
            )}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
