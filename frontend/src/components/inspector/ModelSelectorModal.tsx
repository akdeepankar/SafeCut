"use client";

import React, { useState } from "react";
import { Modal } from "../common/Modal";
import { Button } from "../common/Button";
import { AVAILABLE_VISUAL_PROVIDERS } from "../../lib/constants";
import { Sparkles, SlidersHorizontal } from "lucide-react";

interface ModelSelectorModalProps {
  isOpen: boolean;
  onClose: () => void;
  planId?: string;
  onRegenerate: (params: { provider?: string; model?: string; instruction?: string }) => Promise<void>;
}

export const ModelSelectorModal: React.FC<ModelSelectorModalProps> = ({
  isOpen,
  onClose,
  planId,
  onRegenerate,
}) => {
  const [provider, setProvider] = useState("vertex_ai_veo");
  const [model, setModel] = useState("veo-3.1-generate-001");
  const [instruction, setInstruction] = useState(
    "Replace this moment with a short warm embrace while keeping both characters moving naturally."
  );
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectedProviderObj =
    AVAILABLE_VISUAL_PROVIDERS.find((p) => p.id === provider) ||
    AVAILABLE_VISUAL_PROVIDERS[0];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setIsLoading(true);
      setError(null);
      await onRegenerate({ provider, model, instruction });
      onClose();
    } catch (err: any) {
      setError(err.message || "Failed to regenerate adaptation");
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Regenerate Safe Alternative"
      description="Configure model settings and give custom adaptation instructions."
      maxWidth="md"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="block text-xs font-semibold uppercase text-zinc-400 mb-1">
            Generation Provider
          </label>
          <select
            value={provider}
            onChange={(e) => {
              const newProv = e.target.value;
              setProvider(newProv);
              const found = AVAILABLE_VISUAL_PROVIDERS.find((p) => p.id === newProv);
              if (found && found.models.length > 0) {
                setModel(found.models[0].id);
              }
            }}
            className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:ring-1 focus:ring-red-500"
          >
            {AVAILABLE_VISUAL_PROVIDERS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs font-semibold uppercase text-zinc-400 mb-1">
            Model Engine
          </label>
          <select
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="w-full bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:ring-1 focus:ring-red-500"
          >
            {selectedProviderObj.models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs font-semibold uppercase text-zinc-400 mb-1">
            Custom Adaptation Instruction
          </label>
          <textarea
            rows={3}
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            placeholder="e.g. Replace this kiss with a friendly shoulder hug..."
            className="w-full bg-zinc-950 border border-zinc-800 rounded-lg p-3 text-xs text-zinc-100 focus:outline-none focus:ring-1 focus:ring-red-500"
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
          <Button type="submit" variant="primary" size="sm" isLoading={isLoading} className="cursor-pointer">
            <Sparkles className="w-3.5 h-3.5" />
            <span>Generate Alternative</span>
          </Button>
        </div>
      </form>
    </Modal>
  );
};
