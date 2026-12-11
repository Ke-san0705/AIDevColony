import { expect, test } from '@playwright/test';
import type { Agent, Fact } from '../src/colony';
import { characterState, characterTone, characterTones } from '../src/officeCharacters';
import type { CharacterDirection } from '../src/officeCharacters';

const fact = <T,>(value: T): Fact<T> => ({ value, mode: 'demo', event_id: 'character-fixture' });
const agent = (role: string, status?: string): Agent => ({
  role: fact(role), status: status ? fact(status) : null, room: fact('lounge'),
  model: null, usage: [], task_ids: [],
});

test('keeps base role colors and rotates colors for additional individuals', () => {
  const planner = characterTone(agent('propose'));
  for (const alias of ['proposer', 'plan', 'planner']) {
    expect(characterTone(agent(alias))).toBe(planner);
  }
  expect(characterTone(agent('implementer'))).toBe(characterTone(agent('implement')));
  expect(characterTone(agent('reviewer'))).toBe(characterTone(agent('review')));
  const agents = {
    a: agent('propose'), b: agent('implement'), c: agent('review'),
    d: agent('propose'), e: agent('another-role'),
  };
  const tones = characterTones(agents);
  expect(tones.get('a')).toBe('#9cc7ed');
  expect(tones.get('b')).toBe('#82db9e');
  expect(tones.get('c')).toBe('#ebd08b');
  expect(new Set(tones.values()).size).toBe(5);
  expect(tones).toEqual(characterTones({ e: agents.e, d: agents.d, ...agents }));
});

test('draws expressions from known status and eight distinct views', async ({ page }) => {
  const statuses = [undefined, 'WAITING', 'WORKING', 'BLOCKED', 'FAILED', 'STOPPED', 'SLEEPING', 'unknown'];
  const expressions = statuses.map(status => characterState(agent('propose', status), false).expression);
  expect(expressions).toEqual(['normal', 'normal', 'focused', 'blocked', 'failed', 'failed', 'sleeping', 'normal']);
  expect(characterState(agent('propose', 'WORKING'), true).expression).toBe('normal');
  expect(characterState(agent('propose', 'WORKING'), false, 'PAUSED').expression).toBe('normal');
  expect(characterState(agent('propose', 'WORKING'), false, 'STOPPED').expression).toBe('sleeping');

  await page.goto('/');
  const directions: CharacterDirection[] = ['n', 'ne', 'e', 'se', 's', 'sw', 'w', 'nw'];
  // Vite serves the same renderer that the map imports.
  const moduleUrl = '/src/officeCharacters.ts';
  const images = await page.evaluate(async ({ moduleUrl, directions, expressions }) => {
    const { drawCharacter } = await import(/* @vite-ignore */ moduleUrl) as typeof import('../src/officeCharacters');
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d')!;
    function render(direction: CharacterDirection, expression: (typeof expressions)[number]) {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      drawCharacter(ctx, { x: 100, y: 120 }, 3, expression, '#9cc7ed', false, direction);
      const pixels = ctx.getImageData(70, 40, 60, 28).data;
      let eyePixels = 0;
      for (let i = 0; i < pixels.length; i += 4) {
        if (pixels[i] === 22 && pixels[i + 1] === 26 && pixels[i + 2] === 33) eyePixels++;
      }
      return { eyePixels, image: canvas.toDataURL() };
    }
    return {
      views: directions.map(direction => render(direction, 'normal')),
      expressions: expressions.map(expression => render('s', expression).image),
    };
  }, { moduleUrl, directions, expressions });
  expect(new Set(images.views.map(({ image }) => image)).size).toBe(8);
  for (const index of [0, 1, 7]) expect(images.views[index].eyePixels).toBe(0);
  for (const index of [2, 3, 4, 5, 6]) expect(images.views[index].eyePixels).toBeGreaterThan(0);
  expect(new Set(images.expressions).size).toBe(5);
});
