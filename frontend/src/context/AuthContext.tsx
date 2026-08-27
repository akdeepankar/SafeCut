"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { api } from "../lib/api";

export type AuthState = "AUTH_LOADING" | "SIGNED_OUT" | "GUEST" | "SIGNED_IN";

export interface SimpleUser {
  uid: string;
  email: string | null;
  displayName: string | null;
  photoURL: string | null;
  isAnonymous: boolean;
  getIdToken: () => Promise<string>;
}

interface AuthContextType {
  user: SimpleUser | null;
  authState: AuthState;
  signInWithGoogle: () => Promise<void>;
  continueAsGuest: () => Promise<void>;
  signOutUser: () => Promise<void>;
  linkAnonymousToGoogle: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

// Detect if we should use local mock fallback mode
const isMockMode =
  !process.env.NEXT_PUBLIC_FIREBASE_API_KEY ||
  process.env.NEXT_PUBLIC_FIREBASE_API_KEY === "mock-api-key-safecut";

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<SimpleUser | null>(null);
  const [authState, setAuthState] = useState<AuthState>("AUTH_LOADING");

  useEffect(() => {
    if (isMockMode) {
      // Local Mock Auth Logic
      const storedUser = localStorage.getItem("safecut_mock_user");
      if (storedUser) {
        try {
          const parsed = JSON.parse(storedUser);
          setUser({
            ...parsed,
            getIdToken: async () => parsed.isAnonymous ? "mock-id-token-guest" : "mock-id-token-google",
          });
          setAuthState(parsed.isAnonymous ? "GUEST" : "SIGNED_IN");
        } catch {
          setAuthState("SIGNED_OUT");
        }
      } else {
        setAuthState("SIGNED_OUT");
      }
    } else {
      // Standard Live Firebase Web Auth
      const initFirebase = async () => {
        try {
          const { auth } = await import("../lib/firebase");
          const unsubscribe = auth.onAuthStateChanged((fbUser) => {
            if (fbUser) {
              const wrappedUser: SimpleUser = {
                uid: fbUser.uid,
                email: fbUser.email,
                displayName: fbUser.displayName,
                photoURL: fbUser.photoURL,
                isAnonymous: fbUser.isAnonymous,
                getIdToken: async () => await fbUser.getIdToken(),
              };
              setUser(wrappedUser);
              setAuthState(fbUser.isAnonymous ? "GUEST" : "SIGNED_IN");
            } else {
              setUser(null);
              setAuthState("SIGNED_OUT");
            }
          });
          return () => unsubscribe();
        } catch (err) {
          console.warn("Firebase Auth load failed. Falling back to mock auth mode:", err);
          setAuthState("SIGNED_OUT");
        }
      };
      
      let cleanup: (() => void) | undefined;
      initFirebase().then((unsub) => {
        if (unsub) cleanup = unsub;
      });
      return () => {
        if (cleanup) cleanup();
      };
    }
  }, []);

  const signInWithGoogle = async () => {
    setAuthState("AUTH_LOADING");
    if (isMockMode) {
      // Simulate Google Sign In
      const mockGoogleUser = {
        uid: "mock_google_user_id",
        email: "member@safecut.ai",
        displayName: "Creative Editor",
        photoURL: null,
        isAnonymous: false,
      };
      localStorage.setItem("safecut_mock_user", JSON.stringify(mockGoogleUser));
      setUser({
        ...mockGoogleUser,
        getIdToken: async () => "mock-id-token-google",
      });
      setAuthState("SIGNED_IN");
    } else {
      try {
        const { auth, googleProvider, signInWithPopup } = await import("../lib/firebase");
        const result = await signInWithPopup(auth, googleProvider);
        const fbUser = result.user;
        setUser({
          uid: fbUser.uid,
          email: fbUser.email,
          displayName: fbUser.displayName,
          photoURL: fbUser.photoURL,
          isAnonymous: fbUser.isAnonymous,
          getIdToken: async () => await fbUser.getIdToken(),
        });
        setAuthState("SIGNED_IN");
      } catch (err) {
        setAuthState("SIGNED_OUT");
        console.error("Google login failed:", err);
        throw err;
      }
    }
  };

