"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";

import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { ChangeEvent, EventStatus, Plot } from "@/lib/types";
import EventDetail from "@/components/EventDetail";
import PlotHistory from "@/components/PlotHistory";

const MapView = dynamic(() => import("@/components/MapView"), {
  ssr: false,
  loading: () => <div className="auth-wrap">Loading map…</div>,
});

const STATUS_FILTERS: (EventStatus | "all")[] = ["all", "new", "reviewed", "dismissed"];

function fmtArea(m2: number): string {
  if (m2 >= 1_000_000) return `${(m2 / 1_000_000).toFixed(2)} km²`;
  if (m2 >= 10_000) return `${(m2 / 10_000).toFixed(2)} ha`;
  return `${Math.round(m2).toLocaleString()} m²`;
}

function extractPolygon(json: any): GeoJSON.Polygon | null {
  const fromGeom = (g: any): GeoJSON.Polygon | null => {
    if (!g) return null;
    if (g.type === "Polygon") return g as GeoJSON.Polygon;
    if (g.type === "MultiPolygon" && g.coordinates?.length) {
      return { type: "Polygon", coordinates: g.coordinates[0] };
    }
    return null;
  };
  if (!json || typeof json !== "object") return null;
  if (json.type === "FeatureCollection" && Array.isArray(json.features)) {
    for (const f of json.features) {
      const p = fromGeom(f?.geometry);
      if (p) return p;
    }
    return null;
  }
  if (json.type === "Feature") return fromGeom(json.geometry);
  return fromGeom(json);
}

