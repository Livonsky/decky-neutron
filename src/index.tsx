import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ButtonItem, DialogButton, Dropdown, DropdownItem, ToggleField, Focusable, PanelSection, PanelSectionRow, staticClasses, TextField } from '@decky/ui';
import { addEventListener, removeEventListener, toaster, callable, definePlugin } from '@decky/api';
import { FaSpaceShuttle } from 'react-icons/fa';

type Jump = { name: string; distance?: number; boosted?: boolean | null; must_refuel?: boolean; must_inject?: boolean; id64?: number };
type State = {
  current_system: { name: string; timestamp?: string } | null; ship: { ship: string; jump_range: number; current_fuel?: number; tank_size?: number } | null; ship_error: string;
  route_revision: string; journal_dir: string; journal_error: string; settings: Record<string, any>; route: { destination: string; jumps: Jump[] } | null;
  route_status: string; route_error: string; route_stale: boolean; deviation: boolean; waypoint_index: number;
  refuel_at: string | null; copied: boolean; clipboard_error: string;
  next_jump: Jump | null; remaining: number | null; clipboard_message: string; clipboard_request: { id: number; text: string; automatic: boolean } | null;
};

const getState = callable<[revision: string], Omit<State, 'route'> & { route?: State['route'] }>('get_state');
const updateSettings = callable<[patch: Record<string, any>], any>('update_settings');
const calculateRoute = callable<[destination: string], any>('calculate_route');
const cancelRoute = callable<[], any>('cancel_route');
const copyWaypoint = callable<[], any>('copy_waypoint');
const claimClipboard = callable<[id: number], string | null>('claim_clipboard');
const reportClipboard = callable<[requestId: number, ok: boolean, message?: string], any>('report_clipboard_result');
const selectWaypoint = callable<[index: number], any>('select_waypoint');
const retryDiscovery = callable<[], State>('retry_journal_discovery');

async function writeClipboard(text: string, stillCurrent: () => boolean): Promise<boolean> {
  if (typeof text !== 'string' || !text.trim() || Array.from(text).length > 128 || /[\p{C}\p{Zl}\p{Zp}]/u.test(text)) return false;
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch { /* Try the legacy Chromium copy command below. */ }
  if (!stillCurrent()) return false;
  const previousFocus = document.activeElement;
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
  if (previousFocus instanceof HTMLElement && previousFocus.isConnected) previousFocus.focus({ preventScroll: true });
  return copied;
}

const algorithms = ['Beam', 'Fuel', 'Fuel Jumps', 'Guided', 'Optimistic', 'Pessimistic']
  .map(label => ({ label, data: label.toLowerCase().replace(' ', '_') }));
const reserves = [0, 0.5, 1, 2, 4, 8].map(data => ({ label: data + ' t', data }));
const suggestSystems = callable<[query: string], string[]>('suggest_systems');
const endRoute = callable<[], State>('end_route');
type Field = 'origin' | 'destination';
type Search = { field: Field; text: string; previous: string };

function useSuggestions(search: Search | null) {
  const [result, setResult] = useState<{ query: Search; names: string[] }>();
  useEffect(() => {
    if (!search) return;
    const query = search.text.trim();
    if (query.length < 3 || query.length > 128) return;
    let active = true;
    const timer = window.setTimeout(async () => {
      let names: string[] = [];
      try {
        names = await suggestSystems(query);
      } catch {
        // Keep manual entry available if Spansh is unreachable.
      }
      if (active) setResult({ query: search, names });
    }, 350);
    return () => { active = false; window.clearTimeout(timer); };
  }, [search]);
  if (!search || search.text.trim().length < 3 || search.text.trim().length > 128) return [];
  if (result?.query !== search) return null;
  const exact = result.names.some(name => name.toLowerCase() === search.text.trim().toLowerCase());
  return exact ? [] : result.names;
}

const compactButton: React.CSSProperties = {
  width: 'auto', minWidth: 0, minHeight: 38, padding: '0 10px', flexShrink: 0, boxSizing: 'border-box',
  fontSize: 12, fontWeight: 600, whiteSpace: 'nowrap', borderRadius: 5,
};

