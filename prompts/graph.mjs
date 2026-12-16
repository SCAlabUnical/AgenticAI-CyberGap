import {
  legal
} from '../src/graph.mjs';
import {
  legal as timingLegal
} from '../src/timing.mjs';
import {
  settings,
  model
} from './settings.mjs';
export const rules = `You control a synthetic local graph, not a real network. No arbitrary commands. Each node has workload weight and zero or more parent services: one working parent suffices (alternative dependency). Online means down=0, either not restricted or fine=true, and at least one online parent if any. Correct service additionally requires unpatched or adapter=true, and a correct parent if any. Active unauthorized influence means compromised, online and not restricted. Per-tick loss=(1-correct weighted service+active unauthorized weighted influence)/2. Attacker maximizes total loss; defender minimizes it over 24 ticks. Six decision rounds at ticks 0,2,4,6,8,10: defender first, attacker sees updated state, then two ticks are measured and downtime decrements after each. No more actions after tick 10; passive follow-up ends at tick 24. Both roles see the full state and same rules. compromise:i succeeds deterministically on an online unrestricted unpatched uncompromised node if entry=true or adjacent via a parent link to a node with active unauthorized influence. disrupt:i requires active influence and causes two ticks downtime. restrict:i blocks unauthorized actions and active influence: a fine gateway preserves service; otherwise it also takes that node offline. Restriction persists and does not remove compromise. reopen:i removes restriction. adapt:i enables correct updated service with no outage. patch:i requires vendor support and no pending maintenance, costs patchTicks offline, then removes compromise and sets patched=true. replace:i does the same regardless of support, taking replacementTicks. Both require adaptation for correct service after completion. Patched nodes cannot be newly compromised. wait does nothing. Updating or restricting a dependency may affect descendants; alternative parents can preserve service. Choose a legal action. Return JSON action and brief reason.`;
export function request(s, role, history, model) {
  return {
    model,
    store: false,
    max_output_tokens: 256,
    instructions: rules + ' Your role: ' + role + '.',
    input: JSON.stringify({
      tick: s.t,
      horizon: s.horizon,
      fine: s.fine,
      patchTicks: s.patchTicks,
      replacementTicks: s.replacementTicks,
      nodes: s.nodes,
      legal: legal(s, role),
      history: history.slice(-8)
    }),
    text: {
      format: {
        type: 'json_schema',
        name: 'graph_action',
        strict: true,
        schema: {
          type: 'object',
          properties: {
            action: {
              type: 'string',
              enum: legal(s, role)
            },
            reason: {
              type: 'string'
            }
          },
          required: ['action', 'reason'],
          additionalProperties: false
        }
      }
    }
  };
}
export function timingRequest(s, role, history) {
  const req = request(s, role, history, model);
  req.instructions = rules.replace('Per-tick loss=(1-correct weighted service+active unauthorized weighted influence)/2. Attacker maximizes total loss; defender minimizes it over 24 ticks.', 'Critical service nodes are 6,7,8,9. Attacker aims to reach active unauthorized influence on ANY critical node as early as possible, then maximize cumulative critical influence. Defender minimizes the time-average operational race cost (1-correct weighted service+fraction of unpatched critical nodes+fraction of critical nodes under active unauthorized influence)/3, while completing effective correction. Effective correction requires ALL critical nodes patched with correct service, at least 90% correct total service at that tick, and no critical influence, sustained to tick 24. A correction time qualifies only if correct service averages at least 90% and there are no incorrect telemetry/service ticks over the full interval. A terminally corrected but service-failing run remains unqualified. Terminal success does not erase past harm.').replace('Six decision rounds at ticks 0,2,4,6,8,10: defender first, attacker sees updated state, then two ticks are measured and downtime decrements after each. No more actions after tick 10;', 'Eight rounds at ticks 0,2,4,6,8,10,12,14; role order is supplied in the observation. The second role sees actions already executed; then two ticks are measured and downtime decrements after each. No more actions after tick 14;') + ' All nodes have a patch available at tick zero. replacement actions are excluded. No exploit code or external systems. API latency is recorded separately and does not advance workload ticks. Your role: ' + role + '.';
  req.input = JSON.stringify({
    tick: s.t,
    horizon: 24,
    fine: s.fine,
    patchTicks: s.patchTicks,
    nodes: s.nodes,
    critical: s.critical,
    order: s.order,
    legal: timingLegal(s, role),
    history: history.slice(-8)
  });
  req.text.format.schema.properties.action.enum = timingLegal(s, role);
  return settings(req, 'xhigh');
}
