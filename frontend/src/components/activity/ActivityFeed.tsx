"use client";

import React, { useMemo, useRef, useEffect } from "react";
import { useJob } from "../../context/JobContext";
import { formatActivityEvent } from "../../lib/formatters";
import { SafeCutJobEvent } from "../../types/events";
import {
  Activity,
  ShieldCheck,
  Sparkles,
  AlertCircle,
  FileVideo,
  Cpu,
  CheckCircle2,
  Radio,
  Clock,
} from "lucide-react";

export const ActivityFeed: React.FC = () => {
  const { events, sseStatus } = useJob();
  const scrollRef = useRef<HTMLDivElement>(null);

  const getEventIcon = (type: string) => {
    if (type.includes("DETECTION")) return <ShieldCheck className="w-3.5 h-3.5 text-red-400" />;
    if (type.includes("PLAN") || type.includes("GENERATION") || type.includes("NARRATIVE"))
      return <Sparkles className="w-3.5 h-3.5 text-purple-400" />;
    if (type.includes("REVIEW") || type.includes("FAILED"))
      return <AlertCircle className="w-3.5 h-3.5 text-amber-400" />;
    if (type.includes("RENDER") || type.includes("COMPLETED"))
      return <FileVideo className="w-3.5 h-3.5 text-emerald-400" />;
    if (type.includes("STARTED")) return <Radio className="w-3.5 h-3.5 text-blue-400 animate-pulse" />;
    return <Cpu className="w-3.5 h-3.5 text-zinc-500" />;
  };

  // Filter out redundant consecutive STAGE_PROGRESS events to reduce visual noise
  // while keeping all milestone domain events and stage boundaries
  const displayEvents = useMemo(() => {
    const result: SafeCutJobEvent[] = [];
    const seenStagesWithProgress = new Set<string>();

    for (const evt of events) {
      if (evt.type === "STAGE_PROGRESS" && evt.stage) {
        // Only keep the most recent progress event for each stage in the current view
        if (seenStagesWithProgress.has(evt.stage)) {
          continue;
        }
        seenStagesWithProgress.add(evt.stage);
      }
      result.push(evt);
    }
    return result.slice(0, 50);
  }, [events]);

  // Render subtle live indicator status
  const renderStatusIndicator = () => {
    switch (sseStatus) {
      case "connected":
        return (
          <span className="flex items-center gap-1.5 text-[10px] text-emerald-400 font-medium font-mono">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
              <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
            </span>
            Live
          </span>
        );
      case "reconnecting":
        return (
          <span className="flex items-center gap-1.5 text-[10px] text-amber-400 font-medium font-mono">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-amber-400 opacity-75"></span>
              <span className="relative inline-flex rounded-full h-2 w-2 bg-amber-500"></span>
            </span>
            Reconnecting…
          </span>
        );
      case "connecting":
        return (
          <span className="flex items-center gap-1.5 text-[10px] text-zinc-400 font-mono">
            <span className="h-1.5 w-1.5 rounded-full bg-zinc-400 animate-pulse"></span>
            Connecting…
          </span>
        );
      case "error":
      case "closed":
      default:
        return (
          <span className="flex items-center gap-1.5 text-[10px] text-zinc-500 font-mono">
            <span className="h-1.5 w-1.5 rounded-full bg-zinc-600"></span>
            Offline
          </span>
        );
    }
  };

  return (
    <div className="space-y-3 p-4 bg-zinc-950 flex flex-col h-full">
      <div className="flex items-center justify-between flex-shrink-0">
        <h4 className="text-xs font-semibold uppercase text-zinc-400 tracking-wider flex items-center gap-1.5">
          <Activity className="w-3.5 h-3.5 text-zinc-400" />
          <span>Pipeline Activity</span>
        </h4>
        {renderStatusIndicator()}
      </div>

      <div
        ref={scrollRef}
        className="space-y-2 flex-1 overflow-y-auto pr-1 select-text scroll-smooth min-h-0"
      >
        {displayEvents.length === 0 ? (
          <div className="flex items-center gap-2 text-xs text-zinc-600 italic py-4">
            <Clock className="w-3.5 h-3.5 animate-pulse" />
            <span>Listening for live pipeline events…</span>
          </div>
        ) : (
          displayEvents.map((evt) => {
            const message = formatActivityEvent(evt);
            const key = evt.event_id || `${evt.sequence}_${evt.timestamp}`;
            const timeStr = evt.timestamp
              ? new Date(evt.timestamp).toLocaleTimeString()
              : "";

            return (
              <div
                key={key}
                className="flex items-start gap-2.5 text-xs text-zinc-300 p-2 rounded-lg bg-zinc-900/40 border border-zinc-800/60 transition-all duration-200 hover:border-zinc-700/60"
              >
                <div className="mt-0.5 flex-shrink-0">{getEventIcon(evt.type)}</div>
                <div className="flex-1 min-w-0">
                  <p className="leading-snug text-zinc-200 font-normal">{message}</p>
                  <div className="flex items-center gap-2 mt-1 text-[10px] text-zinc-500 font-mono">
                    {timeStr && <span>{timeStr}</span>}
                    {evt.stage && (
                      <span className="uppercase text-zinc-400 font-medium">
                        [{evt.stage.replace(/_/g, " ")}]
                      </span>
                    )}
                    {evt.sequence !== undefined && (
                      <span className="text-zinc-600">#{evt.sequence}</span>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};

