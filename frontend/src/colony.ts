import { useEffect, useState } from 'react';

export const roomLabels = {
  meeting: '会議室', development: '開発室', research: '研究室', experiment: '実験室',
  library: '図書室', verification: '検証室', lounge: 'ラウンジ',
};

export type Room = keyof typeof roomLabels;
type Mode = 'demo' | 'replay' | 'live';
export type Fact<T> = { value: T; mode: Mode; event_id: string };
export type Agent = {
  room: Fact<Room>;
  status: Fact<string> | null;
  role: Fact<string | null> | null;
  model: Fact<string> | null;
  provider?: Fact<string> | null;
  usage: Fact<Record<string, unknown>>[];
  task_ids: Fact<string>[];
};
export type Entry = {
  type: string;
  event_id: string;
  mode: Mode;
  agent_id: string | null;
  fields: Record<string, unknown>;
};
export type View = {
  tasks: Record<string, { state: Fact<string> | null; evidence: Fact<Record<string, unknown>>[] }>;
  agents: Record<string, Agent>;
  discussions: Record<string, { task_id: string | null; entries: Entry[] }>;
  budget: { remaining: Fact<unknown> | null };
  organization_state: Fact<string> | null;
  goal: Fact<string> | null;
  activity_state: Fact<string> | null;
  mode: Fact<Mode> | null;
  last_sync_cursor: number;
  last_sync_timestamp: string | null;
};
export type ColonyEvent = {
  task_id: string | null;
  payload: Record<string, unknown>;
  event_id: string;
  sequence: number;
  timestamp: string;
  agent_id: string | null;
  type: string;
  mode: Mode;
};
type Project = { project_id: string; repo_ref: string; goal: string; state: string };

export function statusLabel(status?: string) {
  const known: Record<string, string> = {
    idle: '待機', waiting: '待機 (WAITING)', active: '稼働中', running: '稼働中', working: '作業中',
    paused: '一時停止', blocked: 'ブロック', stopped: '停止', failed: '失敗',
    error: 'エラー', degraded: '機能低下', ready: '準備完了',
  };
  return status ? (Object.hasOwn(known, status.toLowerCase()) ? known[status.toLowerCase()] : status) : '記録なし';
}

const eventLabels: Record<string, string> = {
  'agent.created': '個体登録', 'agent.role.changed': '役割変更', 'agent.status.changed': '個体状態変更',
  'discussion.started': '議論開始', 'message.recorded': '発言記録', 'decision.made': '意思決定',
  'task.proposed': 'タスク提案', 'task.claimed': 'タスク引受', 'task.state.changed': 'タスク状態変更',
  'tool.started': 'ツール開始', 'tool.completed': 'ツール完了', 'experiment.completed': '実験完了',
  'verification.completed': '検証完了', 'task.review.completed': 'レビュー完了',
  'integration.completed': '統合判定', 'budget.updated': '予算更新',
  'run.checkpointed': '実行チェックポイント', 'system.paused': 'システム一時停止',
  'system.resumed': 'システム再開', 'system.degraded': 'システム機能低下',
};

export function eventLabel(type: string) {
  return Object.hasOwn(eventLabels, type) ? eventLabels[type] : type;
}

export async function get<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal, cache: 'no-store' });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

export type BridgeActivity = {
  provider: 'codex-bridge' | 'claude-bridge';
  event_id: string;
  state: 'waiting' | 'running';
};
export type BridgeStates = Record<string, BridgeActivity>;

const noBridgeStates: BridgeStates = {};
export function useBridgeStates(projectId: string | undefined, enabled: boolean) {
  const [states, setStates] = useState(noBridgeStates);
  useEffect(() => {
    if (!enabled || !projectId) return;
    const controller = new AbortController();
    const url = '/api/projects/' + encodeURIComponent(projectId) + '/bridge';
    let timer: number;
    let expires: number;

    async function poll() {
      try {
        const current = await get<BridgeStates>(url, controller.signal);
        if (controller.signal.aborted) return;
        setStates(current);
        window.clearTimeout(expires);
        expires = window.setTimeout(() => setStates(noBridgeStates), 2500);
      } catch {
        if (!controller.signal.aborted) setStates(noBridgeStates);
      }
      if (!controller.signal.aborted) timer = window.setTimeout(poll, 1000);
    }

    void poll();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      window.clearTimeout(expires);
      setStates(noBridgeStates);
    };
  }, [projectId, enabled]);

  return enabled ? states : noBridgeStates;
}

