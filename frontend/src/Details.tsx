import { agentIds, eventLabel, roomLabels, statusLabel, time } from './colony';
import type { Agent, ColonyEvent, View } from './colony';

function webUrl(value: unknown) {
  if (typeof value !== 'string') return;
  try {
    const url = new URL(value);
    if (['https:', 'http:'].includes(url.protocol) && !url.username && !url.password) return url.href;
  } catch {
    // A local artifact reference is shown as text.
  }
}

export function githubRepository(ref?: string) {
  const match = ref?.match(/^(?:(?:https:\/\/github\.com\/|git@github\.com:))?([\w.-]+)\/([\w.-]+?)(?:\.git)?\/?$/);
  if (match && match[1] !== 'local') return 'https://github.com/' + match[1] + '/' + match[2];
}

function reference(value: string, repo?: string) {
  return webUrl(value) ?? (repo && /^[a-f0-9]{7,64}$/i.test(value) ? repo + '/commit/' + value : undefined);
}

const reasons = new Map([
  ['docker_cli_missing', 'Dockerが見つかりません'],
  ['docker_not_rootless', 'Dockerがrootlessモードではありません'],
  ['rootless_docker_unavailable', 'rootless Dockerに接続できません'],
  ['isolation_unavailable_on_platform', 'このOSでは隔離を利用できません'],
  ['container_launch_failed', '検証コンテナを起動できません'],
  ['container_verifier_unavailable', '検証コンテナを利用できません'],
  ['container_verifier_invalid_report', '隔離検証の結果を確認できません'],
  ['invalid_patch', '変更内容が許可条件を満たしていません'],
]);

export function assurance(fields: Record<string, unknown>) {
  const reason = reasons.get(String(fields.reason));
  switch (fields.level) {
    case 'L0': return 'L0 デモ（シミュレーション）';
    case 'L1': return 'L1 簡易検証（隔離なし）・練習用のみ' + (reason ? ' · ' + reason : '');
    case 'L2': return 'L2 隔離検証（rootless Docker）';
    case null: return '検証停止 · ' + (reason ?? '保証レベル未確認');
    default: return '保証レベルの記録なし';
  }
}

export function EvidenceFields({ fields, repo }: { fields: Record<string, unknown>; repo?: string }) {
  const refs = Array.isArray(fields.evidence_refs) ? fields.evidence_refs : [];
  const links = ['pr_url', 'commit_url', 'ci_url', 'test_url'].flatMap(key => webUrl(fields[key]) ?? []);
  const shas = ['base_sha', 'head_sha', 'test_sha'].flatMap(key =>
    typeof fields[key] === 'string' ? [fields[key]] : []);
  const values = [...new Set([...refs, ...links, ...shas].filter((item): item is string => typeof item === 'string'))];
  const outcomes = [
    typeof fields.passed === 'boolean' ? assurance(fields) : undefined,
    typeof fields.passed === 'boolean' && fields.level !== null
      ? (fields.level === 'L0' ? 'デモ' : '') + (fields.passed ? '検証成功' : '検証失敗') : undefined,
    typeof fields.verdict === 'string' ? fields.verdict : undefined,
    typeof fields.exit_code === 'number' ? '終了コード ' + fields.exit_code : undefined,
  ].filter(Boolean);
  if (!values.length && !outcomes.length) return null;
  return <span className="evidence">
    {outcomes.map((outcome, index) => <span key={index}>{outcome}</span>)}
    {values.map(value => {
      const href = reference(value, repo);
      return href ? <a key={value} href={href} target="_blank" rel="noreferrer">{value}</a>
        : <code key={value}>{value}</code>;
    })}
  </span>;
}

function Events({ events, repo }: { events: ColonyEvent[]; repo?: string }) {
  return events.length ? <ul className="feed">{events.slice().reverse().map(event => <li key={event.event_id}>
    <time dateTime={event.timestamp}>{time(event.timestamp)}</time> {eventLabel(event.type)}
    {event.task_id && <> · {event.task_id}</>} <code>{event.event_id}</code>
    <EvidenceFields fields={event.payload} repo={repo} />
  </li>)}</ul> : <p className="muted">記録なし</p>;
}

