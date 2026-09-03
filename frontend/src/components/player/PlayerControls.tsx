"use client";

import React from "react";
import {
  Play,
  Pause,
  Volume2,
  VolumeX,
  Maximize2,
  RotateCcw,
  Sparkles,
  Film,
  Columns2,
} from "lucide-react";
import { usePlayer } from "../../context/PlayerContext";
import { useJob } from "../../context/JobContext";
import { DownloadButton } from "../completion/DownloadButton";
import { formatTime } from "../../lib/formatters";
import { cn } from "../../lib/utils";

interface PlayerControlsProps {
  onToggleFullscreen?: () => void;
  hasSafecutRender?: boolean;
}

export const PlayerControls: React.FC<PlayerControlsProps> = ({
  onToggleFullscreen,
  hasSafecutRender = false,
}) => {
  const { job } = useJob();
  const {
    currentTimeMs,
    durationMs,
    isPlaying,
    volume,
    isMuted,
    playbackMode,
    safecutVideoUrl,
    togglePlay,
    seekTo,
    setVolume,
    toggleMute,
    setPlaybackMode,
    fitMode,
    setFitMode,
  } = usePlayer();

  const canPlaySafecut = Boolean(
    hasSafecutRender ||
    safecutVideoUrl ||
    job?.final_output_url ||
    job?.final_render_id ||
    job?.status === "COMPLETED"
  );

  const handleSeekChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = parseFloat(e.target.value);
    seekTo(val * 1000);
  };

  const currentSeconds = currentTimeMs / 1000;
  const totalSeconds = durationMs / 1000;

  return (
    <div className="bg-gradient-to-t from-black/90 via-black/60 to-transparent p-3 sm:p-4 space-y-2">
      {/* Scrubber Progress Bar */}
      <div className="group relative flex items-center cursor-pointer">
        <input
          type="range"
          min={0}
          max={totalSeconds > 0 ? totalSeconds : 32}
          step={0.05}
          value={currentSeconds}
          onChange={handleSeekChange}
          className="w-full h-1.5 bg-zinc-700/80 rounded-lg appearance-none cursor-pointer accent-red-500 focus:outline-none focus:ring-0 group-hover:h-2 transition-all"
        />
      </div>

      {/* Main Control Row */}
      <div className="flex items-center justify-between text-xs text-zinc-300">
        {/* Left: Play/Pause, Replay, Time */}
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={togglePlay}
            className="p-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-white transition focus:outline-none focus:ring-1 focus:ring-red-500 cursor-pointer"
            aria-label={isPlaying ? "Pause" : "Play"}
          >
            {isPlaying ? <Pause className="w-4 h-4 fill-current" /> : <Play className="w-4 h-4 fill-current ml-0.5" />}
          </button>

          <button
            type="button"
            onClick={() => seekTo(0)}
            className="p-1 text-zinc-400 hover:text-zinc-200 transition"
            title="Rewind to start"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>

          {/* Time Display */}
          <div className="font-mono text-zinc-300 tracking-wider text-[11px] select-none">
            <span className="text-white font-semibold">{formatTime(currentTimeMs, false)}</span>
            <span className="text-zinc-500 mx-1">/</span>
            <span className="text-zinc-400">{formatTime(durationMs, false)}</span>
          </div>
        </div>

        {/* Center: Version Selector (Original vs SafeCut vs Side-by-Side) */}
        <div className="flex items-center p-0.5 rounded-lg bg-zinc-900 border border-zinc-800">
          <button
            type="button"
            onClick={() => setPlaybackMode("original")}
            className={cn(
              "px-2.5 py-1 rounded-md text-[11px] font-medium transition flex items-center gap-1.5 cursor-pointer",
              playbackMode === "original"
                ? "bg-zinc-800 text-white shadow-sm"
                : "text-zinc-400 hover:text-zinc-200"
            )}
            title="Watch original unmodified source footage"
          >
            <Film className="w-3 h-3 text-zinc-400" />
            <span>Original</span>
          </button>

          <button
            type="button"
            onClick={() => canPlaySafecut && setPlaybackMode("safecut")}
            disabled={!canPlaySafecut}
            className={cn(
              "px-2.5 py-1 rounded-md text-[11px] font-medium transition flex items-center gap-1.5",
              !canPlaySafecut
                ? "opacity-40 cursor-not-allowed text-zinc-500"
                : playbackMode === "safecut"
                ? "bg-red-600 text-white shadow-sm cursor-pointer"
                : "text-zinc-400 hover:text-zinc-200 cursor-pointer"
            )}
            title={
              canPlaySafecut
                ? "Watch SafeCut adapted version with changes applied"
                : "Available after render"
            }
          >
            <Sparkles className={cn("w-3 h-3", canPlaySafecut ? "text-red-200" : "text-zinc-500")} />
            <span>SafeCut</span>
          </button>

          {canPlaySafecut && (
            <button
              type="button"
              onClick={() => setPlaybackMode("side_by_side")}
              className={cn(
                "px-2 py-1 rounded-md text-[11px] font-medium transition flex items-center gap-1 cursor-pointer",
                playbackMode === "side_by_side"
                  ? "bg-zinc-800 text-white shadow-sm"
                  : "text-zinc-400 hover:text-zinc-200"
              )}
              title="Side-by-side comparison"
            >
              <Columns2 className="w-3 h-3 text-zinc-400" />
              <span className="hidden sm:inline">Compare</span>
            </button>
          )}
        </div>

        {/* Right: Download, Volume & Fullscreen */}
        <div className="flex items-center gap-2 sm:gap-3">
          {canPlaySafecut && (
            <DownloadButton
              renderId={job?.final_render_id}
              outputUrl={job?.final_output_url || safecutVideoUrl || undefined}
              className="h-7 px-2.5 text-[11px] bg-red-600 hover:bg-red-500 text-white font-medium cursor-pointer"
            />
          )}

          {/* Fit/Fill Toggle */}
          <div className="flex items-center p-0.5 rounded-lg bg-zinc-900 border border-zinc-800">
            <button
              type="button"
              onClick={() => setFitMode("fit")}
              className={cn(
                "px-2 py-0.5 rounded-md text-[10px] font-medium transition cursor-pointer",
                fitMode === "fit"
                  ? "bg-zinc-800 text-white shadow-sm"
                  : "text-zinc-500 hover:text-zinc-300"
              )}
              title="Fit video to screen (contain)"
            >
              Fit
            </button>
            <button
              type="button"
              onClick={() => setFitMode("fill")}
              className={cn(
                "px-2 py-0.5 rounded-md text-[10px] font-medium transition cursor-pointer",
                fitMode === "fill"
                  ? "bg-zinc-800 text-white shadow-sm"
                  : "text-zinc-500 hover:text-zinc-300"
              )}
              title="Fill screen with video (cover)"
            >
              Fill
            </button>
          </div>

          <div className="flex items-center gap-1.5 group">
            <button
              type="button"
              onClick={toggleMute}
              className="p-1 text-zinc-400 hover:text-zinc-200 transition"
              aria-label={isMuted ? "Unmute" : "Mute"}
            >
              {isMuted || volume === 0 ? (
                <VolumeX className="w-4 h-4 text-red-400" />
              ) : (
                <Volume2 className="w-4 h-4" />
              )}
            </button>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={isMuted ? 0 : volume}
              onChange={(e) => setVolume(parseFloat(e.target.value))}
              className="w-16 h-1 bg-zinc-700 rounded-lg appearance-none cursor-pointer accent-zinc-300"
            />
          </div>

          {onToggleFullscreen && (
            <button
              type="button"
              onClick={onToggleFullscreen}
              className="p-1 text-zinc-400 hover:text-zinc-200 transition"
              title="Fullscreen"
            >
              <Maximize2 className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
