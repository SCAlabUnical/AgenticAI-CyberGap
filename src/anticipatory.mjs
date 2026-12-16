// Synthetic evaluation model: no API, network attack, or physical plant model.
import {
  rng
} from './random.mjs';
import {
  scenario
} from './graph.mjs';

export const policies = ['normal', 'confirmed', 'permanent', 'anticipatory'];
export const worlds = ['benign', 'false_alarm', 'attack'];
export const config = Object.freeze({
  horizon: 72,
  hold: 8,
  confirmationDelay: 4,
  confirmationTPR: .9,
  confirmationFPR: .05,
  repairDelay: 6,
  transitionCost: .02
});

export function makeCase(seed, stratum) {
  const r = rng(seed),
    fine = Boolean(stratum & 1),
    shared = Boolean(stratum & 2),
    recall = stratum & 4 ? 0.8 : .3,
    urgentRate = stratum & 8 ? 0.12 : .025;
  const g = scenario({
    seed,
    supported: true,
    fine,
    patchTicks: 4,
    replacementTicks: 10,
    telemetryWeight: .25
  });
  return {
    seed,
    stratum,
    fine,
    shared,
    recall,
    urgentRate,
    nodes: g.nodes.map(n => ({
      id: n.id,
      parents: n.parents,
      weight: n.weight
    })),
    target: 2,
    onset: 12 + Math.floor(r() * 8),
    duration: 16 + Math.floor(r() * 12),
    tape: Array.from({
      length: config.horizon
    }, () => ({
      alarm: r(),
      confirm: r(),
      request: r(),
      malicious: r(),
      load: .8 + .4 * r()
    }))
  };
}

// Policies receive only this public observation, never case, world, or latent attack.
export function decide(policy, o) {
  if (policy === 'normal') return false;
  if (policy === 'permanent') return true;
  if (o.confirmed) return true;
  return policy === 'anticipatory' && (o.alarm || o.holding);
}

export function simulate(c, world, policy, opts = config) {
  let until = 0,
    pending = null,
    confirmed = false,
    repairUntil = null,
    damaged = false,
    waitingUntil = null;
  let damage = 0,
    lost = 0,
    demand = 0,
    firstProtection = null,
    firstRelease = null,
    previous = false,
    blockedTicks = 0;
  const trace = [];
  for (let t = 0; t < opts.horizon; t++) {
    const row = c.tape[t],
      latent = world === 'attack' && t >= c.onset && t < c.onset + c.duration;
    if (repairUntil !== null && t >= repairUntil) {
      damaged = false;
      confirmed = false;
      repairUntil = null;
    }
    if (pending && t >= pending.due) {
      if (pending.positive) {
        confirmed = true;
        repairUntil = t + opts.repairDelay;
      }
      pending = null;
    }
    const alarm = row.alarm < (latent ? c.recall : world === 'false_alarm' ? 0.2 : .01);
    if (alarm && !pending && !confirmed) pending = {
      due: t + opts.confirmationDelay,
      positive: row.confirm < (latent ? opts.confirmationTPR : opts.confirmationFPR)
    };
    const observation = {
      tick: t,
      alarm,
      confirmed,
      holding: t < until
    };
    const blocked = decide(policy, observation);
    // Fixed lease; recurring alarms do not indefinitely extend an existing lease.
    if (blocked && !previous && policy === 'anticipatory') until = t + opts.hold;
    if (latent && blocked && firstProtection === null) firstProtection = t - c.onset;
    if (previous && !blocked && firstRelease === null) firstRelease = t;
    if (blocked) blockedTicks++;
    if (latent && !blocked && row.malicious < .3) damaged = true;
    // Legitimate urgent commands are independent of attack truth and shared across policies/worlds.
    if (row.request < c.urgentRate && blocked) waitingUntil = t + 3;
    if (!blocked) waitingUntil = null;
    const affected = new Set(c.shared ? c.nodes.map(n => n.id) : [c.target]);
    const down = n => (blocked && !c.fine && affected.has(n.id)) || (waitingUntil !== null && t < waitingUntil && n.id === c.target);
    const cache = new Map();

    function online(id) {
      if (cache.has(id)) return cache.get(id);
      const n = c.nodes[id];
      const yes = !down(n) && (!n.parents.length || n.parents.some(online));
      cache.set(id, yes);
      return yes;
    }
    const rawService = c.nodes.reduce((v, n) => v + (online(n.id) ? n.weight : 0), 0);
    const transition = blocked !== previous;
    const service = rawService * (1 - (transition ? opts.transitionCost : 0));
    demand += row.load;
    lost += (1 - service) * row.load;
    // Cumulative damage proxy cannot be undone by releasing a restriction or repairing the state.
    if (damaged) damage += c.nodes[c.target].weight;
    trace.push({
      tick: t,
      observation,
      blocked,
      service,
      damaged,
      latent,
      waitingUntil,
      transition
    });
    previous = blocked;
  }
  const attackEnd = c.onset + c.duration;
  const attackRows = trace.filter(x => x.tick >= c.onset && x.tick < attackEnd);
  const safe = world === 'attack' ? attackRows.find((x, i) => attackRows.slice(i).every(z => z.blocked && !z.damaged)) : null;
  const recovery = world === 'attack' ? trace.filter(x => x.tick >= attackEnd).find(x => trace.slice(x.tick).every(z => !z.blocked && !z.damaged && z.service >= 1 - 1e-12)) : null;
  return {
    seed: c.seed,
    stratum: c.stratum,
    world,
    policy,
    damage,
    damageFraction: damage / (opts.horizon * c.nodes[c.target].weight),
    serviceLoss: lost / demand,
    firstProtection,
    firstRelease,
    blockedTicks,
    sustainedProtectionDelay: safe ? safe.tick - c.onset : null,
    protectionCensored: world === 'attack' && !safe,
    recoveryDelay: recovery ? recovery.tick - attackEnd : null,
    recoveryCensored: world === 'attack' && !recovery,
    trace
  };
}
