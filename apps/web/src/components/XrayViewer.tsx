import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { INFERNO } from "@/lib/colormap";
import type { Region } from "@/lib/types";

export interface ViewerHandle {
  zoomIn: () => void;
  zoomOut: () => void;
  reset: () => void;
  cycleWindow: () => void;
}

interface Props {
  src: string | null;
  heatmap: Uint8Array | null; // N*N uint8, row-major
  heatmapSize: number;
  showHeatmap: boolean;
  opacity: number; // 0..1
  threshold: number; // 0..1, hide activations below
  contour: boolean;
  region?: Region | null;
  drawMode?: boolean;
  onRegionDrawn?: (r: { x: number; y: number; w: number; h: number }) => void;
  drawnRegion?: { x: number; y: number; w: number; h: number } | null;
  label?: string;
}

const WL_PRESETS = [
  { name: "Default", center: 128, width: 256 },
  { name: "Lung", center: 100, width: 180 },
  { name: "Mediastinum", center: 150, width: 120 },
  { name: "Bone", center: 180, width: 160 },
];
const UP = 256; // heatmap render resolution

function upsample(src: Uint8Array, n: number): Float32Array {
  const out = new Float32Array(UP * UP);
  for (let y = 0; y < UP; y++) {
    const fy = ((y + 0.5) / UP) * n - 0.5;
    const y0 = Math.max(0, Math.floor(fy));
    const y1 = Math.min(n - 1, y0 + 1);
    const wy = Math.min(1, Math.max(0, fy - y0));
    for (let x = 0; x < UP; x++) {
      const fx = ((x + 0.5) / UP) * n - 0.5;
      const x0 = Math.max(0, Math.floor(fx));
      const x1 = Math.min(n - 1, x0 + 1);
      const wx = Math.min(1, Math.max(0, fx - x0));
      const a = src[y0 * n + x0] * (1 - wx) + src[y0 * n + x1] * wx;
      const b = src[y1 * n + x0] * (1 - wx) + src[y1 * n + x1] * wx;
      out[y * UP + x] = (a * (1 - wy) + b * wy) / 255;
    }
  }
  return out;
}

