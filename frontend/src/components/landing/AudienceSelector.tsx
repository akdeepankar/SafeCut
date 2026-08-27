"use client";

import React from "react";
import { BUILTIN_AUDIENCE_PROFILES, AudienceProfile } from "../../types/audience";
import { Users, Baby, Sparkles, Plane, GraduationCap, Check } from "lucide-react";
import { cn } from "../../lib/utils";

interface AudienceSelectorProps {
  selectedId: string;
  onSelect: (id: string) => void;
}

const ICONS: Record<string, React.ReactNode> = {
  FAMILY: <Users className="w-5 h-5 text-emerald-400" />,
  KIDS: <Baby className="w-5 h-5 text-amber-400" />,
  TEEN: <Sparkles className="w-5 h-5 text-purple-400" />,
  AIRLINE: <Plane className="w-5 h-5 text-sky-400" />,
  SCHOOL: <GraduationCap className="w-5 h-5 text-indigo-400" />,
};

export const AudienceSelector: React.FC<AudienceSelectorProps> = ({
  selectedId,
  onSelect,
}) => {
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <label className="text-sm font-medium text-zinc-200">
          Who are you making this safe for?
        </label>
        <span className="text-xs text-zinc-500">Select audience profile</span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
        {BUILTIN_AUDIENCE_PROFILES.map((profile) => {
          const isSelected = selectedId === profile.profile_id;
          return (
            <button
              key={profile.profile_id}
              type="button"
              onClick={() => onSelect(profile.profile_id)}
              className={cn(
                "relative text-left p-3.5 rounded-xl border transition-all duration-150 flex flex-col justify-between group cursor-pointer",
                isSelected
                  ? "bg-zinc-800/90 border-red-500/80 shadow-md ring-1 ring-red-500/50"
                  : "bg-zinc-900/60 border-zinc-800/80 hover:bg-zinc-800/50 hover:border-zinc-700"
              )}
            >
              <div>
                <div className="flex items-center justify-between mb-2">
                  <div className="p-2 rounded-lg bg-zinc-950/80 border border-zinc-800">
                    {ICONS[profile.profile_id] || <Users className="w-5 h-5 text-zinc-400" />}
                  </div>
                  {isSelected && (
                    <div className="w-5 h-5 rounded-full bg-red-500 flex items-center justify-center text-white">
                      <Check className="w-3 h-3 stroke-[3]" />
                    </div>
                  )}
                </div>
                <div className="text-sm font-semibold text-zinc-100 group-hover:text-white">
                  {profile.name}
                </div>
                <div className="text-[11px] font-medium text-zinc-400 mb-1">
                  {profile.tagline}
                </div>
                <p className="text-xs text-zinc-500 line-clamp-2 leading-relaxed">
                  {profile.description}
                </p>
              </div>

              {profile.target_age_rating && (
                <div className="mt-3 pt-2 border-t border-zinc-800/60">
                  <span className="inline-block text-[10px] font-medium px-2 py-0.5 rounded bg-zinc-950 text-zinc-400 border border-zinc-800">
                    Rating: {profile.target_age_rating}
                  </span>
                </div>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
};
