"use client";

import React from "react";
import { useJob } from "../../context/JobContext";
import { X, Terminal, Cpu, Database, Server } from "lucide-react";
import { cn } from "../../lib/utils";

export const TechnicalDrawer: React.FC = () => {
  const { showTechnicalDrawer, setShowTechnicalDrawer, job, stages, events, video } = useJob();

  if (!showTechnicalDrawer) return null;

  return (
    <div className="fixed inset-y-0 right-0 z-50 w-full sm:w-[480px] bg-zinc-950 border-l border-zinc-800 shadow-2xl flex flex-col animate-in slide-in-from-right duration-200">
      {/* Drawer Header */}
      <div className="px-5 py-4 border-b border-zinc-800 flex items-center justify-between bg-zinc-900">
        <div className="flex items-center gap-2">
          <Terminal className="w-4 h-4 text-red-500" />
          <h3 className="text-sm font-bold text-white tracking-wide">
            Developer & System Inspector
          </h3>
        </div>
        <button
          type="button"
          onClick={() => setShowTechnicalDrawer(false)}
          className="text-zinc-400 hover:text-white p-1 rounded-md hover:bg-zinc-800 transition"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Drawer Content */}
      <div className="flex-1 overflow-y-auto p-5 space-y-6 text-xs font-mono">
        {/* Architecture & Backend Connections */}
        <div className="space-y-2">
          <div className="text-[11px] font-semibold uppercase text-zinc-400 font-sans flex items-center gap-1.5">
            <Server className="w-3.5 h-3.5 text-zinc-400" />
            <span>Operational Architecture</span>
          </div>
          <div className="p-3 rounded-lg bg-zinc-900 border border-zinc-800 space-y-1.5 text-zinc-300">
            <div className="flex justify-between">
              <span className="text-zinc-500">Video Intake:</span>
              <span className="text-zinc-200">YouTube / FFmpeg Demuxer</span>
            </div>
            <div className="flex justify-between">
              <span className="text-zinc-500">Operational DB:</span>
              <span className="text-zinc-200">Google Cloud Firestore</span>
            </div>
            <div className="flex justify-between">
              <span className="text-zinc-500">Analytical Memory:</span>
              <span className="text-zinc-200">ClickHouse Cloud Vector</span>
            </div>
            <div className="flex justify-between">
              <span className="text-zinc-500">LLM Reasoning:</span>
              <span className="text-zinc-200">Vertex AI Gemini 2.5 Flash</span>
            </div>
            <div className="flex justify-between">
              <span className="text-zinc-500">Visual Provider:</span>
              <span className="text-zinc-200">{job?.configuration?.visual_provider || "vertex_ai_veo"}</span>
            </div>
          </div>
        </div>

        {/* Job ID & Config */}
        <div className="space-y-2">
          <div className="text-[11px] font-semibold uppercase text-zinc-400 font-sans flex items-center gap-1.5">
            <Database className="w-3.5 h-3.5 text-zinc-400" />
            <span>Job Configuration</span>
          </div>
          <pre className="p-3 rounded-lg bg-zinc-900 border border-zinc-800 text-[11px] text-emerald-400 overflow-x-auto">
            {JSON.stringify(
              {
                job_id: job?.job_id,
                video_id: job?.video_id,
                audience: job?.audience_profile_id,
                status: job?.status,
                progress: job?.progress_percent,
                config: job?.configuration,
              },
              null,
              2
            )}
          </pre>
        </div>

        {/* Real-time SSE Events Raw Feed */}
        <div className="space-y-2">
          <div className="text-[11px] font-semibold uppercase text-zinc-400 font-sans flex items-center gap-1.5">
            <Cpu className="w-3.5 h-3.5 text-zinc-400" />
            <span>Raw Event Stream ({events.length})</span>
          </div>
          <div className="space-y-2 max-h-72 overflow-y-auto">
            {events.map((evt, idx) => (
              <pre
                key={idx}
                className="p-2.5 rounded bg-zinc-900/80 border border-zinc-800/80 text-[10px] text-zinc-400 overflow-x-auto leading-relaxed"
              >
                {JSON.stringify(evt, null, 2)}
              </pre>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
