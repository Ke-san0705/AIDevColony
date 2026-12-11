import type { OfficeActivity } from './officeActivity';
import { drawCharacter } from './officeCharacters';
import type { CharacterDirection, CharacterPose } from './officeCharacters';
import type { Point } from './officeLayout';

const ink = '#27374a';
const paper = '#fff8e7';
const mint = '#215e51';
const tau = Math.PI * 2;
const origin = { x: 0, y: 0 };

type Pair = readonly [number, number];

function stroke(ctx: CanvasRenderingContext2D, points: readonly Pair[], color = ink, width = 1.3) {
  ctx.beginPath();
  points.forEach(([x, y], index) => index ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.stroke();
}

function fill(ctx: CanvasRenderingContext2D, points: readonly Pair[], color: string) {
  ctx.beginPath();
  points.forEach(([x, y], index) => index ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
}

function rect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, color: string) {
  ctx.fillStyle = color;
  ctx.fillRect(x, y, w, h);
}

function dot(ctx: CanvasRenderingContext2D, x: number, y: number, r: number, color: string) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, tau);
  ctx.fillStyle = color;
  ctx.fill();
}

function arm(ctx: CanvasRenderingContext2D, shoulder: Pair, hand: Pair, tone: string) {
  stroke(ctx, [shoulder, hand], ink, 4.5);
  stroke(ctx, [shoulder, hand], tone, 2.7);
  dot(ctx, ...hand, 2, '#ffffff');
}

function desk(ctx: CanvasRenderingContext2D, x: number, y: number, width: number) {
  rect(ctx, x + 2, y + 3, 2, 8, '#95634c');
  rect(ctx, x + width - 4, y + 3, 2, 8, '#95634c');
  fill(ctx, [[x, y], [x + width, y], [x + width - 6, y + 5], [x - 6, y + 5]], '#ce9872');
  fill(ctx, [[x - 6, y + 5], [x + width - 6, y + 5],
    [x + width - 6, y + 8], [x - 6, y + 8]], '#95634c');
}

export function activityOffset(id: string) {
  let hash = 0;
  for (const char of id) hash = (Math.imul(hash, 31) + char.codePointAt(0)!) >>> 0;
  return (Math.imul(hash, 0x9e3779b1) >>> 0) / 0x100000000;
}

