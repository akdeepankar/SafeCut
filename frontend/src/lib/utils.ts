import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Validates whether a media URL points to an actual video/audio stream rather than a JSON error.
 */
export async function verifyMediaEndpoint(url: string): Promise<{ ok: boolean; contentType?: string; error?: string }> {
  try {
    const res = await fetch(url, { method: "HEAD" });
    const contentType = res.headers.get("content-type") || "";

    if (!res.ok) {
      return { ok: false, error: `Media server returned HTTP ${res.status}` };
    }

    if (contentType.includes("application/json")) {
      return { ok: false, error: "Endpoint returned JSON metadata instead of media stream" };
    }

    return { ok: true, contentType };
  } catch (err: any) {
    return { ok: false, error: err.message || "Failed to reach media endpoint" };
  }
}
