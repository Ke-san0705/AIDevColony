import { useDemoPreview, Wizard } from './Wizard';
import { useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { officeActivities } from './officeActivity';
import { ColonyMap } from './ColonyMap';
import { statusLabel, time, useBridgeStates, useColony } from './colony';
import { AgentDetails, Discussions, assurance, githubRepository } from './Details';
import { Timeline, useReplay } from './Timeline';
import './style.css';

type Command = 'pause' | 'resume' | 'stop' | 'set_goal';
const controls = [
  ['pause', '一時停止'], ['resume', '再開'], ['stop', '停止'],
] as const;

function App() {
  const desktop = document.querySelector('meta[name="adc-desktop"]');
  async function exitApp() {
    try {
      const response = await fetch('/api/desktop/exit', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
      });
      if (!response.ok || !(await response.json()).stopping) throw new Error();
      setCommandMessage('終了を受け付けました。このタブを閉じてください。');
    } catch {
      setCommandMessage('終了を確認できません。');
    }
  }

  const { project, view: liveView, timeline, connection, syncedAt, empty } = useColony();
  const replay = useReplay(project?.project_id, timeline);
  const replaying = !!replay.position;
  const preview = useDemoPreview(!!desktop && !replaying && connection === 'connected' &&
    project?.project_id === 'local-demo' && !liveView?.organization_state, timeline);
  const view = replaying ? replay.view : preview.frame ?? liveView;
  const replayIndex = replay.position?.index;
  const previewCursor = preview.frame?.last_sync_cursor;
  const events = useMemo(() => {
    if (replayIndex !== undefined) return timeline.slice(0, replayIndex);
    // Ignored event types leave gaps in the recorded sequence.
    return previewCursor === undefined ? timeline : timeline.filter(e => e.sequence <= previewCursor);
  }, [replayIndex, previewCursor, timeline]);
  const repo = githubRepository(project?.repo_ref);
  const [selected, select] = useState('');
  const [goalInput, setGoalInput] = useState('');
  const [sending, setSending] = useState(false);
  const [commandMessage, setCommandMessage] = useState('');
  const delivery = useRef<{ request: string; key: string; sending: boolean } | null>(null);
  const canControl = !!project && !replaying && connection === 'connected' &&
    liveView?.mode?.value !== 'replay';
  const goal = view?.goal?.value ?? (replaying ? undefined : project?.goal);

  async function send(command: Command, newGoal?: string) {
    if (!canControl || !project || delivery.current?.sending) return;
    const url = '/api/projects/' + encodeURIComponent(project.project_id) + '/commands';
    const request = JSON.stringify({ url, command, goal: newGoal });
    const key = delivery.current?.request === request ? delivery.current.key : crypto.randomUUID();
    delivery.current = { request, key, sending: true };
    setSending(true);
    setCommandMessage('');
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ command, goal: newGoal, idempotency_key: key }),
      });
      if (response.status < 500) delivery.current = null;
      if (!response.ok) {
        setCommandMessage(`操作を適用できませんでした (HTTP ${response.status})`);
        return;
      }
      if (command === 'set_goal') setGoalInput('');
      setCommandMessage('操作を記録しました。');
    } catch {
      setCommandMessage('操作結果を確認できません。同じ操作を再送できます。');
    } finally {
      if (delivery.current) delivery.current.sending = false;
      setSending(false);
    }
  }

  const agents = view?.agents ?? {};
  const agent = Object.hasOwn(agents, selected) ? agents[selected] : undefined;
  const stale = !replaying && connection === 'disconnected';
  const organization = view?.organization_state?.value;
  const bridgeStates = useBridgeStates(project?.project_id, !replaying && connection === 'connected' &&
    view?.mode?.value === 'live' && Object.values(agents).some(item =>
      item.provider?.value === 'codex-bridge' || item.provider?.value === 'claude-bridge') &&
    (!organization || organization.toLowerCase() === 'running'));
  const activities = useMemo(() => officeActivities(agents, events, view?.tasks, organization?.toLowerCase(),
    !replaying && connection !== 'connected', bridgeStates),
    [agents, events, view?.tasks, organization, replaying, connection, bridgeStates]);
  const status = organization && organization.toLowerCase() !== 'running'
    ? organization : view?.activity_state?.value ?? organization ?? (replaying ? undefined : project?.state);
  const demo = view?.mode?.value === 'demo' ||
    Object.values(agents).some(item => item.room.mode === 'demo' || item.status?.mode === 'demo');
  const reviewing = desktop && !stale && !replaying && Object.values(agents).some(item =>
    item.status?.mode === 'live' && item.status.value === 'working' && item.role?.value === 'review');
  const latestCheck = useMemo(() => events.slice().reverse().find(
    event => event.type === 'verification.completed'), [events]);
  const badge = <>{reviewing && <span className="badge">自分のAIが確認中</span>}
    {!desktop && !replaying && view?.mode?.value === 'live' && <span className="badge">LIVE</span>}
    {(replaying || view?.mode?.value === 'replay') && <span className="badge">REPLAY</span>}
    {demo && <span className="badge demo">DEMO</span>}</>;
  return <>
    <header>
      <div className="identity">
        <span className="logo" aria-hidden="true">◈</span>
        <div><h1>AI Dev Colony</h1><div className="muted">{project?.project_id ?? 'コロニー観察'}</div></div>
        {badge}
      </div>
      <dl className="metrics">
        <div><dt>稼働状態</dt><dd>{stale ? '状態未確認' : reviewing ? '確認中' : statusLabel(status)}</dd></div>
        <div><dt>予算残量</dt><dd>{view?.budget.remaining ? JSON.stringify(view.budget.remaining.value) : '記録なし'}</dd></div>
        <div><dt>最終同期</dt><dd>{syncedAt ? time(syncedAt) : '未同期'}</dd></div>
      </dl>
      <div className="heading-actions" role="group" aria-label="プロジェクト制御">
        {controls.map(([command, label]) => <button key={command} type="button"
          disabled={!canControl || sending} onClick={() => void send(command)}>{label}</button>)}
        {desktop && <button type="button" onClick={exitApp}>アプリを終了</button>}
      </div>
      {commandMessage && <p role="status">{commandMessage}</p>}
    </header>
    <main>
      {desktop && !replaying && <Wizard finish={preview.finish}
        enabled={canControl && (organization ?? project?.state)?.toLowerCase() === 'running'} />}
      {!desktop && goal && <p className="goal"><strong>目標</strong> {goal}</p>}
      <p className={stale ? 'connection disconnected' : 'connection'} role="status">
        {replaying ? '履歴の読み取り専用リプレイ' : stale ? '⚠ 接続切断 · 状態未確認 · 最終同期時点の表示' : connection === 'connecting' ? '接続中…' : desktop ? '● 箱庭と同期中' : '● 接続済み'}
      </p>
      {latestCheck && <p aria-label="検証の保証レベル">
        直近の検証 · {assurance(latestCheck.payload)}
      </p>}
      {empty && <p>登録済みのプロジェクトがありません。</p>}
      <div className="workspace">
        <section className="panel map-panel" aria-labelledby="map-title">
          <div className="panel-heading">
            <h2 id="map-title">{preview.frame ? 'デモを再生中' : 'コロニーマップ'}</h2>
            <div className="heading-actions">{badge}</div>
          </div>
          <ColonyMap agents={agents} activities={activities} bridgeStates={bridgeStates} selected={agent ? selected : ''} select={select} stale={stale}
            organization={organization} revision={replay.revision} loading={!view} />
        </section>
        <aside className="sidebar">
          {!desktop && project && !replaying && <section className="panel" aria-labelledby="goal-title">
            <div className="panel-heading"><h2 id="goal-title">プロジェクトの目標</h2></div>
            <form className="panel-body goal-form" onSubmit={event => {
              event.preventDefault();
              if (goalInput.trim()) void send('set_goal', goalInput.trim());
            }}>
              <label htmlFor="project-goal">新しい目標</label>
              <textarea id="project-goal" value={goalInput} maxLength={2048}
                disabled={!canControl || sending} onChange={event => setGoalInput(event.target.value)} />
              <button disabled={!canControl || sending || !goalInput.trim()}>目標を更新</button>
            </form>
          </section>}
          <section className="panel" aria-labelledby="agent-title">
            <div className="panel-heading"><h2 id="agent-title">個体の詳細</h2></div>
            <AgentDetails id={selected} agent={agent} view={view} events={events} stale={stale} repo={repo} />
          </section>
          <section className="panel" aria-labelledby="discussion-title">
            <div className="panel-heading"><h2 id="discussion-title">会話・意思決定</h2></div>
            <Discussions view={view} events={events} repo={repo} />
          </section>
        </aside>
      </div>
      <Timeline events={preview.frame ? events : timeline} replay={replay} view={view} repo={repo} />
    </main>
  </>;
}

createRoot(document.getElementById('root')!).render(<App />);
