import { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ColonyMap } from './ColonyMap';
import { eventLabel, roomLabels, statusLabel, useColony } from './colony';
import './style.css';

function time(value: string | Date) {
  return new Date(value).toLocaleString('ja-JP', {
    month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit',
  });
}

function App() {
  const { project, view, timeline, connection, syncedAt, empty } = useColony();
  const [selected, select] = useState('');
  const [motion, setMotion] = useState(true);
  const agents = view?.agents ?? {};
  const agent = Object.hasOwn(agents, selected) ? agents[selected] : undefined;
  const stale = connection === 'disconnected';
  const status = view?.organization_state?.value ?? view?.activity_state?.value ?? project?.state;
  const demo = view?.mode?.value === 'demo' ||
    Object.values(agents).some(item => item.room.mode === 'demo' || item.status?.mode === 'demo');
  const badge = <>{view?.mode?.value === 'live' && <span className="badge">LIVE</span>}
    {view?.mode?.value === 'replay' && <span className="badge">REPLAY</span>}
    {demo && <span className="badge demo">DEMO</span>}</>;
  const discussions = Object.values(view?.discussions ?? {}).flatMap(item => item.entries)
    .filter(item => item.fields.summary || item.fields.decision || item.fields.topic).slice(-4).reverse();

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
        {stale ? '⚠ 接続切断 · 状態未確認 · 最終同期時点の表示' : connection === 'connecting' ? '接続中…' : '● 接続済み'}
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
          <ColonyMap agents={agents} selected={selected} select={select} stale={stale} motion={motion && !stale} />
        </section>
        <aside className="sidebar">
          <section className="panel" aria-labelledby="agent-title">
            <div className="panel-heading"><h2 id="agent-title">個体の詳細</h2></div>
            {agent ? <div className="panel-body">
              <h3>{selected}</h3>
              <dl className="details">
                <dt>現在地</dt><dd data-room={agent.room.value}>{roomLabels[agent.room.value]}</dd>
                <dt>状態</dt><dd data-status={agent.status?.value}>{stale ? '状態未確認' : statusLabel(agent.status?.value)}</dd>
                <dt>役割</dt><dd>{agent.role?.value ?? '記録なし'}</dd>
                <dt>担当</dt><dd>{agent.task_ids.map(item => item.value).join('、') || '記録なし'}</dd>
                <dt>モデル</dt><dd>{agent.model?.value ?? '記録なし'}</dd>
                <dt>現在地の根拠</dt><dd><code>{agent.room.event_id}</code></dd>
              </dl>
            </div> : <p className="panel-body muted">マップまたは選択欄から個体を選んでください。</p>}
          </section>
          <section className="panel" aria-labelledby="discussion-title">
            <div className="panel-heading"><h2 id="discussion-title">会話・意思決定</h2></div>
            <div className="panel-body">{discussions.length ? <ul className="feed">
              {discussions.map(item => <li key={item.event_id}>
                <strong>{item.agent_id ?? '議論'}{item.mode === 'demo' ? ' · DEMO' : ''}</strong>
                <p>{item.fields.summary ?? item.fields.decision ?? item.fields.topic}</p>
              </li>)}
            </ul> : <p className="muted">記録された会話・意思決定はありません。</p>}</div>
          </section>
        </aside>
      </div>
      <section className="panel timeline" aria-labelledby="timeline-title">
        <div className="panel-heading"><h2 id="timeline-title">時系列イベント</h2>
          {view && <span className="muted">カーソル {view.last_sync_cursor}</span>}</div>
        <div className="panel-body">{timeline.length ? <ol className="feed">
          {[...timeline].reverse().map(event => <li key={event.event_id}>
            <time dateTime={event.timestamp}>{time(event.timestamp)}</time>
            <strong title={event.type}>{eventLabel(event.type)}</strong><span>{event.agent_id ?? 'プロジェクト'}</span>
            {event.mode === 'demo' && <span className="badge demo">DEMO</span>}
            <code>{event.event_id}</code>
          </li>)}
        </ol> : <p className="muted">イベントの記録はありません。</p>}</div>
      </section>
    </main>
  </>;
}

createRoot(document.getElementById('root')!).render(<App />);
