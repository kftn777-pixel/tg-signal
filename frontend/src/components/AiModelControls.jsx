import { useEffect, useState } from "react";
import { Switch } from "@/components/ui/switch";
import { Input } from "@/components/ui/input";
import { ageLabel, pctLabel } from "@/lib/chmodel";

const num = (v, min, max, fallback) => {
  const n = parseInt(String(v).replace(/[^\d]/g, ""), 10);
  return Number.isFinite(n) ? Math.min(max, Math.max(min, n)) : fallback;
};

export function AiModelControls({ c, onSave, meta }) {
  const [kb, setKb] = useState(String(c.ai_model_kb ?? 64));
  const [days, setDays] = useState(String(c.ai_model_days ?? 30));
  useEffect(() => {
    setKb(String(c.ai_model_kb ?? 64));
    setDays(String(c.ai_model_days ?? 30));
  }, [c.id, c.ai_model_kb, c.ai_model_days]);
  const commit = () => {
    const nextKb = num(kb, 8, 2048, 64);
    const nextDays = num(days, 1, 365, 30);
    setKb(String(nextKb));
    setDays(String(nextDays));
    if (nextKb !== (c.ai_model_kb ?? 64) || nextDays !== (c.ai_model_days ?? 30)) {
      onSave({ ai_model_kb: nextKb, ai_model_days: nextDays });
    }
  };
  const onKey = (e) => { if (e.key === "Enter") e.currentTarget.blur(); };
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 basis-full text-[10px] text-zinc-400">
      <label className="flex items-center gap-1" title="ИИ разбирает входящие сообщения канала; без него работает только быстрый разбор">
        <Switch data-testid={"tg-channel-ai-on-" + c.id} checked={c.ai_enabled !== false} className="scale-75 data-[state=checked]:bg-sky-500"
          onCheckedChange={(v) => onSave({ ai_enabled: v })} />
        ИИ
      </label>
      <label className="flex items-center gap-1" title="Обучение собственной модели канала: памятка и ваши исправления сохраняются в модель">
        <Switch data-testid={"tg-channel-train-" + c.id} checked={!!c.ai_train} className="scale-75 data-[state=checked]:bg-[#00E676]"
          onCheckedChange={(v) => onSave({ ai_train: v })} />
        обучение
      </label>
      <label className="flex items-center gap-1" title="Предельный размер файла модели канала">
        модель
        <Input data-testid={"tg-channel-kb-" + c.id} inputMode="numeric" value={kb} onChange={(e) => setKb(e.target.value)} onBlur={commit} onKeyDown={onKey}
          className="h-6 w-12 px-1 text-[10px] bg-zinc-950 border-zinc-800 rounded-none" />
        КБ
      </label>
      <label className="flex items-center gap-1" title="Срок жизни модели: после него обученная память канала сбрасывается">
        жизнь
        <Input data-testid={"tg-channel-days-" + c.id} inputMode="numeric" value={days} onChange={(e) => setDays(e.target.value)} onBlur={commit} onKeyDown={onKey}
          className="h-6 w-12 px-1 text-[10px] bg-zinc-950 border-zinc-800 rounded-none" />
        дн
      </label>
      <span data-testid={"tg-channel-model-age-" + c.id} className="ml-auto font-mono text-[10px] text-zinc-500"
        title="Возраст модели с момента создания и доля сообщений канала, которые она понимает так же, как принято">
        {meta ? <>{"возраст " + ageLabel(meta.age_days) + " · понято " + pctLabel(meta.trained_pct)}</> : "модель не создана"}
      </span>
    </div>
  );
}
