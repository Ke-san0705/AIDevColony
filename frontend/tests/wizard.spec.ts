import { expect, test } from '@playwright/test';

test('desktop starts in demo and runs only the selected reviewer', async ({ page }) => {
  await page.route('http://127.0.0.1:15173/', async route => {
    const response = await route.fetch();
    const body = (await response.text()).replace('<head>', '<head><meta name="adc-desktop" content="1">');
    await route.fulfill({ response, body });
  });
  // The replay command test stops the shared project. Give this browser its own
  // running demo state while retaining the server's event cursor for SSE.
  await page.route('**/api/projects', route => route.fulfill({
    json: [{ project_id: 'replay', state: 'RUNNING', repo_ref: 'local/demo', goal: '' }],
  }));
  await page.route('**/api/projects/replay/snapshot/ui', async route => {
    const response = await route.fetch();
    await route.fulfill({ json: { ...await response.json(), organization_state: null } });
  });
  let detections = 0;
  let reviewer: string | null = null;
  await page.route('**/api/desktop/settings', route => route.fulfill({ json: { reviewer } }));
  await page.route('**/api/desktop/detect', route => {
    detections++;
    return route.fulfill({ json: [
      { provider: 'codex-cli', version: '1.2.3', warning: '未確認バージョンです。', status: detections === 1 ? 'key' : 'ready' },
      { provider: 'claude-code-cli', version: null, status: detections === 1 ? 'missing' : 'ready' },
    ] });
  });
  await page.route('**/api/desktop/practice', route => {
    reviewer = route.request().postDataJSON().reviewer;
    return route.fulfill({ json: { status: 'limit' } });
  });
  await page.goto('/');
  const wizard = page.getByRole('region', { name: '練習課題' });
  await expect(page.locator('header')).toContainText('DEMO');
  expect(detections).toBe(0);
  await wizard.getByText('自分のAIをつなぐ').click();
  await expect(wizard).toContainText('課金を避ける');
  await expect(wizard.getByRole('alert')).toContainText('未確認バージョン');
  await expect(wizard.getByText('公式の導入手順', { exact: false })).toBeVisible();
  await expect(wizard.getByText('1課題を回す')).toHaveCount(0);
  await wizard.getByRole('button', { name: '再検出' }).click();
  await expect(wizard.getByRole('combobox')).toHaveValue('codex-cli');
  await wizard.getByRole('combobox').selectOption('claude-code-cli');
  await wizard.getByText('1課題を回す').click();
  await expect(wizard).toContainText('利用枠の上限');
  expect(reviewer).toBe('claude-code-cli');
  await page.reload();
  await expect(wizard).toContainText('前回の確認担当はClaude Code CLI');
  await wizard.getByText('接続を再確認').click();
  await expect(wizard.getByRole('combobox')).toHaveValue('claude-code-cli');
});

test('a retired saved reviewer requires explicit replacement', async ({ page }) => {
  await page.route('http://127.0.0.1:15173/', async route => {
    const response = await route.fetch();
    const body = (await response.text()).replace('<head>', '<head><meta name="adc-desktop" content="1">');
    await route.fulfill({ response, body });
  });
  const warning = '提供終了のため停止しました。Claude Code CLI を手動で選択してください。';
  await page.route('**/api/desktop/settings', route => route.fulfill({
    json: { reviewer: 'codex-cli', warning },
  }));
  await page.route('**/api/desktop/detect', route => route.fulfill({ json: [
    { provider: 'codex-cli', version: null, status: 'removed', warning },
    { provider: 'claude-code-cli', version: '1.2.3', status: 'ready' },
  ] }));
  await page.goto('/');
  const wizard = page.getByRole('region', { name: '練習課題' });
  await expect(wizard).toContainText(warning);
  await wizard.getByText('接続を再確認').click();
  await expect(wizard.getByRole('alert')).toContainText(warning);
  await expect(wizard.getByRole('combobox')).toHaveValue('');
  await expect(wizard.getByText('1課題を回す')).toBeDisabled();
});
