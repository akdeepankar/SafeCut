"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronUp, SlidersHorizontal } from "lucide-react";
import { AVAILABLE_VISUAL_PROVIDERS } from "../../lib/constants";

interface AdvancedSettingsProps {
  visualProvider: string;
  setVisualProvider: (val: string) => void;
  visualModel: string;
  setVisualModel: (val: string) => void;
  autoExecuteLowRisk: boolean;
  setAutoExecuteLowRisk: (val: boolean) => void;
  requireReviewForVisual: boolean;
  setRequireReviewForVisual: (val: boolean) => void;
  pauseBeforeGeneration: boolean;
  setPauseBeforeGeneration: (val: boolean) => void;
}

export const AdvancedSettings: React.FC<AdvancedSettingsProps> = ({
  visualProvider,
  setVisualProvider,
  visualModel,
  setVisualModel,
  autoExecuteLowRisk,
  setAutoExecuteLowRisk,
  requireReviewForVisual,
  setRequireReviewForVisual,
  pauseBeforeGeneration,
  setPauseBeforeGeneration,
}) => {
  const [isExpanded, setIsExpanded] = useState(false);

  const selectedProviderObj = AVAILABLE_VISUAL_PROVIDERS.find(
    (p) => p.id === visualProvider
  ) || AVAILABLE_VISUAL_PROVIDERS[0];

  return (
    <div className="border border-zinc-800/80 rounded-xl bg-zinc-900/40 overflow-hidden">
      <button
        type="button"
        onClick={() => setIsExpanded(!isExpanded)}
        className="w-full px-4 py-3 flex items-center justify-between text-xs font-medium text-zinc-400 hover:text-zinc-200 transition"
      >
        <div className="flex items-center gap-2">
          <SlidersHorizontal className="w-3.5 h-3.5 text-zinc-500" />
          <span>Advanced Pipeline Controls</span>
          <span className="text-[10px] text-zinc-500 bg-zinc-800 px-1.5 py-0.5 rounded">
            Optional
          </span>
        </div>
        {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
      </button>

      {isExpanded && (
        <div className="p-4 border-t border-zinc-800/80 space-y-4 text-xs">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-zinc-300 font-medium mb-1">
                Visual Generation Provider
              </label>
              <select
                value={visualProvider}
                onChange={(e) => {
                  const newProvider = e.target.value;
                  setVisualProvider(newProvider);
                  const prov = AVAILABLE_VISUAL_PROVIDERS.find((p) => p.id === newProvider);
                  if (prov && prov.models.length > 0) {
                    setVisualModel(prov.models[0].id);
                  }
                }}
                className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-2 text-zinc-200 focus:outline-none focus:ring-1 focus:ring-red-500"
              >
                {AVAILABLE_VISUAL_PROVIDERS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-zinc-300 font-medium mb-1">
                Visual Model
              </label>
              <select
                value={visualModel}
                onChange={(e) => setVisualModel(e.target.value)}
                className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-2 text-zinc-200 focus:outline-none focus:ring-1 focus:ring-red-500"
              >
                {selectedProviderObj.models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="pt-2 border-t border-zinc-800/60 space-y-2">
            <label className="flex items-center gap-2.5 cursor-pointer text-zinc-300">
              <input
                type="checkbox"
                checked={autoExecuteLowRisk}
                onChange={(e) => setAutoExecuteLowRisk(e.target.checked)}
                className="rounded border-zinc-700 bg-zinc-900 text-red-500 focus:ring-red-500"
              />
              <span>Automatically execute low-risk adaptations (e.g. Dialogue & Cuts)</span>
            </label>

            <label className="flex items-center gap-2.5 cursor-pointer text-zinc-300">
              <input
                type="checkbox"
                checked={requireReviewForVisual}
                onChange={(e) => setRequireReviewForVisual(e.target.checked)}
                className="rounded border-zinc-700 bg-zinc-900 text-red-500 focus:ring-red-500"
              />
              <span>Always require human review before rendering visual replacements</span>
            </label>

            <label className="flex items-center gap-2.5 cursor-pointer text-zinc-300">
              <input
                type="checkbox"
                checked={pauseBeforeGeneration}
                onChange={(e) => setPauseBeforeGeneration(e.target.checked)}
                className="rounded border-zinc-700 bg-zinc-900 text-red-500 focus:ring-red-500"
              />
              <span>Pause after planning to review all proposed adaptations</span>
            </label>
          </div>
        </div>
      )}
    </div>
  );
};
