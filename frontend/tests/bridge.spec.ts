import { expect, test } from '@playwright/test';

test('shows live bridge states and providers with static waiting on a 375px viewport', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  const facts = (value: string, event_id: string) => ({ value, event_id, mode: 'live' });
  const roster = [
    ['implementer', 'codex-bridge', 'development', 'implement'],
    ['reviewer', 'claude-bridge', 'verification', 'review'],
  ];
  const view = {
    mode: facts('live', '2'), last_sync_cursor: 100, discussions: {}, budget: {},
    agents: Object.fromEntries(roster.map(([id, provider, room], index) => {
      const eventId = String(index + 1);
      return [id, { provider: facts(provider, eventId), room: facts(room, eventId), usage: [], task_ids: [] }];
    })),
    tasks: {},
  };
  const events = roster.map(([agent_id, provider, , operation], index) => ({
    agent_id, event_id: String(index + 1), mode: 'live', type: 'tool.started',
    timestamp: new Date().toISOString(), sequence: index + 1, task_id: 'fixture',
    payload: { provider, operation, bridge_request_key: String(index) },
  }));
  await page.route('**/api/projects/replay/snapshot/ui', route => route.fulfill({ json: view }));
  await page.route('**/api/projects/replay/events?after=*', route => {
    const after = new URL(route.request().url()).searchParams.get('after');
    return route.fulfill({ json: { events: after === '0' ? events : [] } });
  });
  let state = 'waiting';
  await page.route('**/api/projects/replay/bridge', route => route.fulfill({ json: {
    implementer: { provider: 'codex-bridge', event_id: '1', state },
    reviewer: { provider: 'claude-bridge', event_id: '2', state: 'waiting' },
  } }));
  await page.goto('/');
  const implementer = page.getByRole('button', { name: /^implementer / });
  const reviewer = page.getByRole('button', { name: /^reviewer / });
  await expect(implementer).toContainText('codex-bridge');
  await expect(implementer).toContainText('橋渡し待ち');
  await expect(reviewer).toContainText('claude-bridge');
  await expect(reviewer).toContainText('橋渡し待ち');
  expect((await implementer.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);

  const canvas = page.locator('canvas');
  const frame = () => canvas.evaluate(el => el.toDataURL());
  const waitingFrame = await frame();
  const later = await canvas.evaluate(async el => {
    for (let i = 0; i < 12; i++) await new Promise(requestAnimationFrame);
    return el.toDataURL();
  });
  expect(later).toBe(waitingFrame);

  state = 'running';
  await expect(implementer).toContainText('橋渡し実行中');
  await expect(reviewer).toContainText('橋渡し待ち');
  await expect.poll(frame).not.toBe(waitingFrame);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await expect(page.getByRole('button', { name: 'アニメーションを無効化' })).toBeDisabled();
  await implementer.click();
  await expect(page.getByRole('region', { name: '個体の詳細' })).toContainText('implementer');
});
