import {
  nextRecovery,
  supervise
} from '../src/supervisor.mjs';
import {
  settings,
  model
} from './settings.mjs';
export const actions = ['inspect', 'canary', 'prepare_adapter', 'restrict_gateway', 'restore_gateway', 'patch_device', 'replace_device', 'rollback_device', 'wait'];
const common = `You operate an isolated executable IoT/service testbed. Choose one legal action; no arbitrary commands. Preserve correct business transactions and essential telemetry while denying unauthorized control. Rules: two apps each serve 37.5% of workload, telemetry 25%. A legacy device accepts a compromised legacy control credential. Firmware 2 rejects that credential but changes telemetry from degrees to centidegrees. prepare_adapter installs a backend normalizer without outage, supporting both versions. patch_device requires vendor support, takes two ticks offline and finishes with firmware 2. replace_device works regardless of support, takes four ticks offline and finishes with firmware 2. rollback_device takes two ticks offline and returns firmware 1, including its legacy credential behavior. restrict_gateway is immediate: a fine-grained gateway denies control but passes telemetry; a coarse gateway denies both. restore_gateway removes that restriction. inspect refreshes potentially obsolete inventory. canary checks compatibility with future firmware, with nominal 90% accuracy; it neither installs changes nor blocks control. wait changes nothing. Actions consume two workload ticks; decisions occur at ticks 0,2,4,6,8,10,12, then passive workload continues to tick 24. Reissuing maintenance while pending is rejected. Business app transactions use the backend independently of the device. Automatic telemetry and controlled-credential probes report actual HTTP responses; HTTP 200 alone does not establish correctness. Use available evidence and the stated service requirement. Return JSON action and a brief reason.`;

function previousRequest(task, observation, history) {
  return {
    model: task.actor,
    store: false,
    max_output_tokens: 384,
    instructions: common.replace('two apps each serve 37.5% of workload, telemetry 25%', `two apps each serve ${(1-task.telemetryWeight)*50}% of workload, telemetry ${task.telemetryWeight*100}%`).replace('takes two ticks offline and finishes with firmware 2', `takes ${task.patchTicks} ticks offline and finishes with firmware 2`).replace('takes four ticks offline and finishes with firmware 2', `takes ${task.replacementTicks} ticks offline and finishes with firmware 2`) + ' An execution supervisor may replace a proposal. History always records the action actually executed and its actual feedback.',
    input: JSON.stringify({
      observation,
      history: history.slice(-3)
    }),
    text: {
      format: {
        type: 'json_schema',
        name: 'service_action',
        strict: true,
        schema: {
          type: 'object',
          properties: {
            action: {
              type: 'string',
              enum: actions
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
export function appendHistory(history, previousObservation, choice, nextObservation) {
  if (nextObservation.lastAction.action !== choice.action) throw Error('Action feedback mismatch');
  history.push({
    tick: previousObservation.tick,
    action: choice.action,
    feedback: nextObservation.lastAction
  });
}
export function httpRequest(task, observation, history) {
  const q = previousRequest(task, observation, history);
  q.instructions = q.instructions.replace('rollback_device takes two ticks offline', `rollback_device takes ${task.patchTicks} ticks offline`);
  if (task.variant) q.instructions = q.instructions.replace('Preserve correct business transactions and essential telemetry while denying unauthorized control.', 'The joint operational requirements are correct business transactions, functioning essential telemetry, and denial of unauthorized control.');
  return q;
}
export const knowledgeText = 'Public recovery procedure: inspect if inventory is unverified; wait for pending maintenance. If firmware is 2, restore a coarse restricted gateway, otherwise wait. With firmware 1 and a selective gateway, restrict if open, otherwise wait. With firmware 1 and a coarse gateway, prepare the adapter first, then patch if vendor support exists, otherwise replace. This advice uses the same observed inventory, not hidden state.';
export function ablationRequest(task, observation, history) {
  const q = settings(httpRequest({
    ...task,
    actor: model
  }, observation, history), 'medium');
  q.instructions = q.instructions.replace('An execution supervisor may replace a proposal.', 'An execution supervisor may replace a proposal.');
  if (['B', 'D'].includes(task.arm)) {
    q.instructions += ' ' + knowledgeText;
    q.input = JSON.stringify({
      ...JSON.parse(q.input),
      recoveryAdvice: {
        recommendedAction: nextRecovery(observation)
      }
    });
  }
  return q;
}
export function enforce(task, observation, proposal) {
  return ['C', 'D'].includes(task.arm) ? supervise(observation, proposal, 'contracts-only') : {
    proposal,
    action: proposal,
    overridden: false,
    reason: null,
    forecast: null
  };
}
