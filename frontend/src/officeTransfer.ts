import type { Point } from './officeLayout';

export function drawTransfer(ctx: CanvasRenderingContext2D, point: Point, size: number, phase: number) {
  ctx.save();
  ctx.translate(point.x, point.y);
  ctx.scale(size, size);
  const glow = Math.sin(phase * Math.PI / 2);
  const flash = phase ** 5;
  const beam = ctx.createLinearGradient(0, -66, 0, 0);
  beam.addColorStop(0, '#b2faff00');
  beam.addColorStop(1, '#d7fbff');
  ctx.globalAlpha = flash * 0.92;
  ctx.fillStyle = beam;
  const width = 5 + 9 * flash;
  ctx.fillRect(-width, -66, 2 * width, 66);
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(-2, -40, 4, 40);

  ctx.globalAlpha = glow;
  ctx.lineWidth = 1.8;
  ctx.strokeStyle = '#81edff';
  for (const [radius, y] of [[13 + 11 * phase, 0], [9 + 9 * phase, -7 - 10 * phase]]) {
    ctx.beginPath();
    ctx.ellipse(0, y, radius, radius * 0.4, 0, 0, Math.PI * 2);
    ctx.stroke();
  }

  for (let i = 0; i < 32; i++) {
    // Fixed trajectories render the same burst in reverse on arrival.
    const angle = i * 2.399963;
    const spread = (8 + (i % 9) * 3) * glow;
    const x = Math.cos(angle) * spread;
    const y = Math.sin(angle) * spread * 0.5 - 12 - (i % 11) * 3 * phase;
    ctx.globalAlpha = glow * (0.65 + (i % 4) * 0.1);
    ctx.fillStyle = i % 3 === 0 ? '#ffffff' : '#8df1ff';
    const pixel = 1.1 + (i % 5) * 0.35;
    ctx.fillRect(x, y, pixel, pixel);
  }
  ctx.restore();
}
