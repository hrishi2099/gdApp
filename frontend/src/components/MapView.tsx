"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import { useEffect, useRef, useState } from "react";
import type { GeoJSONSource, Map as MLMap } from "maplibre-gl";

import type { Plot } from "@/lib/types";

interface MapViewProps {
  plots: Plot[];
  selectedPlotId: string | null;
  highlightGeometry: GeoJSON.Geometry | null;
  previewGeometry?: GeoJSON.Geometry | null;
  drawing: boolean;
  drawHint?: string;
  onDrawComplete: (geometry: GeoJSON.Polygon) => void;
  onCancelDraw: () => void;
  onSelectPlot: (id: string) => void;
}

const OSM_STYLE = {
  version: 8,
  sources: {
    osm: {
      type: "raster",
      tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
      tileSize: 256,
      attribution: "© OpenStreetMap contributors",
    },
  },
  layers: [{ id: "osm", type: "raster", source: "osm" }],
};

const emptyFC = (): GeoJSON.FeatureCollection => ({ type: "FeatureCollection", features: [] });

function geomBounds(geom: GeoJSON.Geometry): [number, number, number, number] | null {
  const coords: number[][] = [];
  const walk = (c: any) => {
    if (typeof c[0] === "number") coords.push(c as number[]);
    else c.forEach(walk);
  };
  if (!("coordinates" in geom)) return null;
  walk((geom as any).coordinates);
  if (!coords.length) return null;
  let minx = Infinity,
    miny = Infinity,
    maxx = -Infinity,
    maxy = -Infinity;
  for (const [x, y] of coords) {
    minx = Math.min(minx, x);
    miny = Math.min(miny, y);
    maxx = Math.max(maxx, x);
    maxy = Math.max(maxy, y);
  }
  return [minx, miny, maxx, maxy];
}

