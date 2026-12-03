import { useEffect, useRef, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { api, errMsg } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Field, inputCls, btnPrimary } from "@/components/kit";

function Shell({ children, testId }) {
  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 grid place-items-center p-4">
      <div data-testid={testId} className="w-full max-w-sm panel p-6 fade-in flex flex-col gap-3">
        <h1 className="text-xl font-bold tracking-tighter">SIGNAL//TRADER</h1>
        {children}
      </div>
    </div>
  );
}

export function LinkLoginPage() {
  const [q] = useSearchParams();
  const { setUser } = useAuth();
  const nav = useNavigate();
  const [error, setError] = useState("");
  const done = useRef(false);
  useEffect(() => {
    if (done.current) return;
    done.current = true;
    api.post("/auth/link-login", { token: q.get("t") || "" })
      .then((r) => { setUser(r.data); nav("/", { replace: true }); })
      .catch((e) => setError(errMsg(e)));
  }, [q, setUser, nav]);
  return (
    <Shell testId="link-login-page">
      {error ? <>
        <p data-testid="link-login-error" className="text-xs text-[#FF3B30]">{error}</p>
        <a data-testid="link-login-back" href="/login" className="text-xs underline text-zinc-300">На страницу входа</a>
      </> : <p className="text-xs text-zinc-400">Входим…</p>}
    </Shell>
  );
}

export function ResetPage() {
  const [q] = useSearchParams();
  const { user, setUser } = useAuth();
  const [pw, setPw] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (user && !q.get("t")) return <Navigate to="/" replace />;
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setError("");
    try { setUser((await api.post("/auth/reset", { token: q.get("t") || "", new_password: pw })).data); window.location.replace("/"); } catch (err) { setError(errMsg(err)); }
    setBusy(false);
  };
  return (
    <Shell testId="reset-page">
      <p className="text-[11px] text-zinc-400">Задайте новый пароль — после этого вы сразу войдёте.</p>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <Field label="Новый пароль"><Input data-testid="reset-page-password" type="password" minLength={6} required className={inputCls} value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
        {error && <p data-testid="reset-page-error" className="text-xs text-[#FF3B30]">{error}</p>}
        <Button data-testid="reset-page-submit" type="submit" disabled={busy} className={btnPrimary}>Сохранить пароль</Button>
      </form>
      <a data-testid="reset-page-back" href="/login" className="text-xs underline text-zinc-400">На страницу входа</a>
    </Shell>
  );
}
