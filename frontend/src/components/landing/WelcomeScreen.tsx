"use client";

import React, { useState, useEffect } from "react";
import { useAuth } from "../../context/AuthContext";
import { Shield, Sparkles, UserCircle } from "lucide-react";

export const WelcomeScreen: React.FC = () => {
  const { signInWithGoogle, continueAsGuest } = useAuth();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Active step highlighter loop (staggered step states)
  const [activeStep, setActiveStep] = useState(0);

  useEffect(() => {
    const interval = setInterval(() => {
      setActiveStep((prev) => (prev + 1) % 3);
    }, 2500);
    return () => clearInterval(interval);
  }, []);

  const handleGoogleSignIn = async () => {
    try {
      setLoading(true);
      setError(null);
      await signInWithGoogle();
    } catch (err: any) {
      console.error(err);
      setError(err?.message || "Couldn't sign you in with Google. Please try again.");
      setLoading(false);
    }
  };

  const handleGuestSignIn = async () => {
    try {
      setLoading(true);
      setError(null);
      await continueAsGuest();
    } catch (err: any) {
      console.error(err);
      setError("Failed to start guest session. Please try again.");
      setLoading(false);
    }
  };

  return (
    <div className="relative min-h-screen flex flex-col items-stretch justify-stretch bg-zinc-950 text-zinc-100 overflow-x-hidden font-sans">
      <style>{`
        @keyframes flowDown {
          0% { transform: translateY(-100%); }
          100% { transform: translateY(350%); }
        }
        .animate-flow-down {
          animation: flowDown 4s linear infinite;
        }
        @keyframes slideLeft {
          0% { transform: translateX(0); }
          100% { transform: translateX(-50%); }
        }
        .animate-slide-left {
          animation: slideLeft 20s linear infinite;
        }
      `}</style>
      {/* Cinematic Ambient Spotlights */}
      <div className="absolute top-1/4 left-1/4 w-[600px] h-[350px] bg-red-950/10 blur-[160px] pointer-events-none rounded-full animate-pulse duration-[8000ms]" />
      <div className="absolute bottom-10 right-1/4 w-[400px] h-[400px] bg-rose-950/5 blur-[120px] pointer-events-none rounded-full" />

      {/* Two-Column split screen container - Full flush grid */}
      <div className="relative flex-1 grid grid-cols-1 lg:grid-cols-12 gap-0 items-stretch">
        
        {/* Left Column: Sign-In Panel (col-span-5) - Completely open layout */}
        <div className="lg:col-span-5 p-8 sm:p-12 lg:p-16 xl:p-20 flex flex-col justify-center space-y-8 text-left">
          <div className="space-y-4">
            {/* Logo Row with Google Cloud partnership */}
            <div className="flex items-center gap-3 group cursor-default">
              <div className="flex items-center gap-2">
                <div className="w-8.5 h-8.5 rounded-lg bg-gradient-to-br from-red-600 to-rose-700 flex items-center justify-center text-white shadow-md transform group-hover:scale-105 transition-transform duration-300">
                  <Shield className="w-4 h-4 fill-current text-white" />
                </div>
                <span className="font-extrabold text-base tracking-tight text-white uppercase font-mono">
                  SafeCut
                </span>
              </div>
              
              {/* Divider */}
              <div className="h-4 w-[1px] bg-zinc-800" />
              
              {/* Google Cloud & Parallel Powered Badge */}
              <div className="flex items-center gap-2.5 opacity-90 hover:opacity-100 transition-opacity duration-300">
                <span className="text-[9px] font-bold tracking-widest text-zinc-500 uppercase font-mono">
                  Powered by
                </span>
                <img 
                  src="https://upload.wikimedia.org/wikipedia/commons/thumb/1/14/Google_Cloud_icon_%282026%29.svg/1280px-Google_Cloud_icon_%282026%29.svg.png?utm_source=en.wikipedia.org&utm_campaign=index&utm_content=thumbnail" 
                  alt="Google Cloud Logo" 
                  className="h-5.5 w-auto object-contain shrink-0"
                  title="Google Cloud Vertex AI & Gemini"
                />
                <div className="h-3.5 w-[1px] bg-zinc-800" />
                <img 
                  src="https://www.nasdaqprivatemarket.com/wp-content/uploads/2025/09/Parallel_logo.jpg" 
                  alt="Parallel Logo" 
                  className="h-5 w-auto rounded-sm object-contain shrink-0"
                  title="Parallel Regulatory Search"
                />
              </div>
            </div>
            
            <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight text-white leading-tight font-sans uppercase">
              <span className="text-xs font-bold tracking-widest text-red-500 uppercase font-mono block mb-2">
                Autonomous workflow
              </span>
              Agentic adaptation <br />
              <span className="text-transparent bg-clip-text bg-gradient-to-r from-red-500 via-rose-500 to-pink-500 font-black">
                infrastructure
              </span> <br />
              for modern studios.
            </h1>
            
            <p className="text-sm text-zinc-400 leading-relaxed max-w-sm">
              Turn one master into audience-appropriate versions with autonomous agents, narrative-aware adaptation, and production-ready rendering.
            </p>
          </div>

          {error && (
            <div className="p-3 bg-red-950/40 border border-red-900/50 rounded-xl text-xs text-red-400">
              {error}
            </div>
          )}

          {/* Auth Card */}
          <div className="bg-zinc-900/40 border border-zinc-900/80 p-6 rounded-2xl backdrop-blur-md shadow-2xl space-y-5 max-w-md w-full">
            <div className="space-y-3">
              <button
                onClick={handleGoogleSignIn}
                disabled={loading}
                className="w-full flex items-center justify-center gap-3 bg-white hover:bg-zinc-100 text-zinc-950 font-bold px-5 py-3 rounded-xl shadow-lg transition-all transform active:scale-[0.99] disabled:opacity-50 text-sm"
              >
                {/* Official Google SVG */}
                <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24">
                  <path
                    fill="#4285F4"
                    d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.35v2.77h3.57c2.08-3.3 3.28-8.17 3.28-13.38z"
                  />
                  <path
                    fill="#34A853"
                    d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                  />
                  <path
                    fill="#FBBC05"
                    d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z"
                  />
                  <path
                    fill="#EA4335"
                    d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z"
                  />
                </svg>
                <span>Continue with Google</span>
              </button>

              <button
                onClick={handleGuestSignIn}
                disabled={loading}
                className="w-full flex items-center justify-center gap-2 bg-zinc-950 hover:bg-zinc-900 border border-zinc-900 text-zinc-300 font-semibold px-5 py-3 rounded-xl transition-all active:scale-[0.99] disabled:opacity-50 text-xs"
              >
                <UserCircle className="w-4 h-4 text-zinc-500" />
                <span>Continue as Guest</span>
              </button>
            </div>
            
            <p className="text-center text-[10px] text-zinc-500 font-medium">
              Guest sessions are stored locally in the browser cache.
            </p>
          </div>
        </div>

        {/* Right Column: Pipeline Preview Timeline (col-span-7) - Full flush height/sidebar style */}
        <div className="lg:col-span-7 bg-zinc-900/30 lg:border-l border-zinc-900 flex flex-col items-stretch justify-between backdrop-blur-sm relative overflow-hidden">
          
          {/* Film Sprocket Strip (Top) - Animated & Shiny */}
          <div className="w-full overflow-hidden flex bg-zinc-950 border-b border-zinc-900/80 py-2.5 pointer-events-none select-none relative">
            <div className="flex gap-3 shrink-0 animate-slide-left w-[200%]">
              {Array.from({ length: 48 }).map((_, i) => (
                <div 
                  key={i} 
                  className="w-5 h-3 bg-gradient-to-br from-zinc-700/60 via-zinc-800/80 to-zinc-900/60 shadow-[inset_0_1px_3px_rgba(255,255,255,0.15),_0_0_8px_rgba(239,68,68,0.15)] border border-zinc-800/50 rounded-[3px] shrink-0" 
                />
              ))}
            </div>
          </div>

          {/* Actual Timeline Content Container (Padded inside) */}
          <div className="flex-1 p-8 sm:p-12 lg:p-16 xl:p-20 flex flex-col justify-center space-y-8">
            <div className="flex items-center gap-2 text-[10px] font-bold tracking-widest text-zinc-500 uppercase">
              <Sparkles className="w-3.5 h-3.5 text-red-500 animate-spin-slow" />
              <span>Process Workflow Pipeline</span>
            </div>

          <div className="space-y-10 relative pl-8">
            {/* Flowing Power/Data Rail */}
            <div className="absolute left-2.5 top-3 bottom-3 w-[2px] overflow-hidden pointer-events-none">
              {/* Static Dotted Guide Track */}
              <div className="absolute inset-y-0 left-0 w-[2px] border-l-2 border-dashed border-zinc-800" />
              {/* Flowing Power Beam */}
              <div 
                className="absolute left-0 w-[2px] h-32 bg-gradient-to-b from-transparent via-red-500 to-transparent animate-flow-down"
                style={{
                  boxShadow: "0 0 8px rgba(239, 68, 68, 0.5)"
                }}
              />
            </div>
            
            {/* Step 1: Source Import */}
            <div className={`relative space-y-2 transition-all duration-500 ${activeStep === 0 ? "opacity-100 scale-101" : "opacity-50"}`}>
              {/* Timeline marker */}
              <div className={`absolute -left-9 top-0.5 w-6 h-6 rounded-full bg-zinc-950 border flex items-center justify-center text-[10px] font-bold transition-colors duration-500 ${activeStep === 0 ? "border-red-500 text-red-400" : "border-zinc-800 text-zinc-400"}`}>
                1
              </div>
              <div className="flex justify-between items-center text-xs text-zinc-400 font-mono">
                <span className="font-bold text-zinc-300 uppercase tracking-wider">Source Scanning</span>
                <span className="text-zinc-500">20s — 32s</span>
              </div>
              
              {/* Dynamic Scanning Range Bar */}
              <div className="relative h-6 w-full bg-zinc-950 border border-zinc-900 rounded-lg overflow-hidden flex items-center">
                <div 
                  className={`absolute h-full bg-red-950/40 border-x border-red-500/40 flex items-center justify-center text-[9px] text-red-400 font-mono transition-all duration-[2500ms] ease-in-out`}
                  style={{
                    left: activeStep === 0 ? "30%" : activeStep === 1 ? "50%" : "10%",
                    width: "35%",
                  }}
                >
                  <span className="relative z-10">Kiss scene</span>
                  {/* Scanning Laser Line */}
                  <div className="absolute top-0 right-0 h-full w-0.5 bg-red-500 shadow-[0_0_8px_rgba(239,68,68,0.8)] animate-pulse" />
                </div>
              </div>
              <p className="text-xs text-zinc-500">
                SafeCut analyzes narrative structures and maps video scene transitions.
              </p>
            </div>

            {/* Step 2: Content Detection */}
            <div className={`relative space-y-2 transition-all duration-500 ${activeStep === 1 ? "opacity-100 scale-101" : "opacity-50"}`}>
              {/* Timeline marker */}
              <div className={`absolute -left-9 top-0.5 w-6 h-6 rounded-full bg-zinc-950 border flex items-center justify-center text-[10px] font-bold transition-colors duration-500 ${activeStep === 1 ? "border-red-500 text-red-400" : "border-zinc-800 text-zinc-400"}`}>
                2
              </div>
              <div className="flex justify-between items-center text-xs text-zinc-400 font-mono">
                <span className="font-bold text-zinc-300 uppercase tracking-wider">Semantic Detection</span>
                <span className="text-red-400 font-bold">28.7s — 30.4s</span>
              </div>
              
              {/* Intimacy Detected with Pulsing Dot */}
              <div className={`p-2.5 bg-zinc-950/80 border rounded-xl flex items-center justify-between text-xs transition-all duration-500 ${activeStep === 1 ? "border-red-500/40 shadow-lg shadow-red-950/10" : "border-zinc-900"}`}>
                <div className="flex items-center gap-2">
                  <span className="relative flex h-2 w-2">
                    <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
                    <span className="relative inline-flex rounded-full h-2 w-2 bg-red-500"></span>
                  </span>
                  <span className="text-zinc-300 font-medium">Romantic intimacy detected</span>
                </div>
                <span className="text-[9px] text-zinc-400 font-bold uppercase tracking-wider bg-zinc-900 px-1.5 py-0.5 rounded border border-zinc-800">
                  Intimacy
                </span>
              </div>
              <p className="text-xs text-zinc-500">
                AI categorizes and measures sensitive moments without losing critical story lines.
              </p>
            </div>

            {/* Step 3: Synthesis Replacement */}
            <div className={`relative space-y-2 transition-all duration-500 ${activeStep === 2 ? "opacity-100 scale-101" : "opacity-50"}`}>
              {/* Timeline marker */}
              <div className={`absolute -left-9 top-0.5 w-6 h-6 rounded-full bg-zinc-950 border flex items-center justify-center text-[10px] font-bold transition-colors duration-500 ${activeStep === 2 ? "border-emerald-500 text-emerald-400" : "border-zinc-800 text-zinc-400"}`}>
                3
              </div>
              <div className="flex justify-between items-center text-xs text-zinc-400 font-mono">
                <span className="font-bold text-zinc-300 uppercase tracking-wider">Generative Replacement</span>
                <span className="text-emerald-400 font-bold">Story Preserved</span>
              </div>
              
              {/* Highlightable Replacement Plate */}
              <div className={`p-3 rounded-xl space-y-1.5 text-xs transition-all duration-500 ${activeStep === 2 ? "bg-emerald-950/20 border-emerald-500/40 border shadow-lg shadow-emerald-950/15" : "bg-emerald-950/10 border-emerald-900/20 border"}`}>
                <div className="flex items-center justify-between text-zinc-500">
                  <span>Original:</span>
                  <span className="text-zinc-400 font-medium font-mono line-through">kiss</span>
                </div>
                <div className="flex items-center justify-between text-emerald-400 font-bold">
                  <span>Replacement:</span>
                  <span className="bg-emerald-500/20 border border-emerald-500/30 px-2 py-0.5 rounded font-mono text-[10px] animate-pulse">
                    warm embrace
                  </span>
                </div>
              </div>
              <p className="text-xs text-zinc-500">
                Vertex AI and Veo synthesis context-aware, seamless replacement media.
              </p>
            </div>

          </div>
        </div>

        {/* Film Sprocket Strip (Bottom) - Animated & Shiny */}
        <div className="w-full overflow-hidden flex bg-zinc-950 border-t border-zinc-900/80 py-2.5 mt-auto pointer-events-none select-none relative">
          <div className="flex gap-3 shrink-0 animate-slide-left w-[200%]">
            {Array.from({ length: 48 }).map((_, i) => (
              <div 
                key={i} 
                className="w-5 h-3 bg-gradient-to-br from-zinc-700/60 via-zinc-800/80 to-zinc-900/60 shadow-[inset_0_1px_3px_rgba(255,255,255,0.15),_0_0_8px_rgba(239,68,68,0.15)] border border-zinc-800/50 rounded-[3px] shrink-0" 
              />
            ))}
          </div>
        </div>

      </div>

      </div>
    </div>
  );
};
