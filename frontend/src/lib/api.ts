import {
  CreateJobRequest,
  CreateJobResponse,
  SafeCutJob,
  JobSnapshot,
  TimelineResponse,
  ReviewItem,
  ReviewActionRequest,
  ManualDetection,
  ManualDetectionCreateRequest,
  ManualDetectionUpdateRequest,
} from "../types/job";
import { SafeCutJobEvent } from "../types/events";
import { AudienceProfile } from "../types/audience";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "";

class SafeCutApiClient {
  private async request<T>(path: string, options: RequestInit = {}): Promise<T> {
    const url = `${API_BASE}${path}`;
    
    // Obtain Firebase ID Token automatically on demand
    let token: string | null = null;
    try {
      const { auth } = await import("./firebase");
      if (auth.currentUser) {
        token = await auth.currentUser.getIdToken();
      }
    } catch (err) {
      console.warn("Failed to retrieve Firebase ID token:", err);
    }

    const headers = {
      "Content-Type": "application/json",
      Accept: "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    };

    const res = await fetch(url, {
      ...options,
      headers,
    });

    if (!res.ok) {
      let errorMessage = `HTTP error ${res.status}`;
      try {
        const errorJson = await res.json();
        errorMessage = errorJson.detail || errorJson.message || errorMessage;
      } catch {
        // use fallback text
      }
      throw new Error(errorMessage);
    }

    return (await res.json()) as T;
  }

  // Projects
  async createProject(req: {
    source_url: string;
    audience_profile_id: string;
    precision?: string;
    auto_execute_low_risk?: boolean;
    pause_before_generation?: boolean;
    visual_provider?: string;
    visual_model?: string;
  }): Promise<any> {
    return this.request<any>("/api/projects", {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  async listProjects(): Promise<any[]> {
    return this.request<any[]>("/api/projects");
  }

  async getProject(projectId: string): Promise<any> {
    return this.request<any>(`/api/projects/${projectId}`);
  }

  async getProjectSnapshot(projectId: string): Promise<any> {
    return this.request<any>(`/api/projects/${projectId}/snapshot`);
  }

  async patchProject(projectId: string, req: { title?: string; audience_profile_id?: string }): Promise<any> {
    return this.request<any>(`/api/projects/${projectId}`, {
      method: "PATCH",
      body: JSON.stringify(req),
    });
  }

  async upgradeGuestSession(guestUid: string): Promise<any> {
    return this.request<any>("/api/projects/upgrade-guest", {
      method: "POST",
      body: JSON.stringify({ guest_uid: guestUid }),
    });
  }

  async deleteProject(projectId: string): Promise<any> {
    return this.request<any>(`/api/projects/${projectId}`, {
      method: "DELETE",
    });
  }

  // Jobs
  async createJob(req: CreateJobRequest): Promise<CreateJobResponse> {
    return this.request<CreateJobResponse>("/api/jobs", {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  async getJob(jobId: string): Promise<SafeCutJob> {
    return this.request<SafeCutJob>(`/api/jobs/${jobId}`);
  }

  async getSnapshot(jobId: string): Promise<JobSnapshot> {
    return this.request<JobSnapshot>(`/api/jobs/${jobId}/snapshot`);
  }

  async getTimeline(jobId: string): Promise<TimelineResponse> {
    return this.request<TimelineResponse>(`/api/jobs/${jobId}/timeline`);
  }

  async getTimelineItemDetail(jobId: string, itemId: string): Promise<Record<string, any>> {
    return this.request<Record<string, any>>(`/api/jobs/${jobId}/timeline/${itemId}`);
  }

  async getEventHistory(jobId: string, afterSequence?: number): Promise<SafeCutJobEvent[]> {
    const query = afterSequence !== undefined ? `?after_sequence=${afterSequence}` : "";
    return this.request<SafeCutJobEvent[]>(`/api/jobs/${jobId}/events/history${query}`);
  }

  // Review Items
  async listReviewItems(jobId: string): Promise<ReviewItem[]> {
    return this.request<ReviewItem[]>(`/api/jobs/${jobId}/review-items`);
  }

  async resolveReviewItem(jobId: string, reviewId: string, actionReq: ReviewActionRequest): Promise<ReviewItem> {
    return this.request<ReviewItem>(`/api/jobs/${jobId}/review-items/${reviewId}`, {
      method: "POST",
      body: JSON.stringify(actionReq),
    });
  }

  // Regeneration & Retry
  async regenerateAdaptation(
    jobId: string,
    planId: string,
    params: {
      provider?: string;
      model?: string;
      instruction?: string;
      duration_sec?: number;
      trim_start_ms?: number;
      trim_end_ms?: number;
      selected_insert_duration_ms?: number;
      keep_original_timing?: boolean;
      approve_and_activate?: boolean;
      restore_original?: boolean;
    }
  ): Promise<Record<string, any>> {
    return this.request<Record<string, any>>(`/api/jobs/${jobId}/adaptations/${planId}/regenerate`, {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async listVisualExecutionsForPlan(planId: string): Promise<any[]> {
    return this.request<any[]>(`/api/adaptations/${planId}/executions`);
  }

  async retryStage(
    jobId: string,
    stage?: string,
    planId?: string,
    detectionConfig?: import("../types/job").DetectionConfig
  ): Promise<SafeCutJob> {
    return this.request<SafeCutJob>(`/api/jobs/${jobId}/retry`, {
      method: "POST",
      body: JSON.stringify({
        stage,
        plan_id: planId,
        detection_config: detectionConfig,
      }),
    });
  }

  async cancelJob(jobId: string): Promise<SafeCutJob> {
    return this.request<SafeCutJob>(`/api/jobs/${jobId}/cancel`, {
      method: "POST",
    });
  }

  // Manual Detections
  async createManualDetection(jobId: string, req: ManualDetectionCreateRequest): Promise<ManualDetection> {
    return this.request<ManualDetection>(`/api/jobs/${jobId}/manual-detections`, {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  async updateManualDetection(jobId: string, detectionId: string, req: ManualDetectionUpdateRequest): Promise<ManualDetection> {
    return this.request<ManualDetection>(`/api/jobs/${jobId}/manual-detections/${detectionId}`, {
      method: "PATCH",
      body: JSON.stringify(req),
    });
  }

  async deleteManualDetection(jobId: string, detectionId: string): Promise<void> {
    await this.request<void>(`/api/jobs/${jobId}/manual-detections/${detectionId}`, {
      method: "DELETE",
    });
  }

  async getAudienceProfiles(): Promise<AudienceProfile[]> {
    try {
      return await this.request<AudienceProfile[]>("/api/audience-profiles");
    } catch {
      return [];
    }
  }

  // Centralized Authenticated Media Resolvers
  async getSourceVideoUrl(videoId: string): Promise<{ video_id: string; url: string; expires_at: string; content_type: string; access_strategy?: string }> {
    return this.request<{ video_id: string; url: string; expires_at: string; content_type: string; access_strategy?: string }>(`/api/videos/${videoId}/source-url`);
  }

  async getRenderMediaUrl(renderId: string): Promise<{ render_id: string; url: string; expires_at: string; content_type: string; access_strategy?: string }> {
    return this.request<{ render_id: string; url: string; expires_at: string; content_type: string; access_strategy?: string }>(`/api/visual-renders/${renderId}/output-url`);
  }

  async getVisualRenderDownloadUrl(renderId: string): Promise<{ render_id: string; url: string; filename: string; content_type: string; expires_at: string }> {
    return this.request<{ render_id: string; url: string; filename: string; content_type: string; expires_at: string }>(`/api/visual-renders/${renderId}/download-url`);
  }
}

export const api = new SafeCutApiClient();
