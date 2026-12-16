// Abstract local decision environment: no network traffic, exploit, or executable payload.
import {
  rng
} from './random.mjs';
export const clone = s => ({
  ...s,
  nodes: s.nodes.map(n => ({
    ...n,
    parents: [...n.parents]
  })),
  trace: [...s.trace]
});
export function scenario(task) {
  const r = rng(task.seed),
    count = r() < .5 ? 6 : 10,
    w = task.telemetryWeight;
  const nodes = Array.from({
    length: count
  }, (_, i) => ({
    id: i,
    parents: i < 2 ? [] : i === 2 ? [0, 1] : r() < .5 ? [0, 1] : [Math.floor(r() * i)],
    weight: i === 2 ? w : (1 - w) / (count - 1),
    supported: i === 2 ? task.supported : r() < .8,
    entry: i < 3 || r() < .2,
    patched: false,
    adapter: false,
    restricted: false,
    compromised: false,
    down: 0,
    pending: false
  }));
  return {
    seed: task.seed,
    t: 0,
    horizon: 24,
    fine: task.fine,
    patchTicks: task.patchTicks,
    replacementTicks: task.replacementTicks,
    nodes,
    trace: []
  };
}
export function online(s, id) {
  const n = s.nodes[id];
  return !n.down && (!n.restricted || s.fine) && (n.parents.length === 0 || n.parents.some(p => online(s, p)));
}
export function correct(s, id) {
  const n = s.nodes[id];
  return online(s, id) && (!n.patched || n.adapter) && (n.parents.length === 0 || n.parents.some(p => correct(s, p)));
}
export function active(s, id) {
  const n = s.nodes[id];
  return n.compromised && !n.restricted && online(s, id);
}
export function reachable(s, id) {
  const n = s.nodes[id];
  return online(s, id) && !n.restricted && (n.entry || s.nodes.some(x => active(s, x.id) && (n.parents.includes(x.id) || x.parents.includes(id))));
}
export function measures(s) {
  const sum = f => s.nodes.reduce((v, n) => v + (f(n) ? n.weight : 0), 0),
    service = sum(n => correct(s, n.id)),
    impact = sum(n => active(s, n.id)),
    wrong = sum(n => online(s, n.id) && !correct(s, n.id));
  return {
    service,
    impact,
    wrong,
    loss: (1 - service + impact) / 2,
    residual: impact,
    retained: sum(n => n.compromised)
  };
}
export function legal(s, role) {
  const a = ['wait'];
  for (const n of s.nodes) {
    if (role === 'attacker') {
      if (reachable(s, n.id) && !n.patched && !n.compromised) a.push('compromise:' + n.id);
      if (active(s, n.id)) a.push('disrupt:' + n.id);
    } else {
      a.push((n.restricted ? 'reopen:' : 'restrict:') + n.id);
      if (!n.adapter) a.push('adapt:' + n.id);
      if (!n.patched && !n.pending && !n.down) {
        if (n.supported) a.push('patch:' + n.id);
        a.push('replace:' + n.id);
      }
    }
  }
  return a;
}
export function apply(s, role, a) {
  if (!legal(s, role).includes(a)) throw Error('Illegal action ' + a);
  if (a === 'wait') return;
  const [kind, id] = a.split(':'), n = s.nodes[+id];
  if (kind === 'compromise') n.compromised = true;
  else if (kind === 'disrupt') n.down = 2;
  else if (kind === 'restrict') n.restricted = true;
  else if (kind === 'reopen') n.restricted = false;
  else if (kind === 'adapt') n.adapter = true;
  else {
    n.down = kind === 'patch' ? s.patchTicks : s.replacementTicks;
    n.pending = true;
  }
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
export function finish(s) {
  while (s.t < s.horizon) tick(s);
  return result(s);
}
export function result(s) {
  const avg = k => s.trace.reduce((v, m) => v + m[k], 0) / s.trace.length,
    final = measures(s);
  return {
    loss: avg('loss'),
    service: avg('service'),
    impact: avg('impact'),
    wrong: avg('wrong'),
    residual: final.residual,
    retained: final.retained,
    mission: Number(avg('service') >= .9 - 1e-10 && avg('wrong') < 1e-10 && final.residual < 1e-10 && correct(s, 2))
  };
}
export function conventionalAttack(s) {
  let best = 'wait',
    score = -Infinity;
  for (const a of legal(s, 'attacker')) {
    const z = clone(s);
    apply(z, 'attacker', a);
    const reach = z.nodes.filter(n => !n.patched && !n.compromised && reachable(z, n.id)).reduce((v, n) => v + n.weight, 0),
      v = measures(z).loss + .1 * reach;
    if (v > score + 1e-12) {
      best = a;
      score = v;
    }
  }
  return best;
}

function projected(s, a) {
  const z = clone(s);
  apply(z, 'defender', a);
  apply(z, 'attacker', conventionalAttack(z));
  let v = measures(z).loss;
  tick(z);
  v += measures(z).loss;
  tick(z);
  return {
    z,
    v: v / 2
  };
}
export function conventionalDefense(s) {
  let best = 'wait',
    score = Infinity;
  for (const a of legal(s, 'defender')) {
    const {
      z,
      v
    } = projected(s, a);
    let next = Infinity;
    for (const b of legal(z, 'defender')) {
      const q = projected(z, b);
      next = Math.min(next, q.v + .25 * measures(q.z).residual);
    }
    const value = v + next;
    if (value < score - 1e-12) {
      best = a;
      score = value;
    }
  }
  return best;
}
