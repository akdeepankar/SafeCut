"use client";

import React, { useState, useEffect } from "react";
import {
  Globe,
  ChevronDown,
  Sparkles,
} from "lucide-react";

// ─── Constants ───────────────────────────────────────────────────────────────

const COUNTRIES = [
  "India",
  "United States",
  "United Kingdom",
  "Australia",
  "Canada",
  "Germany",
  "France",
  "Japan",
  "Singapore",
  "New Zealand",
  "Other",
];

const RELEASE_TYPES = [
  "Streaming",
  "Theatrical",
  "Broadcast",
  "Educational",
  "Airline",
];

const AUDIENCES = ["Family", "Kids", "Teen", "Adult"];

// ─── Sub-components ───────────────────────────────────────────────────────────

function SelectField({
  label,
  value,
  options,
  onChange,
  disabled,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (v: string) => void;
  disabled?: boolean;
}) {
  return (
    <div className="space-y-1.5">
      <label className="text-[10px] font-bold uppercase tracking-wider text-zinc-500">
        {label}
      </label>
      <div className="relative">
        <select
          value={value}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
          className="w-full appearance-none bg-zinc-950 border border-zinc-800 rounded-xl px-3.5 py-2.5 text-sm text-zinc-100 focus:outline-none focus:ring-1 focus:ring-red-500/50 transition disabled:opacity-50 pr-9"
        >
          {options.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
        <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-zinc-500 pointer-events-none" />
      </div>
    </div>
  );
}

// ─── Main Component ───────────────────────────────────────────────────────────

export interface MarketConfig {
  country: string;
  releaseType: string;
  audience: string;
}

interface MarketConfigPanelProps {
  country?: string;
  releaseType?: string;
  audience?: string;
  onChange?: (config: MarketConfig) => void;
}

export const MarketConfigPanel: React.FC<MarketConfigPanelProps> = ({
  country: initialCountry = "India",
  releaseType: initialReleaseType = "Streaming",
  audience: initialAudience = "Family",
  onChange,
}) => {
  // Form state
  const isKnownCountry = COUNTRIES.includes(initialCountry);
  const [country, setCountry] = useState(isKnownCountry ? initialCountry : "Other");
  const [customCountry, setCustomCountry] = useState(isKnownCountry ? "" : initialCountry);
  const [releaseType, setReleaseType] = useState(initialReleaseType);
  const [audience, setAudience] = useState(initialAudience);

  // Sync external audience when parent updates
  useEffect(() => {
    if (initialAudience && initialAudience !== audience) {
      setAudience(initialAudience);
    }
  }, [initialAudience]);

  const getEffectiveCountry = (c: string, custom: string) => {
    return c === "Other" ? (custom.trim() || "Other") : c;
  };

  const handleCountryChange = (newCountry: string) => {
    setCountry(newCountry);
    const eff = getEffectiveCountry(newCountry, customCountry);
    onChange?.({ country: eff, releaseType, audience });
  };

  const handleCustomCountryChange = (newCustom: string) => {
    setCustomCountry(newCustom);
    const eff = getEffectiveCountry(country, newCustom);
    onChange?.({ country: eff, releaseType, audience });
  };

  const handleReleaseTypeChange = (newRelease: string) => {
    setReleaseType(newRelease);
    const eff = getEffectiveCountry(country, customCountry);
    onChange?.({ country: eff, releaseType: newRelease, audience });
  };

  const handleAudienceChange = (newAudience: string) => {
    setAudience(newAudience);
    const eff = getEffectiveCountry(country, customCountry);
    onChange?.({ country: eff, releaseType, audience: newAudience });
  };

  const isOtherCountry = country === "Other";
  const effectiveCountry = getEffectiveCountry(country, customCountry);

  return (
    <div className="border border-zinc-800/80 rounded-2xl bg-zinc-900/30 overflow-hidden">
      {/* Header */}
      <div className="px-5 py-4 flex items-center gap-2.5 border-b border-zinc-800/60">
        <div className="p-1.5 rounded-lg bg-zinc-950 border border-zinc-800">
          <Globe className="w-4 h-4 text-red-400" />
        </div>
        <div>
          <div className="text-sm font-bold text-zinc-100 leading-none">
            Adapt For
          </div>
          <div className="text-[10px] text-zinc-500 mt-0.5">
            Regional market compliance & certification criteria
          </div>
        </div>
        <span className="ml-auto text-[10px] font-medium text-red-400 bg-red-950/40 border border-red-500/20 px-2 py-0.5 rounded flex items-center gap-1">
          <Sparkles className="w-2.5 h-2.5" />
          Auto-Researched in Pipeline
        </span>
      </div>

      {/* Form controls */}
      <div className="p-5 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <SelectField
            label="Country / Region"
            value={country}
            options={COUNTRIES}
            onChange={handleCountryChange}
          />
          <SelectField
            label="Release Type"
            value={releaseType}
            options={RELEASE_TYPES}
            onChange={handleReleaseTypeChange}
          />
          <SelectField
            label="Audience Target"
            value={audience}
            options={AUDIENCES}
            onChange={handleAudienceChange}
          />
        </div>

        {isOtherCountry && (
          <input
            type="text"
            value={customCountry}
            onChange={(e) => handleCustomCountryChange(e.target.value)}
            placeholder="Enter custom country or region name..."
            className="w-full bg-zinc-950 border border-zinc-800 rounded-xl px-3.5 py-2.5 text-sm text-zinc-100 placeholder-zinc-600 focus:outline-none focus:ring-1 focus:ring-red-500/50 transition"
          />
        )}

        <div className="flex items-center gap-2 text-[11px] text-zinc-500 bg-zinc-950/40 rounded-xl px-3 py-2 border border-zinc-800/40">
          <span className="w-1.5 h-1.5 rounded-full bg-red-400/80 shrink-0" />
          <span>
            Market regulations for <strong className="text-zinc-300">{effectiveCountry} · {releaseType}</strong> will be researched via Parallel Search before video analysis.
          </span>
        </div>
      </div>
    </div>
  );
};
