import { useLayoutEffect, useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import { roomLabels, statusLabel } from './colony';
import type { Agent, Room } from './colony';

const rooms: Room[] = ['meeting', 'development', 'research', 'experiment', 'library', 'verification', 'lounge'];
const tones = ['#b6adef', '#82dbbe', '#9cc7ed', '#f0b68c', '#d8a6ca', '#ebd08b', '#aab8ca'];
const width = 840;
const roomHeight = 112;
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

  let top = 16;
  const layout = rooms.map((room, index) => {
    const members = Object.entries(agents).filter(([, agent]) => agent.room.value === room);
    const columns = room === 'lounge' ? 4 : 2;
    const box = {
      room, members, columns, x: index % 2 ? 428 : 16, y: top,
      w: room === 'lounge' ? 808 : 396,
      h: Math.max(roomHeight, 52 + Math.ceil(members.length / columns) * 49),
      tone: tones[index],
    };
    if (index % 2 || room === 'lounge') {
      const previousCount = Object.values(agents).filter(agent => agent.room.value === rooms[index - 1]).length;
      top += (room === 'lounge' ? box.h : Math.max(box.h, 52 + Math.ceil(previousCount / 2) * 49)) + 16;
    }
    return box;
  });
  const tokens = layout.flatMap(box => box.members.map(([id, agent], index) => ({
    id, agent, tone: box.tone,
    x: box.x + 12 + (index % box.columns) * 190,
    y: box.y + 47 + Math.floor(index / box.columns) * 49,
  })));
  const scale = Math.min(size.width / width, size.height / top) * zoom;
  const origin = {
    x: (size.width - width * scale) / 2 + pan.x,
    y: (size.height - top * scale) / 2 + pan.y,
  };

  useLayoutEffect(() => {
    const el = canvas.current!;
    const ctx = el.getContext('2d');
    if (!ctx || !scale) return;
    const dpr = Math.min(devicePixelRatio, 2);
    el.width = Math.round(size.width * dpr);
    el.height = Math.round(size.height * dpr);
    ctx.setTransform(dpr * scale, 0, 0, dpr * scale, dpr * origin.x, dpr * origin.y);

    const label = (value: string, x: number, y: number, color: string, font: string, max?: number) => {
      ctx.font = font + ' system-ui, sans-serif';
      ctx.fillStyle = color;
      if (max && ctx.measureText(value).width > max) {
        const characters = Array.from(value);
        while (characters.length && ctx.measureText(characters.join('') + '…').width > max) characters.pop();
        value = characters.join('') + '…';
      }
      ctx.fillText(value, x, y);
    };
    const rect = (x: number, y: number, w: number, h: number, radius: number, fill: string, stroke: string) => {
      ctx.beginPath();
      ctx.roundRect(x, y, w, h, radius);
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.strokeStyle = stroke;
      ctx.stroke();
    };

    for (const { room, x, y, w, h, tone, members } of layout) {
      rect(x, y, w, h, 11, '#182737', '#314659');
      ctx.fillStyle = tone;
      ctx.fillRect(x + 15, y + 16, 4, 19);
      label(roomLabels[room], x + 28, y + 31, '#eef4fc', '600 19px');
      label(String(members.length) + ' 個体', x + w - 65, y + 30, '#a9bbce', '14px');
      if (!members.length) label('個体なし', x + 17, y + 76, '#a9bbce', '15px');
    }
    for (const { id, agent, x, y, tone } of tokens) {
      const active = selected === id;
      rect(x, y, 181, 44, 7, active ? '#354b60' : '#223649', active ? '#f3dd99' : '#41556a');
      rect(x + 7, y + 8, 27, 27, 6, stale ? '#8394a6' : tone, '#1c2938');
      label(Array.from(id.replace(/^demo-/, ''))[0]?.toUpperCase() ?? '?', x + 14, y + 27, '#122034', '700 15px');
      label(id, x + 42, y + 17, '#f2f6fc', '600 13px', 134);
      label(stale ? '状態未確認' : statusLabel(agent.status?.value), x + 42, y + 35, '#c6d4e2', '13px', 132);
    }
  }, [layout, tokens, origin, scale, size, selected, stale]);

  function release(event: PointerEvent<HTMLCanvasElement>) {
    if (drag.current && !drag.current.moved && scale) {
      const rect = event.currentTarget.getBoundingClientRect();
      const x = (event.clientX - rect.left - origin.x) / scale;
      const y = (event.clientY - rect.top - origin.y) / scale;
      const hit = tokens.find(token => x >= token.x && x <= token.x + 181 && y >= token.y && y <= token.y + 44);
      if (hit) select(hit.id);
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
        aria-label="コロニーの部屋マップ。個体は下の選択欄からも選べます"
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
