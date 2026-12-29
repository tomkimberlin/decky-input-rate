import { toaster } from "@decky/api";
import { useSyncExternalStore } from "react";

export function Wave() {
  return <svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor"
    strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M2 12h4l3-8 5 16 3-8h5" />
  </svg>;
}

type Frame = { quarter: number; rate: number | null; error?: string };

// One native, silent Steam notification. All progress stays inside that toast.
export function createCounter() {
  let frame: Frame = { quarter: 0, rate: null };
  const listeners = new Set<() => void>();
  const subscribe = (fn: () => void) => {
    listeners.add(fn);
    return () => { listeners.delete(fn); };
  };
  const snapshot = () => frame;

  function Counter() {
    const { quarter, rate, error } = useSyncExternalStore(subscribe, snapshot);
    const done = quarter === 12;
    const label = error ?? (rate === null ? "Circle a stick" : done ? "Best second" : "Live stick updates");
    return (
      <div data-input-rate="counter" style={{ width: 252, maxWidth: "100%", lineHeight: "14px" }}>
        <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 10 }}>
          <span>{label}</span>
          {!error && <strong style={{ color: done ? "#91e3bd" : "#83d5fb",
            fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>
            {rate === null ? "—" : rate.toLocaleString("en-US") + "/s"}
          </strong>}
        </div>
        <div aria-hidden="true" style={{ height: 2, marginTop: 0, background: "#ffffff26" }}>
          <div style={{ height: "100%", width: (quarter / 12 * 100) + "%",
            transition: done ? "none" : "width 240ms linear",
            background: error ? "#ffd693" : done ? "#91e3bd" : "#83d5fb" }} />
        </div>
      </div>
    );
  }

  const notification = toaster.toast({
    title: "Input Rate", icon: <Wave />, body: <Counter />,
    duration: 5000, expiration: 5300, playSound: false, showNewIndicator: false
  });
  return {
    update(next: Frame) {
      if (next.quarter < frame.quarter) return;
      frame = next;
      listeners.forEach(fn => fn());
    },
    dismiss() {
      notification.dismiss();
    }
  };
}
