export default function PrioritySelect({ value, onChange, testId }) {
  return (
    <select data-testid={testId} value={value || ""} title="Чьи условия входа главнее: из сигнала или ваши ручные настройки"
      onChange={(e) => onChange(e.target.value)} className="h-5 bg-zinc-950 border border-zinc-800 text-[10px] text-zinc-200">
      <option value="">приоритет: общий</option>
      <option value="signal">приоритет: сигнал</option>
      <option value="manual">приоритет: ручной</option>
    </select>
  );
}
