import { useRef, useState } from "react";
import { ImagePlus, Trash2 } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { api, call } from "@/lib/api";
import { inputCls, btnGhost } from "@/components/kit";

const BASE = `${process.env.REACT_APP_BACKEND_URL}/api`;

function Img({ d, im, reload }) {
  const [note, setNote] = useState(im.note || "");
  const save = () => note !== (im.note || "") && call(() => api.put(`/own/signals/${d.id}/images/${im.id}`, { note }), "Пояснение сохранено");
  const del = async () => { await call(() => api.delete(`/own/signals/${d.id}/images/${im.id}`)); reload(); };
  return (
    <div data-testid={`own-img-${im.id}`} className="border border-zinc-800 flex flex-col">
      <div className="relative group">
        <img data-testid={`own-image-preview-${im.id}`} src={`${BASE}/own/signals/${d.id}/images/${im.id}`} alt={im.name} className="w-full aspect-video object-contain bg-zinc-900" loading="lazy" />
        <button data-testid={`own-img-del-${im.id}`} onClick={del} title="Удалить картинку" className="absolute top-1 right-1 p-1 bg-black/70 text-zinc-300 hover:text-[#FF3B30] md:opacity-0 md:group-hover:opacity-100 transition-opacity"><Trash2 size={12} /></button>
      </div>
      <Input data-testid={`own-img-note-${im.id}`} value={note} onChange={(e) => setNote(e.target.value)} onBlur={save} placeholder="что здесь важно (необязательно)" className={`${inputCls} h-7 text-[10px] border-0 border-t`} />
    </div>
  );
}

export default function OwnImages({ d, reload }) {
  const ref = useRef(null);
  const [busy, setBusy] = useState(false);
  const upload = async (files) => {
    if (!files?.length) return;
    const fd = new FormData();
    [...files].forEach((f) => fd.append("files", f));
    setBusy(true);
    await call(() => api.post(`/own/signals/${d.id}/images`, fd), `Загружено: ${files.length}`);
    setBusy(false);
    ref.current.value = "";
    reload();
  };
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <span className="label-x flex-1">Скриншоты типовой ситуации ({d.images.length}/20)</span>
        <input ref={ref} data-testid="own-upload-input" type="file" accept="image/png,image/jpeg,image/webp" multiple className="hidden" onChange={(e) => upload(e.target.files)} />
        <Button data-testid="own-upload-btn" disabled={busy} onClick={() => ref.current.click()} className={`${btnGhost} h-7`}><ImagePlus size={12} className="mr-1" />{busy ? "Загрузка..." : "Добавить картинки"}</Button>
      </div>
      {d.images.length === 0
        ? <div data-testid="own-images-optional" className="text-xs text-zinc-400 border border-dashed border-zinc-800 p-4">Изображения необязательны. Текст стратегии сохранён отдельно.</div>
        : <div data-testid="own-images" className="grid grid-cols-2 md:grid-cols-4 gap-2">{d.images.map((im) => <Img key={im.id} d={d} im={im} reload={reload} />)}</div>}
    </div>
  );
}
