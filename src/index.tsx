import { addEventListener, callable, definePlugin, removeEventListener, toaster, useQuickAccessVisible } from "@decky/api";
import { ButtonItem, DropdownItem, Navigation, Router, PanelSection, PanelSectionRow, staticClasses } from "@decky/ui";
import { useCallback, useEffect, useRef, useState } from "react";
import { createCounter, Wave } from "./counter";

type State = { us: number | null; saved: number | null; error: string | null };
const read = callable<[], State>("read_rate");
const change = callable<[number], State>("set_rate");
const restore = callable<[], State | null>("restore_rate");
const choices = [
  { data: 2000, label: "500 Hz (default)" },
  { data: 1000, label: "1,000 Hz" },
  { data: 500, label: "2,000 Hz" },
  { data: 250, label: "4,000 Hz" },
  { data: 125, label: "8,000 Hz" }
];
const failure = { us: null, saved: null, error: "Couldn’t connect to Input Rate." };

// Match Decky's native 16/20 label and 12/16 description in both rows.
const rowStyle = {
  display: "flex", justifyContent: "space-between", alignItems: "center",
  width: "100%", gap: 8, fontSize: 16, lineHeight: "20px", color: "#dcdedf"
} as const;
const hintStyle = { fontSize: 12, lineHeight: "16px" } as const;

