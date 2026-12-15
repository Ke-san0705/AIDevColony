import { useEffect, useState } from 'react';
import { get, type ColonyEvent, type View } from './colony';

// Play the recorded demo operations while the visitor is watching the introduction.
// Stop as soon as the project changes or the visitor starts connecting an AI.
export function useDemoPreview(enabled: boolean, timeline: ColonyEvent[]) {
  const [frame, setFrame] = useState<View>();
  const [dismissed, dismiss] = useState(false);
  const active = enabled && !dismissed && timeline.length > 0 && timeline.every(e => e.mode === 'demo');
  useEffect(() => {
    if (!active) return;
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    if (motion.matches) return;
    const controller = new AbortController();
    const stop = () => dismiss(true);
    motion.addEventListener('change', stop);
    let timer: number | undefined;
    const frames = timeline.filter(e => e.type === 'tool.started').slice(0, 3);
    if (frames.length) {
      Promise.all(frames.map(e => get<View>(
        '/api/projects/local-demo/snapshot/ui?through=' + e.sequence, controller.signal,
      ))).then(views => {
        if (controller.signal.aborted) return;
        let index = 0;
        setFrame(views[index]);
        timer = window.setInterval(() => setFrame(views[++index % views.length]), 3000);
      }).catch(() => { if (!controller.signal.aborted) stop(); });
    }
    return () => {
      controller.abort();
      window.clearInterval(timer);
      motion.removeEventListener('change', stop);
    };
  }, [active, timeline]);
  return { frame: active ? frame : undefined, finish: () => dismiss(true) };
}

const providers = {
  'codex-cli': {
    name: 'Codex CLI', login: 'ChatGPT',
    install: 'https://developers.openai.com/codex/cli/',
    guide: 'https://developers.openai.com/codex/auth/',
  },
  'claude-code-cli': {
    name: 'Claude Code CLI', login: 'Claude.ai',
    install: 'https://code.claude.com/docs/ja/setup',
    guide: 'https://code.claude.com/docs/ja/authentication',
  },
};
type Provider = keyof typeof providers;
type Detection = { name?: string; login?: string; warning?: string; provider: Provider; status: string; version: string | null };
const messages: Record<string, string> = {
  removed: '提供終了のため停止しました。',
  missing: '見つかりません。導入後に戻って再検出してください。',
  logout: 'ログインが必要です。ログイン後に再検出してください。',
  key: 'APIキーによる課金を避けるため停止しました。定額のアカウントでログインしてください。',
  unconfirmed: '定額のログインを確認できません。課金を避けるため停止しました。',
  limit: '利用枠の上限です。時間をおいて再検出してください。',
  budget: '今日の実行回数の上限です。',
  stopped: '箱庭が停止しています。',
  failed: '確認できませんでした。再検出してください。',
  busy: '別の課題が進行中です。',
  approved: '確認が終わりました。テストに合格し、AIも承認しました。',
  rejected: '確認が終わりました。修正が必要です。',
};

async function post(action: string, body = {}) {
  const response = await fetch('/api/desktop/' + action, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error();
  return response.json();
}

export function Wizard({ enabled, finish }: { enabled: boolean; finish: () => void }) {
  const [selected, select] = useState<Provider>();
  const [saved, remember] = useState<Provider>();
  const [results, show] = useState<Detection[]>([]);
  const [step, setStep] = useState('loading');
  const [message, report] = useState('');
  useEffect(() => {
    post('settings').then(({ reviewer, warning }) => {
      report(warning ?? '');
      remember(reviewer || undefined);
      select(reviewer || undefined);
    })
      .catch(() => report('前回の設定を読み込めません。')).finally(() => setStep('home'));
  }, []);
  const ready = results.filter(item => item.status === 'ready');
  async function detect() {
    finish();
    setStep('checking');
    report('');
    show([]);
    try {
      const found: Detection[] = await post('detect');
      show(found);
      if (!selected) select(found.find(item => item.status === 'ready')?.provider);
    } catch { report(messages.failed); }
    setStep('choose');
  }
  async function run() {
    setStep('running');
    report('');
    try {
      const { status, warning } = await post('practice', { reviewer: selected });
      report(warning || messages[status] || messages.failed);
      const settings = await post('settings').catch(() => null);
      if (settings) remember(settings.reviewer || undefined);
    } catch { report('結果を受け取れませんでした。箱庭で状態を確認してください。'); }
    show([]);
    setStep('done');
  }
  return <section className="wizard" key={step} aria-label="練習課題">
    {step === 'home' && <>
      <span>デモの箱庭です。{saved ? '前回の確認担当は' + providers[saved].name + 'です。' : 'まずは動きを眺めてみましょう。'}</span>
      <button className="primary" onClick={detect}>{saved ? '接続を再確認' : '自分のAIをつなぐ'}</button>
    </>}
    <span role="status">{step === 'checking' ? 'このパソコンを確認中…' :
      step === 'running' && selected ? providers[selected].name + ' で練習課題を処理中…' : message}</span>
    {results.map(({ provider, version, status, name, login, warning }) => {
      const ai = providers[provider];
      return <div className="detection" key={provider}>
        <strong>{name ?? ai.name} {version ?? (status === 'missing' ? '' : '（版は不明）')}</strong>
        {warning && <span role="alert">{warning}</span>}
        <span>{status === 'ready' ? (login ?? ai.login) + ' でログイン済み' : messages[status]}</span>
        {['missing', 'logout', 'key', 'unconfirmed'].includes(status) &&
          <a href={status === 'missing' ? ai.install : ai.guide} target="_blank" rel="noreferrer">
            {status === 'missing' ? '公式の導入手順' : '公式のログイン手順'} ↗</a>}
      </div>;
    })}
    {step === 'choose' && ready.length > 0 && <>
      <label>確認担当 <select value={selected ?? ''} onChange={e => select(e.target.value as Provider)}>
        {!ready.some(item => item.provider === selected) && <option value="">選んでください</option>}
        {ready.map(({ provider, name }) => <option key={provider} value={provider}>{name ?? providers[provider].name}</option>)}
      </select></label>
      <span>18歳を成人とする修正を確認します。提案・作業はデモです。練習用のコピーだけを使い、rootless Dockerが利用できればL2 隔離検証、利用できなければL1 簡易検証（隔離なし）を行います。</span>
      <button className="primary" disabled={!enabled || !ready.some(item => item.provider === selected)}
        onClick={run}>1課題を回す</button>
    </>}
    {(step === 'choose' || step === 'done') && <>
      <button className={ready.length ? '' : 'primary'} onClick={detect}>再検出</button>
      <button onClick={() => { show([]); report(''); setStep('home'); }}>箱庭に戻る</button>
    </>}
  </section>;
}
