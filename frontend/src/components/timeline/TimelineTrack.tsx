"use client";

import React from "react";
import { TimelineItem } from "../../types/job";
import { TimelineRegion } from "./TimelineRegion";

interface TimelineTrackProps {
  name: string;
  items: TimelineItem[];
  videoDurationMs: number;
  selectedItemId: string | null;
  onSelectItem: (item: TimelineItem) => void;
  icon?: React.ReactNode;
}

export const TimelineTrack: React.FC<TimelineTrackProps> = ({
  name,
  items,
  videoDurationMs,
  selectedItemId,
  onSelectItem,
  icon,
}) => {
  return (
    <div className="flex items-center h-10 border-b border-zinc-800/60 hover:bg-zinc-900/20 transition-colors">
      {/* Track Header Title */}
      <div className="w-28 sm:w-36 flex-shrink-0 px-3 flex items-center gap-1.5 text-zinc-400 text-xs font-medium select-none border-r border-zinc-800/80">
        {icon}
        <span className="truncate">{name}</span>
        {items.length > 0 && (
          <span className="text-[10px] text-zinc-500 bg-zinc-900 px-1 rounded ml-auto">
            {items.length}
          </span>
        )}
      </div>

      {/* Track Lane Content */}
      <div className="relative flex-1 h-full">
        {items.map((item) => (
          <TimelineRegion
            key={item.id}
            item={item}
            videoDurationMs={videoDurationMs}
            isSelected={selectedItemId === item.id}
            onSelect={onSelectItem}
          />
        ))}
      </div>
    </div>
  );
};
