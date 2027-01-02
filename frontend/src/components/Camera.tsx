// The camera as a reader. The browser's own reader is used where it has one for these codes; elsewhere ours is fetched
// (/assets/scanner.js). Pictures stay on the device: only the text of a code is passed on.
import { useEffect, useRef, useState } from "react";
import { Button, SelectField } from "./ui";

type Detector = { detect: (source: CanvasImageSource) => Promise<{ rawValue: string }[]> };
type DetectorClass = { new(o: { formats: string[] }): Detector; getSupportedFormats: () => Promise<string[]> };
type Read = { look: (canvas: HTMLCanvasElement) => Promise<string | null>; end: () => void };
const FORMATS = ["qr_code", "data_matrix", "code_128", "ean_13", "itf", "upc_a"];

async function reader(): Promise<Read> {
  const own = (window as unknown as { BarcodeDetector?: DetectorClass }).BarcodeDetector;
  const formats = own ? await own.getSupportedFormats().catch(() => []) : [];
  if (own && ["qr_code", "data_matrix", "code_128"].every((f) => formats.includes(f))) {
    const d = new own({ formats: FORMATS.filter((f) => formats.includes(f)) });
    return { look: async (c) => (await d.detect(c))[0]?.rawValue ?? null, end: () => undefined };
  }
  // beside the page, so that it stays quick while a picture is read
  const worker = new Worker("/assets/scanner.js", { type: "module" });
  let done: (text: string | null) => void = () => undefined, failed: (e: Error) => void = () => undefined;
  worker.onmessage = (e: MessageEvent<string | null>) => done(e.data);
  worker.onerror = () => failed(new Error("reader"));
  const look = (picture: ImageData) => new Promise<string | null>((yes, no) => { done = yes; failed = no; worker.postMessage(picture, [picture.data.buffer]); });
  await look(new ImageData(8, 8));  // it is there and answers
  return { look: (c) => look(c.getContext("2d", { willReadFrequently: true })!.getImageData(0, 0, c.width, c.height)), end: () => worker.terminate() };
}

const WHY: Record<string, string> = {
  NotAllowedError: "The camera is not allowed for this page. Allow it in the browser's settings for this site, or type the number.",
  NotFoundError: "This device has no camera. Use a handheld reader or type the number.",
  NotReadableError: "Another program is using the camera. Close it and try again.",
};

/** onRead gets each code once; the same code is read again only after it was out of sight for a moment. */
export function Camera({ onRead, paused, onClose }: { onRead: (text: string) => void; paused: boolean; onClose: () => void }) {
  const video = useRef<HTMLVideoElement>(null), stream = useRef<MediaStream | null>(null);
  const tell = useRef(onRead); tell.current = onRead;
  const still = useRef(paused); still.current = paused;
  const [problem, setProblem] = useState(""), [live, setLive] = useState(false);
  const [cameras, setCameras] = useState<{ value: string; label: string }[]>([]), [chosen, setChosen] = useState("");
  const [light, setLight] = useState<boolean | null>(null);  // null: this camera has no light

  useEffect(() => {
    let over = false, timer = 0, read: Read | undefined;
    const start = async () => {
      setProblem(""); setLive(false); setLight(null);
      if (!navigator.mediaDevices?.getUserMedia) { setProblem("The camera works only over a secure connection (https). Use a handheld reader or type the number."); return; }
      try {
        const s = await navigator.mediaDevices.getUserMedia({ audio: false, video: { ...(chosen ? { deviceId: { exact: chosen } } : { facingMode: { ideal: "environment" } }), width: { ideal: 1920 }, height: { ideal: 1080 } } });
        if (over) { s.getTracks().forEach((t) => t.stop()); return; }
        stream.current = s;
        const v = video.current!;
        v.srcObject = s;
        await v.play();
        const track = s.getVideoTracks()[0];
        track.addEventListener("ended", () => { if (!over) setProblem("The camera was switched off. Start it again."); });
        if ((track.getCapabilities?.() as { torch?: boolean } | undefined)?.torch) setLight(false);
        const all = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput" && d.deviceId);
        if (!over) setCameras(all.map((d, i) => ({ value: d.deviceId, label: d.label || `Camera ${i + 1}` })));
      } catch (e) { if (!over) setProblem(WHY[(e as Error).name] ?? "The camera could not be started. Use a handheld reader or type the number."); return; }
      try { read = await reader(); } catch { if (!over) setProblem("The code reader could not be loaded. Check your connection, or type the number."); return; }
      if (over) { read.end(); return; }
      const see = read.look;
      setLive(true);
      const canvas = document.createElement("canvas"), ctx = canvas.getContext("2d", { willReadFrequently: true })!;
      let last = "", seen = 0, turn = 0;
      const look = async () => {
        if (over) return;
        const v = video.current;
        if (v && v.videoWidth && !still.current && !document.hidden) {
          // In turn the middle at full sharpness, for small codes, and the whole picture, for large ones.
          const part = turn++ % 2 === 0 ? 0.5 : 1, w = v.videoWidth * part, h = v.videoHeight * part, scale = Math.min(1, 1280 / Math.max(w, h));
          canvas.width = Math.round(w * scale); canvas.height = Math.round(h * scale);
          ctx.drawImage(v, (v.videoWidth - w) / 2, (v.videoHeight - h) / 2, w, h, 0, 0, canvas.width, canvas.height);
          const text = await see(canvas).catch(() => null);
          if (over) return;
          const now = Date.now();
          if (text) { if (text !== last || now - seen > 2500) { last = text; tell.current(text); } seen = now; }
        }
        timer = window.setTimeout(() => void look(), 120);
      };
      void look();
    };
    void start();
    return () => { over = true; window.clearTimeout(timer); read?.end(); stream.current?.getTracks().forEach((t) => t.stop()); stream.current = null; };
  }, [chosen]);

  const torch = async () => {
    const on = !light;
    try { await stream.current?.getVideoTracks()[0].applyConstraints({ advanced: [{ torch: on } as MediaTrackConstraintSet] }); setLight(on); } catch { setLight(null); }
  };
  return <div className="camera">
    {problem ? <p className="error-text" role="alert">{problem}</p> : <div className={`camera-view${paused ? " paused" : ""}`}>
      <video ref={video} muted playsInline aria-label="Picture of the camera" /><span className="camera-frame" aria-hidden="true" />
      <p className="camera-hint" role="status">{!live ? "Starting the camera…" : paused ? "Checking…" : "Hold the code in the frame."}</p></div>}
    <div className="camera-tools">
      {light !== null && <Button onClick={() => void torch()} aria-pressed={light}>{light ? "Light off" : "Light on"}</Button>}
      {cameras.length > 1 && <SelectField label="Camera" value={chosen || cameras[0].value} onChange={setChosen} options={cameras} />}
      <Button onClick={onClose}>Close the camera</Button></div>
  </div>;
}