export function drawOfficeAction(ctx: CanvasRenderingContext2D, point: Point, size: number,
  activity: OfficeActivity, seconds: number, offset: number, tone: string, selected: boolean) {
  ctx.save();
  ctx.translate(point.x, point.y);
  ctx.scale(size, size);
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  const time = seconds + offset * 13;
  const wave = Math.sin(time * tau);
  const character = (pose: CharacterPose, direction: CharacterDirection = 's') =>
    drawCharacter(ctx, origin, 1, activity === 'sleep' ? 'sleeping' : 'normal', tone, selected,
      direction, 0, 0, 1, pose);

  switch (activity) {
    case 'meeting': {
      rect(ctx, -10, -10, 20, 10, '#64776e');
      character({ seated: true, bob: wave });
      desk(ctx, -17, -7, 41);
      const speaking = Math.floor(time * 3) % 4;
      for (let i = 0; i < 3; i++) dot(ctx, -5 + i * 5, -36, 1.5, i <= speaking ? ink : paper);
      break;
    }
    case 'development': {
      character({ customArms: true, seated: true }, 'se');
      desk(ctx, -11, -7, 36);
      rect(ctx, 8, -11, 15, 4, paper);
      rect(ctx, 16, -17, 3, 5, ink);
      rect(ctx, 10, -30, 20, 14, ink);
      rect(ctx, 12, -28, 16, 10, '#d8f2e6');
      const tick = Math.floor(time * 5);
      for (let i = 0; i < 3; i++) rect(ctx, 14, -26 + i * 3, 4 + (tick + i * 3) % 9, 1, mint);
      const typing = Math.sin(time * 5 * tau) * 1.5;
      arm(ctx, [-5, -9], [10, -11 + typing], tone);
      arm(ctx, [6, -8], [18, -11 - typing], tone);
      break;
    }
    case 'research':
    case 'verification': {
      const checklist = activity === 'verification';
      rect(ctx, 9, -35, 34, 25, ink);
      rect(ctx, 11, -33, 30, 21, paper);
      const progress = (time % 4) / 4;
      let marker: Pair;
      if (checklist) {
        const row = Math.min(2, Math.floor(progress * 3));
        const fraction = progress * 3 - row;
        for (let i = 0; i < 3; i++) {
          const y = -29 + i * 6;
          ctx.strokeStyle = '#95634c';
          ctx.lineWidth = 0.8;
          ctx.strokeRect(14, y - 1, 5, 4);
          stroke(ctx, [[24, y + 1], [37, y + 1]], '#95634c');
          if (i < row) stroke(ctx, [[14, y], [16, y + 2], [20, y - 2]], mint);
        }
        const y = -29 + row * 6;
        marker = fraction < 1 / 3 ? [14 + 6 * fraction, y + 6 * fraction]
          : [16 + 6 * (fraction - 1 / 3), y + 2 - 6 * (fraction - 1 / 3)];
        stroke(ctx, fraction < 1 / 3 ? [[14, y], marker] : [[14, y], [16, y + 2], marker], mint);
      } else {
        stroke(ctx, [[14, -30], [14, -15], [38, -15]], '#95634c');
        const graph = [[15, -18], [20, -24], [25, -21], [30, -28], [37, -30]] as const;
        const segment = Math.floor(progress * (graph.length - 1));
        const t = progress * (graph.length - 1) - segment;
        const [x, y] = graph[segment];
        const [nextX, nextY] = graph[segment + 1];
        marker = [x + (nextX - x) * t, y + (nextY - y) * t];
        stroke(ctx, [...graph.slice(0, segment + 1), marker], mint);
      }
      character({ customArms: true }, 'ne');
      arm(ctx, [-6, -12], [-8, -6], tone);
      arm(ctx, [5, -14], [marker[0] - 2, marker[1] + 2], tone);
      stroke(ctx, [[marker[0] - 3, marker[1] + 3], marker], mint);
      break;
    }
    case 'experiment': {
      character({ customArms: true }, 'se');
      desk(ctx, -10, -6, 38);
      arm(ctx, [-6, -12], [-5, -6], tone);
      const grip: Pair = [13 + 3 * wave, -13 - 2 * Math.abs(wave)];
      arm(ctx, [6, -12], grip, tone);
      ctx.save();
      ctx.translate(...grip);
      ctx.rotate(wave * 0.44);
      const flask: Pair[] = [[-2, -9], [2, -9], [2, -3], [7, 5], [5, 7], [-5, 7], [-7, 5], [-2, -3]];
      fill(ctx, flask, '#e0f4ef');
      fill(ctx, [[-4, 1 - wave], [4, 1 + wave], [6, 5], [4, 6], [-4, 6], [-6, 5]], '#56bea5');
      stroke(ctx, [...flask, flask[0]], mint);
      for (let i = 0; i < 3; i++) {
        const rise = (time * 2 + i / 3) % 1;
        dot(ctx, i * 2 - 2, 5 - rise * 7, 1 - rise * 0.35, paper);
      }
      ctx.restore();
      break;
    }
    case 'library': {
      const cycle = time % 5;
      const turn = Math.max(0, Math.min(1, (cycle - 4) / 0.85));
      const angle = Math.PI * turn;
      const cornerX = 10 + 10 * Math.cos(angle);
      const cornerY = -10 - 10 * Math.sin(angle);
      character({ customArms: true, gaze: { x: turn ? Math.cos(angle) : (cycle % 1) * 2 - 1, y: 2 } }, 'se');
      desk(ctx, -10, -8, 38);
      fill(ctx, [[0, -16], [20, -16], [20, -10], [10, -8], [0, -10]], paper);
      stroke(ctx, [[10, -16], [10, -8]], '#95634c');
      for (const x of [2, 12]) stroke(ctx, [[x, -14], [x + 5, -13]], '#95634c', 0.8);
      if (turn > 0 && turn < 1) {
        // Orthographic projection of a sheet rotating about the book's spine.
        fill(ctx, [[10, -16], [cornerX, cornerY - 6], [cornerX, cornerY], [10, -8]],
          turn < 0.5 ? '#fffdf4' : '#e5d4b4');
        stroke(ctx, [[10, -8], [cornerX, cornerY], [cornerX, cornerY - 6]], '#95634c', 0.8);
      }
      arm(ctx, [-6, -12], [1, -9], tone);
      const reach = Math.max(0, Math.min(1, (cycle - 3.75) / 0.25, (5 - cycle) / 0.15));
      arm(ctx, [6, -12], [15 + (cornerX - 15) * reach, -7 + (cornerY + 7) * reach], tone);
      break;
    }
    case 'sleep':
      character({ bob: Math.sin(time * 2) * 0.6, seated: true });
      break;
    case 'rest': {
      const cycle = time % 13;
      const stretch = cycle < 2 ? Math.sin(cycle / 2 * Math.PI) : 0;
      const sip = Math.max(0, Math.min(1, cycle - 7, 11 - cycle));
      character({ bob: Math.sin(time * 2) * 0.65, customArms: stretch > 0 || sip > 0 });
      if (stretch > 0 || sip > 0) {
        arm(ctx, [-6, -12], [-8 - stretch * 5, -6 - stretch * 22], tone);
        arm(ctx, [6, -12], [9 + stretch * 5, -6 - stretch * 22 - sip * 13], tone);
      }
      if (sip > 0) {
        const y = -11 - sip * 13;
        rect(ctx, 5, y, 8, 7, ink);
        rect(ctx, 6, y + 1, 6, 5, paper);
        stroke(ctx, [[13, y + 1], [16, y + 1], [16, y + 4], [13, y + 4]]);
        const drift = Math.sin(time * 8);
        stroke(ctx, [[8, y - 2], [10 + drift, y - 5], [9 + drift, y - 8]], mint, 1);
      }
      break;
    }
  }
  ctx.restore();
}
