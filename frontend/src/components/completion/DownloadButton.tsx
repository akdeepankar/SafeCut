"use client";

import React, { useState } from "react";
import { Download, AlertCircle } from "lucide-react";
import { Button } from "../common/Button";
import { api } from "../../lib/api";

interface DownloadButtonProps {
  renderId?: string;
  outputUrl?: string;
  fileName?: string;
  className?: string;
}

export const DownloadButton: React.FC<DownloadButtonProps> = ({
  renderId,
  outputUrl,
  fileName = "safecut-adapted-video.mp4",
  className,
}) => {
  const [isDownloading, setIsDownloading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleDownload = async () => {
    if (!renderId && !outputUrl) return;

    try {
      setIsDownloading(true);
      setErrorMessage(null);

      let downloadUrl = "";
      let name = fileName;

      if (renderId) {
        try {
          const response = await api.getVisualRenderDownloadUrl(renderId);
          if (response?.url) {
            downloadUrl = response.url;
            name = response.filename || fileName;
          }
        } catch (e) {
          console.warn("[DownloadButton] getVisualRenderDownloadUrl error, falling back to outputUrl/mediaUrl:", e);
        }
      }

      if (!downloadUrl && renderId) {
        try {
          const media = await api.getRenderMediaUrl(renderId);
          if (media?.url) {
            downloadUrl = media.url;
          }
        } catch (e) {
          console.warn("[DownloadButton] getRenderMediaUrl fallback error:", e);
        }
      }

      if (!downloadUrl && outputUrl) {
        downloadUrl = outputUrl;
      }

      if (!downloadUrl) {
        throw new Error("Couldn't prepare the video download URL.");
      }

      // Browser-native direct download with attachment disposition
      const link = document.createElement("a");
      link.href = downloadUrl;
      link.download = name;
      link.target = "_blank";
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    } catch (err: any) {
      console.error("[DownloadButton] Download flow failed:", err);
      setErrorMessage(err.message || "Failed to download video file.");
    } finally {
      setIsDownloading(false);
    }
  };

  if (!renderId && !outputUrl) return null;

  return (
    <div className="flex flex-col items-end">
      <Button
        size="sm"
        variant="primary"
        onClick={handleDownload}
        isLoading={isDownloading}
        className={className}
      >
        <Download className="w-4 h-4 mr-1" />
        <span>Download SafeCut Video</span>
      </Button>

      {errorMessage && (
        <span className="text-[10px] text-red-400 mt-1 flex items-center gap-1">
          <AlertCircle className="w-3 h-3" /> {errorMessage}
        </span>
      )}
    </div>
  );
};
