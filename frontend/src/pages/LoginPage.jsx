import { useState } from "react";
import { Navigate } from "react-router-dom";
import { Activity } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { api, errMsg } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import LangSwitch from "@/components/LangSwitch";
import { Field, inputCls, btnPrimary, btnGhost } from "@/components/kit";
import { ForgotForm, LinkForm } from "@/components/auth/EmailAuth";

function googleLogin() {
  // REMINDER: DO NOT HARDCODE THE URL, OR ADD ANY FALLBACKS OR REDIRECT URLS, THIS BREAKS THE AUTH
  const redirectUrl = window.location.origin + "/";
  window.location.href = `https://auth.emergentagent.com/?redirect=${encodeURIComponent(redirectUrl)}`;
}

export default function LoginPage() {
  const { user, setUser } = useAuth();
  const refParam = new URLSearchParams(window.location.search).get("ref");
  if (refParam) localStorage.setItem("ref_code", refParam);
  const [mode, setMode] = useState(new URLSearchParams(window.location.search).get("ref") ? "register" : "login");
  const [f, setF] = useState({ email: "", password: "", name: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to="/" replace />;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = mode === "login" ? f : { ...f, ref: localStorage.getItem("ref_code") || "" };
      const { data } = await api.post(mode === "login" ? "/auth/login" : "/auth/register", body);
      if (mode !== "login") localStorage.removeItem("ref_code");
      setUser(data);
    } catch (err) {
      setError(errMsg(err));
    }
    setBusy(false);
  };
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 grid place-items-center p-4">
      <div className="w-full max-w-sm panel p-6 fade-in" data-testid="login-page">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-8 h-8 bg-white text-black grid place-items-center"><Activity size={18} /></div>
          <div>
            <h1 className="text-xl font-bold tracking-tighter leading-none">SIGNAL//TRADER</h1>
            <p className="text-[11px] text-zinc-400">Telegram-сигналы → Pocket Option</p>
          </div>
          <div className="ml-auto"><LangSwitch /></div>
        </div>
        <div className="grid grid-cols-2 border border-zinc-800 mb-4">
          {[["login", "Вход"], ["register", "Регистрация"]].map(([k, l]) => (
            <button key={k} data-testid={`auth-tab-${k}`} onClick={() => { setMode(k); setError(""); }}
              className={`h-8 text-xs font-semibold ${mode === k ? "bg-white text-black" : "text-zinc-400 hover:bg-zinc-800"}`}>{l}</button>
          ))}
        </div>
        {mode === "forgot" && <ForgotForm email={f.email} setEmail={(v) => setF({ ...f, email: v })} />}
        {mode === "link" && <LinkForm email={f.email} setEmail={(v) => setF({ ...f, email: v })} />}
        {(mode === "forgot" || mode === "link") && <button data-testid="auth-back-to-login" onClick={() => setMode("login")} className="mt-3 text-[11px] text-zinc-400 hover:text-white">← Вход по паролю</button>}
        {(mode === "login" || mode === "register") && <form onSubmit={submit} className="flex flex-col gap-3">
          {mode === "register" && (
            <Field label="Имя"><Input data-testid="auth-name-input" className={inputCls} value={f.name} onChange={set("name")} /></Field>
          )}
          <Field label="E-mail"><Input data-testid="auth-email-input" type="email" required className={inputCls} value={f.email} onChange={set("email")} /></Field>
          <Field label="Пароль"><Input data-testid="auth-password-input" type="password" required minLength={6} className={inputCls} value={f.password} onChange={set("password")} /></Field>
          {error && <p data-testid="auth-error" className="text-xs text-[#FF3B30]">{error}</p>}
          <Button data-testid="auth-submit-btn" type="submit" disabled={busy} className={btnPrimary}>
            {mode === "login" ? "Войти" : "Создать аккаунт"}
          </Button>
          {mode === "login" && <div className="flex justify-between text-[11px]">
            <button type="button" data-testid="auth-forgot-link" onClick={() => { setMode("forgot"); setError(""); }} className="text-zinc-400 hover:text-white">Забыли пароль?</button>
            <button type="button" data-testid="auth-email-link" onClick={() => { setMode("link"); setError(""); }} className="text-zinc-400 hover:text-white">Войти по ссылке на почту</button>
          </div>}
        </form>}
        <div className="flex items-center gap-2 my-4 text-[10px] text-zinc-500 uppercase tracking-widest">
          <span className="flex-1 h-px bg-zinc-800" /> или <span className="flex-1 h-px bg-zinc-800" />
        </div>
        <Button data-testid="google-login-btn" onClick={googleLogin} className={`${btnGhost} w-full`}>Войти через Google</Button>
        <p data-testid="google-403-hint" className="text-[10px] text-zinc-500 text-center">Если после «Войти через Google» открылась страница 403 — вернитесь сюда и войдите по email и паролю (или очистите cookies сайта emergentagent.com).</p>
        {mode === "register" && <p className="text-[11px] text-zinc-400 mt-4">После регистрации — бесплатный пробный период с полным доступом.</p>}
      </div>
    </div>
  );
}
