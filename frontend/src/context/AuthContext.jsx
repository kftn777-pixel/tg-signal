import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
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
    try {
      const { data } = await api.get("/auth/me");
      setUser(data);
    } catch {
      try {
        await api.post("/auth/refresh");
        const { data } = await api.get("/auth/me");
        setUser(data);
      } catch {
        setUser(false);
      }
    }
  }, [setUser]);

  useEffect(() => {
    if (window.location.hash?.includes("session_id=")) return;
    check();
  }, [check]);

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
