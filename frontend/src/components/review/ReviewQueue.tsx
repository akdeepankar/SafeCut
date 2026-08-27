"use client";

import React from "react";
import { useJob } from "../../context/JobContext";
import { usePlayer } from "../../context/PlayerContext";
import { formatTime } from "../../lib/formatters";
import { ShieldAlert, CheckCircle2, Clock, Check, X, RefreshCw } from "lucide-react";
import { Button } from "../common/Button";
import { Badge } from "../common/Badge";

export const ReviewQueue: React.FC = () => {
  const { reviewItems, resolveReview, openReview } = useJob();

  if (reviewItems.length === 0) {
    return (
      <div className="p-6 text-center text-xs text-zinc-500 bg-zinc-950">
        <CheckCircle2 className="w-6 h-6 mx-auto mb-2 text-emerald-500" />
        <span className="font-medium text-zinc-300">All Checks Passed</span>
        <p className="mt-1">No items currently require human creative review.</p>
      </div>
    );
  }

  return (
    <div className="space-y-3 p-4 bg-zinc-950">
      <div className="flex items-center justify-between">
        <h4 className="text-xs font-semibold uppercase text-zinc-400 tracking-wider">
          Review Queue ({reviewItems.filter((r) => r.status === "PENDING").length} Pending)
        </h4>
      </div>

      <div className="space-y-2">
        {reviewItems.map((item) => {
          const isPending = item.status === "PENDING";
          return (
            <div
              key={item.review_id}
              className="p-3.5 rounded-xl border border-zinc-800 bg-zinc-900/60 space-y-2.5"
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Badge variant={isPending ? "orange" : "green"} size="sm">
                    {isPending ? "Needs Review" : "Approved"}
                  </Badge>
                  {item.start_ms !== undefined && (
                    <button
                      type="button"
                      onClick={() => openReview(item)}
                      className="font-mono text-xs text-zinc-300 hover:text-white underline cursor-pointer"
                    >
                      {formatTime(item.start_ms, false)}
                    </button>
                  )}
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => openReview(item)}
                  className="text-[11px] h-6 py-0 px-2 text-purple-300 hover:text-purple-100 hover:bg-purple-950/40 cursor-pointer"
                >
                  Review
                </Button>
              </div>

              <p className="text-xs text-zinc-300 leading-relaxed">{item.reason}</p>

              {isPending && (
                <div className="flex gap-2 pt-1">
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={() => resolveReview(item.review_id, { action: "APPROVE", note: "Approved in queue" })}
                    className="flex-1 text-xs py-1 cursor-pointer bg-emerald-600 hover:bg-emerald-500 text-white"
                  >
                    <Check className="w-3.5 h-3.5" />
                    <span>Approve</span>
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => resolveReview(item.review_id, { action: "KEEP_ORIGINAL", note: "Keep original footage" })}
                    className="flex-1 text-xs py-1 cursor-pointer"
                  >
                    <span>Keep Original</span>
                  </Button>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
