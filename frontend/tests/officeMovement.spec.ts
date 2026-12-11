import { createHash } from 'node:crypto';
import { expect, test } from '@playwright/test';
import type { Agent, Room } from '../src/colony';
import { advanceTravelers, displayDestination, displayedPoint, transferPhase, updateTravelers } from '../src/officeMovement';
import type { Destination, Traveler } from '../src/officeMovement';
import { corridorLoop, officeRooms } from '../src/officeLayout';

test.use({ hasTouch: true });

const destination = (room: Room): Destination =>
  ({ room, point: officeRooms.find(item => item.room === room)!.station, stationary: false });

function move(people: Map<string, Traveler>, rooms: Record<string, Room>, immediate = false, paused = false) {
  updateTravelers(people, new Map(Object.entries(rooms).map(([id, room]) => [id, destination(room)])),
    { immediate, paused });
}

test('routes every room pair via the entrances and the shorter corridor arc', () => {
  const [near, , far] = corridorLoop;
  const side = far.x - near.x;
  for (const from of officeRooms) {
    for (const to of officeRooms.filter(room => room !== from)) {
      const people = new Map<string, Traveler>();
      move(people, { agent: from.room });
      move(people, { agent: to.room });
      const traveler = people.get('agent')!;
      const legs = traveler.walk!.legs;
      const openings = (point: typeof near) => [point.x, point.y];
      expect(openings(legs[0].to)).toEqual(openings(from.opening.center));
      expect(openings(legs[1].to)).toEqual(openings(from.opening.corridor));
      expect(openings(legs.at(-2)!.to)).toEqual(openings(to.opening.center));
      const circumference = 4 * side;
      const along = ({ x, y }: typeof near) => y === near.y ? x - near.x
        : x === far.x ? side + y - near.y
        : y === far.y ? 3 * side - (x - near.x)
        : circumference - (y - near.y);
      const gap = Math.abs(along(to.opening.corridor) - along(from.opening.corridor));
      expect(legs.slice(2, -2).reduce((sum, leg) => sum + leg.length, 0))
        .toBeCloseTo(Math.min(gap, circumference - gap));
      expect(traveler.walk!.duration).toBeGreaterThanOrEqual(2000);
      expect(traveler.walk!.duration).toBeLessThanOrEqual(4000);
      advanceTravelers(people, 4000);
      expect(traveler.point).toEqual(to.station);
    }
  }
});

test('retargets at the current location, freezes on pause, and transfers to the latest destination', () => {
  const people = new Map<string, Traveler>();
  move(people, { agent: 'meeting' });
  move(people, { agent: 'development' });
  const traveler = people.get('agent')!;
  advanceTravelers(people, 850);
  const location = traveler.point;
  expect(traveler.step?.corridor).toBe(true);
  move(people, { agent: 'research' }, false, true);
  expect(traveler.destination.room).toBe('development');
  move(people, { agent: 'research' });
  expect(traveler.walk?.legs[0].from).toMatchObject(location);
  advanceTravelers(people, 100);
  const departure = displayedPoint(traveler);
  move(people, { agent: 'library' });
  advanceTravelers(people, 140);
  expect(traveler.point).toEqual(departure);
  expect(transferPhase(traveler)).toBeCloseTo(0.5);
  move(people, { agent: 'lounge' });
  advanceTravelers(people, 280);
  expect(traveler.point).toEqual(destination('lounge').point);
  expect(transferPhase(traveler)).toBeCloseTo(0.5);
  move(people, { agent: 'verification' }, true);
  expect(traveler.point).toEqual(destination('verification').point);
  expect(transferPhase(traveler)).toBeUndefined();
  expect(advanceTravelers(people, 16)).toBe(false);
});

test('redirects an off-loop corridor point without interrupting movement', () => {
  const people = new Map<string, Traveler>();
  move(people, { agent: 'meeting' });
  move(people, { agent: 'development' });
  const traveler = people.get('agent')!;
  advanceTravelers(people, 850);
  expect(traveler.step?.corridor).toBe(true);
  const displaced = { ...traveler.point, y: traveler.point.y + 4 };
  traveler.point = displaced;
  move(people, { agent: 'research' });
  expect(traveler.walk?.legs[0].from).toMatchObject(displaced);
  advanceTravelers(people, 4000);
  expect(traveler.point).toEqual(destination('research').point);
});

