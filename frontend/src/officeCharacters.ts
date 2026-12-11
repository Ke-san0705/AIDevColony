import { statusLabel } from './colony';
import type { Agent } from './colony';
import type { OfficeRoom, Point } from './officeLayout';

type Expression = 'normal' | 'focused' | 'blocked' | 'failed' | 'sleeping';

function characterExpression(status: string | undefined, organization?: string): Expression {
  if (organization === 'stopped') return 'sleeping';
  switch (status) {
    case 'active':
    case 'running':
    case 'working': return organization === 'paused' ? 'normal' : 'focused';
    case 'blocked': return 'blocked';
    case 'failed':
    case 'error':
    case 'stopped': return 'failed';
    case 'sleeping':
    case 'asleep': return 'sleeping';
    default: return 'normal';
  }
}

export function characterState(agent: Agent, stale: boolean, organization?: string) {
  const status = agent.status?.value;
  const unconfirmed = stale || status?.toLowerCase() === 'stale';
  const expression: Expression = unconfirmed ? 'normal'
    : characterExpression(status?.toLowerCase(), organization?.toLowerCase());
  return {
    label: unconfirmed ? '状態未確認' : statusLabel(status),
    expression,
  };
}

export function characterTone(agent: Agent) {
  switch (agent.role?.value?.toLowerCase()) {
    case 'propose':
    case 'proposer':
    case 'plan':
    case 'planner': return '#9cc7ed';
    case 'implement':
    case 'implementer': return '#82db9e';
    case 'review':
    case 'reviewer': return '#ebd08b';
  }
}

export function characterTones(agents: Record<string, Agent>) {
  const baseColors = new Set<string>();
  let extra = 0;
  return new Map(Object.keys(agents).sort().map(id => {
    const tone = characterTone(agents[id]);
    if (tone && !baseColors.has(tone)) {
      baseColors.add(tone);
      return [id, tone];
    }
    const hue = (300 + extra++ * 137.508) % 360;
    return [id, `hsl(${hue} 65% 72%)`];
  }));
}

export function placeCharacter({ station }: OfficeRoom, count: number, index: number): Point {
  const columns = Math.ceil(Math.sqrt(count));
  const rows = Math.ceil(count / columns);
  const row = Math.floor(index / columns);
  const rowLength = Math.min(columns, count - row * columns);
  const spacing = Math.min(17, 32 / Math.max(columns, rows));
  return {
    x: station.x + (index % columns - (rowLength - 1) / 2) * spacing,
    y: station.y + (row - (rows - 1) / 2) * spacing,
  };
}

export const characterBounds = { left: -12, right: 12, top: -34, bottom: 5 };

// Screen-space directions, clockwise from the rear view.
const poses = {
  n:  { turn: 0, profile: false, face: false },
  ne: { turn: 1, profile: false, face: false },
  e:  { turn: 1, profile: true, face: true },
  se: { turn: 1, profile: false, face: true },
  s:  { turn: 0, profile: false, face: true },
  sw: { turn: -1, profile: false, face: true },
  w:  { turn: -1, profile: true, face: true },
  nw: { turn: -1, profile: false, face: false },
};

export type CharacterDirection = keyof typeof poses;

export type CharacterPose = { bob?: number; seated?: boolean; gaze?: Point; customArms?: boolean };

