import { expect, test } from '@playwright/test';

for (const [level, reason, label] of [
  ['L0', 'mock_adapter', 'L0 デモ（シミュレーション）'],
  ['L1', 'docker_cli_missing', 'L1 簡易検証（隔離なし）・練習用のみ · Dockerが見つかりません'],
  ['L2', 'rootless_docker_confirmed', 'L2 隔離検証（rootless Docker）'],
  [null, 'isolation_unavailable_on_platform', '検証停止 · このOSでは隔離を利用できません'],
]) {
  test('verification event displays ' + label, async ({ page }) => {
    const event = {
      type: 'verification.completed', event_id: 'check', sequence: 1,
      mode: level === 'L2' ? 'live' : 'demo', timestamp: new Date().toISOString(),
      payload: { level, reason, passed: !!level },
    };
    await page.route('**/api/projects/replay/events?after=*', route =>
      route.fulfill({ json: { events: [event] } }));
    await page.goto('/');
    await expect(page.getByLabel('検証の保証レベル')).toHaveText('直近の検証 · ' + label);
  });
}
