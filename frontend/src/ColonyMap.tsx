import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import { roomLabels } from './colony';
import type { Agent } from './colony';
import { drawOffice, officeBounds, officeRooms, project } from './isometricOffice';
import type { Point, Workstation } from './isometricOffice';
import { characterHalfWidth, characterState, drawCharacter, headHeight, placeCharacter, workstation } from './officeCharacters';

const point = { x: 0, y: 0 };
const roomTransitionMs = 240;
const reducedMotionQuery = '(prefers-reduced-motion: reduce)';
type Placement = {
  room: Agent['room']['value'];
  target: Point;
  position: Point;
  transition?: { from: Point; startedAt: number };
};
type Bounds = { left: number; top: number; right: number; bottom: number };
type HitTarget = { id: string; center: Point; bounds: Bounds };
const overlaps = (a: Bounds, b: Bounds) =>
  a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;

type Props = {
  agents: Record<string, Agent>;
  selected: string | undefined;
  select: (id: string) => void;
  stale: boolean;
  motion: boolean;
};

export function ColonyMap({ agents, selected, select, stale, motion }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const placements = useRef(new Map<string, Placement>());
  const previouslyAnimated = useRef(false);
  const hitTargets = useRef<HitTarget[]>([]);
  const [reducedMotion, setReducedMotion] = useState(() => matchMedia(reducedMotionQuery).matches);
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

  useLayoutEffect(() => {
    const preference = matchMedia(reducedMotionQuery);
    const update = () => setReducedMotion(preference.matches);
    update();
    preference.addEventListener('change', update);
    return () => preference.removeEventListener('change', update);
  }, []);

  const layout = useMemo(() => officeRooms.map(room => ({
    ...room,
    members: Object.entries(agents).filter(([, agent]) => agent.room.value === room.room),
  })), [agents]);

  // The margin reserves space for labels that stay legible at mobile widths.
  const scale = Math.max(0, Math.min((size.width - 24) / officeBounds.width,
    (size.height - 32) / officeBounds.height)) * zoom;
  const originX = (size.width - officeBounds.width * scale) / 2 - officeBounds.left * scale + pan.x;
  const originY = (size.height - officeBounds.height * scale) / 2 - officeBounds.top * scale + pan.y;

  useLayoutEffect(() => {
    const el = canvas.current!;
    const ctx = el.getContext('2d');
    if (!ctx || !scale) {
      hitTargets.current = [];
      return;
    }
    const dpr = Math.min(devicePixelRatio, 2);
    const width = Math.round(size.width * dpr);
    const height = Math.round(size.height * dpr);
    if (el.width !== width) el.width = width;
    if (el.height !== height) el.height = height;

    const now = performance.now();
    const motionEnabled = motion && !reducedMotion;
    // Returning from replay or reconnecting should snap to the current snapshot.
    const animate = motionEnabled && previouslyAnimated.current;
    previouslyAnimated.current = motionEnabled;
    const stations: Workstation[] = [];
    const next = new Map<string, Placement>();
    const characters = layout.flatMap(room => {
      if (!room.members.length && ['development', 'research', 'verification'].includes(room.room)) {
        stations.push(workstation(room, 1, 0, false));
      }
      return room.members.map(([id, agent], index) => {
        const state = characterState(agent, stale);
        const station = workstation(room, room.members.length, index, state.working);
        stations.push(station);
        const previous = placements.current.get(id);
        const sameRoom = previous?.room === room.room;
        const target = placeCharacter(station, state, sameRoom ? previous.target : undefined);
        const transition = animate && previous
          ? sameRoom ? previous.transition : { from: previous.position, startedAt: now }
          : undefined;
        const placement = { room: room.room, target, position: target, transition };
        next.set(id, placement);
        return { id, state, tone: room.tone, placement };
      });
    });
    placements.current = next;

    const screen = ({ x, y }: Point) => ({ x: originX + x * scale, y: originY + y * scale });
    const spriteSize = Math.max(0.64, scale);
    let frame = 0;

    function paint(time: number) {
      if (!ctx) return;
      let moving = false;
      const markers = characters.map(({ placement, state, ...character }) => {
        const travel = placement.transition;
        if (travel) {
          const progress = Math.min(1, (time - travel.startedAt) / roomTransitionMs);
          if (progress < 1) {
            moving = true;
            placement.position = {
              x: travel.from.x + (placement.target.x - travel.from.x) * progress,
              y: travel.from.y + (placement.target.y - travel.from.y) * progress,
            };
          } else {
            placement.transition = undefined;
            placement.position = placement.target;
          }
        }
        return {
          ...character, state, ...screen(placement.position),
          workingPose: state.working && !placement.transition,
        };
      }).sort((a, b) => a.y - b.y);

      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, width, height);
      ctx.setTransform(dpr * scale, 0, 0, dpr * scale, dpr * originX, dpr * originY);
      drawOffice(ctx, stations);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.font = '600 12px system-ui, sans-serif';

      const occupied: Bounds[] = [];
      function plaque(value: string, x: number, bottom: number, border: string, avoidOverlap = false) {
        if (!ctx || x < 0 || x > size.width || bottom < 0 || bottom > size.height) return;
        const width = Math.min(size.width - 4, avoidOverlap ? 138 : Infinity, Math.ceil(ctx.measureText(value).width) + 12);
        if (width <= 12) return;
        const clamp = (center: number) => Math.max(width / 2 + 2, Math.min(center, size.width - width / 2 - 2));
        let center = clamp(x);
        let y = Math.max(22, bottom);
        const bounds = (): Bounds => ({ left: center - width / 2 - 2, right: center + width / 2 + 2, top: y - 22, bottom: y + 2 });
        if (avoidOverlap && occupied.some(other => overlaps(other, bounds()))) {
          // Prefer a nearby label above the character, with a connector when displaced.
          search: for (let offset = 0; offset <= size.height; offset += 22) {
            for (const candidate of [x, x - width / 2, x + width / 2, x - width, x + width]) {
              center = clamp(candidate);
              y = bottom - offset;
              if (y >= 22 && occupied.every(other => !overlaps(other, bounds()))) break search;
              center = clamp(x);
              y = Math.max(22, bottom);
            }
          }
        }
        if (avoidOverlap && (Math.abs(center - x) > 4 || bottom - y > 4)) {
          ctx.beginPath();
          ctx.moveTo(center, y);
          ctx.lineTo(x, bottom);
          ctx.lineWidth = 1;
          ctx.strokeStyle = border;
          ctx.stroke();
        }
        occupied.push(bounds());
        ctx.beginPath();
        ctx.roundRect(center - width / 2, y - 20, width, 20, 4);
        ctx.fillStyle = '#151f2b';
        ctx.fill();
        ctx.lineWidth = 1;
        ctx.strokeStyle = border;
        ctx.stroke();
        ctx.fillStyle = '#e9f1fb';
        ctx.fillText(value, center, y - 9.5, width - 12);
      }

      for (const room of layout) {
        const anchor = screen(project(room.x + room.width, room.y + room.depth));
        plaque(roomLabels[room.room] + ' · ' + room.members.length, anchor.x, anchor.y + 10, room.tone);
      }

      for (const marker of markers) {
        drawCharacter(ctx, marker, spriteSize, marker.state, marker.workingPose, marker.tone, marker.id === selected);
      }

      const targets = markers.map(({ id, x, y, workingPose }) => {
        const top = y - (headHeight(workingPose) + 8) * spriteSize;
        const bottom = y + 4 * spriteSize;
        const center = { x, y: (top + bottom) / 2 };
        const halfWidth = Math.max(22, characterHalfWidth * spriteSize + 5);
        const halfHeight = Math.max(22, bottom - center.y + 5);
        occupied.push({
          left: x - characterHalfWidth * spriteSize, right: x + characterHalfWidth * spriteSize,
          top, bottom,
        });
        return { id, center, bounds: {
          left: x - halfWidth, right: x + halfWidth,
          top: center.y - halfHeight, bottom: center.y + halfHeight,
        } };
      });
      hitTargets.current = targets;

      const current = markers.find(marker => marker.id === selected);
      if (current) plaque(current.id + ' ／ ' + current.state.label, 0, 23, '#a6e2cc');
      for (const marker of [...markers].reverse()) {
        const { id, x, y, state, tone, workingPose } = marker;
        const letters = Array.from(id.replace(/^demo-/, ''));
        const shortId = letters.length > 9 ? letters.slice(0, 8).join('') + '…' : letters.join('');
        const bottom = y - (headHeight(workingPose) + 9) * spriteSize;
        plaque(shortId + ' ／ ' + state.label, x, bottom, id === selected ? '#a6e2cc' : state.mark ?? tone, true);
      }

      if (moving) frame = requestAnimationFrame(paint);
    }

    paint(now);
    return () => cancelAnimationFrame(frame);
  }, [layout, motion, originX, originY, reducedMotion, scale, selected, size, stale]);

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
          <option key={id} value={id}>{id} ／ {roomLabels[agent.room.value]} ／ {characterState(agent, stale).label}</option>)}
      </select></label>
      <div className="zoom-tools">
        <button type="button" onClick={() => changeZoom(-0.25)} disabled={zoom <= 0.75} aria-label="縮小">−</button>
        <button type="button" onClick={() => { setZoom(1); setPan(point); }} aria-label="表示位置と倍率をリセット">{Math.round(zoom * 100)}%</button>
        <button type="button" onClick={() => changeZoom(0.25)} disabled={zoom >= 3} aria-label="拡大">＋</button>
      </div>
    </div>
  </>;
}
