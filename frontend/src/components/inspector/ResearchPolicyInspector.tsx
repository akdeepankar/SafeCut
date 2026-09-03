"use client";

import React, { useState } from "react";
import { MarketPolicy, MarketPolicyRule, PolicySource } from "../../types/policy";
import {
  Globe,
  ExternalLink,
  ShieldAlert,
  CheckCircle2,
  AlertTriangle,
  FileText,
  Search,
  BookOpen,
  Award,
  Sparkles,
} from "lucide-react";
import { cn } from "../../lib/utils";

interface ResearchPolicyInspectorProps {
  policy: MarketPolicy | null;
  isLoading?: boolean;
}

const ACTION_COLORS: Record<string, { bg: string; border: string; text: string }> = {
  ALLOW: { bg: "bg-emerald-950/40", border: "border-emerald-700/60", text: "text-emerald-300" },
  REVIEW: { bg: "bg-amber-950/40", border: "border-amber-700/60", text: "text-amber-300" },
  ADAPT: { bg: "bg-blue-950/40", border: "border-blue-700/60", text: "text-blue-300" },
  REDUCE: { bg: "bg-purple-950/40", border: "border-purple-700/60", text: "text-purple-300" },
  REMOVE: { bg: "bg-red-950/40", border: "border-red-700/60", text: "text-red-300" },
};