function Suggestions({ names, select, dismiss, list, focusInput }: {
  names: string[]; select: (name: string) => void; dismiss: () => void;
  list: React.RefObject<HTMLDivElement | null>; focusInput: () => void;
}) {
  return <PanelSectionRow>
    <div ref={list} role="listbox" aria-label="System suggestions" style={{ width: '100%', minWidth: 0, marginBottom: 5 }}>
      {names.map((name, index) => (
        <Focusable key={name} role="option" tabIndex={-1} onActivate={() => select(name)} onClick={() => select(name)}
          onOKActionDescription="Select" onCancelActionDescription="Dismiss"
          onCancel={e => { e.stopPropagation(); dismiss(); }}
          onKeyDown={e => {
            if (!['ArrowDown', 'ArrowUp', 'Enter', 'Escape'].includes(e.key)) return;
            e.preventDefault();
            e.stopPropagation();
            if (e.key === 'Escape') dismiss();
            else if (e.key === 'Enter') select(name);
            else if (e.key === 'ArrowUp' && index === 0) focusInput();
            else list.current?.querySelectorAll<HTMLElement>('[role="option"]')[index + (e.key === 'ArrowDown' ? 1 : -1)]?.focus();
          }}
          style={{ padding: '7px 9px', fontSize: 12, background: 'rgba(102,192,244,.09)', borderBottom: '1px solid rgba(255,255,255,.1)', overflowWrap: 'anywhere', cursor: 'pointer' }}>
          <span style={{ color: '#84d4ff', marginRight: 6 }}>›</span>{name}
        </Focusable>
      ))}
    </div>
  </PanelSectionRow>;
}

type Arrival = { next: string | null; arrived: string; completed: number; total: number; refuel: boolean };

