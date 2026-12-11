import { expect, test } from '@playwright/test';
import type { Agent, ColonyEvent, Fact, Room } from '../src/colony';
import { officeActivities } from '../src/officeActivity';

const event = (sequence: number, type: string, agent_id: string | null = 'worker'): ColonyEvent =>
  ({ sequence, type, agent_id, event_id: String(sequence), mode: 'live', task_id: 'task',
    timestamp: new Date(sequence * 1000).toISOString(), payload: {} });
const fact = <T,>(value: T, event_id: string): Fact<T> => ({ value, mode: 'live', event_id });

test('requires work evidence in the projected room and drops it after completion or recovery', () => {
  const start = event(1, 'tool.started');
  const done = event(2, 'tool.completed');
  const recovered = event(3, 'task.state.changed', null);
  const agent: Agent = { room: fact<Room>('development', start.event_id), status: null,
    role: null, model: null, task_ids: [], usage: [] };
  const agents = { worker: agent };
  const resolve = (events: ColonyEvent[], organization = 'running', stale = false) =>
    officeActivities(agents, events, undefined, organization, stale).get('worker');

  expect(resolve([])).toBeUndefined();
  expect(resolve([start])).toBe('development');
  expect(resolve([start], 'paused')).toBeUndefined();
  expect(resolve([start], 'running', true)).toBeUndefined();
  expect(resolve([start, done])).toBeUndefined();
  expect(officeActivities(agents, [start, recovered], {
    task: { state: fact('READY', recovered.event_id), evidence: [] },
  }, 'running', false).size).toBe(0);

  for (const status of ['blocked', 'failed', 'stale', 'paused']) {
    agent.status = fact(status, '4');
    expect(resolve([start])).toBeUndefined();
  }
  for (const status of ['waiting', 'idle']) {
    agent.status = fact(status, '4');
    expect(resolve([start])).toBe('rest');
    expect(resolve([start], 'stopped')).toBe('sleep');
  }
});

test('bridge work requires a current running confirmation for the same tool event', () => {
  const start = event(1, 'tool.started');
  start.payload = { provider: 'codex-bridge', bridge_request_key: 'key' };
  const agent: Agent = { room: fact<Room>('development', start.event_id), status: null,
    role: null, model: null, provider: fact('codex-bridge', start.event_id), task_ids: [], usage: [] };
  const state = { provider: 'codex-bridge', event_id: start.event_id } as const;
  const resolve = (bridge: Parameters<typeof officeActivities>[5], events = [start]) =>
    officeActivities({ worker: agent }, events, undefined, 'running', false, bridge).get('worker');

  expect(resolve(undefined)).toBeUndefined();
  expect(resolve({ worker: { ...state, state: 'waiting' } })).toBeUndefined();
  expect(resolve({ worker: { ...state, state: 'running', event_id: 'old' } })).toBeUndefined();
  expect(resolve({ worker: { ...state, state: 'running' } })).toBe('development');
  expect(resolve({ worker: { ...state, state: 'running' } }, [start, event(2, 'tool.completed')])).toBeUndefined();
});