export const XrayViewer = forwardRef<ViewerHandle, Props>(function XrayViewer(props, ref) {
  const { src, heatmap, heatmapSize, showHeatmap, opacity, threshold, contour, region, drawMode, onRegionDrawn, drawnRegion, label } = props;
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const [gray, setGray] = useState<ImageData | null>(null);
  const [view, setView] = useState({ zoom: 1, px: 0, py: 0 });
  const [wl, setWl] = useState(WL_PRESETS[0]);
  const [size, setSize] = useState({ w: 800, h: 600 });
  const drag = useRef<{ mode: "pan" | "wl" | "draw"; x: number; y: number; start: typeof view; wl: typeof wl; ix?: number; iy?: number } | null>(null);
  const [draft, setDraft] = useState<{ x: number; y: number; w: number; h: number } | null>(null);

  useImperativeHandle(ref, () => ({
    zoomIn: () => setView((v) => ({ ...v, zoom: Math.min(8, v.zoom * 1.25) })),
    zoomOut: () => setView((v) => ({ ...v, zoom: Math.max(0.5, v.zoom / 1.25) })),
    reset: () => {
      setView({ zoom: 1, px: 0, py: 0 });
      setWl(WL_PRESETS[0]);
    },
    cycleWindow: () => setWl((w) => WL_PRESETS[(WL_PRESETS.findIndex((p) => p.name === w.name) + 1) % WL_PRESETS.length]),
  }));

  useEffect(() => {
    if (!src) return;
    const im = new Image();
    im.onload = () => {
      const c = document.createElement("canvas");
      c.width = im.naturalWidth;
      c.height = im.naturalHeight;
      const ctx = c.getContext("2d")!;
      ctx.drawImage(im, 0, 0);
      setGray(ctx.getImageData(0, 0, c.width, c.height));
      setImg(im);
    };
    im.src = src;
  }, [src]);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setSize({ w: e.contentRect.width, h: e.contentRect.height }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Window/level applied to a full-resolution offscreen copy.
  const windowed = useMemo(() => {
    if (!gray) return null;
    const c = document.createElement("canvas");
    c.width = gray.width;
    c.height = gray.height;
    const out = new ImageData(gray.width, gray.height);
    const lo = wl.center - wl.width / 2;
    const lut = new Uint8ClampedArray(256);
    for (let v = 0; v < 256; v++) lut[v] = ((v - lo) / wl.width) * 255;
    for (let i = 0; i < gray.data.length; i += 4) {
      const v = lut[gray.data[i]];
      out.data[i] = out.data[i + 1] = out.data[i + 2] = v;
      out.data[i + 3] = 255;
    }
    c.getContext("2d")!.putImageData(out, 0, 0);
    return c;
  }, [gray, wl]);

  const up = useMemo(() => (heatmap ? upsample(heatmap, heatmapSize) : null), [heatmap, heatmapSize]);

  const heat = useMemo(() => {
    if (!up) return null;
    const c = document.createElement("canvas");
    c.width = c.height = UP;
    const data = new ImageData(UP, UP);
    const levels = [0.5, 0.7, 0.9].map((l) => threshold + (1 - threshold) * (l - 0.4));
    for (let y = 0; y < UP; y++) {
      for (let x = 0; x < UP; x++) {
        const i = y * UP + x;
        const v = up[i];
        let a = 0;
        let t = v;
        if (contour) {
          for (const lv of levels) {
            const inside = v >= lv;
            const right = x + 1 < UP ? up[i + 1] >= lv : inside;
            const down = y + 1 < UP ? up[i + UP] >= lv : inside;
            if (inside !== right || inside !== down) {
              a = 255;
              t = lv;
            }
          }
        } else if (v >= threshold) {
          a = 255 * opacity * (0.35 + (0.65 * (v - threshold)) / Math.max(1e-3, 1 - threshold));
        }
        const k = Math.round(Math.min(1, Math.max(0, contour ? 0.55 + t * 0.45 : t)) * 255) * 3;
        data.data[i * 4] = INFERNO[k];
        data.data[i * 4 + 1] = INFERNO[k + 1];
        data.data[i * 4 + 2] = INFERNO[k + 2];
        data.data[i * 4 + 3] = contour ? a * Math.max(opacity, 0.6) : a;
      }
    }
    c.getContext("2d")!.putImageData(data, 0, 0);
    return c;
  }, [up, opacity, threshold, contour]);

  const geom = useCallback(() => {
    if (!img) return null;
    const fit = Math.min(size.w / img.naturalWidth, size.h / img.naturalHeight);
    const s = fit * view.zoom;
    const w = img.naturalWidth * s;
    const h = img.naturalHeight * s;
    return { x: (size.w - w) / 2 + view.px, y: (size.h - h) / 2 + view.py, w, h };
  }, [img, size, view]);

  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = size.w * dpr;
    c.height = size.h * dpr;
    const ctx = c.getContext("2d")!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#000000";
    ctx.fillRect(0, 0, size.w, size.h);
    const g = geom();
    if (!g || !windowed) return;
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(windowed, g.x, g.y, g.w, g.h);
    if (showHeatmap && heat) ctx.drawImage(heat, g.x, g.y, g.w, g.h);
    if (showHeatmap && region) {
      ctx.strokeStyle = "#F8C932";
      ctx.setLineDash([6, 4]);
      ctx.lineWidth = 2;
      ctx.strokeRect(g.x + region.x * g.w, g.y + region.y * g.h, region.w * g.w, region.h * g.h);
      ctx.setLineDash([]);
    }
    const r = draft ?? drawnRegion;
    if (r) {
      ctx.strokeStyle = "#5FBF86";
      ctx.lineWidth = 2;
      ctx.strokeRect(g.x + r.x * g.w, g.y + r.y * g.h, r.w * g.w, r.h * g.h);
    }
  }, [size, geom, windowed, heat, showHeatmap, region, draft, drawnRegion]);

  const toImage = (cx: number, cy: number) => {
    const g = geom();
    const rect = canvas.current!.getBoundingClientRect();
    if (!g) return { ix: 0, iy: 0 };
    return { ix: Math.min(1, Math.max(0, (cx - rect.left - g.x) / g.w)), iy: Math.min(1, Math.max(0, (cy - rect.top - g.y) / g.h)) };
  };

  return (
    <div ref={wrap} className="relative h-full w-full select-none overflow-hidden bg-black">
      <canvas
        ref={canvas}
        role="img"
        aria-label={label ?? "Chest X-ray"}
        className={drawMode ? "cursor-crosshair" : "cursor-grab"}
        style={{ width: size.w, height: size.h }}
        onContextMenu={(e) => e.preventDefault()}
        onWheel={(e) => {
          const f = e.deltaY < 0 ? 1.1 : 1 / 1.1;
          setView((v) => ({ ...v, zoom: Math.min(8, Math.max(0.5, v.zoom * f)) }));
        }}
        onDoubleClick={() => setView({ zoom: 1, px: 0, py: 0 })}
        onPointerDown={(e) => {
          (e.target as HTMLElement).setPointerCapture(e.pointerId);
          const mode = drawMode && e.button === 0 ? "draw" : e.button === 2 ? "wl" : "pan";
          const { ix, iy } = toImage(e.clientX, e.clientY);
          drag.current = { mode, x: e.clientX, y: e.clientY, start: view, wl, ix, iy };
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d) return;
          const dx = e.clientX - d.x;
          const dy = e.clientY - d.y;
          if (d.mode === "pan") setView({ ...d.start, px: d.start.px + dx, py: d.start.py + dy });
          else if (d.mode === "wl")
            setWl({ name: "Custom", width: Math.max(10, d.wl.width + dx), center: Math.min(255, Math.max(0, d.wl.center - dy)) });
          else {
            const { ix, iy } = toImage(e.clientX, e.clientY);
            setDraft({ x: Math.min(ix, d.ix!), y: Math.min(iy, d.iy!), w: Math.abs(ix - d.ix!), h: Math.abs(iy - d.iy!) });
          }
        }}
        onPointerUp={() => {
          if (drag.current?.mode === "draw" && draft && draft.w > 0.01 && draft.h > 0.01) onRegionDrawn?.(draft);
          setDraft(null);
          drag.current = null;
        }}
      />
      <div className="pointer-events-none absolute bottom-2 left-2 rounded bg-black/60 px-2 py-1 text-[12px] text-[#EDEAE4]">
        <span className="num">
          Zoom {view.zoom.toFixed(2)}× · W/L {wl.name} {Math.round(wl.width)}/{Math.round(wl.center)}
        </span>
      </div>
      {!src && <div className="absolute inset-0 grid place-items-center text-[#B3ADA3]">Loading image…</div>}
    </div>
  );
});