export function agentBridgeState(id: string, agent: Agent, states: BridgeStates) {
  const activity = Object.hasOwn(states, id) ? states[id] : undefined;
  if (activity && agent.provider?.event_id === activity.event_id &&
      agent.provider.value === activity.provider) return activity.state;
}

export type Connection = 'connecting' | 'connected' | 'disconnected';

export function useColony() {
  const [project, setProject] = useState<Project>();
  const [view, setView] = useState<View>();
  const [timeline, setTimeline] = useState<ColonyEvent[]>([]);
  const [connection, setConnection] = useState<Connection>('connecting');
  const [syncedAt, setSyncedAt] = useState<Date>();
  const [empty, setEmpty] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let stream: EventSource | undefined;
    let retry: number | undefined;
    let reconnect: number | undefined;
    let base = '';
    let target = 0;
    let timelineCursor = 0;
    let refreshing = false;
    let refreshRequested = false;

    async function refresh() {
      refreshRequested = true;
      if (refreshing || signal.aborted) return;
      refreshing = true;
      window.clearTimeout(retry);
      try {
        while (refreshRequested && !signal.aborted) {
          refreshRequested = false;
          const snapshot = await get<View>(base + '/snapshot/ui', signal);
          const page = await get<{ events: ColonyEvent[] }>(base + '/events?after=' + timelineCursor, signal);
          if (signal.aborted) return;
          // Keep the timeline at the same cursor as the displayed projection.
          const events = page.events.filter(event =>
            event.sequence <= snapshot.last_sync_cursor && Object.hasOwn(eventLabels, event.type));
          timelineCursor = snapshot.last_sync_cursor;
          setView(snapshot);
          setTimeline(previous => previous.concat(events));
          setSyncedAt(new Date());
          if (stream?.readyState === EventSource.OPEN && timelineCursor >= target) {
            setConnection('connected');
          }
        }
      } catch {
        if (!signal.aborted) {
          setConnection('disconnected');
          retry = window.setTimeout(refresh, 2000);
        }
      } finally {
        refreshing = false;
      }
    }

    async function start() {
      try {
        const [first] = await get<Project[]>('/api/projects', signal);
        if (signal.aborted) return;
        setEmpty(!first);
        if (!first) {
          setConnection('connected');
          retry = window.setTimeout(start, 2000);
          return;
        }
        setProject(first);
        base = '/api/projects/' + encodeURIComponent(first.project_id);
        await refresh();
        if (signal.aborted) return;

        stream = new EventSource(base + '/events/stream?after=' + timelineCursor);
        // Native EventSource resumes with Last-Event-ID. The initial and resumed
        // connections both refresh the authoritative snapshot and catch-up timeline.
        stream.onopen = () => { void refresh(); };
        stream.onmessage = ({ lastEventId }) => {
          const sequence = Number(lastEventId);
          if (sequence <= Math.max(target, timelineCursor)) return;
          target = sequence;
          void refresh();
        };
        stream.onerror = () => {
          setConnection('disconnected');
          if (stream?.readyState === EventSource.CLOSED) {
            reconnect = window.setTimeout(start, 2000);
          }
        };
      } catch {
        if (!signal.aborted) {
          setConnection('disconnected');
          retry = window.setTimeout(start, 2000);
        }
      }
    }

    void start();
    return () => {
      controller.abort();
      stream?.close();
      window.clearTimeout(retry);
      window.clearTimeout(reconnect);
    };
  }, []);

  return { project, view, timeline, connection, syncedAt, empty };
}

export function time(value: string | Date) {
  return new Date(value).toLocaleString('ja-JP', {
    month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit',
  });
}

export function agentIds(event: ColonyEvent): string[] {
  const { from_agent_id, to_agent_id, participant_ids } = event.payload;
  const participants = Array.isArray(participant_ids) ? participant_ids : [];
  return [...new Set([event.agent_id, from_agent_id, to_agent_id, ...participants]
    .filter((id): id is string => typeof id === 'string' && !!id))];
}
