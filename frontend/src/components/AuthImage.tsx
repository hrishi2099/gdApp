"use client";

import { useEffect, useState } from "react";

import { apiFetchObjectUrl } from "@/lib/api";

export default function AuthImage({ src, alt }: { src: string; alt: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let active = true;
    let objectUrl: string | null = null;
    (async () => {
      try {
        const u = await apiFetchObjectUrl(src);
        if (active) {
          objectUrl = u;
          setUrl(u);
        } else {
          URL.revokeObjectURL(u);
        }
      } catch {
        if (active) setError(true);
      }
    })();
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [src]);

  if (error) return <div className="muted">unavailable</div>;
  if (!url) return <div className="muted">loading…</div>;
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={url} alt={alt} />;
}
