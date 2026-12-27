import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ButtonItem, DropdownItem, ToggleField, Focusable, PanelSection, PanelSectionRow, staticClasses, TextField } from '@decky/ui';
import { addEventListener, removeEventListener, toaster, callable, definePlugin } from '@decky/api';
import { FaSpaceShuttle } from 'react-icons/fa';

type Jump = { name: string; distance?: number; boosted?: boolean | null; must_refuel?: boolean; must_inject?: boolean; id64?: number };
type State = {
  current_system: { name: string; timestamp?: string } | null; ship: { ship: string; jump_range: number; current_fuel?: number; tank_size?: number } | null; ship_error: string;
  route_revision: string; journal_dir: string; journal_error: string; settings: Record<string, any>; route: { destination: string; jumps: Jump[] } | null;
  route_status: string; route_error: string; route_stale: boolean; deviation: boolean; waypoint_index: number;
  next_jump: Jump | null; remaining: number | null; clipboard_message: string; clipboard_request: { id: number; text: string } | null;
};

const getState = callable<[revision: string], Omit<State, 'route'> & { route?: State['route'] }>('get_state');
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

const algorithms = ['Beam', 'Fuel', 'Fuel Jumps', 'Guided', 'Optimistic', 'Pessimistic']
  .map(label => ({ label, data: label.toLowerCase().replace(' ', '_') }));
const reserves = [0, 0.5, 1, 2, 4, 8].map(data => ({ label: data + ' t', data }));
const suggestSystems = callable<[query: string], string[]>('suggest_systems');
const endRoute = callable<[], State>('end_route');
type Search = { field: 'origin' | 'destination'; text: string };

function Suggestions({ search, select, dismiss }: {
  search: Search; select: (name: string) => void; dismiss: () => void;
}) {
  const [result, setResult] = useState<{ query: Search; names: string[] }>();
  useEffect(() => {
    const query = search.text.trim();
    if (query.length < 3 || query.length > 128) return;
    let active = true;
    const timer = window.setTimeout(async () => {
      try {
        const names = await suggestSystems(query);
        if (active) setResult({ query: search, names: names.filter(name => name !== query) });
      } catch {
        if (active) setResult(undefined);
      }
    }, 350);
    return () => { active = false; window.clearTimeout(timer); };
  }, [search]);
  if (result?.query !== search || !result.names.length) return null;
  return <PanelSectionRow>
    <div style={{ width: '100%', minWidth: 0, marginBottom: 5 }}>
      {result.names.map(name => (
        <Focusable key={name} onActivate={() => select(name)} onClick={() => select(name)}
          onCancel={e => { e.stopPropagation(); dismiss(); }}
          style={{ padding: '7px 9px', fontSize: 12, background: 'rgba(102,192,244,.09)', borderBottom: '1px solid rgba(255,255,255,.1)', overflowWrap: 'anywhere', cursor: 'pointer' }}>
          <span style={{ color: '#84d4ff', marginRight: 6 }}>›</span>{name}
        </Focusable>
      ))}
    </div>
  </PanelSectionRow>;
}

type Arrival = { next: string | null; arrived: string; completed: number; total: number; refuel: boolean };

function showArrival({ next, arrived, completed, total, refuel }: Arrival) {
  const title = !next ? 'Route complete' : refuel ? 'Refuel now · Next' : 'Next waypoint';
  toaster.toast({
    title: <span style={{ color: '#ff9c35', fontWeight: 700, letterSpacing: '0.07em', fontSize: 12 }}>
      {title.toUpperCase()} · {completed}/{total}
    </span>,
    icon: <FaSpaceShuttle color="#ff9c35" />,
    body: <span style={{ color: '#ffe0ad', fontWeight: 600, overflowWrap: 'anywhere' }}>{next ?? arrived}</span>,
    playSound: false, duration: 3000, expiration: 6000, showNewIndicator: false,
  });
}

