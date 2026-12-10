import { useLayoutEffect, useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import { roomLabels, statusLabel } from './colony';
import type { Agent } from './colony';
import { drawOffice, officeBounds, officeRooms, project } from './isometricOffice';

const point = { x: 0, y: 0 };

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

  const layout = officeRooms.map(room => ({
    ...room,
    members: Object.entries(agents).filter(([, agent]) => agent.room.value === room.room),
  }));
  const tokens = layout.flatMap(room => {
    if (!room.members.length) return [];
    const columns = Math.min(room.members.length, room.room === 'lounge' ? 8 : 3);
    const rows = Math.ceil(room.members.length / columns);
    return room.members.map(([id, agent], index) => {
      const column = index % columns;
      const row = Math.floor(index / columns);
      return {
        id, agent, tone: room.tone,
        ...project(room.x + room.width * (column + 1) / (columns + 1),
          room.y + 58 + 36 * (row + 1) / (rows + 1)),
      };
    });
  }).sort((a, b) => a.y - b.y);
  // The margin reserves space for labels that stay legible at mobile widths.
  const scale = Math.max(0, Math.min((size.width - 24) / officeBounds.width,
    (size.height - 32) / officeBounds.height)) * zoom;
  const origin = {
    x: (size.width - officeBounds.width * scale) / 2 - officeBounds.left * scale + pan.x,
    y: (size.height - officeBounds.height * scale) / 2 - officeBounds.top * scale + pan.y,
  };
  const markers = tokens.map(token => ({
    ...token,
    x: origin.x + token.x * scale,
    y: origin.y + token.y * scale,
  }));

  useLayoutEffect(() => {
    const el = canvas.current!;
    const ctx = el.getContext('2d');
    if (!ctx || !scale) return;
    const dpr = Math.min(devicePixelRatio, 2);
    el.width = Math.round(size.width * dpr);
    el.height = Math.round(size.height * dpr);
    ctx.setTransform(dpr * scale, 0, 0, dpr * scale, dpr * origin.x, dpr * origin.y);
    drawOffice(ctx);

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';

    for (const { id, x, y, tone } of markers) {
      ctx.beginPath();
      ctx.arc(x, y, selected === id ? 8 : 7, 0, 2 * Math.PI);
      ctx.fillStyle = stale ? '#aab8ca' : tone;
      ctx.fill();
      ctx.lineWidth = selected === id ? 2.5 : 1.5;
      ctx.strokeStyle = selected === id ? '#101923' : '#475669';
      ctx.stroke();
      ctx.fillStyle = '#101923';
      ctx.font = '700 10px system-ui, sans-serif';
      ctx.fillText(Array.from(id.replace(/^demo-/, ''))[0]?.toUpperCase() ?? '?', x, y + 0.5, 10);
    }

    const plaque = (value: string, x: number, y: number, maxWidth: number, border: string) => {
      ctx.font = '600 12px system-ui, sans-serif';
      const width = Math.min(maxWidth, Math.ceil(ctx.measureText(value).width) + 12);
      const center = Math.max(width / 2 + 2, Math.min(x, size.width - width / 2 - 2));
      if (x < 0 || x > size.width || y < 0 || y > size.height) return;
      ctx.beginPath();
      ctx.roundRect(center - width / 2, y - 10, width, 20, 4);
      ctx.fillStyle = '#151f2b';
      ctx.fill();
      ctx.lineWidth = 1;
      ctx.strokeStyle = border;
      ctx.stroke();
      ctx.fillStyle = '#e9f1fb';
      ctx.fillText(value, center, y + 0.5, width - 12);
    };

    for (const room of layout) {
      const anchor = project(room.x + room.width, room.y + room.depth);
      plaque(roomLabels[room.room] + ' · ' + room.members.length,
        origin.x + anchor.x * scale, origin.y + anchor.y * scale, size.width - 4, room.tone);
    }

    const current = markers.find(marker => marker.id === selected);
    if (current) {
      const status = stale ? '状態未確認' : statusLabel(current.agent.status?.value);
      const value = current.id + ' ／ ' + status;
      plaque(value, 0, 13, size.width - 4, '#a6e2cc');
    }
  }, [layout, markers, origin, scale, size, selected, stale]);

  function release(event: PointerEvent<HTMLCanvasElement>) {
    if (drag.current && !drag.current.moved && scale) {
      const rect = event.currentTarget.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      // Where targets overlap, choose the closest marker to the tap.
      let distance = Infinity;
      let hit: string | undefined;
      for (const marker of markers) {
        const dx = x - marker.x;
        const dy = y - marker.y;
        const candidate = Math.hypot(dx, dy);
        if (Math.abs(dx) <= 22 && Math.abs(dy) <= 22 && candidate <= distance) {
          distance = candidate;
          hit = marker.id;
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
        className={motion ? 'map-canvas motion' : 'map-canvas'}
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
          <option key={id} value={id}>{id} ／ {roomLabels[agent.room.value]} ／ {stale ? '状態未確認' : statusLabel(agent.status?.value)}</option>)}
      </select></label>
      <div className="zoom-tools">
        <button type="button" onClick={() => changeZoom(-0.25)} disabled={zoom <= 0.75} aria-label="縮小">−</button>
        <button type="button" onClick={() => { setZoom(1); setPan(point); }} aria-label="表示位置と倍率をリセット">{Math.round(zoom * 100)}%</button>
        <button type="button" onClick={() => changeZoom(0.25)} disabled={zoom >= 3} aria-label="拡大">＋</button>
      </div>
    </div>
  </>;
}