function showArrival({ next, arrived, completed, total, refuel }: Arrival) {
  const title = !next ? 'Route complete' : refuel ? 'Refuel here' : 'Next waypoint';
  toaster.toast({
    title: <span style={{ color: '#ff9c35', fontWeight: 700, letterSpacing: '0.07em', fontSize: 12 }}>
      {title.toUpperCase()} · {completed}/{total}
    </span>,
    icon: <FaSpaceShuttle color="#ff9c35" />,
    body: <span style={{ color: '#ffe0ad', fontWeight: 600, overflowWrap: 'anywhere' }}>{refuel ? arrived : next ?? arrived}</span>,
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
  const [journal, setJournal] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const lastReply = useRef(0);
  const busy = useRef(false);
  const copying = useRef(false);
  const [submitting, setSubmitting] = useState(false);
  const [actionError, setActionError] = useState('');
  const lastClipboardRequest = useRef(0);
  const snapshot = useRef<State | null>(null);
  const refreshId = useRef(0);
  const appliedId = useRef(0);
  const mounted = useRef(false);
  const autoCopyBlocked = useRef(false);
  const pendingPoll = useRef(0);
  const refresh = useCallback(async () => {
    const id = ++refreshId.current;
    const cached = snapshot.current;
    try {
      const reply = await getState(cached?.route_revision ?? '');
      if (!mounted.current || id <= appliedId.current) return;
      appliedId.current = id;
      lastReply.current = Date.now();
      setOffline(false);
      const next: State = { ...reply, route: reply.route === undefined ? cached?.route ?? null : reply.route };
      snapshot.current = next;
      setState(next);
      const request = next.clipboard_request;
      if (request && request.id > lastClipboardRequest.current) {
        lastClipboardRequest.current = request.id;
        const text = await claimClipboard(request.id);
        if (!text || !mounted.current) return;
        const stillCurrent = () => {
          const current = snapshot.current;
          return mounted.current && current?.clipboard_request?.id === request.id
            && text === current.next_jump?.name && Date.now() - lastReply.current < 5400
            && (!request.automatic || (current.settings.auto_copy === true && !autoCopyBlocked.current));
        };
        const ok = stillCurrent() && await writeClipboard(text, stillCurrent);
        const reportId = ++refreshId.current;
        const confirmed: State = await reportClipboard(request.id, !!ok);
        if (mounted.current && reportId > appliedId.current && snapshot.current?.clipboard_request?.id === request.id) {
          appliedId.current = reportId;
          snapshot.current = confirmed;
          setState(confirmed);
        }
      }
    } catch {
      // The watchdog also handles requests that never resolve.
      if (mounted.current && id > appliedId.current && Date.now() - lastReply.current > 5400 && lastReply.current) {
        setOffline(true);
      }
    }
  }, []);
  useEffect(() => {
    mounted.current = true;
    const started = Date.now();
    void refresh();
    const id = window.setInterval(() => {
      if (Date.now() - (lastReply.current || started) >= 5400) setOffline(true);
      if (pendingPoll.current && Date.now() - pendingPoll.current < 8000) return;
      const start = Date.now();
      pendingPoll.current = start;
      void refresh().finally(() => { if (pendingPoll.current === start) pendingPoll.current = 0; });
    }, 1800);
    return () => {
      mounted.current = false;
      appliedId.current = refreshId.current;
      window.clearInterval(id);
    };
  }, [refresh]);
  const action = async (fn: () => Promise<any>) => {
    setActionError('');
    try {
      await fn();
      await refresh();
    } catch {
      setActionError('Could not reach Decky Neutron. Try again.');
    }
  };
  const copyNextWaypoint = async () => {
    if (offline || copying.current) return;
    copying.current = true;
    try { await action(copyWaypoint); } finally { copying.current = false; }
  };
  const route = state?.route;
  const calculating = submitting || ['validating', 'submitting', 'queued', 'calculating'].includes(state?.route_status ?? '');
  const waypointOptions = React.useMemo(() => route?.jumps.map((jump, index) => ({
    data: index, label: <span style={{ overflowWrap: 'anywhere', whiteSpace: 'normal', fontSize: 12 }}>{index + 1}. {jump.name}</span>,
  })) ?? [], [route]);
  const totalJumps = route?.jumps.length ?? 0;
  const passedJumps = Math.min(state?.waypoint_index ?? 0, totalJumps);
  const progress = totalJumps ? passedJumps / totalJumps : 0;
  const card: React.CSSProperties = { width: '100%', minWidth: 0, overflowWrap: 'anywhere', boxSizing: 'border-box', padding: '9px 11px', borderRadius: 8, background: 'rgba(255,255,255,0.055)', border: '1px solid rgba(255,255,255,0.08)' };
  const eyebrow: React.CSSProperties = { fontSize: 11, letterSpacing: '0.04em', textTransform: 'uppercase', opacity: 0.85 };
  const originSave = useRef(Promise.resolve(true));
  const fields = useRef<Partial<Record<Field, HTMLInputElement>>>({});
  const list = useRef<HTMLDivElement>(null);
  const names = useSuggestions(search);
  const saveOrigin = (name: string) => {
    originSave.current = originSave.current.then(async () => {
      try {
        if (snapshot.current?.settings.manual_origin === name) return true;
        const reply = await updateSettings({ manual_origin: name });
        if (!reply.ok) throw new Error('Origin rejected');
        await refresh();
        setActionError('');
        return true;
      } catch {
        setActionError('Could not save the origin. Try again.');
        return false;
      }
    });
    return originSave.current;
  };
  const calculate = async () => {
    if (offline || busy.current || calculating || !destination.trim()) return;
    busy.current = true;
    setSubmitting(true);
    setSearch(null);
    try {
      if (state && !state.settings.auto_origin && origin != null) {
        if (!origin.trim()) { setActionError('Enter an origin system.'); return; }
        if (!await saveOrigin(origin.trim())) return;
      }
      await action(() => calculateRoute(destination.trim()));
    } finally {
      busy.current = false;
      setSubmitting(false);
    }
  };
  const edit = (field: Field, input: HTMLInputElement) => {
    if (input.isConnected) fields.current[field] = input;
    const text = input.value;
    const previous = search?.field === field ? search.previous :
      field === 'origin' ? state?.settings.manual_origin ?? '' : destination;
    if (field === 'origin') setOrigin(text);
    else setDestination(text);
    setSearch({ field, text, previous });
  };
  const finishSearch = (name?: string) => {
    if (!search) return;
    const { field, previous } = search;
    if (field === 'origin') {
      setOrigin(name ?? previous);
      if (name) void saveOrigin(name);
    } else {
      setDestination(name ?? previous);
    }
    setSearch(null);
    const input = fields.current[field];
    window.requestAnimationFrame(() => { if (input?.isConnected) input.focus(); });
  };
  const fieldKeys = (field: Field, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.nativeEvent.isComposing || !['Enter', 'Escape', 'ArrowDown'].includes(e.key)) return;
    const editing = search?.field === field;
    if (e.key === 'Escape' && !editing) return;
    if (e.key === 'ArrowDown' && !(editing && names?.length)) return;
    e.preventDefault();
    e.stopPropagation();
    if (e.key === 'Escape') { finishSearch(); return; }
    if (editing && names === null) return;
    if (editing && names?.length) {
      list.current?.querySelector<HTMLElement>('[role="option"]')?.focus();
      return;
    }
    if (field === 'origin') {
      if (editing && search.text.trim()) finishSearch(search.text.trim());
    } else void calculate();
  };
  const suggestions = search && names?.length ? <Suggestions names={names} list={list}
    focusInput={() => fields.current[search.field]?.focus()}
    select={name => finishSearch(name)} dismiss={() => finishSearch()}/> : null;
  const currentSystem = <span style={{ minWidth: 0, fontSize: 12, fontWeight: 500, textAlign: 'right', overflowWrap: 'anywhere' }}>
    {state?.current_system?.name ?? 'Waiting for location…'}
  </span>;
  const originRow = state && !state.settings.auto_origin && <div style={{ display: 'flex', alignItems: 'center', gap: 8, justifyContent: 'space-between', minWidth: 0 }}>
    <span style={eyebrow}>Origin</span>
    <div style={{ minWidth: 0, width: '65%' }}>
      <TextField aria-label="Origin system" placeholder="Set origin system" value={origin ?? state.settings.manual_origin}
        onChange={e => edit('origin', e.target)}
        onFocus={e => { fields.current.origin = e.currentTarget; setSearch(prev => prev?.field === 'destination' ? null : prev); }}
        onKeyDown={e => fieldKeys('origin', e)}
        style={{ width: '100%', boxSizing: 'border-box', fontSize: 12 }} />
    </div>
  </div>;
  return <PanelSection>
    {offline && <PanelSectionRow>
      <div role="status" style={{ ...card, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
        <div style={{ fontSize: 12, color: '#ffb366' }}>Connection lost
          {lastReply.current > 0 && <div>Last update {new Date(lastReply.current).toLocaleTimeString()}</div>}
        </div>
        <DialogButton style={compactButton} onClick={() => void refresh()}>Retry</DialogButton>
      </div>
    </PanelSectionRow>}
    {!state ? !offline && <PanelSectionRow><div>Connecting to journal monitor…</div></PanelSectionRow> : <>
      {route ? <PanelSectionRow><div style={{ ...card, padding: '8px 10px', marginBottom: 5 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 11, marginBottom: 6 }}>
          <span>Jumps completed <b>{passedJumps}</b> / {totalJumps}</span>
          <span style={{ opacity: 0.76 }}>Remaining <b>{state.remaining ?? 0}</b></span>
        </div>
        <div role="progressbar" aria-label="Route progress" aria-valuemin={0} aria-valuemax={totalJumps} aria-valuenow={passedJumps} style={{ height: 6, width: '100%', borderRadius: 99, overflow: 'hidden', background: 'rgba(255,255,255,0.12)' }}>
          <div style={{ width: `${progress * 100}%`, height: '100%', borderRadius: 99, background: 'linear-gradient(90deg, #66c0f4, #70e1b5)', transition: 'width 300ms ease' }}/>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, borderTop: '1px solid rgba(255,255,255,0.08)', marginTop: 6, paddingTop: 5 }}>
          <span style={{ ...eyebrow, flexShrink: 0 }}>Current system</span>
          {currentSystem}
        </div>
        {state.refuel_at && <div role="status" style={{ color: '#ffb366', fontSize: 12, fontWeight: 600, marginTop: 4, overflowWrap: 'anywhere' }}>
          Refuel at {state.refuel_at}
        </div>}
        {originRow}
      </div></PanelSectionRow> : null}
      {route && search?.field === 'origin' && suggestions}
      {route ? <>
        {state.next_jump ? <>
        <PanelSectionRow><Focusable onActivate={() => void copyNextWaypoint()} onClick={() => void copyNextWaypoint()}
          onOKActionDescription={offline ? undefined : 'Copy waypoint'} aria-disabled={offline}
          style={{ width: '100%', minWidth: 0, marginBottom: 5, opacity: offline ? 0.5 : 1 }}>
          <div role="button" aria-label={`Copy waypoint ${state.next_jump.name}`} style={{ ...card, borderLeft: '3px solid #66c0f4', cursor: 'pointer' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
              <span style={{ ...eyebrow, minWidth: 0 }}>Next waypoint · {state.waypoint_index + 1} of {route.jumps.length}</span>
              <span role="status" style={{ fontSize: 12, fontWeight: 600, color: state.copied ? '#70e1b5' : '#9ad9ff', whiteSpace: 'nowrap' }}>
                {offline ? 'Offline' : state.copied ? 'Copied' : 'Copy'}
              </span>
            </div>
            <div style={{ fontSize: 16, fontWeight: 600, marginTop: 3, overflowWrap: 'anywhere' }}>{state.next_jump.name}</div>
            <div style={{ fontSize: 12, opacity: 0.9, marginTop: 3 }}>{typeof state.next_jump.distance === 'number' && Number.isFinite(state.next_jump.distance) ? `${state.next_jump.distance.toFixed(2)} ly · ` : ''}{state.next_jump.boosted === true ? 'Neutron boost' : state.next_jump.boosted === false ? 'Standard jump' : 'Jump'}{state.next_jump.must_refuel ? ' · Refuel on arrival' : ''}{state.next_jump.must_inject ? ' · FSD injection required' : ''}</div>
          </div>
        </Focusable></PanelSectionRow>
        </> : <PanelSectionRow><div style={{ overflowWrap: 'anywhere' }}>Route complete — {route.destination}</div></PanelSectionRow>}
      </> : null}
      {!route && <PanelSectionRow><div style={card}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
          <span style={{ ...eyebrow, flexShrink: 0 }}>Current system</span>{currentSystem}
        </div>
        {originRow}
      </div></PanelSectionRow>}
      {!route && search?.field === 'origin' && suggestions}
      <PanelSectionRow><div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, width: '100%', boxSizing: 'border-box', padding: '0 2px 2px' }}>
        <div style={{ minWidth: 0 }}><div style={eyebrow}>Ship</div><div style={{ marginTop: 3, fontWeight: 500, overflowWrap: 'anywhere' }}>{state.ship?.ship ?? 'Unknown'}</div></div>
        {typeof state.ship?.jump_range === 'number' && state.ship.jump_range > 0 ? <div style={{ textAlign: 'right', flexShrink: 0 }}><div style={eyebrow}>Max range</div><div style={{ marginTop: 3, fontWeight: 500 }}>{state.ship.jump_range.toFixed(2)} ly</div></div> : null}
      </div></PanelSectionRow>
      {state.ship_error ? <PanelSectionRow><div style={{ color: '#ffb366', overflowWrap: 'anywhere' }}>{state.ship_error}</div></PanelSectionRow> : null}
      {typeof state.ship?.current_fuel === 'number' ? <PanelSectionRow><div style={{ fontSize: 12, opacity: 0.9 }}>Fuel {state.ship.current_fuel.toFixed(1)} / {typeof state.ship.tank_size === 'number' ? state.ship.tank_size.toFixed(1) : '—'} t</div></PanelSectionRow> : null}
      {state.journal_error ? <PanelSectionRow><div style={{ color: '#ffb366', overflowWrap: 'anywhere' }}>{state.journal_error}</div></PanelSectionRow> : null}
      {state.deviation ? <PanelSectionRow><div style={{ color: '#ffb366', overflowWrap: 'anywhere' }}>Route deviation detected. Expected waypoint is unchanged.</div></PanelSectionRow> : null}
      {state.route_stale ? <PanelSectionRow><div style={{ color: '#ffb366', overflowWrap: 'anywhere' }}>Ship configuration changed. Recalculate this route.</div></PanelSectionRow> : null}
      <PanelSectionRow><div style={{ display: 'flex', alignItems: 'center', gap: 7, width: '100%' }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <TextField aria-label="Destination system" placeholder="Destination system" value={destination}
            onChange={e => edit('destination', e.target)}
            onFocus={e => { fields.current.destination = e.currentTarget; setSearch(prev => prev?.field === 'origin' ? null : prev); }}
            onKeyDown={e => fieldKeys('destination', e)}
            style={{ width: '100%', maxWidth: '100%', boxSizing: 'border-box' }} bShowClearAction/>
        </div>
        <DialogButton disabled={offline || calculating || !destination.trim()} onClick={() => void calculate()}
          style={compactButton}>{calculating ? 'Working…' : 'Calculate'}</DialogButton>
      </div></PanelSectionRow>
      {search?.field === 'destination' && suggestions}
      {calculating ? <PanelSectionRow><ButtonItem layout="below" onClick={() => void action(cancelRoute)}>Cancel calculation</ButtonItem></PanelSectionRow> : null}
      {actionError && <PanelSectionRow><div style={{ color: '#ff8080', overflowWrap: 'anywhere' }}>{actionError}</div></PanelSectionRow>}
      {state.route_error ? <PanelSectionRow><div style={{ color: '#ff8080', overflowWrap: 'anywhere' }}>{state.route_error}</div></PanelSectionRow> : null}
      {route && state.next_jump && <PanelSectionRow>
        <div style={{ width: '100%', minWidth: 0, maxWidth: '100%' }}>
          <Dropdown menuLabel="Select route waypoint" selectedOption={state.waypoint_index} rgOptions={waypointOptions}
            disabled={offline} onChange={option => void action(() => selectWaypoint(option.data))}
            renderButtonValue={() => <div style={{ maxWidth: '100%', whiteSpace: 'normal', overflowWrap: 'anywhere', fontSize: 12 }}>
              Waypoints · {state.waypoint_index + 1} / {totalJumps}
            </div>}/>
        </div>
      </PanelSectionRow>}
      {state.clipboard_error && <PanelSectionRow><div style={{ fontSize: 12, color: '#ffb366', overflowWrap: 'anywhere' }}>{state.clipboard_error}</div></PanelSectionRow>}
      <PanelSectionRow><ButtonItem layout="below" onClick={() => { setSearch(null); setAdvanced(false); setSettingsOpen(v => !v); }}>{settingsOpen ? 'Hide Settings' : 'Settings & Diagnostics'}</ButtonItem></PanelSectionRow>
      {settingsOpen ? <>
        <PanelSectionRow><ToggleField label="Detect origin automatically" checked={!!state.settings.auto_origin}
          onChange={auto_origin => {
            setSearch(null);
            setOrigin(null);
            void action(() => updateSettings({ auto_origin }));
          }}/></PanelSectionRow>
        <PanelSectionRow><ToggleField label="Copy next waypoint automatically" checked={!!state.settings.auto_copy}
          onChange={auto_copy => {
            autoCopyBlocked.current = !auto_copy;
            void action(async () => {
              try { await updateSettings({ auto_copy }); }
              finally { autoCopyBlocked.current = false; }
            });
          }}/></PanelSectionRow>
        <PanelSectionRow><ToggleField label="Jump notifications" checked={!!state.settings.jump_notifications}
          onChange={jump_notifications => void action(() => updateSettings({ jump_notifications }))}/></PanelSectionRow>
        <PanelSectionRow><TextField aria-label="Journal folder override" placeholder="Journal folder override"
          value={journal ?? state.settings.journal_path} onChange={e => setJournal(e.target.value)}
          onBlur={e => {
            const journal_path = e.currentTarget.value.trim();
            if (journal_path !== state.settings.journal_path) void action(() => updateSettings({ journal_path }));
          }} style={{ width: '100%', minWidth: 0, boxSizing: 'border-box', fontSize: 12 }}/></PanelSectionRow>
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
