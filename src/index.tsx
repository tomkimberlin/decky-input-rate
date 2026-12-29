import { callable, definePlugin, useQuickAccessVisible } from "@decky/api";
import { ButtonItem, DropdownItem, PanelSection, PanelSectionRow, staticClasses } from "@decky/ui";
import { useCallback, useEffect, useRef, useState } from "react";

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

function Panel({ ready }: { ready: Promise<unknown> }) {
  const visible = useQuickAccessVisible();
  const seq = useRef(0);
  const [state, setState] = useState<State>({ us: null, saved: null, error: null });
  const [busy, setBusy] = useState(true);
  const update = useCallback(async (us?: number) => {
    const ticket = ++seq.current;
    setBusy(true);
    await ready;
    const result = await (us === undefined ? read() : change(us)).catch(() => failure);
    if (ticket !== seq.current) return;
    setState(result);
    setBusy(false);
  }, [ready]);

  useEffect(() => {
    if (visible) void update();
    return () => { seq.current++; };
  }, [visible, update]);

  const known = choices.some(option => option.data === state.us);
  const mismatch = state.saved !== null && state.us !== state.saved;
  const warning = state.error ?? (mismatch ? "Steam is using a different rate." : null);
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
        {saved ? "Saved" : busy ? "Checking…" : null}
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
          strDefaultLabel={busy ? "Checking…" : state.us ? "Custom" : "Unavailable"}
          disabled={busy || state.us === null}
          onChange={option => { void update(option.data); }}
        />
      </PanelSectionRow>
      <PanelSectionRow>
        <div data-input-rate="status" aria-live="polite" style={{ padding: "10px 0" }}>
          <div style={rowStyle}>
            <span>Requested interval</span>
            <strong style={{ color: "#83d5fb", fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>
              {busy ? "…" : state.us === null ? "—" : state.us + " µs"}
            </strong>
          </div>
          <div data-input-rate="note" style={{ ...hintStyle, marginTop: 6,
                                               color: warning ? "#ffd693" : "#b8bcbf" }}>
            {warning ?? "Games may read input less often."}
          </div>
        </div>
      </PanelSectionRow>
      {warning && (
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy} onClick={() => {
            void update(mismatch && state.saved !== null ? state.saved : undefined);
          }}>
            {mismatch ? "Apply saved rate" : "Check again"}
          </ButtonItem>
        </PanelSectionRow>
      )}
    </PanelSection>
  );
}

function Wave() {
  return <svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor"
    strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M2 12h4l3-8 5 16 3-8h5" />
  </svg>;
}

export default definePlugin(() => {
  const ready = restore().catch(() => null);
  return {
    name: "Input Rate",
    titleView: <div className={staticClasses.Title}>Input Rate</div>,
    icon: <Wave />,
    content: <Panel ready={ready} />
  };
});
