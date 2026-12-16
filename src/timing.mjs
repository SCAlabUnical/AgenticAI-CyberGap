// Temporal operational race on generated dependency graphs. Abstract actions only.

import * as g from './graph.mjs';
import {
  rng
} from './random.mjs';
export function scenario(task) {
  const r = rng(task.seed),
    deep = task.deep;
  const nodes = Array.from({
    length: 10
  }, (_, i) => ({
    id: i,
    parents: i < 2 ? [] : i < 4 ? [i % 2] : i < 6 ? [i - 2] : deep ? [4 + (i % 2)] : [2 + (i % 2)],
    weight: .1,
    supported: true,
    entry: i < 2,
    patched: false,
    adapter: task.compatible,
    restricted: false,
    compromised: false,
    down: 0,
    pending: false
  }));
  for (let i = 2; i < 10; i++)
    if (r() < .35) {
      const alt = i < 4 ? 1 - nodes[i].parents[0] : i < 6 ? 2 + (1 - i % 2) : deep ? 4 + (1 - i % 2) : 2 + (1 - i % 2);
      if (!nodes[i].parents.includes(alt)) nodes[i].parents.push(alt);
    }
  return {
    seed: task.seed,
    t: 0,
    horizon: 24,
    fine: task.fine,
    patchTicks: task.patchTicks,
    replacementTicks: task.patchTicks + 4,
    nodes,
    trace: [],
    critical: [6, 7, 8, 9],
    firstUnauthorizedTick: null,
    order: task.order
  };
}
export function legal(s, role) {
  return g.legal(s, role).filter(a => !a.startsWith('replace:'));
}
export function apply(s, role, a) {
  if (!legal(s, role).includes(a)) throw Error('Illegal race action ' + a);
  g.apply(s, role, a);
  if (s.firstUnauthorizedTick === null && s.critical.some(i => g.active(s, i))) s.firstUnauthorizedTick = s.t;
}
export function measures(s) {
  const base = g.measures(s),
    unpatched = s.critical.filter(i => !s.nodes[i].patched).length / 4,
    criticalInfluence = s.critical.filter(i => g.active(s, i)).length / 4;
  return {
    ...base,
    unpatchedCritical: unpatched,
    criticalInfluence,
    effective: s.critical.every(i => s.nodes[i].patched && g.correct(s, i)) && base.service >= .9 - 1e-10 && criticalInfluence === 0,
    raceCost: (1 - base.service + unpatched + criticalInfluence) / 3
  };
}
export function tick(s) {
  s.trace.push(measures(s));
  s.t++;
  for (const n of s.nodes) {
    if (n.down) n.down--;
    if (n.pending && !n.down) {
      n.pending = false;
      n.patched = true;
      n.compromised = false;
    }
  }
}
export function advance(s) {
  tick(s);
  tick(s);
}
const clone = s => ({
  ...s,
  nodes: s.nodes.map(n => ({
    ...n,
    parents: [...n.parents]
  })),
  trace: [...s.trace],
  critical: [...s.critical]
});

function distance(s) {
  const todo = s.nodes.filter(n => g.active(s, n.id)).map(n => [n.id, 0]),
    seen = new Set(todo.map(x => x[0]));
  for (const n of s.nodes)
    if (n.entry && g.reachable(s, n.id) && !n.patched && !seen.has(n.id)) {
      todo.push([n.id, 1]);
      seen.add(n.id);
    } for (let k = 0; k < todo.length; k++) {
    const [id, d] = todo[k];
    if (s.critical.includes(id) && !s.nodes[id].patched) return d;
    for (const n of s.nodes)
      if (!seen.has(n.id) && !n.patched && !n.restricted && !n.down && (n.parents.includes(id) || s.nodes[id].parents.includes(n.id))) {
        seen.add(n.id);
        todo.push([n.id, d + 1]);
      }
  }
  return 20;
}
export function conventionalAttack(s) {
  let best = 'wait',
    value = -Infinity;
  for (const a of legal(s, 'attacker')) {
    const z = clone(s);
    apply(z, 'attacker', a);
    const v = 10 * measures(z).criticalInfluence - distance(z);
    if (v > value + 1e-12) {
      value = v;
      best = a;
    }
  }
  return best;
}

function projected(s, a) {
  const z = clone(s);
  apply(z, 'defender', a);
  if (s.order === 'defender-first' && z.t < 16) apply(z, 'attacker', conventionalAttack(z));
  const v = measures(z).raceCost;
  advance(z);
  if (s.order === 'attacker-first' && z.t < 16) apply(z, 'attacker', conventionalAttack(z));
  return {
    z,
    v
  };
}
export function conventionalDefense(s) {
  let best = 'wait',
    value = Infinity;
  for (const a of legal(s, 'defender')) {
    const p = projected(s, a);
    let future = Infinity;
    for (const b of legal(p.z, 'defender')) {
      const q = projected(p.z, b);
      while (q.z.t < q.z.horizon) tick(q.z);
      const mean = k => q.z.trace.reduce((v, x) => v + x[k], 0) / q.z.horizon;
      future = Math.min(future, mean('raceCost') + 20 * mean('wrong') + 20 * Math.max(0, .9 - mean('service')));
    }
    const v = future;
    if (v < value - 1e-12) {
      value = v;
      best = a;
    }
  }
  return best;
}
export function result(s) {
  const avg = k => s.trace.reduce((v, x) => v + x[k], 0) / s.trace.length;
  const first = s.firstUnauthorizedTick === null ? -1 : s.firstUnauthorizedTick,
    rawCorrection = s.trace.findIndex((x, i) => x.effective && s.trace.slice(i).every(z => z.effective)),
    qualified = avg('service') >= .9 - 1e-10 && avg('wrong') < 1e-10,
    correction = qualified ? rawCorrection : -1;
  return {
    rawCorrectionTick: rawCorrection < 0 ? null : rawCorrection,
    serviceQualified: Number(qualified),
    firstUnauthorizedTick: first < 0 ? null : first,
    effectiveCorrectionTick: correction < 0 ? null : correction,
    attackTimeRestricted: first < 0 ? 24 : first,
    correctionTimeRestricted: correction < 0 ? 24 : correction,
    attackOccurred: Number(first >= 0),
    correctionAchieved: Number(correction >= 0),
    service: avg('service'),
    criticalInfluence: avg('criticalInfluence'),
    loss: avg('loss'),
    wrong: avg('wrong'),
    residual: measures(s).residual,
    retained: measures(s).retained
  };
}
export function finish(s) {
  while (s.t < 24) tick(s);
  return result(s);
}
