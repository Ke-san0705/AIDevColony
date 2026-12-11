import type { Room } from './colony';

export type Point = { x: number; y: number };
export type Footprint = Point & { width: number; depth: number };
type Side = 'north' | 'east' | 'south' | 'west';

// All waypoints use floor coordinates. x and y increase toward the viewer.
const corridorSize = 220;
const corridorWidth = 28;
const roomSize = 108;
const loungeSize = corridorSize - 2 * corridorWidth;
const corridorCenter = corridorWidth / 2;
const farCenter = corridorSize - corridorCenter;

export const corridor: Footprint = { x: 0, y: 0, width: corridorSize, depth: corridorSize };
export const corridorLoop: readonly Point[] = [
  { x: corridorCenter, y: corridorCenter }, { x: farCenter, y: corridorCenter },
  { x: farCenter, y: farCenter }, { x: corridorCenter, y: farCenter },
];

export type OfficeRoom = Footprint & {
  room: Room;
  station: Point;
  opening: { side: Side; center: Point; width: number; corridor: Point };
};

function room(room: Room, x: number, y: number, size: number, side: Side): OfficeRoom {
  const station = { x: x + size / 2, y: y + size / 2 };
  const [dx, dy] = {
    north: [0, -1], east: [1, 0], south: [0, 1], west: [-1, 0],
  }[side];
  const center = { x: station.x + dx * size / 2, y: station.y + dy * size / 2 };
  return {
    room, x, y, width: size, depth: size, station,
    opening: {
      side, center, width: 32,
      corridor: { x: center.x + dx * corridorCenter, y: center.y + dy * corridorCenter },
    },
  };
}

const centered = (corridorSize - roomSize) / 2;
const farRoom = corridorSize - roomSize;
export const officeRooms: readonly OfficeRoom[] = [
  room('meeting', 0, -roomSize, roomSize, 'south'),
  room('development', farRoom, -roomSize, roomSize, 'south'),
  room('research', -roomSize, centered, roomSize, 'east'),
  room('experiment', corridorSize, centered, roomSize, 'west'),
  room('library', 0, corridorSize, roomSize, 'north'),
  room('verification', farRoom, corridorSize, roomSize, 'north'),
  room('lounge', corridorWidth, corridorWidth, loungeSize, 'south'),
];

export function project(x: number, y: number, z = 0): Point {
  return { x: x - y, y: (x + y) / 2 - z };
}
