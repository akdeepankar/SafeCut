"use client";

import React from "react";
import Link from "next/link";
import { useJob } from "../../context/JobContext";
import {
  Shield,
  ArrowLeft,
  Terminal,
  RefreshCw,
  XCircle,
  Sparkles,
  Users,
  Film,
} from "lucide-react";
import { Badge } from "../common/Badge";
import { Button } from "../common/Button";
import { DownloadButton } from "../completion/DownloadButton";
import { cn } from "../../lib/utils";

export const EditorHeader: React.FC = () => {
  const {
    job,
    video,
    setShowTechnicalDrawer,
    showTechnicalDrawer,
    retryStage,
    cancelCurrentJob,
    jobId,
  } = useJob();

  const videoTitle = video?.title || `Video ${video?.external_id || job?.video_id || "Adaptation"}`;
  const audience = job?.audience_profile_id || "FAMILY";
  const status = job?.status || "RUNNING";
  const isCompleted = status === "COMPLETED";

  const getStatusBadgeVariant = () => {
    switch (status) {
      case "COMPLETED":
        return "green";
      case "WAITING_FOR_REVIEW":
        return "orange";
      case "FAILED":
      case "CANCELLED":
        return "red";
      default:
        return "zinc";
    }
  };

  return (
    <header className="h-14 border-b border-zinc-800 bg-zinc-950 px-4 flex items-center justify-between z-30 select-none">
      {/* Left: Back & Video Info */}
      <div className="flex items-center gap-3 min-w-0">
        <Link
          href="/"
          className="text-zinc-400 hover:text-zinc-100 p-1.5 rounded-lg hover:bg-zinc-900 transition flex items-center"
          title="Back to Landing"
        >
          <ArrowLeft className="w-4 h-4" />
        </Link>

        <div className="flex items-center gap-2 min-w-0">
          <div className="w-6 h-6 rounded bg-gradient-to-br from-red-600 to-rose-700 flex items-center justify-center text-white flex-shrink-0">
            <Film className="w-3.5 h-3.5" />
          </div>

          <h1 className="text-sm font-semibold text-zinc-100 truncate max-w-[200px] sm:max-w-xs md:max-w-md">
            {videoTitle}
          </h1>

          <Badge variant="zinc" size="sm" className="hidden sm:inline-flex items-center gap-1">
            <Users className="w-3 h-3 text-zinc-400" />
            <span>{audience}</span>
          </Badge>

          <Badge variant={getStatusBadgeVariant()} size="sm">
            {status.replace(/_/g, " ")}
          </Badge>
        </div>
      </div>

      {/* Right: Actions, Technical Inspector & Download */}
      <div className="flex items-center gap-2">
        {/* Retry / Cancel if applicable */}
        {status === "FAILED" && (
          <Button
            size="sm"
            variant="danger"
            onClick={() => retryStage()}
            className="text-xs h-8 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </Button>
        )}

        {status === "RUNNING" && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => cancelCurrentJob()}
            className="text-xs h-8 text-zinc-500 hover:text-red-400 cursor-pointer hidden md:flex"
          >
            <XCircle className="w-3.5 h-3.5" />
            <span>Cancel</span>
          </Button>
        )}

        {/* Technical Drawer Trigger */}
        <Button
          size="sm"
          variant="subtle"
          onClick={() => setShowTechnicalDrawer(!showTechnicalDrawer)}
          className={cn(
            "text-xs h-8 cursor-pointer",
            showTechnicalDrawer ? "bg-zinc-800 text-white" : "text-zinc-400"
          )}
          title="Open Developer & Event Inspector"
        >
          <Terminal className="w-3.5 h-3.5 text-zinc-400" />
          <span className="hidden sm:inline">Inspector</span>
        </Button>

        {/* Download Final Video */}
        {(isCompleted || Boolean(job?.final_render_id || job?.final_output_url)) && (
          <DownloadButton
            renderId={job?.final_render_id}
            outputUrl={job?.final_output_url}
            className="h-8 text-xs cursor-pointer shadow-md bg-red-600 hover:bg-red-500 text-white font-medium"
          />
        )}
      </div>
    </header>
  );
};
