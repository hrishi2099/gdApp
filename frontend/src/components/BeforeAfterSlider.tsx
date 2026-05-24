"use client";

import { useEffect, useState } from "react";

import { apiFetchObjectUrl } from "@/lib/api";

interface Props {
  beforeSrc: string;
  afterSrc: string;
}

export default function BeforeAfterSlider({ beforeSrc, afterSrc }: Props) {
  const [before, setBefore] = useState<string | null>(null);
  const [after, setAfter] = useState<string | null>(null);
  const [pos, setPos] = useState(50);
  const [error, setError] = useState(false);

  useEffect(() => {
    let active = true;
    let urls: string[] = [];
    (async () => {
      try {
        const [b, a] = await Promise.all([apiFetchObjectUrl(beforeSrc), apiFetchObjectUrl(afterSrc)]);
        if (active) {
          urls = [b, a];
          setBefore(b);
          setAfter(a);
        } else {
          URL.revokeObjectURL(b);
          URL.revokeObjectURL(a);
        }
      } catch {
        if (active) setError(true);
      }
    })();
    return () => {
      active = false;
      urls.forEach((u) => URL.revokeObjectURL(u));
    };
  }, [beforeSrc, afterSrc]);

  if (error) return <div className="muted">imagery unavailable</div>;
  if (!before || !after) return <div className="muted">loading imagery…</div>;

  return (
    <div>
      <div className="ba">
        {/* eslint-disable @next/next/no-img-element */}
        <img className="ba-after" src={after} alt="current scene" />
        <img
          className="ba-before"
          src={before}
          alt="baseline scene"
          style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }}
        />
        {/* eslint-enable @next/next/no-img-element */}
        <div className="ba-divider" style={{ left: `${pos}%` }} />
        <span className="ba-tag ba-tag-left">Baseline</span>
        <span className="ba-tag ba-tag-right">Current</span>
      </div>
      <input
        className="ba-range"
        type="range"
        min={0}
        max={100}
        value={pos}
        onChange={(e) => setPos(Number(e.target.value))}
        aria-label="Compare baseline and current imagery"
      />
    </div>
  );
}
