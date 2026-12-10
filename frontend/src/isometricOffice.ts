import type { Room } from './colony';

export type Point = { x: number; y: number };
type Footprint = Point & { width: number; depth: number };
type Colors = readonly [top: string, left: string, right: string];
type Box = Footprint & { height: number; base: number; colors: Colors };
export type OfficeRoom = Footprint & { room: Room; tone: string };

const wallHeight = 28;
const tileSize = 120;
const roomSize = tileSize - 6;
const floorSize = 2 * tileSize + roomSize;

const rooms: OfficeRoom[] = [
  { room: 'development', x: 0, y: 0, width: roomSize, depth: roomSize, tone: '#82dbbe' },
  { room: 'research', x: tileSize, y: 0, width: roomSize, depth: roomSize, tone: '#9cc7ed' },
  { room: 'experiment', x: 2 * tileSize, y: 0, width: roomSize, depth: roomSize, tone: '#f0b68c' },
  { room: 'meeting', x: 0, y: tileSize, width: roomSize, depth: roomSize, tone: '#b6adef' },
  { room: 'library', x: tileSize, y: tileSize, width: roomSize, depth: roomSize, tone: '#d8a6ca' },
  { room: 'verification', x: 2 * tileSize, y: tileSize, width: roomSize, depth: roomSize, tone: '#ebd08b' },
  { room: 'lounge', x: 0, y: 2 * tileSize, width: floorSize, depth: roomSize, tone: '#aab8ca' },
];

// Draw rooms from their rear corners, so foreground walls cover the rooms behind them.
export const officeRooms = rooms.sort((a, b) => project(a.x, a.y).y - project(b.x, b.y).y);

export function project(x: number, y: number, z = 0): Point {
  return { x: x - y, y: (x + y) / 2 - z };
}

export const officeBounds = {
  left: -floorSize,
  top: -wallHeight,
  width: 2 * floorSize,
  height: floorSize + wallHeight + 7,
};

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

function drawRoom(ctx: CanvasRenderingContext2D, room: OfficeRoom) {
  const floor = corners(room);
  const wall = corners(room, wallHeight);
  drawBox(ctx, { ...room, base: -7, height: 7, colors: ['#f4dfc6', '#a57862', '#c39a80'] });
  polygon(ctx, [floor[0], floor[3], wall[3], wall[0]], '#e9bfa6');
  polygon(ctx, [floor[0], floor[1], wall[1], wall[0]], '#ffe9d2');

  // The accent runs along the two open edges of the room.
  const { x, y, width, depth, tone } = room;
  polygon(ctx, [
    floor[3], floor[2], floor[1], project(x + width - 5, y),
    project(x + width - 5, y + depth - 5), project(x, y + depth - 5),
  ], tone);
}

const wood: Colors = ['#dba47b', '#a76e55', '#bb8262'];
const dark: Colors = ['#536279', '#253548', '#38485d'];
const foliage: Colors = ['#9dc395', '#537b63', '#6b9871'];
const white: Colors = ['#fff9ed', '#c7af9e', '#e5d9ca'];

function box(x: number, y: number, width: number, depth: number, height: number, colors: Colors, base = 0): Box {
  return { x, y, width, depth, height, colors, base };
}

function plant(x: number, y: number): Box[] {
  return [
    box(x + 2, y + 2, 9, 9, 8, wood),
    box(x, y, 13, 13, 13, foliage, 8),
  ];
}

export type Workstation = Point & { scale: number; tone: string; lit: boolean };

export function workstationPositions({ x, y, scale }: Workstation) {
  return {
    seat: project(x + 15 * scale, y + 24 * scale),
    standby: project(x + 15 * scale, y + 47 * scale),
  };
}

function drawWorkstation(ctx: CanvasRenderingContext2D, station: Workstation) {
  const { x, y, tone, lit, scale } = station;
  const anchor = project(x, y);
  ctx.save();
  ctx.translate(anchor.x, anchor.y);
  ctx.scale(scale, scale);
  drawBox(ctx, box(0, 0, 29, 16, 12, wood));
  drawBox(ctx, box(8, 4, 14, 4, 10, dark, 12));
  polygon(ctx, [project(9, 8, 21), project(21, 8, 21),
    project(21, 8, 14), project(9, 8, 14)], lit ? '#a6e2cc' : '#101923');
  drawBox(ctx, box(9, 20, 12, 10, 6, [tone, '#7d6e75', '#a08d90']));
  ctx.restore();
}

function furnishings({ room, tone }: OfficeRoom): Box[][] {
  const accent: Colors = [tone, '#7d6e75', '#a08d90'];
  const board = [box(38, 1, 33, 3, 14, white, 10)];
  switch (room) {
    case 'meeting':
      return [board, [box(28, 22, 54, 26, 11, wood)],
        [box(36, 53, 11, 9, 8, accent)], [box(63, 53, 11, 9, 8, accent)], plant(89, 9)];
    case 'development':
      return [plant(91, 12)];
    case 'research':
      return [board, [box(65, 16, 22, 12, 12, wood)], plant(91, 7)];
    case 'experiment':
      return [[box(20, 15, 59, 20, 13, white),
        box(28, 19, 10, 9, 8, accent, 13), box(58, 19, 12, 8, 10, dark, 13)], plant(91, 9)];
    case 'library':
      return [
        [box(14, 2, 68, 10, 22, wood),
          box(19, 5, 19, 6, 4, accent, 22), box(47, 5, 28, 6, 3, dark, 22)],
        [box(22, 23, 30, 19, 9, wood)], plant(85, 17),
      ];
    case 'verification':
      return [board, [box(74, 13, 18, 20, 11, wood)]];
    case 'lounge':
      return [plant(23, 24), plant(308, 25),
        [box(86, 26, 70, 22, 9, accent), box(86, 26, 70, 5, 11, accent, 9)],
        [box(100, 49, 42, 12, 8, wood)],
        [box(204, 24, 62, 22, 9, accent), box(204, 24, 62, 5, 11, accent, 9)],
        [box(213, 48, 42, 12, 8, wood)]];
  }
}

const furniture = officeRooms.flatMap(room => furnishings(room).map(parts => {
  const boxes = parts.map(part => ({ ...part, x: part.x + room.x, y: part.y + room.y }));
  const depth = Math.max(...boxes.map(part => project(part.x + part.width, part.y + part.depth).y));
  return { boxes, depth };
})).sort((a, b) => a.depth - b.depth);

export function drawOffice(ctx: CanvasRenderingContext2D, stations: Workstation[]) {
  for (const room of officeRooms) drawRoom(ctx, room);
  const objects = [
    ...furniture.map(({ boxes, depth }) => ({
      depth, draw: () => { for (const part of boxes) drawBox(ctx, part); },
    })),
    ...stations.map(station => ({
      depth: project(station.x + 29 * station.scale, station.y + 30 * station.scale).y,
      draw: () => drawWorkstation(ctx, station),
    })),
  ];
  for (const { draw } of objects.sort((a, b) => a.depth - b.depth)) draw();
}
