"use client";

import React, { useState } from "react";
import { DetectionConfig, DetectionPrecision } from "../../types/job";
import { Zap, Gauge, Search, Sliders, Info } from "lucide-react";
import { cn } from "../../lib/utils";

interface DetectionPrecisionSelectorProps {
  value: DetectionConfig;
  onChange: (config: DetectionConfig) => void;
  compact?: boolean;
}

export const PRESET_OPTIONS: {
  id: DetectionPrecision;
  label: string;
  badge?: string;
  intervalMs: number;
  rateLabel: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
}[] = [
  {
    id: "FAST",
    label: "Fast",
    intervalMs: 1000,
    rateLabel: "1 frame/sec",
    description: "Initial visual scan every 1000ms. Best for long videos where speed matters.",
    icon: Zap,
  },
  {
    id: "BALANCED",
    label: "Balanced",
    badge: "Recommended",
    intervalMs: 500,
    rateLabel: "2 frames/sec",
    description: "Initial scan every 500ms with automatic 100ms boundary refinement around suspicious regions.",
    icon: Gauge,
  },
  {
    id: "THOROUGH",
    label: "Thorough",
    intervalMs: 250,
    rateLabel: "4 frames/sec",
    description: "Dense scan every 250ms. Catches brief subtle moments and quick cuts.",
    icon: Search,
  },
  {
    id: "CUSTOM",
    label: "Custom",
    intervalMs: 500,
    rateLabel: "Custom interval",
    description: "Specify exact sampling interval between 100ms and 5000ms.",
    icon: Sliders,
  },
];

export const DetectionPrecisionSelector: React.FC<DetectionPrecisionSelectorProps> = ({
  value,
  onChange,
  compact = false,
}) => {
  const [customInterval, setCustomInterval] = useState<number>(
    value.precision === "CUSTOM" ? value.frame_interval_ms : 500
  );

  const handleSelectPrecision = (precision: DetectionPrecision) => {
    if (precision === "CUSTOM") {
      onChange({
        precision: "CUSTOM",
        frame_interval_ms: customInterval,
        boundary_refinement_interval_ms: 100,
      });
    } else {
      const preset = PRESET_OPTIONS.find((p) => p.id === precision);
      const interval = preset ? preset.intervalMs : 500;
      onChange({
        precision,
        frame_interval_ms: interval,
        boundary_refinement_interval_ms: 100,
      });
    }
  };

  const handleCustomIntervalChange = (newVal: number) => {
    const clamped = Math.max(100, Math.min(5000, newVal || 100));
    setCustomInterval(clamped);
    onChange({
      precision: "CUSTOM",
      frame_interval_ms: clamped,
      boundary_refinement_interval_ms: 100,
    });
  };

  const calculatedFps = customInterval > 0 ? (1000 / customInterval).toFixed(1) : "0";

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <label className="text-xs font-semibold uppercase tracking-wider text-zinc-300 flex items-center gap-1.5">
          <Gauge className="w-3.5 h-3.5 text-red-400" />
          <span>Detection Precision</span>
        </label>
        <span className="text-[11px] text-zinc-400 font-mono">
          {value.frame_interval_ms}ms • {(1000 / value.frame_interval_ms).toFixed(1)} frames/sec
        </span>
      </div>

      {/* Preset Buttons Grid */}
      <div className={cn("grid gap-2", compact ? "grid-cols-2 sm:grid-cols-4" : "grid-cols-2 sm:grid-cols-4")}>
        {PRESET_OPTIONS.map((opt) => {
          const isSelected = value.precision === opt.id;
          const Icon = opt.icon;

          return (
            <button
              key={opt.id}
              type="button"
              onClick={() => handleSelectPrecision(opt.id)}
              className={cn(
                "relative p-3 rounded-xl border text-left transition flex flex-col justify-between cursor-pointer group",
                isSelected
                  ? "bg-red-500/10 border-red-500 text-white shadow-sm ring-1 ring-red-500/40"
                  : "bg-zinc-950/60 border-zinc-800 text-zinc-400 hover:text-zinc-200 hover:border-zinc-700 hover:bg-zinc-900/60"
              )}
            >
              <div className="flex items-center justify-between w-full mb-1.5">
                <div className="flex items-center gap-1.5 font-semibold text-xs text-zinc-100">
                  <Icon className={cn("w-3.5 h-3.5", isSelected ? "text-red-400" : "text-zinc-400")} />
                  <span>{opt.label}</span>
                </div>
                {opt.badge && (
                  <span className="text-[9px] font-medium bg-red-500/20 text-red-300 px-1.5 py-0.2 rounded-full">
                    {opt.badge}
                  </span>
                )}
              </div>

              <div className="text-[11px] font-mono text-zinc-300 font-bold mt-1">
                {opt.id === "CUSTOM" ? `${customInterval}ms` : `${opt.intervalMs}ms`}
              </div>
              <div className="text-[10px] font-mono text-zinc-500 uppercase tracking-tight">
                {opt.id === "CUSTOM" ? `${calculatedFps} frames / s` : opt.rateLabel}
              </div>
            </button>
          );
        })}
      </div>

      {/* Custom Slider / Input when CUSTOM is selected */}
      {value.precision === "CUSTOM" && (
        <div className="p-3.5 bg-zinc-950/90 border border-zinc-800 rounded-xl space-y-3 animate-in fade-in-50 duration-150">
          <div className="flex items-center justify-between text-xs">
            <span className="text-zinc-300 font-medium">Custom Frame Interval</span>
            <div className="flex items-center gap-2">
              <input
                type="number"
                min={100}
                max={5000}
                step={50}
                value={customInterval}
                onChange={(e) => handleCustomIntervalChange(parseInt(e.target.value) || 500)}
                className="w-20 bg-zinc-900 border border-zinc-700 rounded px-2 py-1 text-right text-xs font-mono text-zinc-100 focus:outline-none focus:ring-1 focus:ring-red-500"
              />
              <span className="text-zinc-400 font-mono">ms</span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span className="text-[10px] text-zinc-400 font-mono">100ms</span>
            <input
              type="range"
              min={100}
              max={5000}
              step={50}
              value={customInterval}
              onChange={(e) => handleCustomIntervalChange(parseInt(e.target.value))}
              className="w-full accent-red-500 bg-zinc-800 rounded-lg cursor-pointer h-1.5"
            />
            <span className="text-[10px] text-zinc-400 font-mono">5000ms</span>
          </div>

          <div className="flex items-center justify-between text-[11px] text-zinc-400 pt-1 border-t border-zinc-800/80">
            <span>Calculated scan rate: <strong className="text-zinc-200">{calculatedFps} frames / sec</strong></span>
            <span className="text-zinc-400 italic">Smaller interval = more frames checked</span>
          </div>
        </div>
      )}

      {/* Helper text explaining coarse -> fine architecture */}
      <div className="flex items-start gap-1.5 text-[11px] text-zinc-400">
        <Info className="w-3.5 h-3.5 text-zinc-400 flex-shrink-0 mt-0.5" />
        <p>
          Detection precision controls the initial visual discovery scan rate. Candidate regions always receive dense 100ms boundary refinement.
        </p>
      </div>
    </div>
  );
};
