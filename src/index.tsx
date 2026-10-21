import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ButtonItem, Focusable, PanelSection, PanelSectionRow, staticClasses, TextField } from '@decky/ui';
import { callable, definePlugin } from '@decky/api';
import { FaSpaceShuttle } from 'react-icons/fa';

type Jump = { name: string; distance?: number; boosted?: boolean | null; must_refuel?: boolean; must_inject?: boolean; id64?: number };
type State = {
  current_system: { name: string; timestamp?: string } | null; ship: { ship: string; jump_range: number; current_fuel?: number; tank_size?: number } | null; ship_error: string;
  journal_dir: string; journal_error: string; settings: Record<string, any>; route: { destination: string; jumps: Jump[] } | null;
  route_status: string; route_error: string; route_stale: boolean; deviation: boolean; waypoint_index: number;
  next_jump: Jump | null; remaining: number | null; clipboard_message: string; clipboard_request: { id: number; text: string } | null;
};

const getState = callable<[], State>('get_state');
const updateSettings = callable<[patch: Record<string, any>], any>('update_settings');
const calculateRoute = callable<[destination: string], any>('calculate_route');
const cancelRoute = callable<[], any>('cancel_route');
const copyWaypoint = callable<[], any>('copy_waypoint');
const reportClipboard = callable<[requestId: number, ok: boolean, message?: string], any>('report_clipboard_result');
const selectWaypoint = callable<[index: number], any>('select_waypoint');
const retryDiscovery = callable<[], State>('retry_journal_discovery');

async function writeClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch { /* Try the legacy Chromium copy command below. */ }
  const field = document.createElement('textarea');
  field.value = text;
  field.readOnly = true;
  field.style.position = 'fixed';
  field.style.left = '-10000px';
  field.style.top = '0';
  document.body.appendChild(field);
  field.select();
  let copied = false;
  try { copied = document.execCommand('copy'); } catch { /* Clipboard access is unavailable. */ }
  field.remove();
  return copied;
}

