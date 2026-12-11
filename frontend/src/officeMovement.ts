import type { Agent, Room } from './colony';
import type { CharacterDirection } from './officeCharacters';
import { corridorLoop, officeRooms, project } from './officeLayout';
import type { Point } from './officeLayout';

type Waypoint = Point & { room?: Room };
export type Destination = { room: Room; point: Point; stationary: boolean };
type Leg = { from: Waypoint; to: Waypoint; length: number };
type Walk = { legs: Leg[]; legIndex: number; completed: number; length: number; elapsed: number; priorElapsed: number; duration: number; initialSpeed: number; changes: number };
type Transfer = { elapsed: number; from: Point };
type Step = { x: number; y: number; speed: number; corridor: boolean };
export type Traveler = {
  destination: Destination;
  point: Point;
  direction: CharacterDirection;
  stride: number;
  step?: Step;
  walk?: Walk;
  transfer?: Transfer;
  offset: Point;
};

const rooms = new Map(officeRooms.map(room => [room.room, room]));
const distance = (a: Point, b: Point) => Math.hypot(b.x - a.x, b.y - a.y);
const interpolate = (a: Point, b: Point, t: number): Point =>
  ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });
const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));
const origin = { x: 0, y: 0 };
const directions: CharacterDirection[] = ['e', 'se', 's', 'sw', 'w', 'nw', 'n', 'ne'];
const halfTransfer = 280;
const maxTravelLag = 6000;
const waypointTolerance = 0.00001;
const sides = corridorLoop.map((from, index) => {
  const to = corridorLoop[(index + 1) % corridorLoop.length];
  return { from, to, length: distance(from, to), offset: 0 };
});
let perimeter = 0;
for (const side of sides) {
  side.offset = perimeter;
  perimeter += side.length;
}

export function displayDestination(agent: Agent, organization?: string, stale = false) {
  const status = agent.status?.value.toLowerCase();
  if (organization === 'stopped') return { room: 'lounge' as const, stationary: false };
  if (!stale && (status === 'idle' || status === 'waiting')) {
    return { room: 'lounge' as const, stationary: false };
  }
  return { room: agent.room.value, stationary: status === 'blocked' || status === 'failed' || status === 'error' };
}

function loopOffset(point: Point) {
  for (const { from, to, length, offset } of sides) {
    if (Math.abs(distance(from, point) + distance(point, to) - length) < waypointTolerance) {
      return offset + distance(from, point);
    }
  }
  let nearest = Infinity;
  let fallback = 0;
  for (const { from, to, length, offset } of sides) {
    const t = clamp(((point.x - from.x) * (to.x - from.x) +
      (point.y - from.y) * (to.y - from.y)) / length ** 2, 0, 1);
    const gap = distance(point, interpolate(from, to, t));
    if (gap < nearest) {
      nearest = gap;
      fallback = offset + length * t;
    }
  }
  return fallback;
}

function forward(from: number, to: number) {
  return (to - from + perimeter) % perimeter;
}

function loopRoute(from: Point, to: Point) {
  const start = loopOffset(from);
  const end = loopOffset(to);
  const clockwise = forward(start, end) <= forward(end, start);
  const along = (offset: number) => clockwise ? forward(start, offset) : forward(offset, start);
  return sides.map(side => ({ corner: side.from, distance: along(side.offset) }))
    .filter(turn => turn.distance > 0 && turn.distance < along(end))
    .sort((a, b) => a.distance - b.distance)
    .map(turn => turn.corner);
}

function doorway(room: Room): Waypoint {
  return { ...rooms.get(room)!.opening.center, room };
}

function route(traveler: Traveler, destination: Destination) {
  const { point, walk } = traveler;
  const leg = walk?.legs[walk.legIndex];
  const sourceRoom = leg ? leg.from.room ?? leg.to.room : traveler.destination.room;
  const target = { ...destination.point, room: destination.room };
  if (sourceRoom === destination.room) {
    return leg && (!leg.from.room || !leg.to.room)
      ? [point, doorway(sourceRoom), target] : [{ ...point, room: sourceRoom }, target];
  }

  const source = sourceRoom ? rooms.get(sourceRoom)! : undefined;
  const targetEntry = rooms.get(destination.room)!.opening.corridor;
  const exit = source ? source.opening.corridor : point;
  const onConnector = leg && (!leg.from.room || !leg.to.room);
  const start: Waypoint = { ...point, room: sourceRoom };
  return [
    start, ...(source ? (onConnector ? [exit] : [doorway(source.room), exit]) : []),
    ...loopRoute(exit, targetEntry), targetEntry, doorway(destination.room), target,
  ];
}

function settle(traveler: Traveler, destination: Destination) {
  traveler.destination = destination;
  traveler.point = destination.point;
  traveler.direction = 'se';
  traveler.walk = undefined;
  traveler.transfer = undefined;
  traveler.step = undefined;
  traveler.offset = origin;
  traveler.stride = 0;
}

