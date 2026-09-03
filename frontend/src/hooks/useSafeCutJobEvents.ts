"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { SafeCutJobEvent, JobEventType } from "../types/events";
import { useAuth } from "../context/AuthContext";

export type SSEConnectionStatus = "connecting" | "connected" | "reconnecting" | "error" | "closed";

export interface UseSafeCutJobEventsOptions {
  onEvent?: (event: SafeCutJobEvent) => void;
  onStatus?: (status: SSEConnectionStatus) => void;
  enabled?: boolean;
}

const CANONICAL_EVENT_TYPES: JobEventType[] = [
  "JOB_CREATED",
  "JOB_STARTED",
  "JOB_COMPLETED",
  "JOB_FAILED",
  "JOB_CANCELLED",
  "JOB_PAUSED",
  "JOB_RESUMED",
  "STAGE_STARTED",
  "STAGE_PROGRESS",
  "STAGE_COMPLETED",
  "STAGE_FAILED",
  "SCENE_ANALYZED",
  "DETECTION_CREATED",
  "DETECTION_DISCOVERED",
  "DETECTION_UPDATED",
  "NARRATIVE_ANALYSIS_CREATED",
  "ADAPTATION_PLAN_CREATED",
  "PLAN_GENERATED",
  "ADAPTATION_EXECUTION_STARTED",
  "ADAPTATION_EXECUTION_PROGRESS",
  "ADAPTATION_EXECUTION_COMPLETED",
  "ADAPTATION_EXECUTION_FAILED",
  "GENERATION_ATTEMPT_STARTED",
  "GENERATION_ATTEMPT_COMPLETED",
  "VALIDATION_COMPLETED",
  "VALIDATION_FAILED",
  "HUMAN_REVIEW_REQUIRED",
  "HUMAN_REVIEW_RESOLVED",
  "RENDER_STARTED",
  "RENDER_PROGRESS",
  "RENDER_COMPLETED",
  "TIMELINE_UPDATED",
  "MANUAL_DETECTION_CREATED",
  "MANUAL_DETECTION_UPDATED",
  "MANUAL_DETECTION_DELETED",
  "LOG_MESSAGE",
  "HEARTBEAT",
];

