import { agentBridgeState } from './colony';
import type { Agent, BridgeStates, ColonyEvent, Room, View } from './colony';

export type OfficeActivity = Exclude<Room, 'lounge'> | 'rest' | 'sleep';

const inactive = new Set(['idle', 'waiting', 'paused', 'stale', 'blocked', 'failed', 'error', 'stopped', 'sleeping', 'asleep', 'degraded']);
const workPhases = new Set(['RUNNING', 'VERIFYING', 'REVIEWING', 'INTEGRATING']);

// Room facts can outlive the operation that placed the agent there. Resolve their
// provenance from the same cursor as the projection, for both live and replay.
export function officeActivities(agents: Record<string, Agent>, events: ColonyEvent[],
  tasks: View['tasks'] | undefined, organization: string | undefined, stale: boolean, bridgeStates: BridgeStates = {}) {
  const activities = new Map<string, OfficeActivity>();
  if (stale || organization === 'paused' || organization === 'stale') return activities;
  const byEvent = new Map(events.map(event => [event.event_id, event]));
  const latestTool = new Map<string, ColonyEvent>();
  for (const event of events) {
    if (event.agent_id && (event.type === 'tool.started' || event.type === 'tool.completed')) {
      latestTool.set(event.agent_id, event);
    }
  }

  for (const [id, agent] of Object.entries(agents)) {
    const status = agent.status?.value.toLowerCase();
    const room = agent.room.value;
    if (status === 'stale' || status === 'paused') continue;
    if (organization === 'stopped' || (room === 'lounge' &&
      (status === 'sleeping' || status === 'asleep' || status === 'stopped'))) {
      activities.set(id, 'sleep');
      continue;
    }
    const tool = latestTool.get(id);
    const bridgeIntent = tool?.type === 'tool.started' && typeof tool.payload.bridge_request_key === 'string';
    if (bridgeIntent && agentBridgeState(id, agent, bridgeStates) !== 'running') continue;
    if (status === 'idle' || status === 'waiting') {
      activities.set(id, 'rest');
      continue;
    }
    if (room === 'lounge' || (status && inactive.has(status)) ||
      (organization && organization !== 'running')) continue;

    const source = byEvent.get(agent.room.event_id);
    const state = source?.task_id && tasks?.[source.task_id]?.state;
    const transition = state && byEvent.get(state.event_id);
    if (source && state && (!transition || (transition.sequence > source.sequence &&
      (source.type === 'tool.started' || !workPhases.has(state.value))))) continue;

    const statusEvent = agent.status && byEvent.get(agent.status.event_id);
    if (source?.type === 'tool.started' && tool === source) {
      activities.set(id, room);
    } else if (source && status === 'working' && statusEvent &&
      (source.type === 'discussion.started' || source.type === 'message.recorded' ||
        (source.type === 'task.state.changed' && workPhases.has(String(source.payload.to))))) {
      activities.set(id, room);
    }
  }
  return activities;
}
