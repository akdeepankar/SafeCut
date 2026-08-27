"use client";

import React, { useState } from "react";
import { Modal } from "../common/Modal";
import { Button } from "../common/Button";
import { formatTime } from "../../lib/formatters";
import { BookmarkPlus } from "lucide-react";

interface ManualDetectionModalProps {
  isOpen: boolean;
  onClose: () => void;
  startMs: number;
  endMs: number;
  onCreate: (data: {
    start_ms: number;
    end_ms: number;
    category: string;
    instruction: string;
    severity?: string;
  }) => Promise<void>;
}

export const ManualDetectionModal: React.FC<ManualDetectionModalProps> = ({
  isOpen,
  onClose,
  startMs,
  endMs,
  onCreate,
}) => {
  const [category, setCategory] = useState("INTIMACY");
  const [severity, setSeverity] = useState("medium");
  const [instruction, setInstruction] = useState("Replace this moment with a gentle hug.");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setIsLoading(true);
      setError(null);
      await onCreate({
        start_ms: startMs,
        end_ms: endMs,
        category,
        severity,
        instruction,
      });
      onClose();
    } catch (err: any) {
      setError(err.message || "Failed to add manual detection");
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Mark Missed Moment"
      description="Manually designate a timeline interval for SafeCut to adapt."
      maxWidth="md"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {/* Selected Interval Tag */}
        <div className="p-3 rounded-lg bg-zinc-950 border border-zinc-800 flex items-center justify-between text-xs">
          <span className="text-zinc-400">Selected Interval:</span>
          <span className="font-mono text-cyan-400 font-semibold">
            {formatTime(startMs, true)} → {formatTime(endMs, true)}
          </span>
        </div>

        <div>
          <label className="block text-xs font-semibold uppercase text-zinc-400 mb-1">
            Category
          </label>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:ring-1 focus:ring-cyan-500"
          >
            <option value="INTIMACY">Intimacy & Romance</option>
            <option value="VIOLENCE">Violence & Action</option>
            <option value="PROFANITY">Language & Dialogue</option>
            <option value="SUBSTANCE">Substance & Alcohol</option>
            <option value="FRIGHTENING">Frightening / Horror</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-semibold uppercase text-zinc-400 mb-1">
            Desired SafeCut Action & Instruction
          </label>
          <textarea
            rows={3}
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            placeholder="e.g. Replace this action with an implied camera cutaway..."
            className="w-full bg-zinc-950 border border-zinc-800 rounded-lg p-3 text-xs text-zinc-100 focus:outline-none focus:ring-1 focus:ring-cyan-500"
          />
        </div>

        {error && (
          <div className="p-2.5 rounded bg-red-950/40 border border-red-500/30 text-xs text-red-300">
            {error}
          </div>
        )}

        <div className="pt-2 flex justify-end gap-2">
          <Button type="button" variant="ghost" size="sm" onClick={onClose} disabled={isLoading}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="sm" isLoading={isLoading} className="bg-cyan-600 hover:bg-cyan-500 cursor-pointer">
            <BookmarkPlus className="w-3.5 h-3.5" />
            <span>Add SafeCut Marker</span>
          </Button>
        </div>
      </form>
    </Modal>
  );
};
