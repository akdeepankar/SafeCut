"use client";

import React, { createContext, useContext, useState, useRef, useCallback } from "react";
import { api } from "../lib/api";

export type PlaybackMode = "original" | "safecut" | "side_by_side";
export type VideoVersion = "ORIGINAL" | "SAFECUT";
export type SourceVideoStatus = "LOADING" | "READY" | "ERROR";

interface PlayerContextType {
  currentTimeMs: number;
  durationMs: number;
  isPlaying: boolean;
  volume: number;
  playbackRate: number;
  isMuted: boolean;
  playbackMode: PlaybackMode;
  activeVideoVersion: VideoVersion;
  activeVideoUrl: string | null;
  originalVideoUrl: string | null;
  safecutVideoUrl: string | null;
  sourceVideoUrl: string | null;
  safeCutVideoUrl: string | null;
  activePreviewUrl: string | null;
  isBuffering: boolean;
  sourceVideoStatus: SourceVideoStatus;
  backendSourceReady: boolean;
  playerMediaReady: boolean;
  hasMediaError: boolean;
  playerReloadKey: number;
  
  // Methods
  play: () => void;
  pause: () => void;
  togglePlay: () => void;
  seekTo: (ms: number) => void;
  setVolume: (val: number) => void;
  setPlaybackRate: (rate: number) => void;
  toggleMute: () => void;
  setPlaybackMode: (mode: PlaybackMode) => void;
  setActiveVideoVersion: (version: VideoVersion) => void;
  setDurationMs: (ms: number) => void;
  setCurrentTimeMs: (ms: number) => void;
  setOriginalVideoUrl: (url: string | null) => void;
  setSafecutVideoUrl: (url: string | null) => void;
  setSourceVideoUrl: (url: string | null) => void;
  setSafeCutVideoUrl: (url: string | null) => void;
  setActivePreviewUrl: (url: string | null) => void;
  setIsBuffering: (val: boolean) => void;
  setSourceVideoStatus: (status: SourceVideoStatus) => void;
  setPlayerMediaReady: (ready: boolean) => void;
  setHasMediaError: (hasErr: boolean) => void;
  retryPlayer: () => void;
  
  // Caching and secure resolving methods
  resolveOriginalVideoUrl: (videoId: string, force?: boolean) => Promise<string | null>;
  resolveSafecutVideoUrl: (finalRenderId: string, force?: boolean) => Promise<string | null>;

  // Video element refs
  videoRef: React.RefObject<HTMLVideoElement | null>;
  comparisonVideoRef: React.RefObject<HTMLVideoElement | null>;

  // Fit/Fill Mode
  fitMode: "fit" | "fill";
  setFitMode: (mode: "fit" | "fill") => void;
}

const PlayerContext = createContext<PlayerContextType | null>(null);

