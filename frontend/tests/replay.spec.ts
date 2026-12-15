import { expect, test } from '@playwright/test';

test('filters events by individual, task, and type and shows recorded details', async ({ page }) => {
  await page.goto('/');
  const timeline = page.getByRole('region', { name: '時系列イベント' });
  const rows = timeline.locator('li');
  await expect(rows).toHaveCount(8);
  await timeline.getByLabel('個体', { exact: true }).selectOption('worker');
  await expect(rows).toHaveCount(5);
  await timeline.getByLabel('タスク', { exact: true }).selectOption('task-a');
  await expect(rows).toHaveCount(3);
  await timeline.getByLabel('種類', { exact: true }).selectOption('verification.completed');
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText('event-8');

  await page.getByRole('button', { name: /^worker / }).click();
  const details = page.getByRole('region', { name: '個体の詳細' });
  await expect(details.getByText('implement', { exact: true })).toBeVisible();
  await expect(details.getByText('task-a', { exact: true }).first()).toBeVisible();
  await details.getByText('記憶・振り返り').click();
  await expect(details.getByText('artifact:memory').filter({ visible: true })).toBeVisible();
  await details.getByText('関連タスク・根拠・Git／CI').click();
  await expect(details.getByRole('link', { name: /actions\/runs\/1/ })).toHaveAttribute(
    'href', 'https://github.com/example/replay/actions/runs/1',
  );
  const discussions = page.getByRole('region', { name: '会話・意思決定' });
  await expect(discussions.getByText('テスト結果を確認しました')).toBeVisible();
  await expect(discussions.getByText('少数意見')).toBeVisible();
});

test('seeks and replays projected WAITING at the selected speed using only reads', async ({ page }) => {
  const reads: string[] = [];
  const unexpected: string[] = [];
  page.on('request', request => {
    const url = new URL(request.url());
    if (!url.pathname.startsWith('/api/')) return;
    const target = request.method() + ' ' + url.pathname;
    if (!/^GET \/api\/(projects|projects\/replay\/(snapshot\/ui|events|events\/stream))$/.test(target)) {
      unexpected.push(target);
    }
    if (url.searchParams.has('through')) reads.push(url.searchParams.get('through')!);
  });

  await page.clock.install();
  await page.goto('/');
  const timeline = page.getByRole('region', { name: '時系列イベント' });
  await expect(timeline.getByText('カーソル 8')).toBeVisible();
  await page.getByRole('button', { name: /^worker / }).click();
  await timeline.getByRole('button', { name: 'リプレイを開く' }).click();
  await expect(timeline.getByText('カーソル 1')).toBeVisible();
  const controls = page.getByRole('group', { name: 'プロジェクト制御' });
  for (const label of ['一時停止', '再開', '停止']) {
    await expect(controls.getByRole('button', { name: label, exact: true })).toBeDisabled();
  }
  await expect(page.getByRole('button', { name: '目標を更新' })).toHaveCount(0);
  await expect(page.getByRole('region', { name: '会話・意思決定' })).not.toContainText('承認');

  const seek = timeline.getByRole('slider', { name: '再生位置' });
  await seek.fill('4');
  await expect(timeline.getByText('カーソル 4')).toBeVisible();
  await expect(page.locator('header')).toContainText('待機 (WAITING)');
  const agentStatus = page.getByRole('region', { name: '個体の詳細' }).locator('[data-status]');
  await expect(agentStatus).toHaveAttribute('data-status', 'WAITING');
  await expect(agentStatus).toHaveText('待機 (WAITING)');
  await expect(page.locator('[data-room]')).toHaveAttribute('data-room', 'lounge');

  await page.clock.pauseAt(new Date(Date.now() + 1000));
  await timeline.getByRole('button', { name: '再生', exact: true }).click();
  await page.clock.runFor(500);
  await expect(seek).toHaveValue('4');
  await timeline.getByLabel('速度').selectOption('4');
  await page.clock.runFor(250);
  await expect(timeline.getByText('カーソル 5')).toBeVisible();
  await timeline.getByRole('button', { name: '一時停止', exact: true }).click();
  await page.clock.runFor(2000);
  await expect(seek).toHaveValue('5');

  await seek.fill('7');
  await expect(timeline.getByText('カーソル 7')).toBeVisible();
  await timeline.getByRole('button', { name: '再生', exact: true }).click();
  await page.clock.runFor(250);
  await expect(timeline.getByText('カーソル 8')).toBeVisible();
  await expect(page.getByRole('region', { name: '会話・意思決定' })).toContainText('承認');
  await expect(timeline.getByRole('button', { name: '再生', exact: true })).toBeVisible();
  await timeline.getByRole('button', { name: '最新の観察に戻る' }).click();
  await expect(timeline.getByRole('button', { name: 'リプレイを開く' })).toBeVisible();
  expect(reads).toEqual(['1', '4', '5', '7', '8']);
  expect(unexpected).toEqual([]);
});

test('sends local commands and displays their audited results', async ({ page }) => {
  await page.goto('/');
  const controls = page.getByRole('group', { name: 'プロジェクト制御' });
  const state = page.locator('header .metrics dd').first();
  const pause = controls.getByRole('button', { name: '一時停止', exact: true });

  await expect(pause).toBeEnabled();
  const paused = page.waitForResponse(response => response.url().endsWith('/commands'));
  await pause.click();
  expect((await paused).status()).toBe(200);
  await expect(state).toHaveText('一時停止');
  await controls.getByRole('button', { name: '再開', exact: true }).click();
  await expect(state).toHaveText('待機 (WAITING)');
  await controls.getByRole('button', { name: '停止', exact: true }).click();
  await expect(state).toHaveText('停止');

  const goal = 'ブラウザーから更新した目標';
  await page.getByLabel('新しい目標').fill(goal);
  await page.getByRole('button', { name: '目標を更新' }).click();
  await expect(page.locator('main > .goal')).toContainText(goal);

  const response = await page.request.get('/api/projects/replay/events?after=8');
  expect(response.ok()).toBe(true);
  const { events } = await response.json();
  expect(events.map((event: { payload: { command: string } }) => event.payload.command))
    .toEqual(['pause', 'resume', 'stop', 'set_goal']);
});

test('ignores unknown event types and payload additions while keeping later events', async ({ page }) => {
  const response = await page.request.get('/api/projects/replay/events?after=0');
  const json = await response.json();
  json.events[0].type = 'future.addition';
  json.events[1].payload.future = { note: 'future-only' };
  await page.route('**/events?after=0', route => route.fulfill({ json }));
  await page.goto('/');
  const timeline = page.getByRole('region', { name: '時系列イベント' });
  await expect(timeline.getByText('event-2', { exact: true })).toBeVisible();
  await expect(timeline.getByText('event-1', { exact: true })).toHaveCount(0);
  await expect(timeline).toContainText('event-8');
  await expect(timeline).not.toContainText('future-only');
});
