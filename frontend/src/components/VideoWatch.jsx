import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";

const TICK = 400;
const MIN_GAP = 1500;
const DIFF = 4;

function signature(video, r, small) {
  const ctx = small.getContext("2d", { willReadFrequently: true });
  const w = video.videoWidth, h = video.videoHeight;
  ctx.drawImage(video, r.x * w, r.y * h, r.w * w, r.h * h, 0, 0, small.width, small.height);
  const d = ctx.getImageData(0, 0, small.width, small.height).data;
  const g = new Uint8Array(d.length / 4);
  for (let i = 0; i < g.length; i++) g[i] = (d[i * 4] + d[i * 4 + 1] + d[i * 4 + 2]) / 3;
  return g;
}

const diff = (a, b) => { if (!b) return 255; let s = 0; for (let i = 0; i < a.length; i++) s += Math.abs(a[i] - b[i]); return s / a.length; };

function snapshot(video, r) {
  const w = video.videoWidth * r.w, h = video.videoHeight * r.h, k = Math.min(1, 900 / w);
  const c = document.createElement("canvas");
  c.width = w * k; c.height = h * k;
  c.getContext("2d").drawImage(video, r.x * video.videoWidth, r.y * video.videoHeight, w, h, 0, 0, c.width, c.height);
  return c.toDataURL("image/jpeg", 0.8);
}

function useRect(key) {
  const [rect, setRect] = useState(() => JSON.parse(localStorage.getItem(key) || "null"));
  useEffect(() => setRect(JSON.parse(localStorage.getItem(key) || "null")), [key]);
  const save = (r) => { setRect(r); if (r) localStorage.setItem(key, JSON.stringify(r)); else localStorage.removeItem(key); };
  return [rect, save];
}

function useFrameLoop(video, rect, post, onResult, minGap) {
  const busy = useRef(false), last = useRef(null), sentAt = useRef(0);
  useEffect(() => {
    if (!post) return undefined;
    const small = Object.assign(document.createElement("canvas"), { width: 48, height: 27 });
    const t = setInterval(async () => {
      const v = video.current;
      if (!v || !v.videoWidth || busy.current || Date.now() - sentAt.current < minGap) return;
      const r = rect || { x: 0, y: 0, w: 1, h: 1 };
      const sig = signature(v, r, small);
      if (diff(sig, last.current) < DIFF) return;
      busy.current = true; last.current = sig; sentAt.current = Date.now();
      try { onResult.current((await post(snapshot(v, r), Date.now())).data); }
      catch (e) { onResult.current({ error: e?.response?.data?.detail || "ошибка кадра" }); }
      busy.current = false;
    }, TICK);
    return () => clearInterval(t);
  }, [video, rect, post, onResult, minGap]);
}

export default function VideoWatch({ stream, target, onTrade, post, minGap = MIN_GAP, rectKey, hint }) {
  const video = useRef(null);
  const [rect, setRect] = useRect(rectKey || `video_rect_${target?.id || "none"}`);
  const ytPost = useMemo(() => (target?.video ? (image) => api.post("/youtube/video/frame", { channel_id: target.id, image }) : null), [target?.id, target?.video]);
  const [drag, setDrag] = useState(null);
  const [info, setInfo] = useState(null);
  const onResult = useRef(() => {});
  onResult.current = (d) => { setInfo(d); (d.new || []).forEach(onTrade); };
  useEffect(() => { if (video.current && stream) video.current.srcObject = stream; }, [stream]);
  useFrameLoop(video, rect, stream ? (post || ytPost) : null, onResult, minGap);
  const pos = (e) => { const b = e.currentTarget.getBoundingClientRect(); return { x: (e.clientX - b.left) / b.width, y: (e.clientY - b.top) / b.height }; };
  const up = (e) => {
    if (!drag) return;
    const p = pos(e), r = { x: Math.min(drag.x, p.x), y: Math.min(drag.y, p.y), w: Math.abs(p.x - drag.x), h: Math.abs(p.y - drag.y) };
    setDrag(null);
    if (r.w > 0.03 && r.h > 0.03) setRect(r);
  };
  const box = rect && { left: `${rect.x * 100}%`, top: `${rect.y * 100}%`, width: `${rect.w * 100}%`, height: `${rect.h * 100}%` };
  return (
    <div data-testid="video-watch" className="flex flex-col gap-1 text-[11px]">
      <div className="relative cursor-crosshair select-none border border-zinc-800" onMouseDown={(e) => setDrag(pos(e))} onMouseUp={up}>
        <video ref={video} autoPlay muted playsInline className="w-full block pointer-events-none" />
        {box && <div data-testid="video-rect" className="absolute border-2 border-[#00E676] bg-[#00E676]/10 pointer-events-none" style={box} />}
      </div>
      <div className="flex items-center gap-2 text-zinc-400">
        <span className="flex-1">{rect ? "Рамка задана — бот читает только её." : rectKey === "caption_rect" ? "Обведите мышкой окно субтитров — бот будет читать только его." : "Обведите мышкой место, где у трейдера появляются открытые сделки."}</span>
        {rect && <button data-testid="video-rect-reset" onClick={() => setRect(null)} className="border border-zinc-700 px-2 py-0.5 hover:bg-zinc-800">сбросить рамку</button>}
      </div>
      <div data-testid="video-status" className="font-mono text-zinc-400">
        {!post && !target?.video ? hint || "Включите «видео» у канала на панели YouTube." : info?.error ? <span className="text-[#FF9500]">{info.error}</span>
          : info && "caption" in info ? `субтитры: ${info.caption || "—"}${info.detections ? ` · команд ${info.detections}` : ""}`
          : info ? `кадров ${info.frames} · открыто у трейдера ${info.open} · новых сделок ${info.detections}${info.trader_balance ? ` · баланс трейдера $${info.trader_balance}` : ""} · ${info.ms} мс` : "жду изменений в рамке…"}
      </div>
    </div>
  );
}
