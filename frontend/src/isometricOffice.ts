import { corridor, officeRooms, project } from './officeLayout';
import type { Footprint, OfficeRoom, Point } from './officeLayout';

type Colors = readonly [top: string, left: string, right: string];
type Box = Footprint & { height: number; base: number; colors: Colors };
type Line = { points: Point[]; color: string };
type Object3D = { boxes: Box[]; lines?: Line[] };

const rearWall = 18;
const frontWall = 9;
const wallThickness = 4;
const foundation = 7;
const floor: Colors = ['#f4dfc6', '#a57862', '#c39a80'];
const passage: Colors = ['#e9cdb0', '#a57862', '#c39a80'];
const wall: Colors = ['#fff0dc', '#d5aa90', '#eac7ae'];
const wood: Colors = ['#ce9872', '#95634c', '#ae7759'];
const dark: Colors = ['#60768a', '#253548', '#38485d'];
const cushion: Colors = ['#9daaa0', '#64776e', '#7a8d83'];
const foliage: Colors = ['#9dc395', '#537b63', '#6b9871'];
const white: Colors = ['#fff9ed', '#f7f1e5', '#cbb6a2'];
const glass: Colors = ['#b4e2d2', '#5c9b8e', '#7cbbab'];

const floorCorners = officeRooms.flatMap(room => corners(room));
const left = Math.min(...floorCorners.map(point => point.x));
const right = Math.max(...floorCorners.map(point => point.x));
const top = Math.min(...floorCorners.map(point => point.y)) - rearWall;
const bottom = Math.max(...floorCorners.map(point => point.y)) + foundation;
export const officeBounds = { left, top, width: right - left, height: bottom - top };

function polygon(ctx: CanvasRenderingContext2D, points: Point[], color: string) {
  ctx.beginPath();
  ctx.moveTo(points[0].x, points[0].y);
  for (const point of points.slice(1)) ctx.lineTo(point.x, point.y);
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
}

function corners({ x, y, width, depth }: Footprint, z = 0) {
  return [project(x, y, z), project(x + width, y, z),
    project(x + width, y + depth, z), project(x, y + depth, z)];
}

function drawBox(ctx: CanvasRenderingContext2D, box: Box) {
  const top = corners(box, box.base + box.height);
  const bottom = corners(box, box.base);
  polygon(ctx, [top[3], top[2], bottom[2], bottom[3]], box.colors[1]);
  polygon(ctx, [top[1], top[2], bottom[2], bottom[1]], box.colors[2]);
  polygon(ctx, top, box.colors[0]);
}

function box(x: number, y: number, width: number, depth: number, height: number, colors: Colors, base = 0): Box {
  return { x, y, width, depth, height, colors, base };
}

function walls({ x, y, width, depth, opening }: OfficeRoom): Box[] {
  const sides = [
    { side: 'north', horizontal: true, x, y, length: width, rear: true },
    { side: 'west', horizontal: false, x, y, length: depth, rear: true },
    { side: 'south', horizontal: true, x, y: y + depth - wallThickness, length: width, rear: false },
    { side: 'east', horizontal: false, x: x + width - wallThickness, y, length: depth, rear: false },
  ] as const;
  return sides.flatMap(edge => {
    // A rear edge on the corridor also stays low so the corridor remains visible.
    const entrance = edge.side === opening.side;
    const height = edge.rear && !entrance ? rearWall : frontWall;
    const halfGap = opening.width / 2;
    const middle = edge.horizontal ? opening.center.x - x : opening.center.y - y;
    const segments = entrance ? [[0, middle - halfGap], [middle + halfGap, edge.length]] : [[0, edge.length]];
    return segments.map(([start, end]) => edge.horizontal
      ? box(edge.x + start, edge.y, end - start, wallThickness, height, wall)
      : box(edge.x, edge.y + start, wallThickness, end - start, height, wall));
  });
}

function desk(x: number, y: number, width: number, depth: number): Box[] {
  return [
    box(x + 2, y + 2, 4, depth - 4, 10, wood),
    box(x + width - 6, y + 2, 4, depth - 4, 10, wood),
    box(x, y, width, depth, 3, wood, 10),
  ];
}

function pc(x: number, y: number): Object3D {
  return { boxes: [
    ...desk(x, y, 30, 18),
    box(x + 6, y + 3, 17, 5, 12, dark, 13),
    box(x + 8, y + 8, 13, 1, 8, dark, 15),
    box(x + 9, y + 11, 12, 4, 1, white, 13),
  ] };
}

