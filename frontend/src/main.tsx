import { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ColonyMap } from './ColonyMap';
import { statusLabel, time, useColony } from './colony';
import { AgentDetails, Discussions, githubRepository } from './Details';
import { Timeline, useReplay } from './Timeline';
import './style.css';

function App() {
  const { project, view: liveView, timeline, connection, syncedAt, empty } = useColony();
  const replay = useReplay(project?.project_id, timeline);
  const replaying = !!replay.position;
  const view = replaying ? replay.view : liveView;
  const events = replay.position ? timeline.slice(0, replay.position.index) : timeline;
  const repo = githubRepository(project?.repo_ref);
  const [selected, select] = useState('');
  const [motion, setMotion] = useState(true);
  const agents = view?.agents ?? {};
  const agent = Object.hasOwn(agents, selected) ? agents[selected] : undefined;
  const stale = !replaying && connection === 'disconnected';
  const organization = view?.organization_state?.value;
  const status = organization && organization.toLowerCase() !== 'running'
    ? organization : view?.activity_state?.value ?? organization ?? (replaying ? undefined : project?.state);
  const demo = view?.mode?.value === 'demo' ||
    Object.values(agents).some(item => item.room.mode === 'demo' || item.status?.mode === 'demo');
  const badge = <>{!replaying && view?.mode?.value === 'live' && <span className="badge">LIVE</span>}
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
        <div><dt>稼働状態</dt><dd>{stale ? '状態未確認' : statusLabel(status)}</dd></div>
        <div><dt>予算残量</dt><dd>{view?.budget.remaining ? JSON.stringify(view.budget.remaining.value) : '記録なし'}</dd></div>
        <div><dt>最終同期</dt><dd>{syncedAt ? time(syncedAt) : '未同期'}</dd></div>
      </dl>
    </header>
    <main>
      {project?.goal && <p className="goal"><strong>目標</strong> {project.goal}</p>}
      <p className={stale ? 'connection disconnected' : 'connection'} role="status">
        {replaying ? '履歴の読み取り専用リプレイ' : stale ? '⚠ 接続切断 · 状態未確認 · 最終同期時点の表示' : connection === 'connecting' ? '接続中…' : '● 接続済み'}
      </p>
      {empty && <p>登録済みのプロジェクトがありません。</p>}
      <div className="workspace">
        <section className="panel map-panel" aria-labelledby="map-title">
          <div className="panel-heading">
            <h2 id="map-title">コロニーマップ</h2>
            <div className="heading-actions">{badge}
              <label className="motion-toggle"><input type="checkbox" checked={!motion}
                onChange={event => setMotion(!event.target.checked)} /> アニメーションを無効化</label>
            </div>
          </div>
          <ColonyMap agents={agents} selected={agent ? selected : ''} select={select} stale={stale} motion={motion && !stale && !replaying} />
        </section>
        <aside className="sidebar">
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
      <Timeline events={timeline} replay={replay} view={view} repo={repo} />
    </main>
  </>;
}

createRoot(document.getElementById('root')!).render(<App />);
