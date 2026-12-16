// Replay the graph studies and the three scripted worlds in the local simulators.
import assert from 'node:assert/strict';
import {createInterface} from 'node:readline';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';

const [root, study] = process.argv.slice(2);
const engine = await import(pathToFileURL(join(root, 'src', study === 'adoption' ? 'graph.mjs' : study + '.mjs')));

function graph(task, episode) {
  const race = study === 'timing';
  const state = engine.scenario(task);
  const order = state.order ?? 'defender-first';
  assert.equal(episode.order, order);
  const roles = order === 'attacker-first' ? ['attacker', 'defender'] : ['defender', 'attacker'];
  let restriction = 0;
  for (let round = 0; round < (race ? 8 : 6); round++) {
    const row = episode.ticks[2 * round];
    for (const role of roles) {
      if (row.incomplete?.includes(role)) assert.equal(row[role], 'wait');
      engine.apply(state, role, row[role]);
    }
    restriction += 2 * state.nodes.filter(n => n.restricted).length;
    engine.advance(state);
  }
  restriction += (state.horizon - state.t) * state.nodes.filter(n => n.restricted).length;
  const result = engine.finish(state);
  if (race) result.restrictedNodeTicks = restriction;
  for (const [t, step] of state.trace.entries()) {
    const stored = episode.ticks[t];
    for (const k of ['service', 'impact', 'wrong']) assert.equal(stored[k], step[k]);
    if (race) {
      assert.equal(stored.effective, step.effective);
      assert.equal(stored.criticalInfluence, step.criticalInfluence);
      assert.equal(stored.firstInfluence ?? false, result.firstUnauthorizedTick === t);
    }
  }
  return result;
}

function anticipatory(task, episode) {
  const split = episode.arm.lastIndexOf('_');
  const world = episode.arm.slice(0, split);
  const policy = episode.arm.slice(split + 1);
  const {trace, serviceLoss, damageFraction} = engine.simulate(task, world, policy);
  for (const [t, row] of trace.entries()) {
    const {service, damaged, blocked, observation: {alarm, confirmed}} = row;
    assert.deepEqual(episode.ticks[t], {tick:t, service, damaged, blocked, alarm, confirmed});
  }
  return {serviceLoss, damageFraction};
}

for await (const line of createInterface({input:process.stdin, crlfDelay:Infinity})) {
  const [task, episode] = JSON.parse(line);
  const metrics = study === 'anticipatory' ? anticipatory(task, episode) : graph(task, episode);
  process.stdout.write(JSON.stringify(metrics) + '\n');
}

