"use client";

import React, { useState } from "react";
import { cn } from "../../lib/utils";

interface SafeCutVideoFrameProps {
  src: string;
  videoRef?: React.RefObject<HTMLVideoElement | null>;
  onTimeUpdate?: (e: React.SyntheticEvent<HTMLVideoElement>) => void;
  onLoadedMetadata?: (e: React.SyntheticEvent<HTMLVideoElement>) => void;
  onCanPlay?: () => void;
  onError?: () => void;
  playsInline?: boolean;
  muted?: boolean;
  label?: string;
  className?: string;
  labelClassName?: string;
  fitMode?: "fit" | "fill";
  controls?: boolean;
  onDimensionsLoaded?: (width: number, height: number) => void;
}

export const SafeCutVideoFrame: React.FC<SafeCutVideoFrameProps> = ({
  src,
  videoRef,
  onTimeUpdate,
  onLoadedMetadata,
  onCanPlay,
  onError,
  playsInline = true,
  muted = false,
  label,
  className,
  labelClassName,
  fitMode = "fit",
  controls = false,
  onDimensionsLoaded,
}) => {
  const [videoDims, setVideoDims] = useState<{ width: number; height: number } | null>(null);

  const handleLoadedMetadata = (e: React.SyntheticEvent<HTMLVideoElement>) => {
    const video = e.currentTarget;
    if (video.videoWidth && video.videoHeight) {
      setVideoDims({ width: video.videoWidth, height: video.videoHeight });
      if (onDimensionsLoaded) {
        onDimensionsLoaded(video.videoWidth, video.videoHeight);
      }
    }
    if (onLoadedMetadata) {
      onLoadedMetadata(e);
    }
  };

  const aspectRatio = videoDims ? videoDims.width / videoDims.height : undefined;

  return (
    <div
      className={cn(
        "relative flex flex-col items-center justify-center bg-zinc-950/95 w-full h-full min-h-0 overflow-hidden",
        className
      )}
      style={aspectRatio ? { "--video-aspect": aspectRatio } as React.CSSProperties : undefined}
    >
      <video
        ref={videoRef}
        src={src}
        onTimeUpdate={onTimeUpdate}
        onLoadedMetadata={handleLoadedMetadata}
        onCanPlay={onCanPlay}
        onError={onError}
        playsInline={playsInline}
        muted={muted}
        controls={controls}
        className={cn(
          "w-full h-full max-w-full max-h-full transition-all duration-200",
          fitMode === "fill" ? "object-cover" : "object-contain"
        )}
      />
      
      {label && (
        <div
          className={cn(
            "absolute bottom-2 left-2 text-[10px] uppercase font-mono px-2 py-0.5 rounded bg-black/75 text-zinc-300 pointer-events-none z-10 select-none",
            labelClassName
          )}
        >
          {label}
        </div>
      )}
    </div>
  );
};
