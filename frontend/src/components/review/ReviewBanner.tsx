"use client";

import React from "react";
import { useJob } from "../../context/JobContext";
import { usePlayer } from "../../context/PlayerContext";
import { ShieldAlert, ArrowRight, CheckCircle2 } from "lucide-react";
import { Button } from "../common/Button";
import { formatTime } from "../../lib/formatters";

export const ReviewBanner: React.FC = () => {
  const { reviewItems, openReview } = useJob();

  const pendingReviews = reviewItems.filter((r) => r.status === "PENDING");

  if (pendingReviews.length === 0) return null;

  const firstPending = pendingReviews[0];

  const handleReviewClick = () => {
    openReview(firstPending);
  };

  return (
    <div className="bg-amber-950/40 border-b border-amber-500/40 px-4 py-2.5 flex items-center justify-between text-xs text-amber-200">
      <div className="flex items-center gap-2.5">
        <div className="w-6 h-6 rounded-full bg-amber-500/20 border border-amber-500/40 flex items-center justify-center text-amber-400">
          <ShieldAlert className="w-3.5 h-3.5" />
        </div>
        <div>
          <span className="font-semibold text-amber-100">
            SafeCut Needs Your Decision ({pendingReviews.length} item{pendingReviews.length > 1 ? "s" : ""})
          </span>
          <span className="hidden sm:inline text-amber-300/80 ml-2">
            An alternative was generated, but requires human creative verification before rendering.
          </span>
        </div>
      </div>

      <div className="flex items-center gap-2">
        <Button
          size="sm"
          variant="secondary"
          onClick={handleReviewClick}
          className="bg-amber-500/20 hover:bg-amber-500/30 text-amber-200 border-amber-500/40 cursor-pointer h-7 text-xs"
        >
          <span>Review {firstPending.start_ms !== undefined ? formatTime(firstPending.start_ms, false) : "Moment"}</span>
          <ArrowRight className="w-3.5 h-3.5 ml-1" />
        </Button>
      </div>
    </div>
  );
};
