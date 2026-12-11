import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import { roomLabels } from './colony';
import type { Agent } from './colony';
import { drawOffice, officeBounds } from './isometricOffice';
import { officeRooms, project } from './officeLayout';
import type { Point } from './officeLayout';
import { characterBounds, characterState, characterTones, drawCharacter, placeCharacter } from './officeCharacters';

import { advanceTravelers, displayDestination, displayedPoint, transferPhase, updateTravelers } from './officeMovement';
import type { Destination, Traveler } from './officeMovement';
import { drawTransfer } from './officeTransfer';

const point = { x: 0, y: 0 };
const plaqueHeight = 22;
const plaquePadding = 12;
const plaqueInset = 2;
type Bounds = { left: number; top: number; right: number; bottom: number };
type HitTarget = { id: string; center: Point; bounds: Bounds };

type Props = {
  agents: Record<string, Agent>;
  selected: string | undefined;
  select: (id: string) => void;
  stale: boolean;
  organization?: string;
  revision: number;
  loading: boolean;
};

export function ColonyMap({ agents, selected, select, stale, organization, revision, loading }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const sceneryCache = useRef<HTMLCanvasElement>(null);
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const hitTargets = useRef<HitTarget[]>([]);
  const travelers = useRef(new Map<string, Traveler>());
  const appliedRevision = useRef(revision);
  const [motionDisabled, setMotionDisabled] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState(point);
  const [size, setSize] = useState({ width: 0, height: 0 });

  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setSize({
      width: entry.contentRect.width, height: entry.contentRect.height,
    }));
    observer.observe(canvas.current!);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const query = matchMedia('(prefers-reduced-motion: reduce)');
    const sync = () => setReducedMotion(query.matches);
    sync();
    query.addEventListener('change', sync);
    return () => query.removeEventListener('change', sync);
  }, []);

  const organizationState = organization?.toLowerCase();
  const paused = organizationState === 'paused';
  const frozen = paused || stale;
  const layout = useMemo(() => {
    const members = Object.entries(agents).map(([id, agent]) =>
      ({ id, ...displayDestination(agent, organizationState, stale) }));
    return officeRooms.map(room => ({
      ...room,
      members: members.filter(member => member.room === room.room),
    }));
  }, [agents, organizationState, stale]);
  const destinations = useMemo(() => new Map<string, Destination>(layout.flatMap(room =>
    room.members.map(({ id, stationary }, index) => [id, {
      room: room.room, stationary, point: placeCharacter(room, room.members.length, index),
    }]))), [layout]);

  const tones = useMemo(() => characterTones(agents), [agents]);

  // The margin reserves space for labels that stay legible at mobile widths.
  const scale = Math.max(0, Math.min((size.width - 24) / officeBounds.width,
    (size.height - 32) / officeBounds.height)) * zoom;
  const originX = (size.width - officeBounds.width * scale) / 2 - officeBounds.left * scale + pan.x;
  const originY = (size.height - officeBounds.height * scale) / 2 - officeBounds.top * scale + pan.y;
  const dpr = Math.min(devicePixelRatio, 2);
  const width = Math.round(size.width * dpr);
  const height = Math.round(size.height * dpr);
  const showMotion = !reducedMotion && !motionDisabled;

  useLayoutEffect(() => {
    if (!scale) return;
    const screen = ({ x, y }: Point) => ({ x: originX + x * scale, y: originY + y * scale });
    const background = document.createElement('canvas');
    background.width = width;
    background.height = height;
    const scenery = background.getContext('2d')!;
    scenery.setTransform(dpr * scale, 0, 0, dpr * scale, dpr * originX, dpr * originY);
    drawOffice(scenery);

    scenery.setTransform(dpr, 0, 0, dpr, 0, 0);
    scenery.textAlign = 'center';
    scenery.textBaseline = 'middle';
    scenery.font = '600 13px system-ui, sans-serif';
    for (const room of officeRooms) {
      const label = roomLabels[room.room];
      const labelWidth = Math.ceil(scenery.measureText(label).width) + plaquePadding;
      const anchor = screen(project(room.x + room.width - 8, room.y + room.depth - 8));
      if (anchor.x < 0 || anchor.x > size.width || anchor.y < 0 || anchor.y > size.height) continue;
      const center = Math.max(labelWidth / 2 + plaqueInset,
        Math.min(anchor.x, size.width - labelWidth / 2 - plaqueInset));
      const y = Math.max(plaqueInset, Math.min(anchor.y - plaqueHeight / 2, size.height - plaqueHeight - plaqueInset));
      scenery.beginPath();
      scenery.roundRect(center - labelWidth / 2, y, labelWidth, plaqueHeight, 4);
      scenery.fillStyle = '#151f2b';
      scenery.fill();
      scenery.fillStyle = '#e9f1fb';
      scenery.fillText(label, center, y + plaqueHeight / 2);
    }

    sceneryCache.current = background;
  }, [dpr, height, originX, originY, scale, size, width]);

  useLayoutEffect(() => {
    const el = canvas.current!;
    const ctx = el.getContext('2d');
    const background = sceneryCache.current;
    if (!ctx || !scale || !background) {
      hitTargets.current = [];
      return;
    }
    if (el.width !== width) el.width = width;
    if (el.height !== height) el.height = height;
    const spriteSize = Math.max(0.64, scale);

    const people = travelers.current;
    if (!loading) {
      const jumped = appliedRevision.current !== revision;
      appliedRevision.current = revision;
      updateTravelers(people, destinations, {
        immediate: jumped || (!frozen && !showMotion),
        paused: frozen,
      });
    }

    let frame = 0;
    let last = performance.now();
    const render = (now: number) => {
      const moving = !loading && !frozen && advanceTravelers(people, Math.max(0, now - last));
      last = now;
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, width, height);
      ctx.drawImage(background, 0, 0);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      const markers = loading ? [] : [...people].map(([id, traveler]) => {
        const { x, y } = displayedPoint(traveler);
        const projected = project(x, y);
        return { id, traveler, x: originX + projected.x * scale, y: originY + projected.y * scale };
      })
        .sort((a, b) => a.y - b.y);
      hitTargets.current = markers.map(({ id, traveler, x, y }) => {
        const state = characterState(agents[id], stale, organizationState);
        const inTransit = traveler.walk || traveler.transfer;
        const expression = inTransit && (state.expression === 'focused' || state.expression === 'sleeping')
          ? 'normal' : state.expression;
        const phase = transferPhase(traveler);
        const effort = showMotion ? Math.min(1, (traveler.step?.speed ?? 0) / 0.08) : 0;
        const visibility = phase === undefined ? 1 : 1 - phase;
        const anchor = { x, y };
        drawCharacter(ctx, anchor, spriteSize, expression, tones.get(id)!, id === selected,
          traveler.direction, traveler.stride, effort, showMotion ? visibility : 1);
        if (showMotion && phase !== undefined) drawTransfer(ctx, anchor, spriteSize, phase);
        const { left, right, top, bottom } = characterBounds;
        const center = { x, y: y + (top + bottom) / 2 * spriteSize };
        const halfWidth = Math.max(22, (right - left) / 2 * spriteSize + 5);
        const halfHeight = Math.max(22, (bottom - top) / 2 * spriteSize + 5);
        return { id, center, bounds: {
          left: x - halfWidth, right: x + halfWidth,
          top: center.y - halfHeight, bottom: center.y + halfHeight,
        } };
      });
      if (moving) frame = requestAnimationFrame(render);
    };
    render(last);
    return () => cancelAnimationFrame(frame);
  }, [agents, destinations, dpr, frozen, height, loading, organizationState,
    originX, originY, revision, scale, selected, showMotion, stale, tones, width]);

  function release(event: PointerEvent<HTMLCanvasElement>) {
    if (drag.current && !drag.current.moved) {
      const rect = event.currentTarget.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      let distance = Infinity;
      let hit: string | undefined;
      for (const { id, center, bounds } of hitTargets.current) {
        if (x < bounds.left || x > bounds.right || y < bounds.top || y > bounds.bottom) continue;
        const candidate = Math.hypot(x - center.x, y - center.y);
        if (candidate <= distance) {
          distance = candidate;
          hit = id;
        }
      }
      if (hit !== undefined) select(hit);
    }
    drag.current = null;
  }

  function changeZoom(delta: number) {
    setZoom(value => Math.max(0.75, Math.min(3, value + delta)));
  }

  return <>
    <div className="map-viewport">
      <canvas
        ref={canvas}
        role="img"
        aria-label={layout.map(room => roomLabels[room.room] + ' ' + room.members.length + '個体').join('、')}
        className="map-canvas"
        onPointerDown={event => {
          if (event.button !== 0 || !event.isPrimary) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          drag.current = { x: event.clientX, y: event.clientY, moved: false };
        }}
        onPointerMove={event => {
          const start = drag.current;
          if (!start || !event.isPrimary) return;
          const dx = event.clientX - start.x;
          const dy = event.clientY - start.y;
          if (!start.moved && Math.hypot(dx, dy) < 4) return;
          drag.current = { x: event.clientX, y: event.clientY, moved: true };
          setPan(previous => ({ x: previous.x + dx, y: previous.y + dy }));
        }}
        onPointerUp={event => { if (event.isPrimary) release(event); }}
        onLostPointerCapture={event => { if (event.isPrimary) drag.current = null; }}
      />
    </div>
    <div className="map-tools">
      <label>個体を選択 <select value={selected ?? ''} onChange={event => select(event.target.value)}>
        <option value="">選択してください</option>
        {Object.entries(agents).map(([id, agent]) =>
          <option key={id} value={id}>{id} ／ {roomLabels[destinations.get(id)!.room]} ／ {characterState(agent, stale, organizationState).label}</option>)}
      </select></label>
      <button type="button" aria-pressed={motionDisabled || reducedMotion} disabled={reducedMotion}
        onClick={() => setMotionDisabled(value => !value)}>アニメーションを無効化</button>
      <div className="zoom-tools">
        <button type="button" onClick={() => changeZoom(-0.25)} disabled={zoom <= 0.75} aria-label="縮小">−</button>
        <button type="button" onClick={() => { setZoom(1); setPan(point); }} aria-label="表示位置と倍率をリセット">{Math.round(zoom * 100)}%</button>
        <button type="button" onClick={() => changeZoom(0.25)} disabled={zoom >= 3} aria-label="拡大">＋</button>
      </div>
    </div>
  </>;
}