export function updateTravelers(travelers: Map<string, Traveler>, destinations: Map<string, Destination>,
  { immediate, paused }: { immediate: boolean; paused: boolean }) {
  for (const id of travelers.keys()) {
    if (!destinations.has(id)) travelers.delete(id);
  }
  for (const [id, destination] of destinations) {
    const traveler = travelers.get(id);
    if (!traveler) {
      travelers.set(id, { destination, point: destination.point, direction: 'se', stride: 0, offset: origin });
      continue;
    }
    if (immediate) {
      settle(traveler, destination);
      continue;
    }
    if (paused) continue;
    const roomChanged = traveler.destination.room !== destination.room;
    if (destination.stationary) {
      settle(traveler, destination);
      continue;
    }
    if (!roomChanged && !distance(traveler.destination.point, destination.point)) continue;
    if (traveler.transfer) {
      if (traveler.transfer.elapsed >= halfTransfer && roomChanged) {
        traveler.transfer = { elapsed: 0, from: traveler.point };
      }
      traveler.destination = destination;
      continue;
    }
    const changes = (traveler.walk?.changes ?? 0) + Number(roomChanged && !!traveler.walk);

    const points = route(traveler, destination);
    const legs = points.slice(1).map((to, index) => {
      const from = points[index];
      return { from, to, length: distance(from, to) };
    }).filter(leg => leg.length > waypointTolerance);
    const length = legs.reduce((sum, leg) => sum + leg.length, 0);
    const duration = clamp(length * 8, roomChanged ? 2000 : 280, roomChanged ? 4000 : 3200);
    const priorElapsed = (traveler.walk?.priorElapsed ?? 0) + (traveler.walk?.elapsed ?? 0);
    // A second redirect or a trip that would lag too far behind skips the remaining walk.
    if (changes >= 2 || (roomChanged && priorElapsed + duration > maxTravelLag)) {
      traveler.transfer = { elapsed: 0, from: displayedPoint(traveler) };
      traveler.walk = undefined;
      traveler.step = undefined;
      traveler.destination = destination;
      traveler.offset = origin;
      continue;
    }

    const first = legs[0];
    const step = traveler.step;
    const carriedSpeed = first && step
      ? Math.max(0, step.x * (first.to.x - first.from.x) + step.y * (first.to.y - first.from.y)) / first.length * step.speed
      : 0;
    if (!length) settle(traveler, destination);
    else {
      traveler.destination = destination;
      traveler.walk = { legs, legIndex: 0, completed: 0, elapsed: 0, priorElapsed, duration, length, changes,
        initialSpeed: clamp(carriedSpeed * duration / length, 0, 2) };
    }
  }
}

export function displayedPoint(traveler: Traveler): Point {
  return { x: traveler.point.x + traveler.offset.x, y: traveler.point.y + traveler.offset.y };
}

export function transferPhase(traveler: Traveler) {
  if (!traveler.transfer) return;
  const t = traveler.transfer.elapsed / halfTransfer;
  return t < 1 ? t : 2 - t;
}

export function advanceTravelers(travelers: Map<string, Traveler>, dt: number) {
  let active = false;
  const pedestrians: Traveler[] = [];
  for (const traveler of travelers.values()) {
    const { transfer, walk } = traveler;
    if (transfer) {
      transfer.elapsed += dt;
      if (transfer.elapsed >= 2 * halfTransfer) settle(traveler, traveler.destination);
      else {
        traveler.point = transfer.elapsed < halfTransfer ? transfer.from : traveler.destination.point;
        traveler.direction = 'se';
        active = true;
      }
    } else if (walk) {
      walk.elapsed += dt;
      const t = walk.elapsed / walk.duration;
      if (t >= 1) {
        settle(traveler, traveler.destination);
        continue;
      }
      // Cubic Hermite easing carries forward the speed along a retargeted path.
      const progress = t * t * (3 - 2 * t) + walk.initialSpeed * t * (1 - t) ** 2;
      const speed = (6 * t * (1 - t) + walk.initialSpeed * (1 - t) * (1 - 3 * t)) * walk.length / walk.duration;
      const traveled = progress * walk.length;
      while (walk.legIndex < walk.legs.length - 1 &&
        traveled > walk.completed + walk.legs[walk.legIndex].length) {
        walk.completed += walk.legs[walk.legIndex++].length;
      }
      const leg = walk.legs[walk.legIndex];
      traveler.point = interpolate(leg.from, leg.to, (traveled - walk.completed) / leg.length);
      const x = (leg.to.x - leg.from.x) / leg.length;
      const y = (leg.to.y - leg.from.y) / leg.length;
      traveler.step = { x, y, speed, corridor: !leg.from.room && !leg.to.room };
      const heading = project(x, y);
      traveler.direction = directions[(Math.round(Math.atan2(heading.y, heading.x) / (Math.PI / 4)) + 8) % 8];
      traveler.stride += dt * speed * 0.22;
      pedestrians.push(traveler);
      active = true;
    }
  }

  for (const walker of pedestrians) {
    const step = walker.step!;
    let separation = 0;
    if (step.corridor) {
      for (const other of pedestrians) {
        const opposite = other.step!;
        if (!opposite.corridor || step.x * opposite.x + step.y * opposite.y > -0.8) continue;
        const gap = distance(walker.point, other.point);
        separation = Math.max(separation, clamp((42 - gap) / 24, 0, 1) * 6);
      }
    }
    walker.offset = interpolate(walker.offset, { x: -step.y * separation, y: step.x * separation },
      1 - Math.exp(-dt / 75));
  }
  return active;
}