function Content() {
  const [state, setState] = useState<State | null>(null);
  const [destination, setDestination] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [advanced, setAdvanced] = useState(false);
  const [search, setSearch] = useState<Search | null>(null);
  const [origin, setOrigin] = useState<string | null>(null);
  const pendingOrigin = useRef(Promise.resolve(true));
  const busy = useRef(false);
  const [submitting, setSubmitting] = useState(false);
  const [actionError, setActionError] = useState('');
  const lastClipboardRequest = useRef(0);
  const snapshot = useRef<State | null>(null);
  const refreshId = useRef(0);
  const appliedId = useRef(0);
  const refresh = useCallback(async () => {
    try {
      const id = ++refreshId.current;
      const cached = snapshot.current;
      const reply = await getState(cached?.route_revision ?? '');
      if (id <= appliedId.current) return;
      appliedId.current = id;
      const next: State = { ...reply, route: reply.route === undefined ? cached?.route ?? null : reply.route };
      snapshot.current = next;
      setState(next);
      const request = next.clipboard_request;
      if (request && request.id > lastClipboardRequest.current) {
        lastClipboardRequest.current = request.id;
        void writeClipboard(request.text).then(ok => reportClipboard(request.id, ok, ok ? 'Copied next waypoint automatically.' : 'Decky could not access the system clipboard.'));
      }
    } catch { /* Decky reconnects the backend after reload. */ }
  }, []);
  useEffect(() => { void refresh(); const id = window.setInterval(refresh, 1800); return () => { appliedId.current = refreshId.current; window.clearInterval(id); }; }, [refresh]);
  const action = async (fn: () => Promise<any>) => {
    setActionError('');
    try {
      await fn();
      await refresh();
    } catch {
      setActionError('Could not reach Decky Neutron. Try again.');
    }
  };
  const copyNextWaypoint = async () => { await action(copyWaypoint); };
  const route = state?.route;
  const calculating = submitting || ['validating', 'submitting', 'queued', 'calculating'].includes(state?.route_status ?? '');
  const waypointOptions = React.useMemo(() => route?.jumps.map((jump, index) =>
    <option key={index} value={index}>{index + 1}. {jump.name}</option>), [route]);
  const totalJumps = route?.jumps.length ?? 0;
  const passedJumps = Math.min(state?.waypoint_index ?? 0, totalJumps);
  const progress = totalJumps ? passedJumps / totalJumps : 0;
  const card: React.CSSProperties = { width: '100%', boxSizing: 'border-box', padding: '9px 11px', borderRadius: 8, background: 'rgba(255,255,255,0.055)', border: '1px solid rgba(255,255,255,0.08)' };
  const eyebrow: React.CSSProperties = { fontSize: 10, letterSpacing: '0.08em', textTransform: 'uppercase', opacity: 0.65 };
  const inputStyle: React.CSSProperties = { width: '100%', boxSizing: 'border-box', padding: '10px 12px', borderRadius: 6, background: 'rgba(0,0,0,0.24)', color: 'inherit', border: '1px solid rgba(255,255,255,0.14)', outline: 'none' };
  const saveOrigin = (name: string) => {
    pendingOrigin.current = pendingOrigin.current.then(async () => {
      try {
        await updateSettings({ manual_origin: name });
        await refresh();
        setActionError('');
        return true;
      } catch {
        setActionError('Could not save the origin. Edit it and try again.');
        return false;
      }
    });
  };
  const calculate = async () => {
    if (busy.current || calculating || !destination.trim()) return;
    busy.current = true;
    setSubmitting(true);
    setSearch(null);
    try {
      if (!await pendingOrigin.current) return;
      await action(() => calculateRoute(destination.trim()));
    } finally {
      busy.current = false;
      setSubmitting(false);
    }
  };
  const suggestions = search && <Suggestions search={search} dismiss={() => setSearch(null)}
    select={name => {
      if (search.field === 'origin') {
        setOrigin(name);
        saveOrigin(name);
      } else {
        setDestination(name);
      }
      setSearch(null);
    }}/>;
  const originControl = state && !state.settings.auto_origin
    ? <TextField aria-label="Origin system" placeholder="Set origin system" value={origin ?? state.settings.manual_origin}
        onChange={e => { setOrigin(e.target.value); setSearch({ field: 'origin', text: e.target.value }); }}
        onBlur={e => { if (e.currentTarget.value !== state.settings.manual_origin) saveOrigin(e.currentTarget.value); }}
        onFocus={() => setSearch(prev => prev?.field === 'destination' ? null : prev)}
        onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') setSearch(null); }}
        style={{ width: '56%', maxWidth: '56%', boxSizing: 'border-box', fontSize: 12 }} />
    : <span style={{ minWidth: 0, fontSize: 12, fontWeight: 500, textAlign: 'right', overflowWrap: 'anywhere' }}>{state?.current_system?.name ?? 'Waiting for location…'}</span>;

  return <PanelSection>
    <PanelSectionRow><div style={{ fontSize: 12, fontWeight: 600, letterSpacing: '0.04em', opacity: 0.9 }}>DECKY NEUTRON</div></PanelSectionRow>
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
      {route && search?.field === 'origin' && suggestions}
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
      {!route && search?.field === 'origin' && suggestions}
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
        <div style={{ flex: 1, minWidth: 0 }}><TextField aria-label="Destination system" placeholder="Destination system" value={destination} onChange={e => { setDestination(e.target.value); setSearch({ field: 'destination', text: e.target.value }); }}
          onFocus={() => setSearch(prev => prev?.field === 'origin' ? null : prev)}
          onKeyDown={e => { if (e.key === 'Enter') void calculate(); if (e.key === 'Escape') setSearch(null); }} style={{ width: '100%', maxWidth: '100%', boxSizing: 'border-box' }} bShowClearAction/></div>
        <Focusable onActivate={() => void calculate()} style={{ flexShrink: 0 }}>
          <button type="button" disabled={calculating || !destination.trim()} onClick={() => void calculate()} style={{ minHeight: 38, padding: '0 11px', border: 0, borderRadius: 5, color: 'inherit', background: 'rgba(255,255,255,0.12)', font: 'inherit', fontSize: 11, fontWeight: 600, whiteSpace: 'nowrap', opacity: calculating || !destination.trim() ? 0.55 : 1 }}>{calculating ? 'Working…' : 'Calculate'}</button>
        </Focusable>
      </div></PanelSectionRow>
      {search?.field === 'destination' && suggestions}
      {calculating ? <PanelSectionRow><ButtonItem layout="below" onClick={() => void action(cancelRoute)}>Cancel calculation</ButtonItem></PanelSectionRow> : null}
      {actionError && <PanelSectionRow><div style={{ color: '#ff8080' }}>{actionError}</div></PanelSectionRow>}
      {state.route_error ? <PanelSectionRow><div style={{ color: '#ff8080' }}>{state.route_error}</div></PanelSectionRow> : null}
      {route && state.next_jump ? <>
        <PanelSectionRow><select aria-label="Select route waypoint" value={state.waypoint_index} onChange={e => void action(() => selectWaypoint(Number(e.target.value)))} style={{ ...inputStyle, maxWidth: '100%', minWidth: 0, padding: 6, fontSize: 11 }}>
          {waypointOptions}
        </select></PanelSectionRow>
      </> : null}
      {state.clipboard_message ? <PanelSectionRow><div style={{ fontSize: '12px', opacity: 0.8 }}>{state.clipboard_message}</div></PanelSectionRow> : null}
      <PanelSectionRow><ButtonItem layout="below" onClick={() => { setSearch(null); setAdvanced(false); setSettingsOpen(v => !v); }}>{settingsOpen ? 'Hide Settings' : 'Settings & Diagnostics'}</ButtonItem></PanelSectionRow>
      {settingsOpen ? <>
        <PanelSectionRow><label><input type="checkbox" checked={!!state.settings.auto_origin} onChange={e => { setSearch(null); setOrigin(null); pendingOrigin.current = Promise.resolve(true); void action(() => updateSettings({ auto_origin: e.target.checked })); }}/> Detect origin automatically</label></PanelSectionRow>
        <PanelSectionRow><label><input type="checkbox" checked={!!state.settings.auto_copy} onChange={e => void action(() => updateSettings({ auto_copy: e.target.checked }))}/> Copy next waypoint automatically</label></PanelSectionRow>
        <PanelSectionRow><ToggleField label="Jump notifications" checked={!!state.settings.jump_notifications}
          onChange={jump_notifications => void action(() => updateSettings({ jump_notifications }))}/></PanelSectionRow>
        <PanelSectionRow><input placeholder="Journal folder override" defaultValue={state.settings.journal_path} onBlur={e => void action(() => updateSettings({ journal_path: e.target.value }))} style={inputStyle}/></PanelSectionRow>
        <PanelSectionRow><div style={{ overflowWrap: 'anywhere', fontSize: 11 }}>Journal: {state.journal_dir || 'Not detected'}</div></PanelSectionRow>
        <PanelSectionRow><ButtonItem layout="below" onClick={() => void action(retryDiscovery)}>Retry journal discovery</ButtonItem></PanelSectionRow>
        {route && !calculating && <PanelSectionRow><ButtonItem layout="below" onClick={() => void action(endRoute)}>Clear route</ButtonItem></PanelSectionRow>}
        <PanelSectionRow><ButtonItem layout="below" onClick={() => setAdvanced(v => !v)}>
          {advanced ? 'Hide advanced routing' : 'Advanced routing'}
        </ButtonItem></PanelSectionRow>
        {advanced && <>
          <PanelSectionRow><DropdownItem label="Algorithm" layout="below" rgOptions={algorithms} disabled={calculating}
            selectedOption={state.settings.algorithm} onChange={option => void action(() => updateSettings({ algorithm: option.data }))}/></PanelSectionRow>
          <PanelSectionRow><DropdownItem label="Fuel reserve" layout="below" rgOptions={reserves} disabled={calculating}
            description="Fuel kept aside when plotting." selectedOption={state.settings.fuel_reserve}
            onChange={option => void action(() => updateSettings({ fuel_reserve: option.data }))}/></PanelSectionRow>
        </>}
      </> : null}
    </>}
  </PanelSection>;
}

export default definePlugin(() => {
  const listener = addEventListener<[Arrival]>('jump_arrival', showArrival);
  return {
    name: 'Decky Neutron',
    titleView: <div className={staticClasses.Title}>Decky Neutron</div>,
    content: <Content />,
    icon: <FaSpaceShuttle />,
    onDismount: () => removeEventListener('jump_arrival', listener),
  };
});
