"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Film, Play, Sparkles, ArrowRight, ShieldCheck, Clapperboard } from "lucide-react";
import { AudienceSelector } from "./AudienceSelector";
import { DetectionPrecisionSelector } from "./DetectionPrecisionSelector";
import { AdvancedSettings } from "./AdvancedSettings";
import { Button } from "../common/Button";
import { api } from "../../lib/api";
import { DetectionConfig } from "../../types/job";

const SAMPLE_VIDEOS = [
  {
    title: "Cinematic Romance Scene",
    url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    duration: "0:32",
    tag: "Intimacy",
  },
  {
    title: "Action Thriller Clip",
    url: "https://www.youtube.com/watch?v=jNQXAC9IVRw",
    duration: "0:45",
    tag: "Violence",
  },
  {
    title: "Dramatic Dialogue Scene",
    url: "https://www.youtube.com/watch?v=9bZkp7q19f0",
    duration: "1:15",
    tag: "Language",
  },
];

export const Hero: React.FC = () => {
  const router = useRouter();
  const [sourceUrl, setSourceUrl] = useState("");
  const [audienceId, setAudienceId] = useState("FAMILY");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Detection precision state (Balanced 500ms default)
  const [detectionConfig, setDetectionConfig] = useState<DetectionConfig>({
    precision: "BALANCED",
    frame_interval_ms: 500,
    boundary_refinement_interval_ms: 100,
  });

  // Advanced settings state
  const [visualProvider, setVisualProvider] = useState("vertex_ai_veo");
  const [visualModel, setVisualModel] = useState("veo-3.1-generate-preview");
  const [autoExecuteLowRisk, setAutoExecuteLowRisk] = useState(true);
  const [requireReviewForVisual, setRequireReviewForVisual] = useState(false);
  const [pauseBeforeGeneration, setPauseBeforeGeneration] = useState(false);

  const handleStartAnalysis = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanUrl = sourceUrl.trim();
    if (!cleanUrl) {
      setErrorMessage("Please enter a YouTube video URL or select a sample clip.");
      return;
    }

    try {
      setIsSubmitting(true);
      setErrorMessage(null);

      const res = await api.createJob({
        source_url: cleanUrl,
        audience_profile_id: audienceId,
        detection_config: detectionConfig,
        auto_execute_low_risk: autoExecuteLowRisk,
        pause_before_generation: pauseBeforeGeneration,
        visual_provider: visualProvider,
        visual_model: visualModel,
        require_review_for_visual: requireReviewForVisual,
      });

      // Navigate immediately to the SafeCut Editor
      router.push(`/jobs/${res.job_id}`);
    } catch (err: any) {
      console.error("Failed to start SafeCut job:", err);
      setErrorMessage(err.message || "Could not start video adaptation job.");
      setIsSubmitting(false);
    }
  };

  const handleSelectSample = (url: string) => {
    setSourceUrl(url);
    setErrorMessage(null);
  };

  return (
    <div className="relative min-h-[calc(100vh-4rem)] flex flex-col justify-center px-4 sm:px-6 lg:px-8 py-12 max-w-5xl mx-auto">
      {/* Subtle Background Glow */}
      <div className="absolute top-1/4 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[600px] h-[300px] bg-red-950/20 blur-[140px] pointer-events-none rounded-full" />

      {/* Header Badge */}
      <div className="flex justify-center mb-6">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-zinc-900 border border-zinc-800 text-xs text-zinc-300 shadow-inner">
          <ShieldCheck className="w-3.5 h-3.5 text-red-500" />
          <span>Agentic Video Adaptation Platform</span>
        </div>
      </div>

      {/* Main Headline & Supporting Text */}
      <div className="text-center space-y-4 mb-10">
        <h1 className="text-4xl sm:text-5xl lg:text-6xl font-extrabold tracking-tight text-white leading-tight">
          Make any video fit <br className="hidden sm:inline" />
          <span className="text-transparent bg-clip-text bg-gradient-to-r from-red-500 via-rose-400 to-amber-400">
            your audience.
          </span>
        </h1>
        <p className="text-base sm:text-lg text-zinc-400 max-w-2xl mx-auto leading-relaxed">
          SafeCut understands sensitive moments, preserves the story, and creates
          audience-appropriate alternatives.
        </p>
      </div>

      {/* Primary Input Card */}
      <div className="bg-zinc-900/80 border border-zinc-800 backdrop-blur-md rounded-2xl p-6 sm:p-8 shadow-2xl space-y-8">
        <form onSubmit={handleStartAnalysis} className="space-y-6">
          {/* URL Input */}
          <div className="space-y-2">
            <label className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
              <Film className="w-3.5 h-3.5 text-zinc-400" />
              Source Video
            </label>
            <div className="relative flex items-center">
              <input
                type="text"
                value={sourceUrl}
                onChange={(e) => {
                  setSourceUrl(e.target.value);
                  if (errorMessage) setErrorMessage(null);
                }}
                placeholder="https://youtube.com/watch?v=..."
                className="w-full bg-zinc-950 border border-zinc-800 rounded-xl px-4 py-3.5 text-sm sm:text-base text-zinc-100 placeholder-zinc-500 focus:outline-none focus:ring-2 focus:ring-red-500/50 focus:border-red-500 transition shadow-inner font-mono"
              />
            </div>

            {/* Quick Sample Chips */}
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <span className="text-xs text-zinc-500 flex items-center gap-1">
                <Clapperboard className="w-3 h-3" /> Sample clips:
              </span>
              {SAMPLE_VIDEOS.map((sample) => (
                <button
                  key={sample.title}
                  type="button"
                  onClick={() => handleSelectSample(sample.url)}
                  className="text-xs px-2.5 py-1 rounded-md bg-zinc-950/80 hover:bg-zinc-800 border border-zinc-800/90 text-zinc-300 hover:text-white transition flex items-center gap-1.5 cursor-pointer"
                >
                  <Play className="w-2.5 h-2.5 fill-current text-red-500" />
                  <span>{sample.title}</span>
                  <span className="text-[10px] text-zinc-500">({sample.tag})</span>
                </button>
              ))}
            </div>
          </div>

          {/* Audience Selector */}
          <AudienceSelector
            selectedId={audienceId}
            onSelect={(id) => setAudienceId(id)}
          />

          {/* Detection Precision Selector */}
          <div className="p-4 rounded-xl bg-zinc-900/40 border border-zinc-800/80">
            <DetectionPrecisionSelector
              value={detectionConfig}
              onChange={setDetectionConfig}
            />
          </div>

          {/* Advanced Settings (Collapsible) */}
          <AdvancedSettings
            visualProvider={visualProvider}
            setVisualProvider={setVisualProvider}
            visualModel={visualModel}
            setVisualModel={setVisualModel}
            autoExecuteLowRisk={autoExecuteLowRisk}
            setAutoExecuteLowRisk={setAutoExecuteLowRisk}
            requireReviewForVisual={requireReviewForVisual}
            setRequireReviewForVisual={setRequireReviewForVisual}
            pauseBeforeGeneration={pauseBeforeGeneration}
            setPauseBeforeGeneration={setPauseBeforeGeneration}
          />

          {/* Error Message */}
          {errorMessage && (
            <div className="p-3.5 rounded-lg bg-red-950/40 border border-red-500/30 text-xs text-red-300">
              {errorMessage}
            </div>
          )}

          {/* Primary CTA */}
          <Button
            type="submit"
            size="lg"
            variant="primary"
            isLoading={isSubmitting}
            className="w-full text-base py-3.5 font-semibold shadow-lg shadow-red-950/40 cursor-pointer"
          >
            <span>Analyze with SafeCut</span>
            <ArrowRight className="w-5 h-5 ml-1" />
          </Button>
        </form>
      </div>

      {/* Feature Pillar Badges */}
      <div className="mt-12 grid grid-cols-1 sm:grid-cols-3 gap-4 text-center text-xs text-zinc-400">
        <div className="p-3 rounded-lg bg-zinc-900/30 border border-zinc-800/40">
          <span className="font-semibold text-zinc-200 block mb-0.5">Narrative-First AI</span>
          Understands why a scene exists before proposing adaptations.
        </div>
        <div className="p-3 rounded-lg bg-zinc-900/30 border border-zinc-800/40">
          <span className="font-semibold text-zinc-200 block mb-0.5">Generative Replacements</span>
          Creates voice-matched audio & photorealistic visual video edits.
        </div>
        <div className="p-3 rounded-lg bg-zinc-900/30 border border-zinc-800/40">
          <span className="font-semibold text-zinc-200 block mb-0.5">Human In The Loop</span>
          Review, regenerate, or adjust any moment with custom instructions.
        </div>
      </div>
    </div>
  );
};