export function drawCharacter(ctx: CanvasRenderingContext2D, point: Point, size: number,
  expression: Expression, tone: string, selected: boolean, direction: CharacterDirection = 'se',
  stride = 0, effort = 0, visibility = 1, pose: CharacterPose = {}) {
  ctx.save();
  ctx.translate(point.x, point.y);
  ctx.scale(size, size);

  const outline = '#202b38';
  const { turn, profile, face } = poses[direction];
  const headX = turn * (profile ? 1.5 : face ? 1 : 2);
  const headY = -24;
  const bodyWidth = profile ? 10 : 14;
  const legGap = profile ? 2 : 3.5;
  ctx.lineWidth = 1;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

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

  function shape(x: number, y: number, width: number, height: number, radius: number, color: string) {
    ctx.beginPath();
    ctx.roundRect(x, y, width, height, radius);
    ctx.fillStyle = color;
    ctx.fill();
    ctx.strokeStyle = outline;
    ctx.stroke();
  }

  ctx.lineWidth = selected ? 2 : 1;
  ellipse(0, 0, selected ? 11 : 9, selected ? 4 : 2.5,
    selected ? '#a6e2cc' : '#202b383d', selected ? outline : undefined);
  ctx.globalAlpha *= visibility;
  const shrink = 0.14 + 0.86 * visibility;
  ctx.scale(shrink, shrink);
  const swing = Math.sin(stride) * effort;
  const across = turn * swing * 3;
  const lift = (profile ? 1 : 3) * swing;
  ctx.lineWidth = 1;
  if (pose.seated) ctx.translate(0, 4);
  shape(-legGap - 2 + across, -7 - Math.max(0, lift), 4, 7, 2, '#dce5eb');
  shape(legGap - 2 - across, -7 + Math.min(0, lift), 4, 7, 2, '#eef3f6');
  ctx.translate(0, (pose.bob ?? 0) - Math.abs(swing) * 1.8);
  if (!profile && !pose.customArms) shape(-10 - across * 0.65, -13 + lift * 0.6, 5, 8, 2.5, tone);
  shape(-bodyWidth / 2, -17, bodyWidth, 13, 4, tone);
  if (!pose.customArms) shape((profile ? -turn * 3 - 2.5 : 5) + across * 0.65, -13 - lift * 0.6, 5, 8, 2.5, tone);
  shape(headX - 9.5, headY - 9, 19, 18, 7, '#ffffff');

  if (face) {
    ctx.save();
    ctx.translate(headX + turn * (profile ? 5.5 : 2.5) + (pose.gaze?.x ?? 0),
      headY + (profile ? 0.5 : 1.5) + (pose.gaze?.y ?? 0));
    if (profile) {
      drawEye(ctx, 0, turn, expression);
    } else {
      const halfGap = turn ? 2.5 : 3.5;
      drawEye(ctx, -halfGap, 1, expression);
      drawEye(ctx, halfGap, -1, expression);
    }
    ctx.restore();
  }
  drawExpressionMark(ctx, expression);
  ctx.restore();
}

function drawEye(ctx: CanvasRenderingContext2D, x: number, inward: number, expression: Expression) {
  ctx.save();
  ctx.translate(x, 0);
  ctx.fillStyle = '#161a21';
  ctx.strokeStyle = '#161a21';
  ctx.lineWidth = 1.15;
  ctx.beginPath();
  switch (expression) {
    case 'normal':
      ctx.arc(0, 0, 1.15, 0, Math.PI * 2);
      ctx.fill();
      break;
    case 'focused':
      ctx.ellipse(0, 0, 1.6, 0.7, 0, 0, Math.PI * 2);
      ctx.fill();
      break;
    case 'blocked':
      ctx.moveTo(-inward * 1.25, -1.4);
      ctx.lineTo(inward, 0);
      ctx.lineTo(-inward * 1.25, 1.4);
      ctx.stroke();
      break;
    case 'failed':
      ctx.moveTo(-1.25, -1.25);
      ctx.lineTo(1.25, 1.25);
      ctx.moveTo(1.25, -1.25);
      ctx.lineTo(-1.25, 1.25);
      ctx.stroke();
      break;
    case 'sleeping':
      ctx.moveTo(-1.5, -0.4);
      ctx.quadraticCurveTo(0, 1.25, 1.5, -0.4);
      ctx.stroke();
      break;
  }
  ctx.restore();
}

function drawExpressionMark(ctx: CanvasRenderingContext2D, expression: Expression) {
  if (expression === 'normal') return;
  ctx.save();
  ctx.translate(13, -30);
  ctx.beginPath();
  switch (expression) {
    case 'focused':
      ctx.strokeStyle = '#684900';
      ctx.moveTo(0, -3);
      ctx.lineTo(0, 3);
      ctx.moveTo(-2.5, 0);
      ctx.lineTo(2.5, 0);
      ctx.stroke();
      break;
    case 'blocked':
      ctx.fillStyle = '#25537a';
      ctx.moveTo(0, 5);
      ctx.quadraticCurveTo(3.5, 10, 0, 10);
      ctx.quadraticCurveTo(-3.5, 10, 0, 5);
      ctx.fill();
      drawGlyph(ctx, '?');
      break;
    case 'failed':
      ctx.strokeStyle = '#445063';
      ctx.moveTo(-1, 3);
      ctx.bezierCurveTo(-4, 1, 4, 0, 1, -3);
      ctx.moveTo(2, 3);
      ctx.quadraticCurveTo(5, 1, 4, -1);
      ctx.stroke();
      break;
    case 'sleeping':
      drawGlyph(ctx, 'Z');
      break;
  }
  ctx.restore();
}

function drawGlyph(ctx: CanvasRenderingContext2D, glyph: string) {
  ctx.font = 'bold 9px system-ui, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.lineWidth = 2;
  ctx.strokeStyle = '#ffffff';
  ctx.strokeText(glyph, 0, 0);
  ctx.fillStyle = '#202b38';
  ctx.fillText(glyph, 0, 0);
}