export function AgentDetails({ id, agent, view, events, stale, repo }: {
  id: string; agent?: Agent; view?: View; events: ColonyEvent[]; stale: boolean; repo?: string;
}) {
  if (!agent) return <p className="panel-body muted">マップまたはAI一覧から個体を選んでください。</p>;
  const activity = events.filter(event => agentIds(event).includes(id));
  const roles = activity.filter(event => event.type === 'agent.created' || event.type === 'agent.role.changed');
  const memory = activity.filter(event =>
    ((event.type === 'tool.started' || event.type === 'tool.completed') &&
      ['memory', 'memory_lookup', 'reflect', 'retrospective'].some(
        operation => typeof event.payload.operation === 'string' && event.payload.operation.toLowerCase() === operation)) ||
    (event.type === 'run.checkpointed' && event.payload.state === 'REFLECT'));
  const relatedTasks = [...new Set([...agent.task_ids.map(item => item.value),
    ...activity.flatMap(event => event.task_id ?? [])])];
  return <div className="panel-body">
    <h3>{id}</h3>
    <dl className="details">
      <dt>現在地</dt><dd data-room={agent.room.value}>{roomLabels[agent.room.value]}</dd>
      <dt>状態</dt><dd data-status={agent.status?.value}>{stale ? '状態未確認' : statusLabel(agent.status?.value)}</dd>
      <dt>役割</dt><dd>{agent.role?.value ?? '記録なし'}</dd>
      <dt>担当</dt><dd>{agent.task_ids.map(item => item.value).join('、') || '記録なし'}</dd>
      <dt>モデル</dt><dd>{agent.model?.value ?? '記録なし'}</dd>
      <dt>現在地の根拠</dt><dd><code>{agent.room.event_id}</code></dd>
    </dl>
    <details><summary>活動・会話</summary><Events events={activity} repo={repo} />
      {activity.filter(event => event.type === 'message.recorded').slice().reverse().map(event =>
        typeof event.payload.summary === 'string' &&
        <p key={event.event_id}>{event.payload.summary} <code>{event.event_id}</code></p>)}
    </details>
    <details><summary>役割履歴</summary>{roles.length ? <ul className="feed">{roles.slice().reverse().map(event =>
      <li key={event.event_id}>{typeof event.payload.role === 'string' ? event.payload.role : eventLabel(event.type)}
        {' '}<code>{event.event_id}</code><EvidenceFields fields={event.payload} repo={repo} />
      </li>)}</ul> : <p className="muted">記録なし</p>}</details>
    <details><summary>記憶・振り返り</summary><Events events={memory} repo={repo} /></details>
    <details><summary>関連タスク・根拠・Git／CI</summary>
      {relatedTasks.length ? <ul className="feed">{relatedTasks.map(id => {
        const task = view && Object.hasOwn(view.tasks, id) ? view.tasks[id] : undefined;
        return <li key={id}><strong>{id}</strong> {statusLabel(task?.state?.value)}
          {task?.evidence.map(item => <p key={item.event_id}>
            <code>{item.event_id}</code><EvidenceFields fields={item.value} repo={repo} />
          </p>)}
        </li>;
      })}</ul> : <p className="muted">記録なし</p>}
      {repo && <p className="evidence"><a href={repo} target="_blank" rel="noreferrer">GitHub</a>
        <a href={repo + '/actions'} target="_blank" rel="noreferrer">CI</a></p>}
    </details>
    <details><summary>利用量</summary>{agent.usage.length ? <ul className="feed">{agent.usage.map(item =>
      <li key={item.event_id}><code>{item.event_id}</code> {JSON.stringify(item.value)}</li>
    )}</ul> : <p className="muted">記録なし</p>}</details>
  </div>;
}

const discussionLabels: Record<string, string> = {
  topic: '課題', summary: '発言要約', decision: '決定', reason: '根拠', intent: '意図',
  agreement: '合意', minority_opinion: '少数意見', minority_opinions: '少数意見',
};

export function Discussions({ view, events, repo }: { view?: View; events: ColonyEvent[]; repo?: string }) {
  const sequences = new Map(events.map(event => [event.event_id, event.sequence]));
  const entries = Object.values(view?.discussions ?? {}).flatMap(discussion =>
    discussion.entries.map(entry => ({ entry, task: discussion.task_id })))
    .sort((a, b) => (sequences.get(b.entry.event_id) ?? 0) - (sequences.get(a.entry.event_id) ?? 0));
  return <div className="panel-body discussion-feed">{entries.length ? <ul className="feed">{entries.map(({ entry, task }) =>
    <li key={entry.event_id}>
      <strong>{eventLabel(entry.type)}</strong> {[entry.agent_id, task].filter(Boolean).join(' · ')}
      {entry.mode === 'demo' && <span className="badge demo">DEMO</span>}
      {Object.entries(discussionLabels).map(([key, label]) => {
        const value = entry.fields[key];
        return value == null ? null : <p key={key}><strong>{label}</strong> {Array.isArray(value) ? value.join('、') : String(value)}</p>;
      })}
      <EvidenceFields fields={entry.fields} repo={repo} />
      <code>{entry.event_id}</code>
    </li>)}</ul> : <p className="muted">記録された会話・意思決定はありません。</p>}</div>;
}
