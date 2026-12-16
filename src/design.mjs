// Rebuild the design from the simulation seeds, independently of any model choices.
import assert from 'node:assert/strict';
import {
  readFileSync
} from 'node:fs';
import {
  rng
} from './random.mjs';
import {
  makeCase
} from './anticipatory.mjs';

const read = name => JSON.parse(readFileSync(new URL('../cases/' + name + '.json', import.meta.url), 'utf8'));

export function cases(battery) {
  const r = rng(battery === 'Q1' ? 2026110711 : 2026110712),
    rows = [];
  for (let s = 0; s < 16; s++)
    for (let j = 0; j < 20; j++) {
      const bits = s.toString(2).padStart(4, '0'),
        [supported, fine, heavy, long] = [...bits].map(x => x === '1');
      rows.push({
        caseId: s * 20 + j,
        stratum: bits,
        seed: (battery === 'Q1' ? 11900000 : 11800000) + s * 100 + 2 * j + (r() < .5 ? 0 : 1),
        supported,
        fine,
        patchTicks: r() < .5 ? 2 : 4,
        replacementTicks: (long ? [8, 10] : [4, 6])[Math.floor(r() * 2)],
        telemetryWeight: Math.round(((heavy ? 0.35 : .15) + r() * .15) * 1e6) / 1e6,
        variant: Number(r() < .5)
      });
    }
  return rows;
}

function timingCases() {
  const r = rng(2026110903),
    cases = [];
  for (let s = 0; s < 16; s++)
    for (let j = 0; j < 8; j++) {
      const stratum = s.toString(2).padStart(4, '0'),
        [compatible, fine, long, deep] = [...stratum].map(x => x === '1');
      cases.push({
        caseId: s * 8 + j,
        stratum,
        seed: 14300000 + s * 100 + 2 * j + (r() < .5 ? 0 : 1),
        compatible,
        fine,
        patchTicks: long ? 4 : 2,
        deep,
        order: j % 2 ? 'attacker-first' : 'defender-first'
      });
    }
  return cases;
}

// This sample is the fixed 320-case subset of the original supervision pool.
// Verify the fields for each selected case ID in the original generation order.
function supervisionCases(ids) {
  const r = rng(2026110601),
    cases = [];
  for (let j = 0; j < 1600; j++) {
    const supported = r() < .5,
      fine = r() < .5,
      heavy = r() < .5,
      long = r() < .5,
      seed = 900000 + 2 * j + (r() < .5 ? 0 : 1),
      variant = Number(r() < .5);
    const task = {
      caseId: j,
      seed,
      supported,
      fine,
      patchTicks: r() < .5 ? 2 : 4,
      replacementTicks: (long ? [8, 10] : [4, 6])[Math.floor(r() * 2)],
      telemetryWeight: Math.round(((heavy ? 0.35 : .15) + r() * .15) * 1000000) / 1000000,
      variant,
      stratum: `${Number(supported)}${Number(fine)}${Number(heavy)}${Number(long)}`
    };
    if (ids.has(j)) cases.push(task);
    // Five arms were shuffled at this point in the original sampling code.
    for (let k = 4; k > 0; k--) r();
  }
  return cases;
}

assert.deepEqual(cases('Q1'), read('adoption'));
assert.deepEqual(cases('Q2'), read('ablation'));
assert.deepEqual(timingCases(), read('timing'));
const selected = read('supervision');
assert.deepEqual(supervisionCases(new Set(selected.map(x => x.caseId))), selected);
const initial = read('anticipatory');
for (const [i, c] of initial.entries()) {
  const stratum = Math.floor(i / 20);
  assert.deepEqual(makeCase(820000 + stratum * 1000 + i % 20, stratum), c);
}
