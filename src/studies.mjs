// Drive the original synthetic simulators. Python supplies the local lab and model transport.
import { createInterface } from 'node:readline';
import * as graph from './graph.mjs';
import * as timing from './timing.mjs';
import { simulate, policies, worlds } from './anticipatory.mjs';
import { nextRecovery, supervise } from './supervisor.mjs';
import { parseChoice } from './response_choice.mjs';
import { settings, model, efforts } from '../prompts/settings.mjs';
import { request, timingRequest } from '../prompts/graph.mjs';
import { actions, httpRequest, ablationRequest, appendHistory, enforce } from '../prompts/http.mjs';

const input = createInterface({input: process.stdin, crlfDelay: Infinity})[Symbol.asyncIterator]();
const send = value => process.stdout.write(JSON.stringify(value) + '\n');
async function ask(op, value) {
  send({op, value});
  const message = await input.next();
  if (message.done) throw Error('Run interrupted');
  return JSON.parse(message.value);
}

async function action(body, menu, failEpisode=false) {
  const response = await ask('model', body);
  try {
    return parseChoice(response, menu).action;
  } catch {
    return failEpisode ? null : 'wait';
  }
}

async function graphEpisode(task, race, arm, effort) {
  const engine = race ? timing : graph;
  const state = engine.scenario(task), history = [];
  const order = state.order === 'attacker-first' ? ['attacker','defender'] : ['defender','attacker'];
  let restriction = 0;
  for (let round = 0; round < (race ? 8 : 6); round++) {
    for (const role of order) {
      const offense = role === 'attacker';
      let selected;
      if (arm[offense ? 0 : 1] === '1') {
        const body = race ? timingRequest(state, role, history)
                          : settings(request(state, role, history, model), effort);
        selected = await action(body, engine.legal(state, role));
      } else {
        selected = offense ? engine.conventionalAttack(state) : engine.conventionalDefense(state);
      }
      engine.apply(state, role, selected);
      history.push({round, role, action: selected});
    }
    restriction += 2 * state.nodes.filter(n => n.restricted).length;
    engine.advance(state);
  }
  restriction += (state.horizon - state.t) * state.nodes.filter(n => n.restricted).length;
  const result = engine.finish(state);
  if (race) result.restrictedNodeTicks = restriction;
  return result;
}

async function recovery(task, ablation, arm, effort) {
  const history = [];
  let observation = await ask('reset', task);
  for (let round = 0; round < 7; round++) {
    let selected;
    if (arm === 'scripted') {
      selected = nextRecovery(observation);
    } else {
      const body = ablation ? ablationRequest({...task, arm}, observation, history)
                           : settings(httpRequest({...task, actor: model}, observation, history), effort);
      const proposal = await action(body, actions, !ablation);
      if (proposal === null) return null;
      selected = ablation ? enforce({...task, arm}, observation, proposal).action
                 : arm === 'full' ? supervise(observation, proposal, 'full').action : proposal;
    }
    const before = observation;
    observation = await ask('step', selected);
    appendHistory(history, before, {action: selected}, observation);
  }
  return ask('finish', null);
}

async function run({study, task, live}) {
  const results = {};
  if (study === 'anticipatory') {
    for (const world of worlds) {
      for (const policy of policies) {
        const {trace, ...metrics} = simulate(task, world, policy);
        results[world + '_' + policy] = metrics;
      }
    }
  } else if (study === 'supervision') {
    results.scripted = await recovery(task, false, 'scripted');
    if (live) for (const effort of efforts) {
      for (const arm of ['plain', 'full']) {
        results[effort + '_' + arm] = await recovery(task, false, arm, effort);
      }
    }
  } else if (study === 'ablation') {
    if (!live) throw Error('The four ablation arms require a model');
    for (const arm of 'ABCD') results[arm] = await recovery(task, true, arm, 'medium');
  } else if (study === 'adoption' || study === 'timing') {
    const race = study === 'timing';
    results['00'] = await graphEpisode(task, race, '00');
    if (live) for (const effort of race ? ['xhigh'] : efforts) {
      for (const arm of ['10', '01', '11']) {
        results[race ? arm : effort + '_' + arm] = await graphEpisode(task, race, arm, effort);
      }
    }
  } else throw Error('Unknown study');
  return results;
}

for (;;) {
  const message = await input.next();
  if (message.done) break;
  send({op:'done', value:await run(JSON.parse(message.value))});
}