export function PlayerProvider({ children }: { children: React.ReactNode }) {
  const [currentTimeMs, setCurrentTimeMs] = useState<number>(0);
  const [durationMs, setDurationMs] = useState<number>(32000);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [volume, setVolumeState] = useState<number>(1);
  const [playbackRate, setPlaybackRateState] = useState<number>(1);
  const [isMuted, setIsMuted] = useState<boolean>(false);
  const [playbackMode, setPlaybackModeState] = useState<PlaybackMode>("original");
  const [originalVideoUrl, setOriginalVideoUrlState] = useState<string | null>(null);
  const [safecutVideoUrl, setSafecutVideoUrlState] = useState<string | null>(null);
  const [activePreviewUrl, setActivePreviewUrl] = useState<string | null>(null);
  const [isBuffering, setIsBuffering] = useState<boolean>(false);
  const [fitMode, setFitMode] = useState<"fit" | "fill">("fit");
  
  // Dedicated Video Readiness States
  const [sourceVideoStatus, setSourceVideoStatus] = useState<SourceVideoStatus>("LOADING");
  const [playerMediaReady, setPlayerMediaReady] = useState<boolean>(false);
  const [hasMediaError, setHasMediaError] = useState<boolean>(false);
  const [playerReloadKey, setPlayerReloadKey] = useState<number>(0);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const comparisonVideoRef = useRef<HTMLVideoElement | null>(null);
  const pendingSeekMsRef = useRef<number | null>(null);

  const activeVideoVersion: VideoVersion = playbackMode === "safecut" ? "SAFECUT" : "ORIGINAL";
  const backendSourceReady = sourceVideoStatus === "READY";

  // Caching refs
  const resolvedOriginalUrlRef = useRef<string | null>(null);
  const originalExpiresAtRef = useRef<number | null>(null);
  const resolvedSafecutUrlRef = useRef<string | null>(null);
  const safecutExpiresAtRef = useRef<number | null>(null);
  const activeVideoIdRef = useRef<string | null>(null);

  const originalPromiseRef = useRef<Promise<string | null> | null>(null);
  const safecutPromiseRef = useRef<Promise<string | null> | null>(null);

  // Synced URL setters
  const setOriginalVideoUrl = useCallback((url: string | null) => {
    setOriginalVideoUrlState(url);
    resolvedOriginalUrlRef.current = url;
  }, []);

  const setSafecutVideoUrl = useCallback((url: string | null) => {
    setSafecutVideoUrlState(url);
    resolvedSafecutUrlRef.current = url;
  }, []);

  const setSourceVideoUrl = setOriginalVideoUrl;
  const setSafeCutVideoUrl = setSafecutVideoUrl;

  const sourceVideoUrl = originalVideoUrl;
  const safeCutVideoUrl = safecutVideoUrl;

  // Determine active primary video url based on mode
  const activeVideoUrl = activePreviewUrl
    ? activePreviewUrl
    : playbackMode === "safecut" && safecutVideoUrl
    ? safecutVideoUrl
    : originalVideoUrl;

  // Cache-aware media resolvers with in-flight guards (Requirement 5, 6, 14, 15)
  const resolveOriginalVideoUrl = useCallback(async (videoId: string, force: boolean = false): Promise<string | null> => {
    const now = Date.now();
    if (
      !force &&
      activeVideoIdRef.current === videoId &&
      resolvedOriginalUrlRef.current &&
      originalExpiresAtRef.current &&
      originalExpiresAtRef.current - now > 2 * 60 * 1000
    ) {
      console.log("[PlayerContext] Reusing cached original video URL:", resolvedOriginalUrlRef.current);
      return resolvedOriginalUrlRef.current;
    }

    if (originalPromiseRef.current) {
      console.log("[PlayerContext] Reusing in-flight request for original video URL");
      return originalPromiseRef.current;
    }

    console.log("[PlayerContext] Requesting fresh original video URL for videoId:", videoId);
    const p = (async () => {
      try {
        const media = await api.getSourceVideoUrl(videoId);
        if (media.access_strategy && media.access_strategy !== "GCS_SIGNED_URL" && media.access_strategy !== "LOCAL_DEV_PLAYBACK") {
          throw new Error("MEDIA_SIGNING_UNAVAILABLE");
        }
        const expiresAtMs = media.expires_at ? new Date(media.expires_at).getTime() : now + 30 * 60 * 1000;
        
        resolvedOriginalUrlRef.current = media.url;
        originalExpiresAtRef.current = expiresAtMs;
        activeVideoIdRef.current = videoId;
        
        setOriginalVideoUrlState(media.url);
        return media.url;
      } catch (err) {
        console.error("[PlayerContext] Failed to resolve source video URL:", err);
        throw err;
      } finally {
        originalPromiseRef.current = null;
      }
    })();
    
    originalPromiseRef.current = p;
    return p;
  }, []);

  const resolveSafecutVideoUrl = useCallback(async (renderIdOrUrl: string, force: boolean = false): Promise<string | null> => {
    if (!renderIdOrUrl) return null;

    // Direct URL support
    if (renderIdOrUrl.startsWith("http://") || renderIdOrUrl.startsWith("https://") || renderIdOrUrl.startsWith("/")) {
      const fullUrl = renderIdOrUrl.startsWith("/") && process.env.NEXT_PUBLIC_API_URL
        ? `${process.env.NEXT_PUBLIC_API_URL}${renderIdOrUrl}`
        : renderIdOrUrl;
      resolvedSafecutUrlRef.current = fullUrl;
      setSafecutVideoUrlState(fullUrl);
      return fullUrl;
    }

    const now = Date.now();
    if (
      !force &&
      resolvedSafecutUrlRef.current &&
      safecutExpiresAtRef.current &&
      safecutExpiresAtRef.current - now > 2 * 60 * 1000
    ) {
      console.log("[PlayerContext] Reusing cached safecut video URL:", resolvedSafecutUrlRef.current);
      return resolvedSafecutUrlRef.current;
    }

    if (safecutPromiseRef.current) {
      console.log("[PlayerContext] Reusing in-flight request for safecut video URL");
      return safecutPromiseRef.current;
    }

    console.log("[PlayerContext] Requesting fresh safecut video URL for renderId/url:", renderIdOrUrl);
    const p = (async () => {
      try {
        const media = await api.getRenderMediaUrl(renderIdOrUrl);
        const expiresAtMs = media.expires_at ? new Date(media.expires_at).getTime() : now + 30 * 60 * 1000;
        
        resolvedSafecutUrlRef.current = media.url;
        safecutExpiresAtRef.current = expiresAtMs;
        
        setSafecutVideoUrlState(media.url);
        return media.url;
      } catch (err) {
        console.warn("[PlayerContext] getRenderMediaUrl failed, using direct output route fallback:", err);
        const fallbackUrl = `${process.env.NEXT_PUBLIC_API_URL || ""}/api/visual-renders/${renderIdOrUrl}/output`;
        resolvedSafecutUrlRef.current = fallbackUrl;
        safecutExpiresAtRef.current = now + 30 * 60 * 1000;
        setSafecutVideoUrlState(fallbackUrl);
        return fallbackUrl;
      } finally {
        safecutPromiseRef.current = null;
      }
    })();
    
    safecutPromiseRef.current = p;
    return p;
  }, []);

  const play = useCallback(() => {
    if (videoRef.current) {
      videoRef.current.play().catch(() => {});
    }
    if (comparisonVideoRef.current && playbackMode === "side_by_side") {
      comparisonVideoRef.current.play().catch(() => {});
    }
    setIsPlaying(true);
  }, [playbackMode]);

  const pause = useCallback(() => {
    if (videoRef.current) {
      videoRef.current.pause();
    }
    if (comparisonVideoRef.current) {
      comparisonVideoRef.current.pause();
    }
    setIsPlaying(false);
  }, []);

  const togglePlay = useCallback(() => {
    if (isPlaying) {
      pause();
    } else {
      play();
    }
  }, [isPlaying, play, pause]);

  const seekTo = useCallback((ms: number) => {
    const targetSeconds = Math.max(0, ms / 1000);
    if (videoRef.current) {
      videoRef.current.currentTime = targetSeconds;
    }
    if (comparisonVideoRef.current) {
      comparisonVideoRef.current.currentTime = targetSeconds;
    }
    setCurrentTimeMs(ms);
  }, []);

  const setVolume = useCallback((val: number) => {
    const clamped = Math.max(0, Math.min(1, val));
    setVolumeState(clamped);
    if (clamped > 0 && isMuted) {
      setIsMuted(false);
    }
    if (videoRef.current) {
      videoRef.current.volume = clamped;
    }
    if (comparisonVideoRef.current) {
      comparisonVideoRef.current.volume = clamped;
    }
  }, [isMuted]);

  const setPlaybackRate = useCallback((rate: number) => {
    setPlaybackRateState(rate);
    if (videoRef.current) {
      videoRef.current.playbackRate = rate;
    }
    if (comparisonVideoRef.current) {
      comparisonVideoRef.current.playbackRate = rate;
    }
  }, []);

  const setPlaybackMode = useCallback((mode: PlaybackMode) => {
    const currentMs = currentTimeMs;
    const wasPlaying = isPlaying;
    const currentVol = volume;
    const currentMuted = isMuted;

    pendingSeekMsRef.current = currentMs;
    setPlayerMediaReady(false);
    setPlaybackModeState(mode);

    // Give browser video element a moment to attach new src, then restore position & state
    setTimeout(() => {
      if (videoRef.current) {
        videoRef.current.currentTime = currentMs / 1000;
        videoRef.current.volume = currentVol;
        videoRef.current.muted = currentMuted;
        if (wasPlaying) {
          videoRef.current.play().catch(() => {});
        }
      }
      if (comparisonVideoRef.current && mode === "side_by_side") {
        comparisonVideoRef.current.currentTime = currentMs / 1000;
        comparisonVideoRef.current.muted = true;
        if (wasPlaying) {
          comparisonVideoRef.current.play().catch(() => {});
        }
      }
    }, 60);
  }, [currentTimeMs, isPlaying, volume, isMuted]);

  const setActiveVideoVersion = useCallback((version: VideoVersion) => {
    setPlaybackMode(version === "SAFECUT" ? "safecut" : "original");
  }, [setPlaybackMode]);

  const toggleMute = useCallback(() => {
    setIsMuted((prev) => {
      const next = !prev;
      if (videoRef.current) videoRef.current.muted = next;
      if (comparisonVideoRef.current) comparisonVideoRef.current.muted = next;
      return next;
    });
  }, []);

  const retryPlayer = useCallback(() => {
    setHasMediaError(false);
    setPlayerMediaReady(false);
    setPlayerReloadKey((k) => k + 1);
    if (videoRef.current) {
      try {
        videoRef.current.load();
      } catch {
        // ignore
      }
    }
  }, []);

  return (
    <PlayerContext.Provider
      value={{
        currentTimeMs,
        durationMs,
        isPlaying,
        volume,
        playbackRate,
        isMuted,
        playbackMode,
        activeVideoVersion,
        activeVideoUrl,
        originalVideoUrl,
        safecutVideoUrl,
        sourceVideoUrl,
        safeCutVideoUrl,
        activePreviewUrl,
        isBuffering,
        sourceVideoStatus,
        backendSourceReady,
        playerMediaReady,
        hasMediaError,
        playerReloadKey,
        play,
        pause,
        togglePlay,
        seekTo,
        setVolume,
        setPlaybackRate,
        toggleMute,
        setPlaybackMode,
        setActiveVideoVersion,
        setDurationMs,
        setCurrentTimeMs,
        setOriginalVideoUrl,
        setSafecutVideoUrl,
        setSourceVideoUrl,
        setSafeCutVideoUrl,
        setActivePreviewUrl,
        setIsBuffering,
        setSourceVideoStatus,
        setPlayerMediaReady,
        setHasMediaError,
        retryPlayer,
        resolveOriginalVideoUrl,
        resolveSafecutVideoUrl,
        videoRef,
        comparisonVideoRef,
        fitMode,
        setFitMode,
      }}
    >
      {children}
    </PlayerContext.Provider>
  );
}

export function usePlayer() {
  const context = useContext(PlayerContext);
  if (!context) {
    throw new Error("usePlayer must be used within a PlayerProvider");
  }
  return context;
}
