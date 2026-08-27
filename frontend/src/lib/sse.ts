import { SafeCutJobEvent, JobEventType } from "../types/events";

export type SSEConnectionStatus = "connecting" | "connected" | "reconnecting" | "error" | "closed";

export type SSEEventHandler = (event: SafeCutJobEvent) => void;
export type SSEStatusHandler = (status: SSEConnectionStatus) => void;

export class SafeCutEventSubscriber {
  private jobId: string;
  private eventSource: EventSource | null = null;
  private lastSequence: number = 0;
  private eventHandlers: Set<SSEEventHandler> = new Set();
  private statusHandlers: Set<SSEStatusHandler> = new Set();
  private reconnectTimer: any = null;
  private isExplicitlyClosed: boolean = false;
  private retryCount: number = 0;
  private maxRetries: number = 10;

  constructor(jobId: string, initialSequence: number = 0) {
    this.jobId = jobId;
    this.lastSequence = initialSequence;
  }

  public subscribe(onEvent: SSEEventHandler, onStatus?: SSEStatusHandler): () => void {
    this.eventHandlers.add(onEvent);
    if (onStatus) this.statusHandlers.add(onStatus);

    if (!this.eventSource && !this.isExplicitlyClosed) {
      this.connect();
    }

    return () => {
      this.eventHandlers.delete(onEvent);
      if (onStatus) this.statusHandlers.delete(onStatus);
      if (this.eventHandlers.size === 0) {
        this.close();
      }
    };
  }

  private processedSequences: Set<number> = new Set();

  private notifyStatus(status: SSEConnectionStatus) {
    this.statusHandlers.forEach((handler) => handler(status));
  }

  private notifyEvent(event: SafeCutJobEvent) {
    if (event.sequence && this.processedSequences.has(event.sequence)) {
      return;
    }
    if (event.sequence) {
      this.processedSequences.add(event.sequence);
    }
    if (event.sequence > this.lastSequence) {
      this.lastSequence = event.sequence;
    }
    this.eventHandlers.forEach((handler) => handler(event));
  }

  public connect() {
    if (this.isExplicitlyClosed) return;
    this.notifyStatus(this.retryCount > 0 ? "reconnecting" : "connecting");

    const query = this.lastSequence > 0 ? `?last_event_id=${this.lastSequence}` : "";
    const url = `/api/jobs/${this.jobId}/events${query}`;

    try {
      this.eventSource = new EventSource(url);

      this.eventSource.onopen = () => {
        this.retryCount = 0;
        this.notifyStatus("connected");
      };

      const handleRawMessage = (typeStr: string, msgEvent: MessageEvent) => {
        try {
          const data = JSON.parse(msgEvent.data);
          const rawType = (data.type || typeStr || "LOG_MESSAGE").toString().toUpperCase();
          const event: SafeCutJobEvent = {
            event_id: data.event_id || `evt_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`,
            job_id: data.job_id || this.jobId,
            video_id: data.video_id,
            type: rawType as JobEventType,
            stage: data.stage,
            timestamp: data.timestamp || new Date().toISOString(),
            sequence: data.sequence !== undefined ? data.sequence : (msgEvent.lastEventId ? parseInt(msgEvent.lastEventId, 10) : ++this.lastSequence),
            payload: data.payload || data,
          };
          this.notifyEvent(event);
        } catch (err) {
          console.warn("[SafeCut SSE] Error parsing event data:", err, msgEvent.data);
        }
      };

      this.eventSource.onmessage = (messageEvent) => {
        handleRawMessage("LOG_MESSAGE", messageEvent);
      };

      // Listen to named custom event types (both uppercase and lowercase)
      const knownEventTypes: JobEventType[] = [
        "JOB_CREATED", "JOB_STARTED", "JOB_COMPLETED", "JOB_FAILED", "JOB_CANCELLED", "JOB_PAUSED", "JOB_RESUMED",
        "STAGE_STARTED", "STAGE_PROGRESS", "STAGE_COMPLETED", "STAGE_FAILED",
        "SCENE_ANALYZED", "DETECTION_CREATED", "DETECTION_DISCOVERED", "DETECTION_UPDATED",
        "NARRATIVE_ANALYSIS_CREATED", "ADAPTATION_PLAN_CREATED", "PLAN_GENERATED",
        "ADAPTATION_EXECUTION_STARTED", "ADAPTATION_EXECUTION_PROGRESS", "ADAPTATION_EXECUTION_COMPLETED", "ADAPTATION_EXECUTION_FAILED",
        "GENERATION_ATTEMPT_STARTED", "GENERATION_ATTEMPT_COMPLETED",
        "VALIDATION_COMPLETED", "VALIDATION_FAILED",
        "HUMAN_REVIEW_REQUIRED", "HUMAN_REVIEW_RESOLVED",
        "RENDER_STARTED", "RENDER_PROGRESS", "RENDER_COMPLETED",
        "TIMELINE_UPDATED", "MANUAL_DETECTION_CREATED", "MANUAL_DETECTION_UPDATED", "MANUAL_DETECTION_DELETED",
        "LOG_MESSAGE", "HEARTBEAT"
      ];

      knownEventTypes.forEach((type) => {
        // Upper case listener
        this.eventSource?.addEventListener(type, (msgEvent: any) => {
          handleRawMessage(type, msgEvent);
        });
        // Lower case listener for backwards compatibility
        this.eventSource?.addEventListener(type.toLowerCase(), (msgEvent: any) => {
          handleRawMessage(type, msgEvent);
        });
      });

      this.eventSource.onerror = (err) => {
        console.warn("[SafeCut SSE] Stream connection issue, attempting reconnect...", err);
        this.notifyStatus("reconnecting");
        this.cleanupEventSource();
        this.scheduleReconnect();
      };
    } catch (err) {
      console.error("[SafeCut SSE] Failed to initialize EventSource:", err);
      this.notifyStatus("error");
      this.scheduleReconnect();
    }
  }

  private cleanupEventSource() {
    if (this.eventSource) {
      this.eventSource.close();
      this.eventSource = null;
    }
  }

  private scheduleReconnect() {
    if (this.isExplicitlyClosed) return;
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);

    if (this.retryCount >= this.maxRetries) {
      this.notifyStatus("error");
      return;
    }

    const backoffMs = Math.min(1000 * Math.pow(1.5, this.retryCount), 10000);
    this.retryCount++;

    this.reconnectTimer = setTimeout(() => {
      this.connect();
    }, backoffMs);
  }

  public close() {
    this.isExplicitlyClosed = true;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.cleanupEventSource();
    this.notifyStatus("closed");
  }
}
