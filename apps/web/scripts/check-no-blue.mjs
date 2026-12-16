// Acceptance check: no blue colour values in the theme tokens or the built CSS.
// A colour counts as "blue" when its hue is 190-260 deg with meaningful saturation.
import fs from "node:fs";
import path from "node:path";

const files = ["tailwind.config.js", "src/index.css", "src/styles/reactflow-base.css"];
const dist = "dist/assets";
if (fs.existsSync(dist)) for (const f of fs.readdirSync(dist)) if (f.endsWith(".css")) files.push(path.join(dist, f));

function hue(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
  if (d === 0) return { h: 0, s: 0 };
  let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h = (h * 60 + 360) % 360;
  const l = (mx + mn) / 2;
  return { h, s: d / (1 - Math.abs(2 * l - 1)) };
}
const bad = [];
for (const f of files) {
  const text = fs.readFileSync(f, "utf8");
  for (const m of text.matchAll(/#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b/g)) {
    let hex = m[1];
    if (hex.length === 3) hex = hex.split("").map((c) => c + c).join("");
    const [r, g, b] = [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));
    const { h, s } = hue(r, g, b);
    if (h >= 190 && h <= 260 && s > 0.2) bad.push(`${f}: #${m[1]}`);
  }
  for (const m of text.matchAll(/\b(blue|indigo|sky|cyan|violet|purple)-\d{2,3}\b/g)) bad.push(`${f}: ${m[0]}`);
  for (const m of text.matchAll(/rgba?\((\d+),\s*(\d+),\s*(\d+)/g)) {
    const { h, s } = hue(+m[1], +m[2], +m[3]);
    if (h >= 190 && h <= 260 && s > 0.2) bad.push(`${f}: ${m[0]}`);
  }
}
if (bad.length) {
  console.error("Blue colour values found:\n" + bad.join("\n"));
  process.exit(1);
}
console.log(`No blue colour values in ${files.length} theme/CSS files.`);
