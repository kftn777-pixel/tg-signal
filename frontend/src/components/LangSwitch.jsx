import { useAuth } from "@/context/AuthContext";

export default function LangSwitch() {
  const { lang, changeLang } = useAuth();
  return (
    <div data-testid="lang-switch" className="flex border border-zinc-800" translate="no">
      {["ru", "en"].map((l) => (
        <button key={l} data-testid={`lang-switch-${l}`} onClick={() => l !== lang && changeLang(l)}
          className={`text-[11px] font-mono px-2 py-1 transition-colors ${lang === l ? "bg-white text-black" : "text-zinc-400 hover:bg-zinc-800"}`}>
          {l.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