  const continueAsGuest = async () => {
    setAuthState("AUTH_LOADING");
    if (isMockMode) {
      // Simulate Anonymous Guest Sign In
      const mockGuestUser = {
        uid: "mock_guest_user_id",
        email: null,
        displayName: "Guest User",
        photoURL: null,
        isAnonymous: true,
      };
      localStorage.setItem("safecut_mock_user", JSON.stringify(mockGuestUser));
      setUser({
        ...mockGuestUser,
        getIdToken: async () => "mock-id-token-guest",
      });
      setAuthState("GUEST");
    } else {
      try {
        const { auth, signInAnonymously } = await import("../lib/firebase");
        const result = await signInAnonymously(auth);
        const fbUser = result.user;
        setUser({
          uid: fbUser.uid,
          email: fbUser.email,
          displayName: fbUser.displayName,
          photoURL: fbUser.photoURL,
          isAnonymous: fbUser.isAnonymous,
          getIdToken: async () => await fbUser.getIdToken(),
        });
        setAuthState("GUEST");
      } catch (err) {
        setAuthState("SIGNED_OUT");
        console.error("Guest login failed:", err);
        throw err;
      }
    }
  };

  const signOutUser = async () => {
    setAuthState("AUTH_LOADING");
    if (isMockMode) {
      localStorage.removeItem("safecut_mock_user");
      setUser(null);
      setAuthState("SIGNED_OUT");
    } else {
      try {
        const { auth, signOut } = await import("../lib/firebase");
        await signOut(auth);
        setUser(null);
        setAuthState("SIGNED_OUT");
      } catch (err) {
        console.error("Sign out failed:", err);
      }
    }
  };

  const linkAnonymousToGoogle = async () => {
    if (!user) throw new Error("No active session.");
    const guestUid = user.uid;
    setAuthState("AUTH_LOADING");

    if (isMockMode) {
      // Simulate guest account upgrade
      const mockGoogleUser = {
        uid: "mock_google_user_id",
        email: "member@safecut.ai",
        displayName: "Creative Editor",
        photoURL: null,
        isAnonymous: false,
      };
      localStorage.setItem("safecut_mock_user", JSON.stringify(mockGoogleUser));
      setUser({
        ...mockGoogleUser,
        getIdToken: async () => "mock-id-token-google",
      });
      setAuthState("SIGNED_IN");
      
      // Update backend projects ownership mapping
      await api.upgradeGuestSession(guestUid);
    } else {
      try {
        const { auth, googleProvider, signInWithPopup, linkWithCredential, GoogleAuthProvider } = await import("../lib/firebase");
        if (!auth.currentUser) throw new Error("No active currentUser.");
        
        const result = await signInWithPopup(auth, googleProvider);
        const fbUser = result.user;
        const credential = GoogleAuthProvider.credentialFromResult(result);
        if (credential) {
          await linkWithCredential(auth.currentUser, credential);
          await api.upgradeGuestSession(guestUid);
        }
        
        setUser({
          uid: fbUser.uid,
          email: fbUser.email,
          displayName: fbUser.displayName,
          photoURL: fbUser.photoURL,
          isAnonymous: fbUser.isAnonymous,
          getIdToken: async () => await fbUser.getIdToken(),
        });
        setAuthState("SIGNED_IN");
      } catch (err: any) {
        if (err.code === "auth/credential-already-in-use" && err.customData?._tokenResponse?.idToken) {
          console.log("Account already linked. Manually updating database ownership...");
          const { auth, googleProvider, signInWithPopup } = await import("../lib/firebase");
          await signInWithPopup(auth, googleProvider);
          await api.upgradeGuestSession(guestUid);
          setAuthState("SIGNED_IN");
        } else {
          setAuthState("GUEST");
          console.error("Google session upgrade failed:", err);
          throw err;
        }
      }
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        authState,
        signInWithGoogle,
        continueAsGuest,
        signOutUser,
        linkAnonymousToGoogle,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
};