export default function DashboardPage() {
  const { user } = useAuth();
  const canManage = user?.role === "admin" || user?.role === "analyst";

  const [plots, setPlots] = useState<Plot[]>([]);
  const [events, setEvents] = useState<ChangeEvent[]>([]);
  const [selectedPlotId, setSelectedPlotId] = useState<string | null>(null);
  const [selectedEvent, setSelectedEvent] = useState<ChangeEvent | null>(null);
  const [statusFilter, setStatusFilter] = useState<EventStatus | "all">("all");
  const [drawing, setDrawing] = useState(false);
  const [pendingGeometry, setPendingGeometry] = useState<GeoJSON.Polygon | null>(null);
  const [newName, setNewName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [editingPlotId, setEditingPlotId] = useState<string | null>(null);
  const [historyPlotId, setHistoryPlotId] = useState<string | null>(null);
  const [historyEvents, setHistoryEvents] = useState<ChangeEvent[]>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadPlots = useCallback(async () => {
    setPlots(await apiFetch<Plot[]>("/plots"));
  }, []);

  const loadEvents = useCallback(async () => {
    const qs = statusFilter === "all" ? "" : `?status=${statusFilter}`;
    setEvents(await apiFetch<ChangeEvent[]>(`/change-events${qs}`));
  }, [statusFilter]);

  useEffect(() => {
    loadPlots().catch((e) => setError(String(e.message ?? e)));
  }, [loadPlots]);

  useEffect(() => {
    loadEvents().catch((e) => setError(String(e.message ?? e)));
  }, [loadEvents]);

  const visibleEvents = useMemo(
    () => events.filter((e) => !selectedPlotId || e.plot_id === selectedPlotId),
    [events, selectedPlotId],
  );

  const highlightGeometry = selectedEvent?.geometry ?? null;

  const onDrawComplete = async (geometry: GeoJSON.Polygon) => {
    setDrawing(false);
    if (editingPlotId) {
      const id = editingPlotId;
      setEditingPlotId(null);
      setError(null);
      try {
        await apiFetch<Plot>(`/plots/${id}`, { method: "PATCH", body: { geometry } });
        await loadPlots();
      } catch (e) {
        setError(e instanceof ApiError ? e.message : "Failed to update boundary");
      }
      return;
    }
    setPendingGeometry(geometry);
  };

  const cancelDrawing = () => {
    setDrawing(false);
    setEditingPlotId(null);
  };

  const startEditBoundary = (id: string) => {
    setPendingGeometry(null);
    setNewName("");
    setEditingPlotId(id);
    setSelectedPlotId(id);
    setDrawing(true);
  };

  const onImportFile = async (file: File) => {
    setError(null);
    try {
      const json = JSON.parse(await file.text());
      const polygon = extractPolygon(json);
      if (!polygon) {
        setError("No Polygon found. Provide a GeoJSON Polygon, Feature, or FeatureCollection.");
        return;
      }
      setEditingPlotId(null);
      setDrawing(false);
      setPendingGeometry(polygon);
    } catch {
      setError("Could not parse the file as GeoJSON.");
    }
  };

  const openHistory = async (id: string) => {
    setHistoryPlotId(id);
    setHistoryEvents([]);
    try {
      setHistoryEvents(await apiFetch<ChangeEvent[]>(`/change-events?plot_id=${id}&limit=200`));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to load history");
    }
  };

  const savePlot = async () => {
    if (!pendingGeometry || !newName.trim()) return;
    setError(null);
    try {
      await apiFetch<Plot>("/plots", {
        method: "POST",
        body: { name: newName.trim(), geometry: pendingGeometry },
      });
      setPendingGeometry(null);
      setNewName("");
      await loadPlots();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to save plot");
    }
  };

  const analyzePlot = async (id: string) => {
    setError(null);
    try {
      await apiFetch(`/plots/${id}/analyze`, { method: "POST" });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to queue analysis");
    }
  };

  const deletePlot = async (id: string) => {
    if (!confirm("Delete this plot and its change events?")) return;
    try {
      await apiFetch(`/plots/${id}`, { method: "DELETE" });
      if (selectedPlotId === id) setSelectedPlotId(null);
      await Promise.all([loadPlots(), loadEvents()]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to delete plot");
    }
  };

  const updateStatus = async (id: string, status: "reviewed" | "dismissed") => {
    try {
      const updated = await apiFetch<ChangeEvent>(`/change-events/${id}/status`, {
        method: "PATCH",
        body: { status },
      });
      setSelectedEvent(updated);
      await loadEvents();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to update status");
    }
  };

  const openEvent = (ev: ChangeEvent) => {
    setSelectedEvent(ev);
    setSelectedPlotId(ev.plot_id);
  };

  return (
    <div className="dash">
      <div className="sidebar">
        {error && (
          <div className="error" style={{ marginBottom: 12 }}>
            {error} <button onClick={() => setError(null)}>×</button>
          </div>
        )}

        <div className="row spread">
          <div className="section-title" style={{ margin: 0 }}>
            Plots ({plots.length})
          </div>
          {canManage && !pendingGeometry && (
            <div className="row" style={{ gap: 6 }}>
              <button className="primary" onClick={() => (drawing ? cancelDrawing() : setDrawing(true))}>
                {drawing ? (editingPlotId ? "Editing…" : "Drawing…") : "+ New plot"}
              </button>
              <button onClick={() => fileInputRef.current?.click()} disabled={drawing}>
                Import
              </button>
              <input
                ref={fileInputRef}
                type="file"
                accept=".geojson,.json,application/geo+json,application/json"
                style={{ display: "none" }}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) onImportFile(f);
                  e.target.value = "";
                }}
              />
            </div>
          )}
        </div>

        {pendingGeometry && (
          <div className="list-item" style={{ borderColor: "var(--warn)" }}>
            <label htmlFor="newname">Name your new plot</label>
            <input id="newname" value={newName} onChange={(e) => setNewName(e.target.value)} autoFocus />
            <div className="row" style={{ marginTop: 10 }}>
              <button className="primary" onClick={savePlot} disabled={!newName.trim()}>
                Save plot
              </button>
              <button
                onClick={() => {
                  setPendingGeometry(null);
                  setNewName("");
                }}
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {plots.map((p) => (
          <div
            key={p.id}
            className={`list-item ${selectedPlotId === p.id ? "selected" : ""}`}
            onClick={() => {
              setSelectedPlotId(p.id);
              setSelectedEvent(null);
            }}
          >
            <div className="row spread">
              <b>{p.name}</b>
              <span className="muted">{fmtArea(p.area_m2)}</span>
            </div>
            <div className="muted">
              {p.monitoring_enabled ? "Monitoring on" : "Monitoring off"} ·{" "}
              {p.last_checked_at ? `checked ${new Date(p.last_checked_at).toLocaleDateString()}` : "not checked yet"}
            </div>
            <div className="row" style={{ marginTop: 8, flexWrap: "wrap" }}>
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  openHistory(p.id);
                }}
              >
                History
              </button>
              {canManage && (
                <>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      analyzePlot(p.id);
                    }}
                  >
                    Analyze now
                  </button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      startEditBoundary(p.id);
                    }}
                  >
                    Edit boundary
                  </button>
                  <button
                    className="danger"
                    onClick={(e) => {
                      e.stopPropagation();
                      deletePlot(p.id);
                    }}
                  >
                    Delete
                  </button>
                </>
              )}
            </div>
          </div>
        ))}
        {plots.length === 0 && !pendingGeometry && (
          <p className="muted">No plots yet. {canManage ? "Click “+ New plot” and draw one on the map." : ""}</p>
        )}

        <div className="section-title">Change events</div>
        <div className="row" style={{ gap: 6, marginBottom: 10, flexWrap: "wrap" }}>
          {STATUS_FILTERS.map((s) => (
            <button
              key={s}
              onClick={() => setStatusFilter(s)}
              style={statusFilter === s ? { borderColor: "var(--accent)", color: "var(--accent)" } : undefined}
            >
              {s}
            </button>
          ))}
        </div>
        {selectedPlotId && (
          <p className="muted">
            Showing events for selected plot.{" "}
            <a href="#" onClick={(e) => (e.preventDefault(), setSelectedPlotId(null))}>
              Show all
            </a>
          </p>
        )}

        {visibleEvents.map((ev) => {
          const plot = plots.find((p) => p.id === ev.plot_id);
          return (
            <div key={ev.id} className="list-item" onClick={() => openEvent(ev)}>
              <div className="row spread">
                <b>{plot?.name ?? "Plot"}</b>
                <span className={`badge ${ev.status}`}>{ev.status}</span>
              </div>
              <div className="muted">
                {fmtArea(ev.area_changed_m2)} disturbed · {(ev.change_score * 100).toFixed(1)}%
              </div>
              <div className="muted">{new Date(ev.detected_at).toLocaleString()}</div>
            </div>
          );
        })}
        {visibleEvents.length === 0 && <p className="muted">No change events.</p>}
      </div>

      <div className="maparea">
        <MapView
          plots={plots}
          selectedPlotId={selectedPlotId}
          highlightGeometry={highlightGeometry}
          previewGeometry={editingPlotId ? null : pendingGeometry}
          drawing={drawing}
          drawHint={editingPlotId ? "Redraw this plot's boundary" : "Click the map to add corners"}
          onDrawComplete={onDrawComplete}
          onCancelDraw={cancelDrawing}
          onSelectPlot={(id) => {
            setSelectedPlotId(id);
            setSelectedEvent(null);
          }}
        />
      </div>

      {selectedEvent && (
        <EventDetail
          event={selectedEvent}
          canReview={!!canManage}
          onClose={() => setSelectedEvent(null)}
          onUpdateStatus={updateStatus}
        />
      )}

      {historyPlotId && (
        <PlotHistory
          plotName={plots.find((p) => p.id === historyPlotId)?.name ?? "Plot"}
          events={historyEvents}
          onClose={() => setHistoryPlotId(null)}
          onSelectEvent={(ev) => {
            setHistoryPlotId(null);
            openEvent(ev);
          }}
        />
      )}
    </div>
  );
}