export const ResearchPolicyInspector: React.FC<ResearchPolicyInspectorProps> = ({
  policy,
  isLoading = false,
}) => {
  const [activeSubTab, setActiveSubTab] = useState<"rules" | "sources" | "queries">("rules");
  const [filterCategory, setFilterCategory] = useState<string>("ALL");

  if (isLoading) {
    return (
      <div className="flex flex-col items-center justify-center p-12 text-center text-zinc-500 space-y-3">
        <div className="w-10 h-10 rounded-full border border-emerald-500/30 bg-emerald-950/30 flex items-center justify-center text-emerald-400 animate-pulse">
          <Globe className="w-5 h-5 animate-spin" />
        </div>
        <p className="text-xs font-semibold text-zinc-300">
          Synthesizing Authoritative Market Policy...
        </p>
        <p className="text-[11px] text-zinc-500 max-w-xs">
          Parallel Search is scouring official regulatory bodies and local classification guidelines.
        </p>
      </div>
    );
  }

  if (!policy) {
    return (
      <div className="flex flex-col items-center justify-center p-12 text-center text-zinc-500 space-y-3">
        <div className="w-10 h-10 rounded-full border border-zinc-800 bg-zinc-900 flex items-center justify-center text-zinc-400">
          <Globe className="w-5 h-5" />
        </div>
        <p className="text-xs font-semibold text-zinc-300">
          No Market Policy Researched
        </p>
        <p className="text-[11px] text-zinc-500 max-w-xs">
          Policy research will appear automatically once the policy research pipeline stage completes.
        </p>
      </div>
    );
  }

  const categories = ["ALL", ...Array.from(new Set(policy.rules?.map((r) => r.category) || []))];
  const filteredRules =
    filterCategory === "ALL"
      ? policy.rules || []
      : (policy.rules || []).filter((r) => r.category === filterCategory);

  return (
    <div className="space-y-5 text-xs">
      {/* Header card with Parallel logo branding */}
      <div className="p-4 rounded-xl bg-gradient-to-br from-zinc-900 via-zinc-900/90 to-zinc-950 border border-zinc-800 relative overflow-hidden shadow-lg">
        <div className="flex items-start justify-between gap-3 relative z-10">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <span className="px-2 py-0.5 rounded bg-emerald-950/60 border border-emerald-700/60 text-emerald-300 text-[10px] font-mono uppercase tracking-wider font-semibold">
                {policy.country} · {policy.release_type}
              </span>
              <span className="px-2 py-0.5 rounded bg-zinc-800 text-zinc-300 text-[10px] font-medium">
                Audience: {policy.audience}
              </span>
            </div>
            <h3 className="text-sm font-bold text-white tracking-wide flex items-center gap-1.5 pt-1">
              <span>Market Compliance & Classification Policy</span>
            </h3>
          </div>

          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-zinc-950/80 border border-zinc-800 flex-shrink-0">
            {/* Parallel Search Logo */}
            <img
              src="https://www.nasdaqprivatemarket.com/wp-content/uploads/2025/09/Parallel_logo.jpg"
              alt="Parallel Search"
              className="w-4 h-4 rounded-sm object-cover"
            />
            <span className="text-[10px] font-semibold text-zinc-300">Parallel Search</span>
          </div>
        </div>

        {policy.summary && (
          <p className="mt-3 text-zinc-300 text-[11px] leading-relaxed bg-zinc-950/50 p-2.5 rounded-lg border border-zinc-800/80">
            {policy.summary}
          </p>
        )}

        {/* Stats strip */}
        <div className="mt-3 pt-3 border-t border-zinc-800/80 grid grid-cols-3 gap-2 text-center">
          <div className="bg-zinc-900/40 p-2 rounded-lg border border-zinc-800/50">
            <div className="text-zinc-500 text-[10px] font-mono uppercase">Rules Synthesized</div>
            <div className="text-white font-bold text-sm mt-0.5">{policy.rules?.length || 0}</div>
          </div>
          <div className="bg-zinc-900/40 p-2 rounded-lg border border-zinc-800/50">
            <div className="text-zinc-500 text-[10px] font-mono uppercase">Total Sources</div>
            <div className="text-emerald-400 font-bold text-sm mt-0.5">{policy.source_count || policy.sources?.length || 0}</div>
          </div>
          <div className="bg-zinc-900/40 p-2 rounded-lg border border-zinc-800/50">
            <div className="text-zinc-500 text-[10px] font-mono uppercase">Authoritative</div>
            <div className="text-indigo-400 font-bold text-sm mt-0.5">{policy.authoritative_source_count || 0}</div>
          </div>
        </div>
      </div>

      {/* Sub-tabs: Rules, Sources, Search Queries */}
      <div className="flex items-center justify-between border-b border-zinc-800 pb-2">
        <div className="flex items-center gap-1 bg-zinc-900/70 p-0.5 rounded-lg border border-zinc-800">
          <button
            type="button"
            onClick={() => setActiveSubTab("rules")}
            className={cn(
              "px-3 py-1 rounded text-[11px] font-medium transition cursor-pointer flex items-center gap-1.5",
              activeSubTab === "rules"
                ? "bg-zinc-800 text-white shadow-sm"
                : "text-zinc-400 hover:text-zinc-200"
            )}
          >
            <ShieldAlert className="w-3 h-3 text-red-400" />
            <span>Classification Rules ({policy.rules?.length || 0})</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveSubTab("sources")}
            className={cn(
              "px-3 py-1 rounded text-[11px] font-medium transition cursor-pointer flex items-center gap-1.5",
              activeSubTab === "sources"
                ? "bg-zinc-800 text-white shadow-sm"
                : "text-zinc-400 hover:text-zinc-200"
            )}
          >
            <BookOpen className="w-3 h-3 text-cyan-400" />
            <span>Web Sources ({policy.sources?.length || 0})</span>
          </button>

          {policy.search_queries_used && policy.search_queries_used.length > 0 && (
            <button
              type="button"
              onClick={() => setActiveSubTab("queries")}
              className={cn(
                "px-3 py-1 rounded text-[11px] font-medium transition cursor-pointer flex items-center gap-1.5",
                activeSubTab === "queries"
                  ? "bg-zinc-800 text-white shadow-sm"
                  : "text-zinc-400 hover:text-zinc-200"
              )}
            >
              <Search className="w-3 h-3 text-amber-400" />
              <span>Queries</span>
            </button>
          )}
        </div>
      </div>

      {/* Rules Subtab */}
      {activeSubTab === "rules" && (
        <div className="space-y-3">
          {/* Category Pills */}
          {categories.length > 2 && (
            <div className="flex flex-wrap gap-1.5">
              {categories.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setFilterCategory(cat)}
                  className={cn(
                    "px-2 py-0.5 rounded text-[10px] font-mono transition cursor-pointer",
                    filterCategory === cat
                      ? "bg-red-950/80 border border-red-700/80 text-red-200 font-semibold"
                      : "bg-zinc-900 border border-zinc-800 text-zinc-400 hover:text-zinc-200"
                  )}
                >
                  {cat.replace("_", " ")}
                </button>
              ))}
            </div>
          )}

          <div className="space-y-2.5">
            {filteredRules.map((rule, idx) => {
              const actStyle = ACTION_COLORS[rule.recommended_action] || ACTION_COLORS.REVIEW;
              return (
                <div
                  key={rule.rule_id || idx}
                  className="p-3.5 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-2 hover:border-zinc-700 transition"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-[11px] font-bold text-white tracking-wide uppercase font-mono">
                        {rule.category.replace("_", " ")}
                      </span>
                      {rule.severity && (
                        <span className="px-1.5 py-0.2 rounded text-[9px] font-mono uppercase bg-zinc-800 text-zinc-400 border border-zinc-700/60">
                          {rule.severity}
                        </span>
                      )}
                    </div>
                    <span
                      className={cn(
                        "px-2 py-0.5 rounded border text-[10px] font-mono font-bold uppercase",
                        actStyle.bg,
                        actStyle.border,
                        actStyle.text
                      )}
                    >
                      {rule.recommended_action}
                    </span>
                  </div>

                  <p className="text-[11px] text-zinc-300 leading-relaxed">
                    {rule.guidance}
                  </p>

                  {rule.notes && (
                    <div className="text-[10px] text-zinc-400 italic bg-zinc-950/40 p-2 rounded border border-zinc-800/60">
                      Note: {rule.notes}
                    </div>
                  )}

                  {rule.source_ids && rule.source_ids.length > 0 && (
                    <div className="flex items-center gap-1.5 text-[10px] text-zinc-500 pt-1">
                      <Award className="w-3 h-3 text-zinc-500" />
                      <span>Supported by {rule.source_ids.length} authoritative source(s)</span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Sources Subtab */}
      {activeSubTab === "sources" && (
        <div className="space-y-2.5">
          {policy.sources && policy.sources.length > 0 ? (
            policy.sources.map((src, idx) => (
              <div
                key={src.source_id || idx}
                className="p-3.5 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-2 hover:border-zinc-700 transition"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                      {src.is_authoritative && (
                        <span className="px-1.5 py-0.2 rounded text-[9px] font-mono uppercase bg-indigo-950/80 border border-indigo-700/60 text-indigo-300 font-semibold flex items-center gap-1">
                          <Award className="w-2.5 h-2.5" />
                          Authoritative
                        </span>
                      )}
                      {src.domain && (
                        <span className="text-[10px] font-mono text-zinc-400">{src.domain}</span>
                      )}
                    </div>
                    <h4 className="text-xs font-semibold text-zinc-200 line-clamp-1">{src.title}</h4>
                  </div>

                  {src.url && (
                    <a
                      href={src.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-zinc-400 hover:text-white p-1 rounded hover:bg-zinc-800 transition flex-shrink-0"
                    >
                      <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  )}
                </div>

                {src.excerpt && (
                  <p className="text-[11px] text-zinc-400 leading-relaxed bg-zinc-950/40 p-2 rounded border border-zinc-800/60">
                    "{src.excerpt}"
                  </p>
                )}
              </div>
            ))
          ) : (
            <div className="text-center py-6 text-zinc-500">No sources recorded for this policy.</div>
          )}
        </div>
      )}

      {/* Queries Subtab */}
      {activeSubTab === "queries" && (
        <div className="space-y-2">
          <div className="text-[11px] text-zinc-400 font-medium">
            Search Queries Executed on Parallel Search API:
          </div>
          <div className="space-y-1.5">
            {policy.search_queries_used.map((q, idx) => (
              <div
                key={idx}
                className="p-2.5 rounded-lg bg-zinc-900 border border-zinc-800 text-[11px] text-zinc-300 font-mono flex items-center gap-2"
              >
                <Search className="w-3 h-3 text-amber-400 flex-shrink-0" />
                <span>{q}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
