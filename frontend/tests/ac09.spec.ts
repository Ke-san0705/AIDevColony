import { writeFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';
import type { ColonyEvent } from '../src/colony';

test.use({ hasTouch: true });

const live = !!process.env.ADC_LIVE_DB;
const mode = live ? 'live' : 'demo';
const project = live ? 'local-discovery' : 'local-demo';
const base = '/api/projects/' + project;

test(`AC-09 ${mode}: shows recorded facts, catches up, and reproduces the view`, async ({
  page, context, request,
}, info) => {
  const apiMethods: string[] = [];
  const cursors: string[] = [];
  page.on('request', req => {
    const url = new URL(req.url());
    if (url.pathname.startsWith('/api/') && req.method() !== 'GET') apiMethods.push(req.method());
    if (url.pathname === base + '/events') cursors.push(url.searchParams.get('after') ?? '');
  });

  async function history() {
    const response = await request.get(base + '/events?after=0');
    expect(response.ok()).toBe(true);
    return (await response.json()).events as ColonyEvent[];
  }

  const original = await history();
  const lastSeen = original.at(-1)!;
  expect(lastSeen.mode).toBe(mode);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  const timeline = page.getByRole('region', { name: '時系列イベント' });
  const map = page.getByRole('region', { name: 'コロニーマップ' });
  const agentRow = (id: string) => map.getByRole('button').filter({
    has: page.getByText(id, { exact: true }),
  });
  const details = page.getByRole('region', { name: '個体の詳細' });
  const conversations = page.getByRole('region', { name: '会話・意思決定' });
  const header = page.locator('header');
  const connection = page.locator('main > .connection');
  const cursor = (sequence: number) => timeline.getByText('カーソル ' + sequence, { exact: true });

  for (const panel of [header, map]) {
    await expect(panel.getByText(mode.toUpperCase(), { exact: true })).toBeVisible();
    await expect(panel.getByText(live ? 'DEMO' : 'LIVE', { exact: true })).toHaveCount(0);
  }
  await expect(connection).toContainText('接続済み');
  await expect(cursor(lastSeen.sequence)).toBeVisible();
  const initialAgent = original.find(event =>
    event.type === 'tool.completed' && event.payload.operation === 'propose',
  )!;
  await agentRow(initialAgent.agent_id!).click();
  const sync = header.locator('dd').last();
  const lastSync = await sync.innerText();

  await context.setOffline(true);
  // Chromium's offline emulation blocks new requests but leaves open SSE sockets alive.
  const drop = await request.post('http://127.0.0.1:18765/_test/disconnect');
  expect(await drop.json()).toEqual({ closed: 1 });
  await expect(connection).toContainText('接続切断');
  await expect(header).toContainText('状態未確認');
  await expect(details.locator('.details dd').nth(1)).toHaveText('状態未確認');
  await expect(sync).toHaveText(lastSync);
  expect(lastSync).not.toBe('未同期');

  const advance = await request.post('http://127.0.0.1:18765/_test/advance');
  expect(advance.ok()).toBe(true);
  const events = await history();
  expect(events.length).toBeGreaterThan(original.length);
  expect(events.slice(0, original.length)).toEqual(original);
  expect(events.every(event => event.mode === mode)).toBe(true);
  const last = events.at(-1)!;
  await expect(cursor(lastSeen.sequence)).toBeVisible();
  await expect(timeline.getByText(last.event_id, { exact: true })).toHaveCount(0);
  await page.screenshot({ path: info.outputPath('disconnected.png') });

  const beforeReconnect = cursors.length;
  await context.setOffline(false);
  await expect(connection).toContainText('接続済み', { timeout: 12_000 });
  await expect(cursor(last.sequence)).toBeVisible();
  expect(cursors.slice(beforeReconnect)).toContain(String(lastSeen.sequence));

  async function assertTimeline() {
    const more = timeline.getByRole('button', { name: '以前のイベントを表示' });
    while (await more.isVisible()) await more.click();
    await expect(timeline.locator('ol > li > code')).toHaveText(
      events.map(event => event.event_id).reverse(),
    );
  }

  const review = events.findLast(event => event.type === 'task.review.completed')!;
  const verification = events.findLast(event =>
    event.type === 'verification.completed' && event.task_id === review.task_id && event.payload.passed === true,
  )!;
  const taskState = events.findLast(event => event.type === 'task.state.changed' && event.task_id === review.task_id)!;
  const checkpoint = events.findLast(event => event.type === 'run.checkpointed')!;
  expect(checkpoint.payload.state).toBe(live ? 'SUCCEEDED' : 'WAITING');
  expect(taskState.payload.to).toBe('SUCCEEDED');
  expect(review.agent_id).toBeTruthy();
  const discussionEvents = events.filter(event =>
    ['discussion.started', 'message.recorded', 'decision.made'].includes(event.type));
  const messages = discussionEvents.filter(event => event.type === 'message.recorded');
  if (!live) expect(messages.length).toBeGreaterThan(0);

  async function assertRecordedView() {
    await expect(cursor(last.sequence)).toBeVisible();
    await expect(header).toContainText(live ? 'SUCCEEDED' : '待機 (WAITING)');
    await agentRow(review.agent_id!).click();
    await expect(details.locator('[data-room]')).toHaveText('検証室');
    await expect(details.locator('.details code')).toHaveText(review.event_id);
    const status = events.findLast(event =>
      event.agent_id === review.agent_id && (event.type === 'agent.status.changed' ||
      (event.type === 'agent.created' && typeof event.payload.status === 'string')),
    );
    if (status) {
      await expect(details.locator('[data-status]')).toHaveAttribute(
        'data-status', String(status.payload.to ?? status.payload.status),
      );
    } else {
      await expect(details.locator('.details dd').nth(1)).toHaveText('記録なし');
    }
    const taskDetails = details.locator('details').filter({
      has: page.getByText('関連タスク・根拠・Git／CI', { exact: true }),
    });
    if (await taskDetails.getAttribute('open') === null) await taskDetails.locator('summary').click();
    const task = taskDetails.locator('li').filter({ has: page.getByText(review.task_id!, { exact: true }) });
    await expect(task).toContainText(String(taskState.payload.to));
    const evidence = task.locator('p').filter({ hasText: verification.event_id });
    await expect(evidence).toContainText('検証成功');
    if (live) {
      expect(verification.payload.test_sha).toMatch(/^[a-f0-9]{40}$/);
      await expect(evidence).toContainText(String(verification.payload.test_sha));
    }
    await expect(conversations.locator('li > code')).toHaveText(
      discussionEvents.map(event => event.event_id).reverse(),
    );
    for (const event of discussionEvents) {
      const row = conversations.locator('li').filter({ hasText: event.event_id });
      for (const key of ['topic', 'summary', 'intent', 'decision'] as const) {
        if (typeof event.payload[key] === 'string') await expect(row).toContainText(event.payload[key]);
      }
      for (const ref of (event.payload.evidence_refs as string[] | undefined) ?? []) {
        await expect(row).toContainText(ref);
      }
    }
    if (!discussionEvents.length) await expect(conversations).toContainText('記録された会話・意思決定はありません');
    await assertTimeline();
  }

  await assertRecordedView();
  const canvas = map.locator('canvas');
  const canvasPixels = await canvas.evaluate(node => node.toDataURL());
  expect(canvasPixels.length).toBeGreaterThan(1000);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: info.outputPath('reconnected.png') });

  await page.reload();
  await expect(cursor(last.sequence)).toBeVisible();
  await timeline.getByRole('button', { name: 'リプレイを開く' }).click();
  const seek = timeline.getByRole('slider', { name: '再生位置' });
  if (messages.length && messages[0].agent_id) {
    const message = messages[0];
    await seek.fill(String(events.indexOf(message) + 1));
    await expect(cursor(message.sequence)).toBeVisible();
    await agentRow(message.agent_id!).click();
    await expect(details.locator('[data-room]')).toHaveText('会議室');
    await expect(details.locator('.details code')).toHaveText(message.event_id);
    await expect(conversations.getByText(message.event_id, { exact: true })).toBeVisible();
    await expect(timeline.getByText(last.event_id, { exact: true })).toHaveCount(0);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: info.outputPath('replay-meeting.png') });
  }
  await seek.fill(String(events.length));
  await expect(header.getByText('REPLAY', { exact: true })).toBeVisible();
  await expect(header.getByText('DEMO', { exact: true })).toHaveCount(live ? 0 : 1);
  await assertRecordedView();
  await expect.poll(() => canvas.evaluate(node => node.toDataURL())).toBe(canvasPixels);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: info.outputPath('replay.png') });
  const controls = page.getByRole('group', { name: 'プロジェクト制御' });
  for (const button of await controls.getByRole('button').all()) await expect(button).toBeDisabled();
  expect(apiMethods).toEqual([]);
  expect(await history()).toEqual(events);

  if (!live) {
    await page.setViewportSize({ width: 375, height: 812 });
    await seek.fill(String(original.length));
    await expect(cursor(lastSeen.sequence)).toBeVisible();
    const colors = [
      { id: 'demo-planner', rgb: [156, 199, 237] },
      { id: 'demo-implementer', rgb: [130, 219, 158] },
      { id: 'demo-reviewer', rgb: [235, 208, 139] },
    ];
    const shirtPosition = (rgb: number[]) => canvas.evaluate((node, rgb) => {
      const { width, height } = node;
      const pixels = node.getContext('2d')!.getImageData(0, 0, width, height).data;
      for (let i = 0; i < pixels.length; i += 4) {
        if (rgb.every((channel, offset) => pixels[i + offset] === channel)) {
          const pixel = i / 4;
          return {
            x: (pixel % width + 0.5) * node.clientWidth / width,
            y: (Math.floor(pixel / width) + 0.5) * node.clientHeight / height,
          };
        }
      }
      return null;
    }, rgb);
    async function tapShirt({ id, rgb }: (typeof colors)[number]) {
      await expect.poll(() => shirtPosition(rgb), { message: id }).not.toBeNull();
      await canvas.tap({ position: (await shirtPosition(rgb))! });
      await expect(agentRow(id)).toHaveAttribute('aria-pressed', 'true');
    }
    for (const character of colors) {
      await tapShirt(character);
      await expect(agentRow(character.id).locator('.agent-tone')).toHaveCSS(
        'background-color', 'rgb(' + character.rgb.join(', ') + ')');
      expect((await agentRow(character.id).boundingBox())!.height).toBeGreaterThanOrEqual(44);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
    await map.getByRole('button', { name: '拡大', exact: true }).click();
    const box = (await canvas.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 10, box.y + box.height / 2 + 10);
    await page.mouse.up();
    await tapShirt(colors[0]);
    await map.getByRole('button', { name: '表示位置と倍率をリセット' }).click();
    await expect(map.getByRole('button', { name: '表示位置と倍率をリセット' })).toHaveText('100%');
  }

  if (!live) {
    const start = events.find(event => event.type === 'tool.started' && event.payload.operation === 'implement')!;
    const end = events.find(event => event.type === 'tool.completed' &&
      event.agent_id === start.agent_id && event.sequence > start.sequence)!;
    const pixels = () => canvas.evaluate(node => node.toDataURL());
    const toggle = map.getByRole('button', { name: 'アニメーションを無効化' });
    await seek.fill(String(events.indexOf(start) + 1));
    await expect(cursor(start.sequence)).toBeVisible();
    await expect(agentRow(start.agent_id!)).toContainText('開発室');
    const reduced = await pixels();
    await page.waitForTimeout(250);
    expect(await pixels()).toBe(reduced);
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await expect(toggle).toBeEnabled();
    const working = await pixels();
    await expect.poll(pixels).not.toBe(working);
    await toggle.click();
    const disabled = await pixels();
    await page.waitForTimeout(250);
    expect(await pixels()).toBe(disabled);
    await toggle.click();
    await seek.fill(String(events.indexOf(end) + 1));
    await expect(cursor(end.sequence)).toBeVisible();
    const completed = await pixels();
    await page.waitForTimeout(250);
    expect(await pixels()).toBe(completed);
  }

  const manifest = info.outputPath('event-ids.json');
  await writeFile(manifest, JSON.stringify({
    mode, project, beforeDisconnect: lastSeen.sequence, afterReconnect: last.sequence,
    caughtUp: events.slice(original.length).map(event => event.event_id),
    room: review.event_id, status: checkpoint.event_id, taskState: taskState.event_id,
    discussions: discussionEvents.map(event => event.event_id), evidence: verification.event_id,
  }, null, 2) + '\n');
  await info.attach('event-ids', { contentType: 'application/json', path: manifest });
});
