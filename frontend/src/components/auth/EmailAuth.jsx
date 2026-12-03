import { useState } from "react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { api, errMsg } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Field, inputCls, btnPrimary } from "@/components/kit";

function useSend(path) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const send = async (email) => {
    setBusy(true); setError(""); setMsg("");
    try { setMsg((await api.post(path, { email })).data.message); } catch (e) { setError(errMsg(e)); }
    setBusy(false);
  };
  return { busy, msg, error, send };
}

export function LinkForm({ email, setEmail }) {
  const s = useSend("/auth/login-link");
  return (
    <form data-testid="link-form" onSubmit={(e) => { e.preventDefault(); s.send(email); }} className="flex flex-col gap-3">
      <p className="text-[11px] text-zinc-400">Пришлём на почту ссылку — нажмите её, и вы войдёте без пароля.</p>
      <Field label="E-mail"><Input data-testid="link-email-input" type="email" required className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
      {s.msg && <p data-testid="link-sent" className="text-xs text-[#00E676]">{s.msg}</p>}
      {s.error && <p data-testid="link-error" className="text-xs text-[#FF3B30]">{s.error}</p>}
      <Button data-testid="link-submit-btn" type="submit" disabled={s.busy} className={btnPrimary}>Прислать ссылку для входа</Button>
    </form>
  );
}

export function ForgotForm({ email, setEmail }) {
  const s = useSend("/auth/forgot");
  const { setUser } = useAuth();
  const [code, setCode] = useState("");
  const [pw, setPw] = useState("");
  const [error, setError] = useState("");
  const reset = async (e) => {
    e.preventDefault(); setError("");
    try { setUser((await api.post("/auth/reset", { email, code, new_password: pw })).data); } catch (err) { setError(errMsg(err)); }
  };
  if (!s.msg) {
    return (
      <form data-testid="forgot-form" onSubmit={(e) => { e.preventDefault(); s.send(email); }} className="flex flex-col gap-3">
        <p className="text-[11px] text-zinc-400">Пришлём на почту код и ссылку для нового пароля (код также придёт в «Избранное» Telegram, если он подключён).</p>
        <Field label="E-mail"><Input data-testid="forgot-email-input" type="email" required className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        {s.error && <p data-testid="forgot-error" className="text-xs text-[#FF3B30]">{s.error}</p>}
        <Button data-testid="forgot-submit-btn" type="submit" disabled={s.busy} className={btnPrimary}>Прислать код</Button>
      </form>
    );
  }
  return (
    <form data-testid="reset-code-form" onSubmit={reset} className="flex flex-col gap-3">
      <p data-testid="forgot-sent" className="text-xs text-[#00E676]">{s.msg}</p>
      <Field label="Код из письма"><Input data-testid="reset-code-input" inputMode="numeric" maxLength={6} required className={inputCls} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} /></Field>
      <Field label="Новый пароль"><Input data-testid="reset-password-input" type="password" minLength={6} required className={inputCls} value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
      {error && <p data-testid="reset-error" className="text-xs text-[#FF3B30]">{error}</p>}
      <Button data-testid="reset-submit-btn" type="submit" className={btnPrimary}>Сменить пароль и войти</Button>
      <button type="button" data-testid="forgot-resend-btn" onClick={() => s.send(email)} className="text-[11px] text-zinc-500 hover:text-zinc-300">Прислать код ещё раз</button>
    </form>
  );
}
