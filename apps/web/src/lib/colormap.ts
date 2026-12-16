// Perceptually uniform "inferno" colormap (matplotlib), interpolated from 9
// control points. Readable over grayscale X-rays; never use "jet".
const STOPS = ["#000004", "#1f0c48", "#550f6d", "#88226a", "#ba3655", "#e35933", "#f98e09", "#f8c932", "#fcffa4"].map(
  (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)),
);

export const INFERNO: Uint8ClampedArray = (() => {
  const lut = new Uint8ClampedArray(256 * 3);
  for (let i = 0; i < 256; i++) {
    const t = (i / 255) * (STOPS.length - 1);
    const k = Math.min(Math.floor(t), STOPS.length - 2);
    const f = t - k;
    for (let c = 0; c < 3; c++) lut[i * 3 + c] = STOPS[k][c] * (1 - f) + STOPS[k + 1][c] * f;
  }
  return lut;
})();

export const infernoCss = (t: number) => {
  const i = Math.max(0, Math.min(255, Math.round(t * 255))) * 3;
  return `rgb(${INFERNO[i]},${INFERNO[i + 1]},${INFERNO[i + 2]})`;
};

export function decodeHeatmap(b64: string): Uint8Array {
  const s = atob(b64);
  const out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}
