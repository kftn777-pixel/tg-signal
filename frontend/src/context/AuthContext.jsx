import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { refreshSession, api } from "@/lib/api";
import { getLang, setLang } from "@/lib/i18n";

const AuthCtx = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUserRaw] = useState(null);
  const [lang, setLangState] = useState(getLang());

  const applyLang = useCallback((l) => { setLang(l); setLangState(l); }, []);
  const setUser = useCallback((u) => {
    setUserRaw(u);
    if (u?.lang && u.lang !== getLang()) applyLang(u.lang);
    else if (u && !u.lang && getLang() !== "ru") api.put("/auth/lang", { lang: getLang() }).catch(() => {});
  }, [applyLang]);
  const changeLang = async (l) => {
    applyLang(l);
    if (user) setUserRaw((await api.put("/auth/lang", { lang: l })).data);
  };

  const check = useCallback(async () => {
    for (let i = 0; i < 4; i++) {
      try {
        const { data } = await api.get("/auth/me");
        return setUser(data);
      } catch (e) {
        if (e.response?.status === 401) {
          try {
            await refreshSession();
            const { data } = await api.get("/auth/me");
            return setUser(data);
          } catch (e2) {
            if (e2.response?.status === 401) return setUser(false);
          }
        }
        await new Promise((r) => setTimeout(r, 1500 * (i + 1)));
      }
    }
    setUser(false);
  }, [setUser]);

  useEffect(() => {
    if (window.location.hash?.includes("session_id=")) return;
    check();
  }, [check]);

  useEffect(() => {
    if (!user) return undefined;
    const keep = () => refreshSession().catch((e) => e.response?.status === 401 && setUser(false));
    const t = setInterval(keep, 10 * 60 * 1000);
    const vis = () => document.visibilityState === "visible" && keep();
    document.addEventListener("visibilitychange", vis);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", vis); };
  }, [!!user, setUser]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const h = () => setUser(false);
    window.addEventListener("auth:expired", h);
    return () => window.removeEventListener("auth:expired", h);
  }, [setUser]);

  const logout = async () => {
    await api.post("/auth/logout").catch(() => {});
    setUser(false);
  };

  return <AuthCtx.Provider value={{ user, setUser, check, logout, lang, changeLang }}>{children}</AuthCtx.Provider>;
}

export const useAuth = () => useContext(AuthCtx);