test('opposing walkers move to opposite sides and return to their stations', () => {
  const people = new Map<string, Traveler>();
  move(people, { one: 'meeting', two: 'development' });
  move(people, { one: 'development', two: 'meeting' });
  for (let i = 0; i < 63; i++) advanceTravelers(people, 16);
  const [one, two] = [...people.values()];
  expect(one.offset.y).toBeGreaterThan(3);
  expect(two.offset.y).toBeLessThan(-3);
  advanceTravelers(people, 1000);
  expect(displayedPoint(one)).toEqual(destination('development').point);
  expect(displayedPoint(two)).toEqual(destination('meeting').point);
});

test('interprets waiting and organization state without changing the recorded room', () => {
  const agent = (status: string): Agent => ({
    status: { value: status, mode: 'live', event_id: 'status' },
    room: { value: 'development', mode: 'live', event_id: 'room' },
    role: null, model: null, task_ids: [], usage: [],
  });
  for (const status of ['IDLE', 'waiting']) {
    const waiting = agent(status);
    expect(displayDestination(waiting).room).toBe('lounge');
    expect(displayDestination(waiting, undefined, true).room).toBe('development');
    expect(waiting.room.value).toBe('development');
  }
  for (const status of ['blocked', 'FAILED']) {
    expect(displayDestination(agent(status))).toEqual({ room: 'development', stationary: true });
    expect(displayDestination(agent(status), 'stopped').room).toBe('lounge');
  }
  expect(displayDestination(agent('working')).room).toBe('development');
});

test('plays recorded movement, selects a moving agent, and honors reduced motion at 375px', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.clock.install();
  await page.goto('/');
  const timeline = page.getByRole('region', { name: '時系列イベント' });
  const map = page.getByRole('region', { name: 'コロニーマップ' });
  const seek = timeline.getByRole('slider', { name: '再生位置' });
  const toggle = map.getByRole('button', { name: 'アニメーションを無効化' });
  const canvas = map.locator('canvas');
  const pixels = async () => createHash('sha256')
    .update(await canvas.evaluate(node => node.toDataURL())).digest('hex');

  await timeline.getByRole('button', { name: 'リプレイを開く' }).click();
  await expect(timeline.getByText('カーソル 1', { exact: true })).toBeVisible();
  await page.clock.pauseAt(new Date(Date.now() + 1000));
  await timeline.getByRole('button', { name: '再生', exact: true }).click();
  await page.clock.runFor(1000);
  await expect(timeline.getByText('カーソル 2', { exact: true })).toBeVisible();
  const start = await pixels();
  await timeline.getByRole('button', { name: '一時停止', exact: true }).click();
  await page.clock.runFor(1200);
  expect(await pixels()).not.toBe(start);

  const shirt = await canvas.evaluate(node => {
    const { width, height } = node;
    const data = node.getContext('2d')!.getImageData(0, 0, width, height).data;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i] === 130 && data[i + 1] === 219 && data[i + 2] === 158) {
        const pixel = i / 4;
        return { x: (pixel % width + 0.5) * node.clientWidth / width,
          y: (Math.floor(pixel / width) + 0.5) * node.clientHeight / height };
      }
    }
    throw new Error('Moving character shirt was not drawn');
  });
  await canvas.tap({ position: shirt });
  await expect(map.getByRole('button', { name: /^worker / })).toHaveAttribute('aria-pressed', 'true');
  const walking = await pixels();
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await expect(toggle).toBeDisabled();
  await expect(toggle).toHaveAttribute('aria-pressed', 'true');
  const settled = await pixels();
  expect(settled).not.toBe(walking);
  await page.clock.runFor(1000);
  expect(await pixels()).toBe(settled);

  await seek.fill('1');
  await expect(timeline.getByText('カーソル 1', { exact: true })).toBeVisible();
  await seek.fill('2');
  await expect(timeline.getByText('カーソル 2', { exact: true })).toBeVisible();
  expect(await pixels()).toBe(settled);
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await expect(toggle).toBeEnabled();
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-pressed', 'true');
  await toggle.click();
  await timeline.getByRole('button', { name: '再生', exact: true }).click();
  await page.clock.runFor(1000);
  await expect(timeline.getByText('カーソル 3', { exact: true })).toBeVisible();
  await expect(map.getByRole('button', { name: /^worker /, pressed: true })).toContainText('ラウンジ');
  const leaving = await pixels();
  await timeline.getByRole('button', { name: '一時停止', exact: true }).click();
  await page.clock.runFor(4000);
  const lounge = await pixels();
  expect(lounge).not.toBe(leaving);
  await toggle.click();
  const staticLounge = await pixels();
  await seek.fill('2');
  await expect(timeline.getByText('カーソル 2', { exact: true })).toBeVisible();
  await seek.fill('3');
  await expect(timeline.getByText('カーソル 3', { exact: true })).toBeVisible();
  expect(await pixels()).toBe(staticLounge);
});