function Content() {
  const [state, setState] = useState<State | null>(null);
  const [destination, setDestination] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const lastClipboardRequest = useRef(0);
  const refresh = useCallback(async () => {
    try {
      const next = await getState();
      setState(next);
      const request = next.clipboard_request;
      if (request && request.id > lastClipboardRequest.current) {
        lastClipboardRequest.current = request.id;
        void writeClipboard(request.text).then(ok => reportClipboard(request.id, ok, ok ? 'Copied next waypoint automatically.' : 'Decky could not access the system clipboard.'));
      }
    } catch { /* Decky reconnects the backend after reload. */ }
  }, []);
  useEffect(() => { void refresh(); const id = window.setInterval(refresh, 1800); return () => window.clearInterval(id); }, [refresh]);
  const action = async (fn: () => Promise<any>) => { await fn(); await refresh(); };
  const copyNextWaypoint = async () => { await action(copyWaypoint); };
  const route = state?.route;
  const calculating = ['validating', 'submitting', 'queued', 'calculating'].includes(state?.route_status ?? '');
  const totalJumps = route?.jumps.length ?? 0;
  const passedJumps = Math.min(state?.waypoint_index ?? 0, totalJumps);
  const progress = totalJumps ? passedJumps / totalJumps : 0;
  const card: React.CSSProperties = { width: '100%', boxSizing: 'border-box', padding: '9px 11px', borderRadius: 8, background: 'rgba(255,255,255,0.055)', border: '1px solid rgba(255,255,255,0.08)' };
  const eyebrow: React.CSSProperties = { fontSize: 10, letterSpacing: '0.08em', textTransform: 'uppercase', opacity: 0.65 };
  const inputStyle: React.CSSProperties = { width: '100%', boxSizing: 'border-box', padding: '10px 12px', borderRadius: 6, background: 'rgba(0,0,0,0.24)', color: 'inherit', border: '1px solid rgba(255,255,255,0.14)', outline: 'none' };
  const originControl = state && !state.settings.auto_origin
    ? <TextField key={state.settings.manual_origin} aria-label="Origin system" placeholder="Set origin system" defaultValue={state.settings.manual_origin} onBlur={e => void action(() => updateSettings({ manual_origin: e.currentTarget.value }))} onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); }} style={{ width: '56%', maxWidth: '56%', boxSizing: 'border-box', fontSize: 12 }} />
    : <span style={{ minWidth: 0, fontSize: 12, fontWeight: 500, textAlign: 'right', overflowWrap: 'anywhere' }}>{state?.current_system?.name ?? 'Waiting for location…'}</span>;

  return <PanelSection>
    <PanelSectionRow><div style={{ fontSize: 12, fontWeight: 600, letterSpacing: '0.04em', opacity: 0.9 }}>NEUTRON NAVIGATOR</div></PanelSectionRow>
    {!state ? <PanelSectionRow><div>Connecting to journal monitor…</div></PanelSectionRow> : <>
      {route ? <PanelSectionRow><div style={{ ...card, padding: '8px 10px', marginBottom: 5 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 11, marginBottom: 6 }}>
          <span>Jumps completed <b>{passedJumps}</b> / {totalJumps}</span>
          <span style={{ opacity: 0.76 }}>Remaining <b>{state.remaining ?? 0}</b></span>
        </div>
        <div role="progressbar" aria-label="Route progress" aria-valuemin={0} aria-valuemax={totalJumps} aria-valuenow={passedJumps} style={{ height: 6, width: '100%', borderRadius: 99, overflow: 'hidden', background: 'rgba(255,255,255,0.12)' }}>
          <div style={{ width: `${progress * 100}%`, height: '100%', borderRadius: 99, background: 'linear-gradient(90deg, #66c0f4, #70e1b5)', transition: 'width 300ms ease' }}/>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, borderTop: '1px solid rgba(255,255,255,0.08)', marginTop: 6, paddingTop: 5 }}>
          <span style={eyebrow}>Current system</span>
          {originControl}
        </div>
      </div></PanelSectionRow> : null}
      {route ? <>
        {state.next_jump ? <>
        <PanelSectionRow><Focusable onActivate={() => void copyNextWaypoint()} onClick={() => void copyNextWaypoint()} style={{ width: '100%', marginBottom: 5 }}>
          <div role="button" aria-label={`Copy waypoint ${state.next_jump.name}`} style={{ ...card, borderLeft: '3px solid #66c0f4', cursor: 'pointer' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
              <span style={eyebrow}>Next waypoint · {state.waypoint_index + 1} of {route.jumps.length}</span>
              <span style={{ fontSize: 9, fontWeight: 600, letterSpacing: '0.06em', opacity: 0.58, whiteSpace: 'nowrap' }}>TAP TO COPY</span>
            </div>
            <div style={{ fontSize: 16, fontWeight: 600, marginTop: 3, overflowWrap: 'anywhere' }}>{state.next_jump.name}</div>
            <div style={{ fontSize: 10, opacity: 0.7, marginTop: 3 }}>{state.next_jump.distance != null ? `${state.next_jump.distance.toFixed(2)} ly · ` : ''}{state.next_jump.boosted === true ? 'Neutron boost' : state.next_jump.boosted === false ? 'Standard jump' : 'Jump'}{state.next_jump.must_refuel ? ' · Refuel here' : ''}{state.next_jump.must_inject ? ' · FSD injection required' : ''}</div>
          </div>
        </Focusable></PanelSectionRow>
        </> : <PanelSectionRow><div>Route complete — {route.destination}</div></PanelSectionRow>}
      </> : null}
      {!route ? <PanelSectionRow><div style={{ ...card, padding: '9px 12px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}><span style={eyebrow}>Current system</span>{originControl}</div></PanelSectionRow> : null}
      <PanelSectionRow><div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, width: '100%', padding: '0 2px 2px' }}>
        <div style={{ minWidth: 0 }}><div style={eyebrow}>Ship</div><div style={{ marginTop: 3, fontWeight: 500, overflowWrap: 'anywhere' }}>{state.ship?.ship ?? (state.ship_error || 'Unknown')}</div></div>
        {state.ship?.jump_range ? <div style={{ textAlign: 'right', flexShrink: 0 }}><div style={eyebrow}>Max range</div><div style={{ marginTop: 3, fontWeight: 500 }}>{state.ship.jump_range.toFixed(2)} ly</div></div> : null}
      </div></PanelSectionRow>
      {state.ship_error ? <PanelSectionRow><div style={{ color: '#ffb366' }}>{state.ship_error}</div></PanelSectionRow> : null}
      {state.ship?.current_fuel != null ? <PanelSectionRow><div style={{ fontSize: 10, opacity: 0.72, marginTop: -5 }}>Fuel {state.ship.current_fuel.toFixed(1)} / {(state.ship.tank_size ?? 0).toFixed(1)} t</div></PanelSectionRow> : null}
      {state.journal_error ? <PanelSectionRow><div style={{ color: '#ffb366' }}>{state.journal_error}</div></PanelSectionRow> : null}
      {state.deviation ? <PanelSectionRow><div style={{ color: '#ffb366' }}>Route deviation detected. Expected waypoint is unchanged.</div></PanelSectionRow> : null}
      {state.route_stale ? <PanelSectionRow><div style={{ color: '#ffb366' }}>Ship configuration changed. Recalculate this route.</div></PanelSectionRow> : null}
      <PanelSectionRow><div style={{ display: 'flex', alignItems: 'center', gap: 7, width: '100%' }}>
        <div style={{ flex: 1, minWidth: 0 }}><TextField aria-label="Destination system" placeholder="Destination system" value={destination} onChange={e => setDestination(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !calculating && destination.trim()) void action(() => calculateRoute(destination)); }} style={{ width: '100%', maxWidth: '100%', boxSizing: 'border-box' }} bShowClearAction/></div>
        <Focusable onActivate={() => { if (!calculating && destination.trim()) void action(() => calculateRoute(destination)); }} style={{ flexShrink: 0 }}>
          <button type="button" disabled={calculating || !destination.trim()} onClick={() => void action(() => calculateRoute(destination))} style={{ minHeight: 38, padding: '0 11px', border: 0, borderRadius: 5, color: 'inherit', background: 'rgba(255,255,255,0.12)', font: 'inherit', fontSize: 11, fontWeight: 600, whiteSpace: 'nowrap', opacity: calculating || !destination.trim() ? 0.55 : 1 }}>{calculating ? 'Working…' : 'Calculate'}</button>
        </Focusable>
      </div></PanelSectionRow>
      {calculating ? <PanelSectionRow><ButtonItem layout="below" onClick={() => void action(cancelRoute)}>Cancel calculation</ButtonItem></PanelSectionRow> : null}
      {state.route_error ? <PanelSectionRow><div style={{ color: '#ff8080' }}>{state.route_error}</div></PanelSectionRow> : null}
      {route ? <>
        <PanelSectionRow><select aria-label="Select route waypoint" value={state.waypoint_index} onChange={e => void action(() => selectWaypoint(Number(e.target.value)))} style={{ ...inputStyle, maxWidth: '100%', minWidth: 0, padding: 6, fontSize: 11 }}>
          {route.jumps.map((jump, index) => <option key={`${jump.id64 ?? jump.name}-${index}`} value={index}>{index + 1}. {jump.name}</option>)}
        </select></PanelSectionRow>
      </> : null}
      {state.clipboard_message ? <PanelSectionRow><div style={{ fontSize: '12px', opacity: 0.8 }}>{state.clipboard_message}</div></PanelSectionRow> : null}
      <PanelSectionRow><ButtonItem layout="below" onClick={() => setSettingsOpen(v => !v)}>{settingsOpen ? 'Hide Settings' : 'Settings & Diagnostics'}</ButtonItem></PanelSectionRow>
      {settingsOpen ? <>
        <PanelSectionRow><label><input type="checkbox" checked={!!state.settings.auto_origin} onChange={e => void action(() => updateSettings({ auto_origin: e.target.checked }))}/> Detect origin automatically</label></PanelSectionRow>
        <PanelSectionRow><label><input type="checkbox" checked={!!state.settings.auto_copy} onChange={e => void action(() => updateSettings({ auto_copy: e.target.checked }))}/> Copy next waypoint automatically</label></PanelSectionRow>
        <PanelSectionRow><input placeholder="Journal folder override" defaultValue={state.settings.journal_path} onBlur={e => void action(() => updateSettings({ journal_path: e.target.value }))} style={inputStyle}/></PanelSectionRow>
        <PanelSectionRow><div style={{ overflowWrap: 'anywhere', fontSize: 11 }}>Journal: {state.journal_dir || 'Not detected'}</div></PanelSectionRow>
        <PanelSectionRow><ButtonItem layout="below" onClick={() => void action(retryDiscovery)}>Retry journal discovery</ButtonItem></PanelSectionRow>
      </> : null}
    </>}
  </PanelSection>;
}

export default definePlugin(() => ({
  name: 'Neutron Navigator',
  titleView: <div className={staticClasses.Title}>Neutron Navigator</div>,
  content: <Content />,
  icon: <FaSpaceShuttle />,
}));
