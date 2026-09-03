"use client";

import React, { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "../context/AuthContext";
import { Header } from "../components/layout/Header";
import { WelcomeScreen } from "../components/landing/WelcomeScreen";
import { api } from "../lib/api";
import { useSafeCutJobEvents } from "../hooks/useSafeCutJobEvents";
import {
  Film,
  Plus,
  Play,
  Calendar,
  Sparkles,
  Trash2,
  Tv,
  Users,
  ShieldCheck,
  Search,
  Activity,
  AlertTriangle,
  UploadCloud,
} from "lucide-react";
import { Button } from "../components/common/Button";
import { AudienceSelector } from "../components/landing/AudienceSelector";
import { AdvancedSettings } from "../components/landing/AdvancedSettings";
import { MarketConfigPanel, MarketConfig } from "../components/landing/MarketConfigPanel";
import { MarketPolicy } from "../types/policy";

// A modular inline listener that automatically refetches the projects list (Requirement 8)
// when any background job reaches a complete/resolved state.
function ActiveJobListener({ jobId, onTriggerRefresh }: { jobId: string; onTriggerRefresh: () => void }) {
  useSafeCutJobEvents(jobId, {
    onEvent: (event) => {
      if (
        event.type === "JOB_COMPLETED" ||
        event.type === "RENDER_COMPLETED" ||
        event.type === "HUMAN_REVIEW_RESOLVED"
      ) {
        console.log(`[SSE Homepage Listener] Refreshing projects list due to event: ${event.type} on job: ${jobId}`);
        onTriggerRefresh();
      }
    }
  });
  return null;
}

export default function HomePage() {
  const router = useRouter();
  const { user, authState, linkAnonymousToGoogle } = useAuth();

  // Workspace states
  const [projects, setProjects] = useState<any[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [loadedVideos, setLoadedVideos] = useState<any[]>([]);
  const [videosLoading, setVideosLoading] = useState(true);
  const [isUploading, setIsUploading] = useState(false);
  
  // Create Project inputs
  const [sourceUrl, setSourceUrl] = useState("");
  const [audienceId, setAudienceId] = useState("FAMILY");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Market policy
  const [marketConfig, setMarketConfig] = useState<MarketConfig>({
    country: "India",
    releaseType: "Streaming",
    audience: "Family",
  });
  const [selectedPolicyId, setSelectedPolicyId] = useState<string | null>(null);

  // Advanced settings
  const [autoExecuteLowRisk, setAutoExecuteLowRisk] = useState(true);
  const [pauseBeforeGeneration, setPauseBeforeGeneration] = useState(false);
  const [visualProvider, setVisualProvider] = useState("vertex_ai_veo");
  const [visualModel, setVisualModel] = useState("veo-3.1-generate-001");

  // Load user's projects if authenticated or guest
  useEffect(() => {
    if (authState === "SIGNED_IN" || authState === "GUEST") {
      loadProjects();
      loadVideos();
    }
  }, [authState, user]);

  const loadProjects = useCallback(async () => {
    try {
      setProjectsLoading(true);
      const list = await api.listProjects();
      setProjects(list);
    } catch (err) {
      console.error("Failed to load projects:", err);
    } finally {
      setProjectsLoading(false);
    }
  }, []);

  const loadVideos = useCallback(async () => {
    try {
      setVideosLoading(true);
      const list = await api.listVideos();
      setLoadedVideos(list || []);
    } catch (err) {
      console.error("Failed to load videos list:", err);
    } finally {
      setVideosLoading(false);
    }
  }, []);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    try {
      setIsUploading(true);
      setErrorMessage(null);
      const uploadedRecord = await api.uploadVideo(file);
      setSourceUrl(uploadedRecord.source_url);
      
      // Refresh list of loaded videos
      await loadVideos();
    } catch (err: any) {
      console.error("File upload failed:", err);
      setErrorMessage(err.message || "Failed to upload video file.");
    } finally {
      setIsUploading(false);
    }
  };

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanUrl = sourceUrl.trim();
    if (!cleanUrl) {
      setErrorMessage("Please enter a valid video link (YouTube or direct GCS/MP4 URL).");
      return;
    }

    try {
      setIsSubmitting(true);
      setErrorMessage(null);

      // Create a persistent project which starts the pipeline orchestration
      const project = await api.createProject({
        source_url: cleanUrl,
        audience_profile_id: audienceId,
        auto_execute_low_risk: autoExecuteLowRisk,
        pause_before_generation: pauseBeforeGeneration,
        visual_provider: visualProvider,
        visual_model: visualModel,
        country: marketConfig.country,
        release_type: marketConfig.releaseType,
        audience: marketConfig.audience,
        policy_id: selectedPolicyId || undefined,
      });

      // Route immediately to the editor for this project's active job
      router.push(`/jobs/${project.active_job_id}`);
    } catch (err: any) {
      console.error("Failed to create project:", err);
      setErrorMessage(err.message || "Failed to create and launch project.");
      setIsSubmitting(false);
    }
  };

  const handleDeleteProject = async (projectId: string, e: React.MouseEvent) => {
    e.stopPropagation(); // Avoid triggering card navigation
    if (!confirm("Are you sure you want to delete this project? This action is permanent.")) {
      return;
    }

    try {
      await api.deleteProject(projectId);
      setProjects((prev) => prev.filter((p) => p.project_id !== projectId));
    } catch (err) {
      console.error("Failed to delete project:", err);
    }
  };

  const getAudienceColor = (id: string) => {
    switch (id) {
      case "KIDS":
        return "bg-emerald-950/50 border-emerald-500/30 text-emerald-400";
      case "FAMILY":
        return "bg-teal-950/50 border-teal-500/30 text-teal-400";
      case "TEEN":
        return "bg-blue-950/50 border-blue-500/30 text-blue-400";
      case "GENERAL":
        return "bg-zinc-900 border-zinc-800 text-zinc-300";
      default:
        return "bg-purple-950/50 border-purple-500/30 text-purple-400";
    }
  };

  // Centralized status display mapping (Requirement 7)
  const getProjectDisplayStatus = (project: any): string => {
    switch (project.status) {
      case "ANALYZING":
        return "Processing";
      case "NEEDS_REVIEW":
        return "Needs review";
      case "RENDERING":
        return "Rendering";
      case "READY":
        return "Ready";
      case "UPDATING":
        return "Updating";
      case "FAILED":
        return "Failed";
      default:
        return project.status || "Unknown";
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case "READY":
        return (
          <span className="inline-flex items-center gap-1 text-[9px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded bg-emerald-950/60 border border-emerald-500/30 text-emerald-400">
            <span className="w-1 h-1 rounded-full bg-emerald-400" />
            Ready
          </span>
        );
      case "ANALYZING":
        return (
          <span className="inline-flex items-center gap-1 text-[9px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded bg-amber-950/60 border border-amber-500/30 text-amber-400">
            <span className="w-1 h-1 rounded-full bg-amber-400 animate-pulse" />
            Processing
          </span>
        );
      case "RENDERING":
        return (
          <span className="inline-flex items-center gap-1 text-[9px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded bg-purple-950/60 border border-purple-500/30 text-purple-400">
            <span className="w-1 h-1 rounded-full bg-purple-400 animate-pulse" />
            Rendering
          </span>
        );
      case "UPDATING":
        return (
          <span className="inline-flex items-center gap-1 text-[9px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded bg-amber-950/60 border border-amber-500/30 text-amber-400">
            <span className="w-1 h-1 rounded-full bg-amber-400 animate-pulse" />
            Updating
          </span>
        );
      case "NEEDS_REVIEW":
        return (
          <span className="inline-flex items-center gap-1 text-[9px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded bg-blue-950/60 border border-blue-500/30 text-blue-400">
            <span className="w-1 h-1 rounded-full bg-blue-400" />
            Needs review
          </span>
        );
      case "FAILED":
        return (
          <span className="inline-flex items-center gap-1 text-[9px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded bg-red-950/60 border border-red-500/30 text-red-400">
            Failed
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center gap-1 text-[9px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded bg-zinc-900 border border-zinc-800 text-zinc-400">
            {status}
          </span>
        );
    }
  };

  const formatDuration = (ms: number) => {
    if (!ms) return "0s";
    const totalSecs = Math.max(0, Math.floor(ms / 1000));
    const hours = Math.floor(totalSecs / 3600);
    const minutes = Math.floor((totalSecs % 3600) / 60);
    const seconds = totalSecs % 60;
    if (hours > 0) {
      return `${hours}h ${minutes}m`;
    }
    if (minutes > 0) {
      return `${minutes}m ${seconds}s`;
    }
    return `${seconds}s`;
  };

  const formatTimeAgo = (dateStr: string) => {
    const now = Date.now();
    const past = new Date(dateStr).getTime();
    const diffMs = now - past;
    if (diffMs < 0) return "just now";
    const diffSecs = Math.floor(diffMs / 1000);
    const diffMins = Math.floor(diffSecs / 60);
    const diffHours = Math.floor(diffMins / 60);
    const diffDays = Math.floor(diffHours / 24);
    if (diffDays > 0) return `${diffDays}d ago`;
    if (diffHours > 0) return `${diffHours}h ago`;
    if (diffMins > 0) return `${diffMins}m ago`;
    return "just now";
  };

  // 1. Initial Authentication Loading State
  if (authState === "AUTH_LOADING") {
    return (
      <div className="min-h-screen bg-zinc-950 flex flex-col items-center justify-center text-zinc-100">
        <div className="w-10 h-10 border-2 border-red-500/20 border-t-red-500 rounded-full animate-spin mb-4" />
        <span className="text-xs font-semibold tracking-widest uppercase text-zinc-500 animate-pulse">
          Authenticating SafeCut Session...
        </span>
      </div>
    );
  }

  // 2. Unauthenticated landing page
  if (authState === "SIGNED_OUT") {
    return <WelcomeScreen />;
  }

  // 3. Premium Creative Workspace (SignedIn & Guest)
  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 flex flex-col selection:bg-red-500 selection:text-white">
      <Header />

      {/* Render modular background SSE listeners for non-terminal projects */}
      {projects
        .filter((p) => p.status === "ANALYZING" || p.status === "RENDERING" || p.status === "UPDATING")
        .map((p) => (
          <ActiveJobListener
            key={p.project_id}
            jobId={p.active_job_id}
            onTriggerRefresh={loadProjects}
          />
        ))}

      <main className="flex-1 w-full p-0 flex flex-col">
        
        <div className="grid grid-cols-1 lg:grid-cols-12 min-h-[calc(100vh-64px)] w-full gap-0">
          
          {/* Left Column: Solid Editing Panel (~75% width, touches borders) */}
          <div className="lg:col-span-9 bg-zinc-900/30 lg:border-r border-zinc-900 p-8 sm:p-12 lg:px-16 space-y-6 backdrop-blur-sm flex flex-col justify-center">
            
            {/* Guest conversion banner warning */}
            {authState === "GUEST" && (
              <div className="mb-6 p-4 bg-amber-950/30 border border-amber-500/20 rounded-2xl flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                <div className="flex gap-3">
                  <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5 sm:mt-0" />
                  <div className="space-y-0.5">
                    <div className="text-sm font-bold text-amber-200">Temporary Guest Session</div>
                    <div className="text-xs text-zinc-400">
                      Your guest projects are kept only in this browser and will be deleted once your session expires.
                    </div>
                  </div>
                </div>
                <button
                  onClick={linkAnonymousToGoogle}
                  className="bg-amber-500 hover:bg-amber-400 text-zinc-950 text-xs font-bold px-4 py-2 rounded-xl transition-all font-sans inline-flex items-center gap-1.5 self-end sm:self-center"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  Sign in to save permanently
                </button>
              </div>
            )}

            <div className="space-y-1">
              <div className="flex items-center gap-2 text-red-500 font-extrabold text-sm tracking-wider uppercase">
                <Plus className="w-4 h-4" />
                New SafeCut Project
              </div>
              <p className="text-xs text-zinc-400">
                Adapt a new YouTube video or direct GCS / MP4 video URL for custom audience safety criteria.
              </p>
            </div>
 
            <form onSubmit={handleCreateProject} className="space-y-5">
              {/* Source video URL */}
              <div className="space-y-2">
                <div className="flex justify-between items-center">
                  <label className="text-[10px] font-bold uppercase tracking-wider text-zinc-500">
                    Video URL (YouTube or direct GCS Link)
                  </label>
                  
                  {/* File Upload Selector */}
                  <label className="text-[10px] font-bold text-red-500 hover:text-red-400 cursor-pointer uppercase flex items-center gap-1">
                    <UploadCloud className="w-3.5 h-3.5" />
                    {isUploading ? "Uploading..." : "Upload File"}
                    <input
                      type="file"
                      accept="video/mp4,video/*"
                      onChange={handleFileUpload}
                      className="hidden"
                      disabled={isUploading || isSubmitting}
                    />
                  </label>
                </div>
                <input
                  type="text"
                  value={sourceUrl}
                  onChange={(e) => {
                    setSourceUrl(e.target.value);
                    if (errorMessage) setErrorMessage(null);
                  }}
                  placeholder="e.g. https://storage.googleapis.com/... or https://youtube.com/watch?v=..."
                  className="w-full bg-zinc-950 border border-zinc-800 rounded-xl px-3.5 py-3 text-sm text-zinc-100 placeholder-zinc-600 focus:outline-none focus:ring-1.5 focus:ring-red-500/50 transition font-mono"
                  disabled={isSubmitting || isUploading}
                />
              </div>


              {/* Target Audience Profile */}
              <div className="space-y-2">
                <label className="text-[10px] font-bold uppercase tracking-wider text-zinc-500">
                  Audience Profile
                </label>
                <AudienceSelector
                  selectedId={audienceId}
                  onSelect={(id: string) => {
                    setAudienceId(id);
                    setMarketConfig((prev) => ({ ...prev, audience: id }));
                  }}
                />
              </div>

              {/* Adapt For Card */}
              <MarketConfigPanel
                country={marketConfig.country}
                releaseType={marketConfig.releaseType}
                audience={marketConfig.audience}
                onChange={setMarketConfig}
              />

              {errorMessage && (
                <div className="p-3 bg-red-950/40 border border-red-900/40 rounded-xl text-xs text-red-400">
                  {errorMessage}
                </div>
              )}

              {/* Submit button */}
              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full bg-red-600 hover:bg-red-500 text-white font-bold py-3 px-4 rounded-xl shadow transition-colors flex items-center justify-center gap-2 disabled:opacity-50"
              >
                {isSubmitting ? (
                  <>
                    <div className="w-4 h-4 border-2 border-white/20 border-t-white rounded-full animate-spin" />
                    <span>Analyzing Video...</span>
                  </>
                ) : (
                  <>
                    <Film className="w-4 h-4" />
                    <span>Adapt Video</span>
                  </>
                )}
              </button>
            </form>
          </div>

          {/* Right Column: Projects list (Narrower, compact, vertically scrollable layout - Requirements 11-20) */}
          <div className="lg:col-span-3 p-8 sm:p-12 lg:px-6 space-y-4 flex flex-col justify-start max-h-screen">
            
            {/* Header Area with View All Link */}
            <div className="flex items-center justify-between border-b border-zinc-900 pb-3">
              <div className="space-y-0.5">
                <h2 className="text-sm font-extrabold tracking-tight text-white flex items-center gap-1.5">
                  <Tv className="w-4 h-4 text-red-500" />
                  {authState === "GUEST" ? "This Session" : "Recent Projects"}
                </h2>
                <p className="text-[10px] text-zinc-500">
                  {authState === "GUEST" ? "Temporary" : "Access persistent works"}
                </p>
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={() => router.push("/projects")}
                  className="text-[10px] font-bold text-red-500 hover:text-red-400 transition-colors uppercase tracking-wider hover:underline"
                >
                  View all
                </button>
                {projects.length > 0 && (
                  <span className="text-[9px] px-1.5 py-0.5 rounded bg-zinc-900 text-zinc-400 font-mono">
                    {projects.length}
                  </span>
                )}
              </div>
            </div>

            {/* Bounded Scrollable Container */}
            <div className="flex-1 overflow-y-auto max-h-[380px] lg:max-h-[440px] pr-1 space-y-2.5 custom-scrollbar">
              {projectsLoading ? (
                // 2-3 Compact skeleton rows (Requirement 19)
                <div className="space-y-2">
                  {[1, 2, 3].map((n) => (
                    <div key={n} className="flex items-center gap-2.5 p-2 bg-zinc-900/10 border border-zinc-900/40 rounded-xl animate-pulse">
                      <div className="w-[84px] h-[48px] bg-zinc-900 rounded shrink-0" />
                      <div className="flex-1 space-y-1.5">
                        <div className="h-2.5 bg-zinc-900 rounded w-5/6" />
                        <div className="h-2 bg-zinc-900 rounded w-1/2" />
                      </div>
                    </div>
                  ))}
                </div>
              ) : projects.length === 0 ? (
                // Compact empty state (Requirement 18)
                <div className="py-8 text-center border border-dashed border-zinc-900 rounded-xl">
                  <p className="text-xs text-zinc-500">No SafeCuts yet.</p>
                </div>
              ) : (
                // List of compact project rows (Requirement 13)
                <div className="space-y-2">
                  {projects.map((proj) => (
                    <div
                      key={proj.project_id}
                      onClick={() => router.push(`/jobs/${proj.active_job_id}`)}
                      className="group flex items-center gap-2.5 p-2 bg-zinc-900/10 hover:bg-zinc-900/40 border border-zinc-900/30 hover:border-zinc-800/40 rounded-xl transition cursor-pointer"
                    >
                      {/* Thumbnail Container (Requirement 14) */}
                      <div className="relative w-[84px] h-[48px] bg-black border border-zinc-900 rounded overflow-hidden shrink-0 flex items-center justify-center">
                        {proj.thumbnail_url ? (
                          <img
                            src={proj.thumbnail_url}
                            alt={proj.title}
                            className="w-full h-full object-contain transition-transform duration-300 group-hover:scale-105"
                          />
                        ) : (
                          <Film className="w-4 h-4 text-zinc-700" />
                        )}
                        
                        {/* Play Hover Overlay */}
                        <div className="absolute inset-0 bg-black/50 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center">
                          <Play className="w-3.5 h-3.5 fill-current text-white" />
                        </div>
                      </div>

                      {/* Compact Details (Requirement 13) */}
                      <div className="flex-1 min-w-0 space-y-0.5">
                        <h3 className="text-xs font-bold text-zinc-200 line-clamp-1 group-hover:text-white transition-colors">
                          {proj.title}
                        </h3>
                        
                        <div className="flex items-center gap-1.5 text-[10px] text-zinc-500">
                          <span className={`px-1 rounded text-[9px] font-bold border ${getAudienceColor(proj.audience_profile_id)}`}>
                            {proj.audience_profile_id}
                          </span>
                          <span>•</span>
                          <span>{formatDuration(proj.duration_ms)}</span>
                        </div>

                        <div className="flex items-center justify-between">
                          {/* Compact Status Badge (Requirement 15) */}
                          <div className="scale-90 origin-left">
                            {getStatusBadge(proj.status)}
                          </div>
                          
                          <span className="text-[9px] text-zinc-600 font-mono">
                            {formatTimeAgo(proj.updated_at)}
                          </span>
                        </div>
                      </div>

                      {/* Compact Delete Button */}
                      <button
                        onClick={(e) => handleDeleteProject(proj.project_id, e)}
                        className="p-1 text-zinc-700 hover:text-red-400 rounded hover:bg-zinc-800/50 transition shrink-0 self-center"
                        title="Delete Project"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
            
          </div>

        </div>
      </main>

      <style jsx global>{`
        /* Subtle Custom Scrollbar for Recent Projects (Requirement 16) */
        .custom-scrollbar::-webkit-scrollbar {
          width: 4px;
        }
        .custom-scrollbar::-webkit-scrollbar-track {
          background: transparent;
        }
        .custom-scrollbar::-webkit-scrollbar-thumb {
          background: #1f1f22;
          border-radius: 9999px;
        }
        .custom-scrollbar::-webkit-scrollbar-thumb:hover {
          background: #2f2f33;
        }
      `}</style>
    </div>
  );
}
