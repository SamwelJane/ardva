// The reader for bar codes and 2D codes in pictures, built as a file of its own (/assets/scanner.js) and run beside the page
// (a worker), so that reading never holds the page up. It is fetched only when the camera is switched on in a browser without
// a reader of its own. Plain script: nothing leaves the device, and the rule against foreign code (Content-Security-Policy) stays.
import { BinaryBitmap, BitArray, type BitMatrix, Code128Reader, DataMatrixReader, DecodeHintType, EAN13Reader, GlobalHistogramBinarizer, HybridBinarizer, ITFReader, InvertedLuminanceSource, type LuminanceSource, QRCodeReader, RGBLuminanceSource, ResultPoint } from "@zxing/library";
import Detector from "@zxing/library/esm/core/qrcode/detector/Detector";
import type FinderPattern from "@zxing/library/esm/core/qrcode/detector/FinderPattern";
import FinderPatternFinder from "@zxing/library/esm/core/qrcode/detector/FinderPatternFinder";
import FinderPatternInfo from "@zxing/library/esm/core/qrcode/detector/FinderPatternInfo";

const hints = new Map<DecodeHintType, unknown>([[DecodeHintType.ASSUME_GS1, true]]);  // keeps the separators of a GS1-128; without them two fields run together
type RowReader = { decodeRow: (n: number, row: BitArray, hints: Map<DecodeHintType, unknown>) => { getText: () => string } };
const ROW_READERS = [new Code128Reader(), new EAN13Reader(), new ITFReader()] as unknown as RowReader[];
const FINER = 4, MARGIN = 120 * FINER;
/** ITF has no check of its own: half a code reads as a shorter one. Only the 14 figures with their check digit count. */
const whole = (text: string, r: RowReader) => r !== ROW_READERS[2] || (text.length === 14 && [...text].reduce((n, c, i) => n + Number(c) * (i % 2 ? 1 : 3), 0) % 10 === 0);

/** One line across the picture as bars and gaps. Sampled finer than the picture, against the light and dark around each point: in a
 *  hand-held picture a bar is two or three dots wide, and one threshold for the whole line would make bars too wide or lose them. */
function bars(line: Uint8ClampedArray, near: number): BitArray {
  const n = line.length, low = new Uint8ClampedArray(n), high = new Uint8ClampedArray(n);
  for (let i = 0; i < n; i++) {
    let a = 255, b = 0;
    for (let k = Math.max(0, i - near), end = Math.min(n - 1, i + near); k <= end; k++) { const v = line[k]; if (v < a) a = v; if (v > b) b = v; }
    low[i] = a; high[i] = b;
  }
  const row = new BitArray((n - 1) * FINER);
  for (let i = 0; i < n - 1; i++) {
    if (high[i] - low[i] < 40) continue;  // nothing but paper here
    const edge = (low[i] + high[i]) / 2;
    for (let k = 0; k < FINER; k++) if (line[i] + (line[i + 1] - line[i]) * k / FINER < edge) row.set(i * FINER + k);
  }
  return row;
}

/** The line from each place where a bar code may begin: after a gap much wider than the bar that follows it. The library looks
 *  only at the first bars of a line, and the edge of a label on a dark table would be those. Each part ends at the next wide gap
 *  and gets a broad margin: what lies beside the label does not matter. */
function starts(row: BitArray): BitArray[] {
  const out: BitArray[] = [], n = row.getSize();
  for (let dark = row.getNextSet(0), light = 0; dark < n && out.length < 6; ) {
    const end = row.getNextUnset(dark);
    if (dark - light >= 4 * (end - dark) && dark - light > 2 * FINER) {
      const from = dark - MARGIN, part = new BitArray(n - from + MARGIN);
      for (let i = dark, stop = dark; i < n && i - stop < 6 * (end - dark); i = row.getNextSet(stop)) { stop = row.getNextUnset(i); for (let k = i; k < stop; k++) part.set(k - from); }
      out.push(part);
    }
    light = end; dark = row.getNextSet(end);
  }
  return out;
}

