"use client";

import React from "react";
import Link from "next/link";
import { useAuth } from "../../context/AuthContext";
import { LogOut, LogIn, Sparkles, Shield, User } from "lucide-react";

export const Header: React.FC = () => {
  const { user, authState, signOutUser, linkAnonymousToGoogle } = useAuth();

  return (
    <header className="h-16 border-b border-zinc-800/80 bg-zinc-950/80 backdrop-blur-md sticky top-0 z-40 px-4 sm:px-8 flex items-center justify-between">
      <Link href="/" className="flex items-center gap-2.5 group">
        <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-red-600 to-rose-700 flex items-center justify-center text-white shadow-md group-hover:scale-105 transition-transform">
          <Shield className="w-4 h-4 fill-current text-white" />
        </div>
        <div className="flex flex-col">
          <div className="flex items-center gap-1.5">
            <span className="font-extrabold text-base tracking-tight text-white">
              SafeCut
            </span>
            <span className="text-[10px] uppercase font-mono px-1.5 py-0.2 rounded bg-red-950/80 text-red-400 border border-red-500/30">
              AI
            </span>
          </div>
          <span className="text-[10px] text-zinc-400 -mt-0.5 font-medium">
            Story-Preserving Video Adaptation
          </span>
        </div>
      </Link>

      {/* Partner Logos */}
      <div className="hidden md:flex items-center gap-3 px-3 py-1.5 rounded-full bg-zinc-900/60 border border-zinc-800/80">
        <span className="text-[10px] font-mono uppercase font-bold text-zinc-400 tracking-wider">
          Powered by
        </span>
        <img 
          src="https://upload.wikimedia.org/wikipedia/commons/thumb/1/14/Google_Cloud_icon_%282026%29.svg/1280px-Google_Cloud_icon_%282026%29.svg.png?utm_source=en.wikipedia.org&utm_campaign=index&utm_content=thumbnail" 
          alt="Google Cloud" 
          className="h-4.5 w-auto object-contain"
          title="Google Cloud Vertex AI & Gemini"
        />
        <div className="h-3 w-[1px] bg-zinc-700" />
        <img 
          src="https://www.nasdaqprivatemarket.com/wp-content/uploads/2025/09/Parallel_logo.jpg" 
          alt="Parallel" 
          className="h-4 w-auto rounded-sm object-contain"
          title="Parallel Regulatory Compliance Search"
        />
      </div>

      <div className="flex items-center gap-4">
        {authState === "SIGNED_IN" && user && (
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2 bg-zinc-900 border border-zinc-800 rounded-full pl-2 pr-4 py-1">
              {user.photoURL ? (
                <img
                  src={user.photoURL}
                  alt={user.displayName || "User"}
                  className="w-6 h-6 rounded-full border border-zinc-700"
                />
              ) : (
                <div className="w-6 h-6 rounded-full bg-zinc-800 border border-zinc-700 flex items-center justify-center text-xs text-white">
                  <User className="w-3.5 h-3.5" />
                </div>
              )}
              <span className="text-xs font-semibold text-zinc-200 hidden md:inline">
                {user.displayName || "Member"}
              </span>
            </div>
            <button
              onClick={signOutUser}
              className="text-zinc-400 hover:text-red-400 transition-colors p-1.5 hover:bg-zinc-900 rounded-lg"
              title="Sign Out"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        )}

        {authState === "GUEST" && (
          <div className="flex items-center gap-3">
            <div className="text-[10px] tracking-widest font-bold uppercase bg-amber-950/40 border border-amber-500/30 text-amber-400 px-2 py-1 rounded-md">
              Guest Session
            </div>
            <button
              onClick={linkAnonymousToGoogle}
              className="flex items-center gap-1.5 bg-red-600 hover:bg-red-500 text-white text-xs font-bold px-3 py-1.5 rounded-lg shadow transition-colors"
            >
              <LogIn className="w-3.5 h-3.5" />
              <span>Sign in to save</span>
            </button>
            <button
              onClick={signOutUser}
              className="text-zinc-400 hover:text-red-400 transition-colors p-1.5 hover:bg-zinc-900 rounded-lg"
              title="Sign Out of Session"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        )}

        {authState === "SIGNED_OUT" && (
          <div className="hidden sm:flex items-center gap-2 text-xs text-zinc-400">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            <span>Vertex AI Veo 3.1 Ready</span>
          </div>
        )}
      </div>
    </header>
  );
};
