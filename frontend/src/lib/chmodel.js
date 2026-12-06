export const ageLabel = (days) => (days == null ? "—" : days === 0 ? "меньше суток" : `${days} дн`);
export const pctLabel = (pct) => (pct == null ? "—" : `${pct}%`);