/** A bar code is believed when two lines across it say the same. */
function barCode(grey: Uint8ClampedArray, width: number, height: number): string | null {
  const seen = new Set<string>(), near = Math.max(12, Math.round(width / 50)), step = Math.max(4, Math.round(height / 72)), until = Date.now() + 500;
  for (let i = 0; i < 49 && Date.now() < until; i++) {
    const y = (height >> 1) + (i % 2 ? 1 : -1) * Math.ceil(i / 2) * step;  // from the middle outwards, over two thirds of the picture
    const row = bars(grey.subarray(y * width, (y + 1) * width), near);
    for (const back of [false, true]) {
      if (back) row.reverse();  // the label upside down
      for (const part of starts(row)) for (const r of ROW_READERS) {
        try { const text = r.decodeRow(y, part, hints).getText(); if (!whole(text, r)) continue; if (seen.has(text)) return text; seen.add(text); } catch { /* no bar code on this line */ }
      }
    }
  }
  return null;
}

/** The parts of the picture that may be a 2D code: busy areas about as wide as high, the largest first. The library looks for a
 *  DataMatrix only around the middle of what it is given, and on a label the code stands beside the text. `gap` is how much paper,
 *  in cells, still belongs to one area: a pale code falls apart with a small one, a code close to its text needs it. */
function areas(grey: Uint8ClampedArray, width: number, height: number, gap: number): [number, number, number, number][] {
  const cell = Math.max(3, Math.round(Math.min(width, height) / 120)), w = Math.floor(width / cell), h = Math.floor(height / cell);
  const busy = new Uint8Array(w * h), found: [number, number, number, number][] = [];
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    let a = 255, b = 0;
    for (let j = y * cell; j < Math.min(height, (y + 1) * cell + 1); j++) for (let i = x * cell; i < Math.min(width, (x + 1) * cell + 1); i++) { const v = grey[j * width + i]; if (v < a) a = v; if (v > b) b = v; }
    if (b - a > 60) busy[y * w + x] = 1;
  }
  for (let from = 0; from < busy.length; from++) {
    if (busy[from] !== 1) continue;
    let left = w, right = 0, top = h, bottom = 0;
    const open = [from]; busy[from] = 2;
    while (open.length) {
      const at = open.pop()!, x = at % w, y = (at - x) / w;
      left = Math.min(left, x); right = Math.max(right, x); top = Math.min(top, y); bottom = Math.max(bottom, y);
      for (let j = Math.max(0, y - gap); j <= Math.min(h - 1, y + gap); j++) for (let i = Math.max(0, x - gap); i <= Math.min(w - 1, x + gap); i++) if (busy[j * w + i] === 1) { busy[j * w + i] = 2; open.push(j * w + i); }
    }
    const across = (right - left + 1) * cell, down = (bottom - top + 1) * cell;
    if (Math.min(across, down) >= 20 && across < 1.6 * down && down < 1.6 * across) found.push([left * cell, top * cell, across, down]);
  }
  return found.sort((p, q) => q[2] * q[3] - p[2] * p[3]).slice(0, 5);
}

/** One area on paper of its own, enlarged when it is small. */
function cut(grey: Uint8ClampedArray, width: number, height: number, [x, y, w, h]: [number, number, number, number]): LuminanceSource {
  const times = Math.max(1, Math.min(4, Math.round(240 / Math.max(w, h)))), edge = 16, W = w * times + 2 * edge, H = h * times + 2 * edge, out = new Uint8ClampedArray(W * H).fill(255);
  for (let j = 0; j < h * times; j++) for (let i = 0; i < w * times; i++) {
    const u = Math.max(0, Math.min(width - 1.001, x + (i + 0.5) / times - 0.5)), v = Math.max(0, Math.min(height - 1.001, y + (j + 0.5) / times - 0.5)), a = Math.floor(u), b = Math.floor(v), k = b * width + a;
    out[(j + edge) * W + i + edge] = (grey[k] * (1 - u + a) + grey[k + 1] * (u - a)) * (1 - v + b) + (grey[k + width] * (1 - u + a) + grey[k + width + 1] * (u - a)) * (v - b);
  }
  return new RGBLuminanceSource(out, W, H);
}

const far = (a: ResultPoint, b: ResultPoint) => Math.hypot(a.getX() - b.getX(), a.getY() - b.getY());
type Inside = Record<string, (...x: unknown[]) => unknown>;
/** The library keeps these steps to itself; its version is fixed in package.json, and test_codes_ui.py reads such labels. */
const inner = (x: object) => x as unknown as Inside;