export function useSafeCutJobEvents(
  jobId: string | null | undefined,
  options: UseSafeCutJobEventsOptions = {}
) {
  const { onEvent, onStatus, enabled = true } = options;

  const [status, setStatus] = useState<SSEConnectionStatus>("connecting");

  // Keep latest callbacks in refs so changing function identity doesn't restart EventSource
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  const onStatusRef = useRef(onStatus);
  onStatusRef.current = onStatus;

  const abortControllerRef = useRef<AbortController | null>(null);
  const processedSequencesRef = useRef<Set<number>>(new Set());
  const processedEventIdsRef = useRef<Set<string>>(new Set());
  const lastSequenceRef = useRef<number>(0);
  const reconnectTimerRef = useRef<NodeJS.Timeout | null>(null);
  const retryCountRef = useRef<number>(0);

  const updateStatus = useCallback((newStatus: SSEConnectionStatus) => {
    setStatus(newStatus);
    if (onStatusRef.current) {
      onStatusRef.current(newStatus);
    }
  }, []);

  const handleIncomingMessage = useCallback((typeStr: string, msgEvent: MessageEvent) => {
    try {
      const data = typeof msgEvent.data === "string" ? JSON.parse(msgEvent.data) : msgEvent.data;
      if (!data) return;

      const rawType = (data.type || typeStr || "LOG_MESSAGE").toString().toUpperCase() as JobEventType;
      if (rawType === "HEARTBEAT") {
        return;
      }

      const seq: number = data.sequence !== undefined
        ? Number(data.sequence)
        : msgEvent.lastEventId
        ? parseInt(msgEvent.lastEventId, 10)
        : ++lastSequenceRef.current;

      const eventId: string = data.event_id || `evt_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;

      // Deduplicate by sequence number or event_id
      if (seq > 0 && processedSequencesRef.current.has(seq)) {
        return;
      }
      if (eventId && processedEventIdsRef.current.has(eventId)) {
        return;
      }

      if (seq > 0) {
        processedSequencesRef.current.add(seq);
      }
      if (eventId) {
        processedEventIdsRef.current.add(eventId);
      }
      if (seq > lastSequenceRef.current) {
        lastSequenceRef.current = seq;
      }

      const normalizedEvent: SafeCutJobEvent = {
        event_id: eventId,
        job_id: data.job_id || (jobId || ""),
        video_id: data.video_id,
        type: rawType,
        stage: data.stage,
        timestamp: data.timestamp || new Date().toISOString(),
        sequence: seq,
        payload: data.payload || data,
      };

      if (process.env.NODE_ENV !== "production") {
        console.log(`[SafeCut SSE] event: ${normalizedEvent.type} (#${normalizedEvent.sequence})`, normalizedEvent);
      }

      if (onEventRef.current) {
        onEventRef.current(normalizedEvent);
      }
    } catch (err) {
      console.warn("[SafeCut SSE] Error parsing event data:", err, msgEvent.data);
    }
  }, [jobId]);

  const { user } = useAuth();

  const connect = useCallback(() => {
    if (!jobId || !enabled) return;

    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }

    const query = lastSequenceRef.current > 0 ? `?last_event_id=${lastSequenceRef.current}` : "";
    const apiBase = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
    const url = `${apiBase}/api/jobs/${jobId}/events${query}`;

    updateStatus(retryCountRef.current > 0 ? "reconnecting" : "connecting");

    const controller = new AbortController();
    abortControllerRef.current = controller;

    const startStream = async () => {
      try {
        console.log("[SafeCut SSE] Firebase user resolved:", user?.uid);
        const token = user ? await user.getIdToken() : "";
        console.log("[SafeCut SSE] token acquired");
        console.log("[SafeCut SSE] opening authenticated stream");

        const response = await fetch(url, {
          signal: controller.signal,
          headers: {
            "Authorization": `Bearer ${token}`,
            "Accept": "text/event-stream",
            "Last-Event-ID": lastSequenceRef.current > 0 ? String(lastSequenceRef.current) : "",
          },
        });

        if (!response.ok) {
          throw new Error(`SSE stream failed with status ${response.status}`);
        }

        console.log("[SafeCut SSE] HTTP 200");
        updateStatus("connected");
        retryCountRef.current = 0;

        const reader = response.body?.getReader();
        if (!reader) {
          throw new Error("No readable stream on response body");
        }

        const decoder = new TextDecoder();
        let buffer = "";

        while (!controller.signal.aborted) {
          const { value, done } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() || "";

          let currentEvent = { type: "LOG_MESSAGE", id: "", data: "" };

          for (const line of lines) {
            const trimmed = line.trim();
            if (!trimmed) {
              if (currentEvent.data) {
                const msgEvent = {
                  data: currentEvent.data,
                  lastEventId: currentEvent.id || String(lastSequenceRef.current),
                } as MessageEvent;
                console.log("[SafeCut SSE] event #" + currentEvent.id + " / type: " + currentEvent.type);
                handleIncomingMessage(currentEvent.type, msgEvent);
              }
              currentEvent = { type: "LOG_MESSAGE", id: "", data: "" };
              continue;
            }

            if (trimmed.startsWith("event:")) {
              currentEvent.type = trimmed.substring(6).trim();
            } else if (trimmed.startsWith("data:")) {
              currentEvent.data = trimmed.substring(5).trim();
            } else if (trimmed.startsWith("id:")) {
              currentEvent.id = trimmed.substring(3).trim();
            }
          }
        }
      } catch (err: any) {
        if (err.name === "AbortError" || controller.signal.aborted) {
          console.log("[SafeCut SSE] Stream aborted manually.");
          return;
        }

        console.warn("[SafeCut SSE] Connection error, scheduling reconnect...", err);
        updateStatus("reconnecting");

        if (abortControllerRef.current) {
          abortControllerRef.current.abort();
          abortControllerRef.current = null;
        }

        if (reconnectTimerRef.current) {
          clearTimeout(reconnectTimerRef.current);
        }

        const backoffMs = Math.min(1000 * Math.pow(1.5, retryCountRef.current), 8000);
        retryCountRef.current += 1;

        reconnectTimerRef.current = setTimeout(() => {
          connect();
        }, backoffMs);
      }
    };

    startStream();
  }, [jobId, enabled, updateStatus, handleIncomingMessage, user]);

  useEffect(() => {
    if (!jobId || !enabled) {
      updateStatus("closed");
      return;
    }

    connect();

    return () => {
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
        abortControllerRef.current = null;
      }
      updateStatus("closed");
    };
  }, [jobId, enabled, connect, updateStatus]);

  const reconnect = useCallback(() => {
    retryCountRef.current = 0;
    connect();
  }, [connect]);

  return {
    status,
    reconnect,
    lastSequence: lastSequenceRef.current,
  };
}
