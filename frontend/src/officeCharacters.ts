import { statusLabel } from './colony';
import type { Agent } from './colony';
import type { OfficeRoom, Point, Workstation } from './isometricOffice';
import { workstationPositions } from './isometricOffice';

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
    hold: unconfirmed || warning || failure,
    mark: unconfirmed ? undefined : warning ? '#f4cb76' : failure ? '#ff9c98' : undefined,
  };
}

export function workstation(room: OfficeRoom, count: number, index: number, lit: boolean): Workstation {
  const columns = Math.min(count, room.room === 'lounge' ? 8 : 3);
  const rows = Math.ceil(count / columns);
  const width = (room.width - 10) / columns;
  const depth = 46 / rows;
  const scale = Math.min(1, width / 35, depth / 50);
  return {
    x: room.x + 5 + (index % columns) * width + (width - 29 * scale) / 2,
    y: room.y + 63 + Math.floor(index / columns) * depth,
    scale, tone: room.tone, lit,
  };
}

export function placeCharacter(station: Workstation, state: ReturnType<typeof characterState>, previous?: Point) {
  const { seat, standby } = workstationPositions(station);
  return state.hold && previous ? previous : state.working ? seat : standby;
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
    // The monitor is in the negative y direction on the floor (upper right on screen).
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