export default function MapView(props: MapViewProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MLMap | null>(null);
  const propsRef = useRef(props);
  const drawingRef = useRef(props.drawing);
  const pointsRef = useRef<[number, number][]>([]);
  const prevSelRef = useRef<string | null>(null);
  const fittedRef = useRef(false);
  const [ready, setReady] = useState(false);
  const [pointCount, setPointCount] = useState(0);

  useEffect(() => {
    propsRef.current = props;
  });

  const setSourceData = (id: string, data: GeoJSON.FeatureCollection) => {
    const src = mapRef.current?.getSource(id) as GeoJSONSource | undefined;
    src?.setData(data);
  };

  const clearDraw = () => {
    pointsRef.current = [];
    setPointCount(0);
    setSourceData("draw", emptyFC());
    setSourceData("draw-pts", emptyFC());
  };

  const updateDraw = () => {
    const pts = pointsRef.current;
    const features: GeoJSON.Feature[] = [];
    if (pts.length >= 2) {
      const line = pts.length >= 3 ? [...pts, pts[0]] : pts;
      features.push({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: line } });
    }
    if (pts.length >= 3) {
      features.push({
        type: "Feature",
        properties: {},
        geometry: { type: "Polygon", coordinates: [[...pts, pts[0]]] },
      });
    }
    setSourceData("draw", { type: "FeatureCollection", features });
    setSourceData("draw-pts", {
      type: "FeatureCollection",
      features: pts.map((p) => ({ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: p } })),
    });
  };

  const finishDraw = () => {
    const pts = pointsRef.current;
    if (pts.length < 3) return;
    const polygon: GeoJSON.Polygon = { type: "Polygon", coordinates: [[...pts, pts[0]]] };
    clearDraw();
    propsRef.current.onDrawComplete(polygon);
  };

  const cancelDraw = () => {
    clearDraw();
    propsRef.current.onCancelDraw();
  };

  // Initialize the map once.
  useEffect(() => {
    let cancelled = false;
    let map: MLMap | undefined;
    (async () => {
      const maplibregl = (await import("maplibre-gl")).default;
      if (cancelled || !containerRef.current) return;
      map = new maplibregl.Map({
        container: containerRef.current,
        style: OSM_STYLE as any,
        center: [0, 20],
        zoom: 2,
      });
      map.addControl(new maplibregl.NavigationControl(), "top-right");

      map.on("load", () => {
        map!.addSource("plots", { type: "geojson", data: emptyFC(), promoteId: "id" });
        map!.addLayer({
          id: "plots-fill",
          type: "fill",
          source: "plots",
          paint: {
            "fill-color": "#38bdf8",
            "fill-opacity": ["case", ["boolean", ["feature-state", "selected"], false], 0.4, 0.12],
          },
        });
        map!.addLayer({ id: "plots-line", type: "line", source: "plots", paint: { "line-color": "#38bdf8", "line-width": 2 } });

        map!.addSource("events", { type: "geojson", data: emptyFC() });
        map!.addLayer({ id: "events-fill", type: "fill", source: "events", paint: { "fill-color": "#f87171", "fill-opacity": 0.45 } });
        map!.addLayer({ id: "events-line", type: "line", source: "events", paint: { "line-color": "#f87171", "line-width": 1.5 } });

        map!.addSource("preview", { type: "geojson", data: emptyFC() });
        map!.addLayer({ id: "preview-fill", type: "fill", source: "preview", paint: { "fill-color": "#fbbf24", "fill-opacity": 0.2 } });
        map!.addLayer({ id: "preview-line", type: "line", source: "preview", paint: { "line-color": "#fbbf24", "line-width": 2, "line-dasharray": [2, 1] } });

        map!.addSource("draw", { type: "geojson", data: emptyFC() });
        map!.addLayer({ id: "draw-fill", type: "fill", source: "draw", paint: { "fill-color": "#fbbf24", "fill-opacity": 0.25 } });
        map!.addLayer({ id: "draw-line", type: "line", source: "draw", paint: { "line-color": "#fbbf24", "line-width": 2 } });
        map!.addSource("draw-pts", { type: "geojson", data: emptyFC() });
        map!.addLayer({ id: "draw-pts", type: "circle", source: "draw-pts", paint: { "circle-radius": 4, "circle-color": "#fbbf24" } });

        setReady(true);
      });

      map.on("click", (e) => {
        if (!drawingRef.current) return;
        pointsRef.current.push([e.lngLat.lng, e.lngLat.lat]);
        setPointCount(pointsRef.current.length);
        updateDraw();
      });

      map.on("click", "plots-fill", (e) => {
        if (drawingRef.current) return;
        const id = e.features?.[0]?.properties?.id;
        if (id) propsRef.current.onSelectPlot(String(id));
      });
      map.on("mouseenter", "plots-fill", () => {
        if (map && !drawingRef.current) map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "plots-fill", () => {
        if (map) map.getCanvas().style.cursor = "";
      });

      mapRef.current = map;
    })();

    return () => {
      cancelled = true;
      map?.remove();
      mapRef.current = null;
    };
  }, []);

  // Drawing toggle.
  useEffect(() => {
    drawingRef.current = props.drawing;
    if (mapRef.current) mapRef.current.getCanvas().style.cursor = props.drawing ? "crosshair" : "";
    if (!props.drawing) clearDraw();
  }, [props.drawing]);

  // Update plots layer + fit bounds the first time we have plots.
  useEffect(() => {
    if (!ready) return;
    const features: GeoJSON.Feature[] = props.plots
      .filter((p) => p.geometry)
      .map((p) => ({
        type: "Feature",
        id: p.id,
        properties: { id: p.id, name: p.name },
        geometry: p.geometry as GeoJSON.Geometry,
      }));
    setSourceData("plots", { type: "FeatureCollection", features });

    if (!fittedRef.current && features.length && mapRef.current) {
      let b: [number, number, number, number] | null = null;
      for (const f of features) {
        const fb = geomBounds(f.geometry!);
        if (!fb) continue;
        b = b
          ? [Math.min(b[0], fb[0]), Math.min(b[1], fb[1]), Math.max(b[2], fb[2]), Math.max(b[3], fb[3])]
          : fb;
      }
      if (b) {
        mapRef.current.fitBounds(
          [
            [b[0], b[1]],
            [b[2], b[3]],
          ],
          { padding: 60, maxZoom: 16, duration: 0 },
        );
        fittedRef.current = true;
      }
    }
  }, [ready, props.plots]);

  // Selected plot highlight + fly-to.
  useEffect(() => {
    if (!ready || !mapRef.current) return;
    const map = mapRef.current;
    if (prevSelRef.current) map.setFeatureState({ source: "plots", id: prevSelRef.current }, { selected: false });
    if (props.selectedPlotId) {
      map.setFeatureState({ source: "plots", id: props.selectedPlotId }, { selected: true });
      const plot = props.plots.find((p) => p.id === props.selectedPlotId);
      if (plot?.geometry) {
        const b = geomBounds(plot.geometry);
        if (b)
          map.fitBounds(
            [
              [b[0], b[1]],
              [b[2], b[3]],
            ],
            { padding: 80, maxZoom: 17, duration: 600 },
          );
      }
    }
    prevSelRef.current = props.selectedPlotId;
  }, [ready, props.selectedPlotId, props.plots]);

  // Event geometry overlay.
  useEffect(() => {
    if (!ready) return;
    setSourceData(
      "events",
      props.highlightGeometry
        ? { type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry: props.highlightGeometry }] }
        : emptyFC(),
    );
  }, [ready, props.highlightGeometry]);

  // Pending/imported geometry preview overlay (+ fit to it).
  useEffect(() => {
    if (!ready) return;
    setSourceData(
      "preview",
      props.previewGeometry
        ? { type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry: props.previewGeometry }] }
        : emptyFC(),
    );
    if (props.previewGeometry && mapRef.current) {
      const b = geomBounds(props.previewGeometry);
      if (b)
        mapRef.current.fitBounds(
          [
            [b[0], b[1]],
            [b[2], b[3]],
          ],
          { padding: 80, maxZoom: 17, duration: 600 },
        );
    }
  }, [ready, props.previewGeometry]);

  return (
    <div style={{ position: "absolute", inset: 0 }}>
      <div ref={containerRef} style={{ position: "absolute", inset: 0 }} />
      {props.drawing && (
        <div className="draw-banner">
          <span>{props.drawHint ?? "Click the map to add corners"} ({pointCount}).</span>
          <button className="primary" onClick={finishDraw} disabled={pointCount < 3}>
            Finish
          </button>
          <button onClick={cancelDraw}>Cancel</button>
        </div>
      )}
    </div>
  );
}
