import { useEffect, useState } from 'react';
import { agentIds, eventLabel, get, time } from './colony';
import type { ColonyEvent, View } from './colony';
import { EvidenceFields } from './Details';

type Position = { index: number; end: number; playing: boolean };

export function useReplay(projectId: string | undefined, events: ColonyEvent[]) {
  const [position, setPosition] = useState<Position>();
  const [speed, setSpeed] = useState(1);
  const [frame, setFrame] = useState<View>();
  const [revision, setRevision] = useState(0);
  const [retry, setRetry] = useState(0);
  const [failedCursor, setFailedCursor] = useState<number>();
  const cursor = position ? events[position.index - 1]?.sequence ?? 0 : undefined;
  const view = cursor !== undefined && frame?.last_sync_cursor === cursor ? frame : undefined;
  const failed = cursor !== undefined && failedCursor === cursor && !view;

  useEffect(() => {
    if (!projectId || cursor === undefined) return;
    const controller = new AbortController();
    const url = '/api/projects/' + encodeURIComponent(projectId) + '/snapshot/ui?through=' + cursor;
    get<View>(url, controller.signal).then(snapshot => {
      if (controller.signal.aborted) return;
      if (snapshot.last_sync_cursor !== cursor) throw new Error('Replay cursor mismatch');
      setFrame(snapshot);
    }).catch(() => {
      if (!controller.signal.aborted) {
        setFailedCursor(cursor);
        setPosition(current => current && { ...current, playing: false });
      }
    });
    return () => controller.abort();
  }, [projectId, cursor, retry]);

  useEffect(() => {
    if (!view || !position?.playing || position.index >= position.end) return;
    // Advance one recorded event per interval. A slow snapshot read never skips a frame.
    const timer = window.setTimeout(() => {
      setPosition(current => {
        if (current !== position) return current;
        const index = current.index + 1;
        return { ...current, index, playing: index < current.end };
      });
    }, 1000 / speed);
    return () => window.clearTimeout(timer);
  }, [view, position, speed]);

  return {
    position, view, failed, speed, setSpeed, revision,
    start: () => {
      setRevision(value => value + 1);
      setFrame(undefined);
      setFailedCursor(undefined);
      setPosition({ index: 1, end: events.length, playing: false });
    },
    stop: () => {
      setRevision(value => value + 1);
      setPosition(undefined);
    },
    seek: (index: number) => {
      if (!position) return;
      setFailedCursor(undefined);
      if (failed) setRetry(value => value + 1);
      if (index !== position.index) setRevision(value => value + 1);
      setPosition({ ...position, index, playing: false });
    },
    toggle: () => {
      if (!position) return;
      setFailedCursor(undefined);
      if (failed) setRetry(value => value + 1);
      const index = !failed && position.index >= position.end ? 0 : position.index;
      if (index !== position.index) setRevision(value => value + 1);
      setPosition({ ...position, index, playing: !position.playing });
    },
  };
}

export function Timeline({ events, replay, view, repo }: {
  events: ColonyEvent[];
  replay: ReturnType<typeof useReplay>;
  view?: View;
  repo?: string;
}) {
  const [agent, setAgent] = useState('');
  const [task, setTask] = useState('');
  const [type, setType] = useState('');
  const [limit, setLimit] = useState(40);
  const { position } = replay;
  const history = position ? events.slice(0, position.end) : events;
  const visible = position ? history.slice(0, position.index) : history;
  const filtered = visible.filter(event =>
    (!agent || agentIds(event).includes(agent)) &&
    (!task || event.task_id === task) &&
    (!type || event.type === type));
  const filters = [
    { label: '個体', value: agent, set: setAgent, options: history.flatMap(agentIds) },
    { label: 'タスク', value: task, set: setTask, options: history.flatMap(event => event.task_id ?? []) },
    { label: '種類', value: type, set: setType, options: history.map(event => event.type) },
  ];

  return <section className="panel timeline" aria-labelledby="timeline-title">
    <div className="panel-heading"><h2 id="timeline-title">時系列イベント</h2>
      {view && <span className="muted">カーソル {view.last_sync_cursor}</span>}
    </div>
    <div className="timeline-tools">
      {position ? <>
        <button onClick={replay.stop}>最新の観察に戻る</button>
        <button onClick={replay.toggle}>{position.playing ? '一時停止' : '再生'}</button>
        <label>速度 <select value={replay.speed} onChange={event => replay.setSpeed(Number(event.target.value))}>
          {[0.5, 1, 2, 4].map(speed => <option key={speed} value={speed}>{speed}×</option>)}
        </select></label>
        <label>再生位置 <input type="range" min={0} max={position.end} value={position.index}
          aria-valuetext={history[position.index - 1] ? time(history[position.index - 1].timestamp) : '開始前'}
          onChange={event => replay.seek(Number(event.target.value))} /></label>
        <output>{history[position.index - 1] ? time(history[position.index - 1].timestamp) : '開始前'}</output>
        {replay.failed && <p role="alert">投影を取得できませんでした。再生または時間移動で再試行できます。</p>}
        {!view && !replay.failed && <p role="status">投影を読み込み中…</p>}
      </> : <button disabled={!events.length} onClick={replay.start}>リプレイを開く</button>}
    </div>
    <div className="timeline-tools">{filters.map(filter => <div key={filter.label}>
      <label htmlFor={'timeline-' + filter.label}>{filter.label}</label>{' '}
      <select id={'timeline-' + filter.label} value={filter.value} onChange={event => {
        filter.set(event.target.value);
        setLimit(40);
      }}>
        <option value="">すべて</option>
        {[...new Set(filter.options)].sort().map(option => <option key={option} value={option}>
          {filter.label === '種類' ? eventLabel(option) : option}
        </option>)}
      </select>
    </div>)}</div>
    <div className="panel-body">{filtered.length ? <><ol className="feed">
      {filtered.slice(-limit).reverse().map(event => <li key={event.event_id}>
        <time dateTime={event.timestamp}>{time(event.timestamp)}</time>
        <strong title={event.type}>{eventLabel(event.type)}</strong>
        <span>{agentIds(event).join('、') || 'プロジェクト'}</span>
        {event.task_id && <span>{event.task_id}</span>}
        {event.mode === 'demo' && <span className="badge demo">DEMO</span>}
        <code>{event.event_id}</code>
        {(event.type === 'run.checkpointed' || event.type === 'agent.status.changed') &&
          typeof (event.payload.state ?? event.payload.to) === 'string' &&
          <span>{String(event.payload.state ?? event.payload.to)}</span>}
        <EvidenceFields fields={event.payload} repo={repo} />
        {position && <button onClick={() => replay.seek(history.indexOf(event) + 1)}
          aria-label={time(event.timestamp) + ' のイベントに移動'}>移動</button>}
      </li>)}
    </ol>
      {filtered.length > limit && <button onClick={() => setLimit(current => current + 40)}>以前のイベントを表示</button>}
    </> : <p className="muted">{visible.length ? '条件に一致するイベントはありません。' : 'イベントの記録はありません。'}</p>}</div>
  </section>;
}
