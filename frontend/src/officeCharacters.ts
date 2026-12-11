import { statusLabel } from './colony';
import type { Agent } from './colony';
import type { OfficeRoom, Point } from './officeLayout';
import { project } from './officeLayout';

export function characterState(agent: Agent, stale: boolean) {
  const status = agent.status?.value.toLowerCase();
  const unconfirmed = stale || status === 'stale';
  const working = !unconfirmed && (status === 'active' || status === 'running' || status === 'working');
  const warning = status === 'blocked' || status === 'degraded';
  const failure = status === 'failed' || status === 'error';

  return {
    label: unconfirmed ? '状態未確認' : statusLabel(agent.status?.value),
    working,
    unconfirmed,
    mark: unconfirmed ? undefined : warning ? '#f4cb76' : failure ? '#ff9c98' : undefined,
  };
}

export function characterTone(agent: Agent) {
  switch (agent.role?.value) {
    case 'plan':
    case 'planner': return '#9cc7ed';
    case 'implement':
    case 'implementer': return '#82dbbe';
    case 'review':
    case 'reviewer': return '#ebd08b';
    default: return '#aab8ca';
  }
}

export function placeCharacter({ station }: OfficeRoom, count: number, index: number): Point {
  const columns = Math.ceil(Math.sqrt(count));
  const rows = Math.ceil(count / columns);
  const row = Math.floor(index / columns);
  const rowLength = Math.min(columns, count - row * columns);
  const spacing = Math.min(17, 32 / Math.max(columns, rows));
  return project(
    station.x + (index % columns - (rowLength - 1) / 2) * spacing,
    station.y + (row - (rows - 1) / 2) * spacing,
  );
}

export const characterHalfWidth = 10;
export const headHeight = (working: boolean) => working ? 17 : 24;

export function drawCharacter(ctx: CanvasRenderingContext2D, point: Point, size: number,
  state: ReturnType<typeof characterState>, working: boolean, tone: string, selected: boolean) {
  ctx.save();
  ctx.translate(point.x, point.y);
  ctx.scale(size, size);

  const { unconfirmed, mark } = state;
  const outline = '#202b38';
  const skin = unconfirmed ? '#c3c9d1' : '#ffe5ca';
  const shirt = unconfirmed ? '#929eac' : tone;
  const head = -headHeight(working);

  function ellipse(x: number, y: number, rx: number, ry: number, color: string, border?: string) {
    ctx.beginPath();
    ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
    if (border) {
      ctx.strokeStyle = border;
      ctx.stroke();
    }
  }

  function limb(x: number, y: number, width: number, height: number, color: string) {
    ctx.beginPath();
    ctx.roundRect(x, y, width, height, 2.5);
    ctx.fillStyle = color;
    ctx.fill();
    ctx.strokeStyle = outline;
    ctx.stroke();
  }

  ctx.lineWidth = selected ? 2 : 1;
  ellipse(0, 0, selected ? 10 : 8, selected ? 4 : 2.5,
    selected ? '#a6e2cc' : '#202b383d', selected ? outline : undefined);
  ctx.lineWidth = 1;
  if (working) {
    // The seated pose faces toward the upper right.
    limb(0, -7, 7, 4, outline);
    limb(3, -6, 4, 6, outline);
    limb(-6, -15, 10, 11, shirt);
  } else {
    limb(-5, -9, 4, 9, outline);
    limb(1, -9, 4, 9, outline);
    limb(-7, -19, 14, 12, shirt);
  }
  ellipse(working ? 1.5 : 0, head, 6, 6, skin, outline);
  if (working) {
    ellipse(5.5, head - 1.5, 1, 1, outline);
  } else {
    ellipse(-2, head, 0.9, 0.9, outline);
    ellipse(2, head, 0.9, 0.9, outline);
  }
  if (mark) ellipse(8, head - 4, 3, 3, mark, outline);
  ctx.restore();
}
