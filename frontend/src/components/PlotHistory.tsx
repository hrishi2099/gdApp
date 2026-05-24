"use client";

import type { ChangeEvent } from "@/lib/types";

interface Props {
  plotName: string;
  events: ChangeEvent[];
  onClose: () => void;
  onSelectEvent: (ev: ChangeEvent) => void;
}

function fmtArea(m2: number): string {
  if (m2 >= 1_000_000) return `${(m2 / 1_000_000).toFixed(2)} km²`;
  if (m2 >= 10_000) return `${(m2 / 10_000).toFixed(2)} ha`;
  return `${Math.round(m2).toLocaleString()} m²`;
}

function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const w = 280;
  const h = 48;
  const max = Math.max(...values, 0.0001);
  const step = w / (values.length - 1);
  const pts = values
    .map((v, i) => `${(i * step).toFixed(1)},${(h - (v / max) * (h - 6) - 3).toFixed(1)}`)
    .join(" ");
  return (
    <svg width={w} height={h} style={{ display: "block", marginTop: 8 }}>
      <polyline points={pts} fill="none" stroke="var(--accent)" strokeWidth={2} />
      {values.map((v, i) => (
        <circle key={i} cx={i * step} cy={h - (v / max) * (h - 6) - 3} r={2.5} fill="var(--accent)" />
      ))}
    </svg>
  );
}

export default function PlotHistory({ plotName, events, onClose, onSelectEvent }: Props) {
  // Chronological for the sparkline (oldest -> newest); feed is newest-first.
  const chrono = [...events].sort(
    (a, b) => new Date(a.detected_at).getTime() - new Date(b.detected_at).getTime(),
  );
  const feed = [...chrono].reverse();
  const scores = chrono.map((e) => e.change_score);
  const totalArea = events.reduce((s, e) => s + e.area_changed_m2, 0);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="row spread">
          <h2 style={{ margin: 0 }}>History · {plotName}</h2>
          <button onClick={onClose}>Close</button>
        </div>

        <p className="muted" style={{ marginTop: 8 }}>
          {events.length} change event{events.length === 1 ? "" : "s"} · {fmtArea(totalArea)} total disturbed
        </p>
        {scores.length >= 2 && (
          <>
            <div className="section-title" style={{ marginBottom: 0 }}>Change score over time</div>
            <Sparkline values={scores} />
          </>
        )}

        <div className="section-title">Timeline</div>
        {feed.length === 0 && <p className="muted">No change events recorded for this plot yet.</p>}
        <div className="timeline">
          {feed.map((ev) => (
            <div key={ev.id} className="timeline-item" onClick={() => onSelectEvent(ev)}>
              <div className="timeline-dot" />
              <div style={{ flex: 1 }}>
                <div className="row spread">
                  <b>{new Date(ev.detected_at).toLocaleDateString()}</b>
                  <span className={`badge ${ev.status}`}>{ev.status}</span>
                </div>
                <div className="muted">
                  {fmtArea(ev.area_changed_m2)} · score {(ev.change_score * 100).toFixed(1)}%
                  {ev.current_scene_date ? ` · scene ${ev.current_scene_date}` : ""}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
