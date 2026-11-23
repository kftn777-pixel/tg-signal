import { SeriesBox } from "@/components/special/SeriesBox";
import { AiTradeBox } from "@/components/special/AiTradeBox";
import { Button } from "@/components/ui/button";
import { api, call, fmt } from "@/lib/api";
import { btnPrimary } from "@/components/kit";

const MODES = { off: "Как у трейдера", on: "Разворот", auto: "Авто по задержке", series: "Серии по 10", ai: "ИИ-торговля" };
const sec = (ms) => (ms == null ? "∞" : `${ms / 1000}`);
const pl = (v) => <span className={v >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"}>{v >= 0 ? "+" : ""}{fmt(v)}</span>;

export function ReverseModes({ p, onChange }) {
  const set = async (reverse_mode) => {
    const body = { name: p.name, url: p.url, enabled: p.enabled, min_stake: p.min_stake, max_stake: p.max_stake, daily_stop: p.daily_stop, vol_skip: p.vol_skip ?? true, vol_skip_main: p.vol_skip_main ?? true, min_payout: p.min_payout ?? 80, payout_auto: p.payout_auto ?? true, zone_auto: !!p.zone_auto, zone_real: !!p.zone_real, exp_auto: p.exp_auto ?? true, exp_min_s: Number(p.exp_min_s || 0), exp_min_vol: p.exp_min_vol || "any", reverse_mode };
    if (await call(() => api.put(`/special/projects/${p.id}`, body), `Режим: ${MODES[reverse_mode]}`)) onChange();
  };
  const cur = p.reverse_mode || "off";
  return (
    <div data-testid="special-reverse" className="flex flex-col gap-1">
      <div className="label-x">Направление сделок</div>
      <div className="grid grid-cols-5 gap-1">
        {Object.entries(MODES).map(([k, l]) => (
          <button key={k} data-testid={`special-reverse-${k}`} onClick={() => k !== cur && set(k)}
            className={`h-8 text-[11px] border transition-colors ${cur === k ? (k === "off" ? "bg-white text-black border-white" : k === "ai" ? "bg-violet-500 text-black border-violet-500" : "bg-sky-500 text-black border-sky-500") : "border-zinc-800 text-zinc-300 hover:bg-zinc-800"}`}>
            {l}
          </button>
        ))}
      </div>
      <p className="text-[10px] text-zinc-500">«Разворот» — реальная ставка против трейдера. «Авто» — разворачивает только сделки, у которых задержка выше найденного порога. Обратное направление каждой сделки всегда считается виртуально. «Серии по 10» — вход сериями по 10 сделок в самом выгодном сейчас направлении; плюс — сразу новая серия, минус — пауза. «ИИ-торговля» — перед каждой сделкой ИИ оценивает по истории проекта задержку (с учётом пинга, который меряется каждую секунду), σ пары, экспирацию, направление (зелёная/красная), выплату, час и день, частоту смены направления и размах колебаний на окне робота — и входит как у трейдера, разворачивает или делает паузу; пропущенные сделки досчитываются виртуально, ИИ дообучается после каждой.</p>
      {cur === "ai" && <AiTradeBox pid={p.id} />}
      {cur === "series" && <SeriesBox key={JSON.stringify([p.series_view?.auto, p.series_view?.pause_loss, p.series_view?.pause_win, p.series_view?.max_day])} p={p} onChange={onChange} />}
    </div>
  );
}

export default function ReverseAnalysis({ s, p, onChange }) {
  const a = s?.analysis;
  if (!a) return null;
  const apply = async () => {
    const body = { name: p.name, url: p.url, enabled: p.enabled, min_stake: p.min_stake, max_stake: p.max_stake, daily_stop: p.daily_stop, vol_skip: p.vol_skip ?? true, vol_skip_main: p.vol_skip_main ?? true, min_payout: p.min_payout ?? 80, payout_auto: p.payout_auto ?? true, zone_auto: !!p.zone_auto, zone_real: !!p.zone_real, exp_auto: p.exp_auto ?? true, exp_min_s: Number(p.exp_min_s || 0), exp_min_vol: p.exp_min_vol || "any", reverse_mode: a.recommend };
    if (await call(() => api.put(`/special/projects/${p.id}`, body), "Рекомендация применена")) onChange();
  };
  return (
    <div data-testid="special-reverse-analysis" className="flex flex-col gap-2">
      <div className={`border p-2 text-xs flex items-center gap-2 ${a.recommend && a.recommend !== (p.reverse_mode || "off") ? "border-sky-500/50 bg-sky-500/5" : "border-zinc-800"}`}>
        <div className="flex-1">
          <div data-testid="special-recommend-text">Рекомендация: {a.text}</div>
          {a.threshold_ms != null && <div className="text-zinc-400 font-mono text-[11px]">порог задержки: {sec(a.threshold_ms)} с · по реальным сделкам Pocket Option и их виртуальному развороту</div>}
        </div>
        {a.recommend && a.recommend !== (p.reverse_mode || "off") && <Button data-testid="special-recommend-apply" onClick={apply} className={btnPrimary}>Применить: {MODES[a.recommend]}</Button>}
      </div>
      <table className="w-full text-[11px]">
        <thead><tr className="text-left">{["Задержка, с", "Сделок", "Как у трейдера: WR · P/L", "Разворот: WR · P/L", "Лучше"].map((h) => <th key={h} className="label-x px-2 py-1">{h}</th>)}</tr></thead>
        <tbody>
          {a.buckets.map((b) => (
            <tr key={b.from_ms} data-testid={`special-bucket-${b.from_ms}`} className="border-t border-zinc-900 font-mono">
              <td className="px-2 py-1">{sec(b.from_ms)}–{sec(b.to_ms)}</td>
              <td className="px-2 py-1">{b.n}</td>
              <td className="px-2 py-1">{b.n ? <>{b.copy_wr}% · {pl(b.copy_pl)}</> : "—"}</td>
              <td className="px-2 py-1">{b.n ? <>{b.rev_wr}% · {pl(b.rev_pl)}</> : "—"}</td>
              <td className="px-2 py-1">{b.better === "rev" ? <span className="text-sky-400">разворот</span> : b.better === "copy" ? "как у трейдера" : <span className="text-zinc-500">мало данных (&lt;{a.min_n})</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
