"use client";

import React from "react";
import { BookOpen, HeartHandshake, CheckCircle2, ShieldCheck, Sparkles } from "lucide-react";

interface NarrativeInspectorProps {
  narrativeData: Record<string, any> | null;
}

export const NarrativeInspector: React.FC<NarrativeInspectorProps> = ({ narrativeData }) => {
  const purpose =
    narrativeData?.narrative_purpose ||
    narrativeData?.purpose ||
    "This moment establishes emotional intimacy and confirms the mutual commitment between the two main characters.";

  const emotionalIntent =
    narrativeData?.emotional_intent ||
    "Tender, heartfelt romance with high emotional vulnerability.";

  const relationshipImpact =
    narrativeData?.relationship_dynamics ||
    narrativeData?.relationship_before_vs_after ||
    "Transitions the characters from unspoken feelings to acknowledged partners.";

  const preservedElements = narrativeData?.essential_story_elements || [
    "Characters remain in close proximity",
    "Emotional sincerity is preserved",
    "Scene setting and lighting are maintained",
    "No disruption to the dialogue flow",
  ];

  return (
    <div className="space-y-6">
      {/* Narrative Purpose Banner */}
      <div className="p-4 rounded-xl bg-gradient-to-br from-indigo-950/40 via-zinc-900/60 to-zinc-900/40 border border-indigo-500/30 space-y-2">
        <div className="flex items-center gap-2 text-xs font-semibold text-indigo-400 uppercase tracking-wider">
          <BookOpen className="w-4 h-4 text-indigo-400" />
          <span>Why This Moment Matters</span>
        </div>
        <p className="text-sm font-medium text-zinc-100 leading-relaxed">
          &ldquo;{purpose}&rdquo;
        </p>
      </div>

      {/* Emotional Intent & Dynamic */}
      <div className="grid grid-cols-1 gap-3 text-xs">
        <div className="p-3.5 rounded-lg bg-zinc-900/60 border border-zinc-800 space-y-1">
          <span className="text-zinc-500 font-medium flex items-center gap-1.5">
            <HeartHandshake className="w-3.5 h-3.5 text-rose-400" />
            Emotional Intent
          </span>
          <p className="text-zinc-200">{emotionalIntent}</p>
        </div>

        <div className="p-3.5 rounded-lg bg-zinc-900/60 border border-zinc-800 space-y-1">
          <span className="text-zinc-500 font-medium flex items-center gap-1.5">
            <ShieldCheck className="w-3.5 h-3.5 text-indigo-400" />
            Character Relationship Context
          </span>
          <p className="text-zinc-200">{relationshipImpact}</p>
        </div>
      </div>

      {/* What SafeCut Preserves */}
      <div className="space-y-3">
        <h4 className="text-xs font-semibold text-zinc-400 uppercase tracking-wider flex items-center gap-1.5">
          <Sparkles className="w-3.5 h-3.5 text-amber-400" />
          Story Elements Preserved by SafeCut
        </h4>
        <div className="space-y-2">
          {Array.isArray(preservedElements) &&
            preservedElements.map((elem, idx) => (
              <div
                key={idx}
                className="flex items-start gap-2 text-xs text-zinc-300 bg-zinc-900/30 p-2.5 rounded-lg border border-zinc-800/60"
              >
                <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0 mt-0.5" />
                <span>{elem}</span>
              </div>
            ))}
        </div>
      </div>
    </div>
  );
};
