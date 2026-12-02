import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "@/index.css";
import App from "@/App";
import { getLang, setLang } from "@/lib/i18n";

setLang(getLang());

// Every form field gets a name (from data-testid) so browsers can autofill and DevTools stops warning.
const nameFields = (root) => root.querySelectorAll?.("input:not([id]):not([name]),select:not([id]):not([name]),textarea:not([id]):not([name])")
  .forEach((el, i) => el.setAttribute("name", el.dataset.testid || `${el.tagName.toLowerCase()}-${i}`));
let nameTick = 0;
new MutationObserver(() => { if (!nameTick) nameTick = requestAnimationFrame(() => { nameTick = 0; nameFields(document); }); }).observe(document.documentElement, { childList: true, subtree: true });

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      refetchOnWindowFocus: false,
    },
  },
});

window.addEventListener("unhandledrejection", (e) => {
  if (e.reason?.response?.status === 401) e.preventDefault();
});
const root = ReactDOM.createRoot(document.getElementById("root"));
root.render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </React.StrictMode>,
);