/** A QR code from its three corner marks. What is written in a code can by chance look like a fourth mark, and the library then
 *  takes the wrong three: a few labels in a hundred could never be read, however good the picture. Here every mark is collected,
 *  and the three that stand in a right angle with equal sides are tried first. */
function qr(bits: BitMatrix): string | null {
  const finder = new FinderPatternFinder(bits, null as never);
  let marks: FinderPattern[] = [];
  Object.assign(finder, { findRowSkip: () => 0, haveMultiplyConfirmedCenters: () => false, selectBestPatterns: () => { throw new Error("only the marks are wanted"); } });
  try { finder.find(null as never); } catch { marks = inner(finder).getPossibleCenters() as FinderPattern[]; }
  marks = marks.filter((m) => m.getCount() > 1).sort((a, b) => b.getCount() * b.getEstimatedModuleSize() - a.getCount() * a.getEstimatedModuleSize()).slice(0, 12);
  const threes: { off: number; marks: FinderPattern[] }[] = [];
  for (let i = 0; i < marks.length; i++) for (let j = i + 1; j < marks.length; j++) for (let k = j + 1; k < marks.length; k++) {
    const three = [marks[i], marks[j], marks[k]], [a, b, long] = [far(three[0], three[1]), far(three[0], three[2]), far(three[1], three[2])].sort((x, y) => x - y);
    const sizes = three.map((m) => m.getEstimatedModuleSize());
    const off = (b - a) / b + Math.abs(long / Math.hypot(a, b) - 1) + (Math.max(...sizes) / Math.min(...sizes) - 1) / 2;
    if (off < 0.6) threes.push({ off, marks: three });
  }
  for (const t of threes.sort((x, y) => x.off - y.off).slice(0, 4)) {
    try {
      ResultPoint.orderBestPatterns(t.marks);
      const found = inner(new Detector(bits)).processFinderPatternInfo(new FinderPatternInfo(t.marks)) as { getBits: () => BitMatrix };
      return (inner(new QRCodeReader()).getDecoder() as { decodeBitMatrix: (b: BitMatrix, h: null) => { getText: () => string } }).decodeBitMatrix(found.getBits(), null).getText();
    } catch { /* not these three */ }
  }
  return null;
}

/** A QR code or DataMatrix on the picture or the part of it. */
function square(source: LuminanceSource): string | null {
  for (const make of [() => new HybridBinarizer(source), () => new GlobalHistogramBinarizer(source)]) {
    try {
      const picture = new BinaryBitmap(make()), text = qr(picture.getBlackMatrix());
      if (text !== null) return text;
      return new DataMatrixReader().decode(picture).getText();
    } catch { /* neither */ }
  }
  return null;
}

/** The text of the code on the picture, or null. Separators between GS1 fields stay in the text. */
export function decode({ width, height, data }: Pick<ImageData, "width" | "height" | "data">): string | null {
  const grey = new Uint8ClampedArray(width * height);
  for (let i = 0; i < grey.length; i++) grey[i] = (data[i * 4] * 77 + data[i * 4 + 1] * 150 + data[i * 4 + 2] * 29) >> 8;
  const source: LuminanceSource = new RGBLuminanceSource(grey, width, height);
  const text = square(source) ?? square(new InvertedLuminanceSource(source));
  if (text !== null) return text;
  const tried = new Set<string>(), until = Date.now() + 250;
  for (const gap of [1, 2, 3]) for (const area of areas(grey, width, height, gap)) {
    if (tried.has(String(area)) || Date.now() > until) continue;
    tried.add(String(area));
    const part = square(cut(grey, width, height, area));
    if (part !== null) return part;
  }
  const across = barCode(grey, width, height);
  if (across !== null) return across;
  const turned = new Uint8ClampedArray(grey.length);  // the label held upright
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) turned[x * height + y] = grey[y * width + x];
  return barCode(turned, height, width);
}

const scope = globalThis as unknown as { document?: unknown; postMessage?: (v: unknown) => void; onmessage?: (e: MessageEvent<ImageData>) => void };
if (!scope.document && scope.postMessage) scope.onmessage = (e) => { let text: string | null = null; try { text = decode(e.data); } catch { /* an unreadable picture */ } scope.postMessage!(text); };
