"use client";

import AuthImage from "./AuthImage";
import BeforeAfterSlider from "./BeforeAfterSlider";
import type { ChangeEvent } from "@/lib/types";

interface Props {
  event: ChangeEvent;
  canReview: boolean;
  onClose: () => void;
  onUpdateStatus: (id: string, status: "reviewed" | "dismissed") => void;
}

export default function EventDetail({ event, canReview, onClose, onUpdateStatus }: Props) {
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="row spread">
          <h2 style={{ margin: 0 }}>Change event</h2>
          <button onClick={onClose}>Close</button>
        </div>

        <div className="row" style={{ gap: 16, marginTop: 12, flexWrap: "wrap" }}>
          <span className={`badge ${event.status}`}>{event.status}</span>
          <span className="muted">Detected {new Date(event.detected_at).toLocaleString()}</span>
        </div>

        <p>
          Disturbed area: <b>{Math.round(event.area_changed_m2).toLocaleString()} m²</b> · change score{" "}
          <b>{(event.change_score * 100).toFixed(1)}%</b>
        </p>
        <p className="muted">
          Baseline {event.baseline_scene_date ?? "?"} → current {event.current_scene_date ?? "?"}
        </p>

        {event.before_thumb_url && event.after_thumb_url ? (
          <>
            <p className="muted" style={{ margin: "12px 0 6px" }}>Drag to compare baseline vs current</p>
            <BeforeAfterSlider beforeSrc={event.before_thumb_url} afterSrc={event.after_thumb_url} />
            {event.diff_thumb_url && (
              <figure className="diff-figure">
                <AuthImage src={event.diff_thumb_url} alt="detected change" />
                <figcaption>Detected change (red)</figcaption>
              </figure>
            )}
          </>
        ) : (
          <div className="thumbs">
            {event.before_thumb_url && (
              <figure>
                <AuthImage src={event.before_thumb_url} alt="baseline" />
                <figcaption>Baseline</figcaption>
              </figure>
            )}
            {event.after_thumb_url && (
              <figure>
                <AuthImage src={event.after_thumb_url} alt="current" />
                <figcaption>Current</figcaption>
              </figure>
            )}
            {event.diff_thumb_url && (
              <figure>
                <AuthImage src={event.diff_thumb_url} alt="detected change" />
                <figcaption>Detected change (red)</figcaption>
              </figure>
            )}
          </div>
        )}

        {canReview && (
          <div className="row" style={{ marginTop: 18 }}>
            <button className="primary" onClick={() => onUpdateStatus(event.id, "reviewed")}>
              Mark reviewed
            </button>
            <button className="danger" onClick={() => onUpdateStatus(event.id, "dismissed")}>
              Dismiss
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