function shelf(x: number, y: number): Object3D {
  return { boxes: [
    box(x, y, 25, 10, 12, wood),
    box(x + 1, y + 1, 4, 8, 12, wood, 12),
    box(x + 20, y + 1, 4, 8, 12, wood, 12),
    box(x + 5, y + 2, 4, 6, 9, dark, 12),
    box(x + 10, y + 2, 6, 6, 8, cushion, 12),
    box(x, y, 25, 10, 3, wood, 24),
  ] };
}

function board(x: number, y: number, kind: 'plain' | 'graph' | 'checklist'): Object3D {
  const marks = kind === 'graph'
    ? [[[4, 16], [4, 5], [28, 5]], [[6, 7], [12, 12], [18, 9], [26, 16]]]
    : kind === 'checklist'
      ? [8, 13, 18].flatMap(z => [[[5, z], [7, z - 1], [10, z + 2]], [[13, z], [26, z]]])
      : [];
  return {
    boxes: [box(x, y, 32, 4, 21, white, 3)],
    lines: marks.map(points => ({ points: points.map(([u, z]) => project(x + u, y + 4, z + 3)), color: '#45665e' })),
  };
}

function plant(x: number, y: number): Object3D {
  return { boxes: [box(x + 2, y + 2, 9, 9, 8, wood), box(x, y, 13, 13, 13, foliage, 8)] };
}

function furnishings({ room, x, y }: OfficeRoom): Object3D[] {
  // Leave the center axes clear for the room's station-to-opening segment.
  switch (room) {
    case 'meeting':
      return [
        board(x + 7, y + 6, 'plain'),
        { boxes: desk(x + 6, y + 22, 35, 16) },
        ...[7, 27].map(offset => ({ boxes: [
          box(x + offset, y + 42, 12, 10, 7, cushion),
          box(x + offset, y + 49, 12, 3, 7, cushion, 7),
        ] })),
      ];
    case 'development':
      return [pc(x + 7, y + 17), pc(x + 71, y + 12)];
    case 'research':
      return [
        board(x + 7, y + 5, 'graph'), shelf(x + 72, y + 8),
        { boxes: [...desk(x + 8, y + 20, 30, 18), box(x + 17, y + 23, 11, 9, 2, cushion, 13)] },
      ];
    case 'experiment':
      return [{ boxes: [
        ...desk(x + 6, y + 16, 32, 20),
        box(x + 10, y + 21, 10, 10, 4, glass, 13),
        box(x + 12, y + 23, 6, 6, 3, glass, 17),
        box(x + 13, y + 24, 4, 4, 5, glass, 20),
        box(x + 24, y + 20, 10, 11, 8, dark, 13),
      ] }];
    case 'library':
      return [shelf(x + 7, y + 7), shelf(x + 75, y + 7), shelf(x + 7, y + 22),
        { boxes: [...desk(x + 67, y + 27, 34, 18), box(x + 78, y + 31, 11, 8, 2, white, 13)] }];
    case 'verification':
      return [board(x + 70, y + 7, 'checklist'), pc(x + 7, y + 17)];
    case 'lounge':
      return [
        plant(x + 20, y + 25), plant(x + 133, y + 36),
        { boxes: [box(x + 23, y + 72, 41, 18, 9, cushion), box(x + 23, y + 72, 41, 5, 10, cushion, 9)] },
        { boxes: desk(x + 30, y + 99, 28, 15) },
      ];
  }
}

const roomWalls = officeRooms.flatMap(walls);
const rearWalls = roomWalls.filter(part => part.height === rearWall).sort((a, b) => a.x + a.y - b.x - b.y);
const objects: Object3D[] = [
  ...roomWalls.filter(part => part.height === frontWall).map(part => ({ boxes: [part] })),
  ...officeRooms.flatMap(furnishings),
].sort((a, b) => depth(a) - depth(b));

function depth(object: Object3D) {
  return Math.max(...object.boxes.map(part => part.x + part.width + part.y + part.depth));
}

export function drawOffice(ctx: CanvasRenderingContext2D) {
  drawBox(ctx, { ...corridor, base: -foundation, height: foundation, colors: passage });
  for (const room of officeRooms) {
    drawBox(ctx, { ...room, base: -foundation, height: foundation, colors: floor });
  }
  for (const part of rearWalls) drawBox(ctx, part);
  for (const { boxes, lines } of objects) {
    for (const part of boxes) drawBox(ctx, part);
    for (const line of lines ?? []) {
      const [first, ...rest] = line.points;
      ctx.beginPath();
      ctx.moveTo(first.x, first.y);
      for (const point of rest) ctx.lineTo(point.x, point.y);
      ctx.strokeStyle = line.color;
      ctx.lineWidth = 1.7;
      ctx.stroke();
    }
  }
}