type Reading = { best: number; error?: never } | { error: string; best?: never };
type Test = { token: number; app: number; us: number; result?: Reading; interrupted?: string };
const measure = callable<[number], Reading>("test_output");
const gameId = () => Router?.MainRunningAppID ?? Router?.MainRunningApp?.appid;
const format = (value: number) => value.toLocaleString("en-US");
const valueStyle = { color: "#83d5fb", fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" } as const;

async function bounded<T>(work: Promise<T>, ms: number): Promise<T> {
  let timer: number | undefined;
  try {
    return await Promise.race([work, new Promise<never>((_, reject) => {
      timer = window.setTimeout(() => reject(new Error("Timed out")), ms);
    })]);
  } finally {
    window.clearTimeout(timer);
  }
}

// Decky can unmount the panel as soon as the menu closes. Keep a single
// in-memory result across mounts, scoped to this game and rate.
let unloaded = false;
let latest: Test | null = null;
let expiry: number | undefined;
const listeners = new Set<() => void>();
function publish(test: Test | null) {
  window.clearTimeout(expiry);
  latest = test;
  if (test?.result) expiry = window.setTimeout(() => publish(null), 300000);
  listeners.forEach(refresh => refresh());
}

const measuring = () => latest !== null && !latest.result;
let counter: ReturnType<typeof createCounter> | undefined;

function reportProgress(token: number, quarter: number, rate: number | null) {
  if (!latest || latest.token !== token || latest.result || latest.interrupted) return;
  if (latest.app !== gameId()) {
    latest.interrupted = "Game changed. Run the test again.";
    return;
  }
  counter ??= createCounter();
  counter.update({ quarter, rate });
}

async function startTest(app: number, us: number) {
  if (unloaded || measuring() || app !== gameId()) return;
  counter?.dismiss();
  counter = undefined;
  const test: Test = { app, us, token: Date.now() };
  publish(test);
  let result: Reading;
  try {
    Navigation.CloseSideMenus();
    result = await bounded(measure(test.token), 7000);
  } catch {
    result = { error: "Couldn’t run the test. Try again." };
  }
  if (latest !== test) return;
  finishTest(test, result);
}

function finishTest(test: Test, result: Reading) {
  if (gameId() !== test.app || test.interrupted) {
    counter?.update({ quarter: 12, rate: null, error: "Test interrupted" });
    counter?.dismiss();
    publish(test.interrupted && gameId() === test.app
      ? { ...test, result: { error: test.interrupted } } : null);
    return;
  }
  publish({ ...test, result });
  if (counter) {
    counter.update({
      quarter: 12, rate: result.best ?? null,
      error: result.error
    });
  } else {
    // Device discovery errors and clients without progress events.
    toaster.toast({
      title: "Input Rate", icon: <Wave />,
      body: result.best !== undefined ? `Best second · ${format(result.best)} stick updates/s` : result.error,
      duration: 4500, expiration: 4800, playSound: false, showNewIndicator: false
    });
  }
}

function OutputTest({ us, busy }: { us: number | null; busy: boolean }) {
  const app = gameId();
  const running = measuring();
  const result = !busy && latest?.app === app && latest?.us === us ? latest?.result : undefined;
  const best = result?.best;
  const hint = !app ? "Start a game with Steam Input to test."
    : running ? "Keep Quick Access closed for 3 seconds."
    : best !== undefined ? "Best second on Steam’s virtual gamepad."
    : result?.error ?? "Menu closes. Circle a stick for 3 seconds.";
  return (
    <PanelSectionRow>
      <ButtonItem layout="below" disabled={busy || running || !app || us === null}
        label={best !== undefined ? (
          <span style={rowStyle} aria-live="polite">
            <span>Last stick test</span>
            <strong style={valueStyle}>{format(best)}/s</strong>
          </span>
        ) : undefined}
        description={result?.error ? <span style={{ color: "#ffd693" }}>{hint}</span> : hint}
        onClick={() => { if (app && us !== null && !busy) void startTest(app, us); }}>
        {running ? "Measuring…" : result ? "Test again" : "Test gamepad output"}
      </ButtonItem>
    </PanelSectionRow>
  );
}

function Panel({ ready }: { ready: Promise<unknown> }) {
  const visible = useQuickAccessVisible();
  const seq = useRef(0);
  const [state, setState] = useState<State>({ us: null, saved: null, error: null });
  const [pending, setPending] = useState<string | null>("Checking…");
  const [, refresh] = useState(0);
  const busy = pending !== null;
  const update = useCallback(async (us?: number) => {
    if (unloaded) return;
    if (us !== undefined) {
      if (measuring()) return;
      publish(null);
    }
    const ticket = ++seq.current;
    setPending(us === undefined ? "Checking…" : "Saving…");
    await ready;
    if (unloaded || (us === undefined && ticket !== seq.current)) return;
    const result = await bounded(us === undefined ? read() : change(us), 9500).catch(() => failure);
    if (unloaded || ticket !== seq.current) return;
    if (latest?.result && (latest.app !== gameId() || latest.us !== result.us)) publish(null);
    setState(result);
    setPending(null);
  }, [ready]);

  useEffect(() => {
    const listener = () => refresh(value => value + 1);
    listeners.add(listener);
    return () => { listeners.delete(listener); };
  }, []);

  useEffect(() => {
    if (visible && !unloaded) {
      if (latest && !latest.result) latest.interrupted ??= "Leave Quick Access closed during the test.";
      void update();
    }
    return () => { seq.current++; };
  }, [visible, update]);

  // Decky can retain an open panel across plugin upgrades.
  if (unloaded) return (
    <PanelSection title="Steam Input">
      <PanelSectionRow>Reopen Input Rate from the Decky plugin list.</PanelSectionRow>
    </PanelSection>
  );

  const known = choices.some(option => option.data === state.us);
  const mismatch = !state.error && state.us !== null && state.saved !== null && state.us !== state.saved;
  const savedLabel = choices.find(option => option.data === state.saved)?.label.replace(" (default)", "");
  const warning = state.error ?? (mismatch ? `Your saved rate is ${savedLabel}.` : null);
  const saved = !busy && !warning && state.saved !== null;
  const status = (
    <span data-input-rate="label" style={rowStyle}>
      <span>Polling rate</span>
      <span aria-live="polite" style={{ ...hintStyle, display: "inline-flex", gap: 4,
                                      alignItems: "center", color: saved ? "#91e3bd" : "inherit" }}>
        {saved && (
          <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true" fill="none"
               stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="m3 8 3.25 3.25L13 4.5" />
          </svg>
        )}
        {saved ? "Saved" : pending}
      </span>
    </span>
  );
  return (
    <PanelSection title="Steam Input">
      <PanelSectionRow>
        <DropdownItem
          layout="below"
          label={status}
          menuLabel="Polling rate"
          description="Applies to all Steam Input controllers."
          rgOptions={choices}
          selectedOption={known ? state.us : undefined}
          strDefaultLabel={pending ?? (state.us !== null ? "Custom" : "Unavailable")}
          disabled={busy || measuring() || state.us === null}
          onChange={option => { void update(option.data); }}
        />
      </PanelSectionRow>
      <PanelSectionRow>
        <div data-input-rate="status" aria-live="polite" style={{ padding: "10px 0" }}>
          <div style={rowStyle}>
            <span>Requested interval</span>
            <strong style={valueStyle}>
              {busy ? "…" : state.us === null ? "—" : state.us + " µs"}
            </strong>
          </div>
          <div data-input-rate="note" style={{ ...hintStyle, marginTop: 6,
                                               color: warning ? "#ffd693" : "#b8bcbf" }}>
            {warning ?? "Games may read input less often."}
          </div>
        </div>
      </PanelSectionRow>
      {!warning && <OutputTest us={state.us} busy={busy} />}
      {warning && (
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy || measuring()} onClick={() => {
            void update(mismatch && state.saved !== null ? state.saved : undefined);
          }}>
            {mismatch ? "Apply saved rate" : "Check again"}
          </ButtonItem>
        </PanelSectionRow>
      )}
    </PanelSection>
  );
}

export default definePlugin(() => {
  addEventListener("stick_progress", reportProgress);
  unloaded = false;
  const ready = bounded(restore(), 9500).catch(() => null);
  return {
    name: "Input Rate",
    titleView: <div className={staticClasses.Title}>Input Rate</div>,
    icon: <Wave />,
    onDismount: () => {
      removeEventListener("stick_progress", reportProgress);
      unloaded = true;
      publish(null);
      listeners.clear();
      counter?.dismiss();
      counter = undefined;
    },
    content: <Panel ready={ready} />
  };
});
