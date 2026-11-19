import axios from "axios";
import { toast } from "sonner";

export const api = axios.create({ baseURL: `${process.env.REACT_APP_BACKEND_URL}/api` });

export const errMsg = (e) => e?.response?.data?.detail || e?.message || "Ошибка";

export async function call(fn, okText) {
  try {
    const r = await fn();
    if (okText) toast.success(okText);
    return r?.data ?? true;
  } catch (e) {
    toast.error(typeof errMsg(e) === "string" ? errMsg(e) : JSON.stringify(errMsg(e)));
    return null;
  }
}

export const STRATEGY_LABELS = {
  fixed: "Фиксированная",
  percent: "% от баланса",
  martingale: "Мартингейл",
};

export const STRATEGY_COLORS = { fixed: "#3B82F6", percent: "#A855F7", martingale: "#F59E0B" };

export const fmt = (n, d = 2) =>
  n === null || n === undefined ? "—" : Number(n).toLocaleString("ru-RU", { minimumFractionDigits: d, maximumFractionDigits: d });

export const fmtTime = (iso) =>
  iso ? new Date(iso).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "—";
