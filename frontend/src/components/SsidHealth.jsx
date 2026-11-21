import { AlertTriangle, Clock } from "lucide-react";

const fmtH = (h) => (h == null ? "—" : h >= 48 ? `${(h / 24).toFixed(1)} дн` : `${h.toFixed(1)} ч`);

export default function SsidHealth({ health }) {
  const rows = Object.entries(health || {});
  if (!rows.length) return null;
  return (
    <div data-testid="ssid-health" className="flex flex-col gap-1">
      {rows.map(([acc, v]) => {
        const bad = v.level === "bad", soon = v.level === "soon";
        return (
          <div key={acc} data-testid={`ssid-health-${acc}`} className={`flex items-start gap-1.5 text-[11px] px-2 py-1 border ${bad ? "border-[#FF3B30]/60 bg-[#FF3B30]/10 text-[#FF3B30]" : soon ? "border-[#FF9500]/60 bg-[#FF9500]/10 text-[#FF9500]" : "border-zinc-800 text-zinc-400"}`}>
            {bad || soon ? <AlertTriangle size={12} className="mt-0.5 shrink-0" /> : <Clock size={12} className="mt-0.5 shrink-0" />}
            <span>
              <b>{acc === "demo" ? "Demo" : "Real"} SSID</b>{" · "}
              {bad ? `не работает (${v.error || "нет ответа"}) — вставьте новый SSID` : soon ? `скоро может закончиться: осталось ~${fmtH(Math.max(v.left_h, 0))}` : "работает"}
              {" · возраст "}{fmtH(v.age_h)}
              {v.life_h != null ? ` · обычно живёт ${fmtH(v.life_h)} (по ${v.samples} прошлым)` : " · прогноз появится после первой замены SSID"}
              {v.checked_at && ` · проверен ${new Date(v.checked_at).toLocaleTimeString()}`}
            </span>
          </div>
        );
      })}
    </div>
  );
}
