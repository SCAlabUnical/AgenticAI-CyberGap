# Experimental trajectories

Companion data for *Agentic AI in Cybersecurity: Does It Narrow or Widen the Attack–Defense Gap?* by Fabrizio Marozzo and Loris Belcastro. The [companion repository](https://github.com/SCAlabUnical/AgenticAI-CyberGap/) supplies the initial cases, simulator code and analysis functions. This folder contains the recorded choices and selected measurements needed to replay the seven studies in the manuscript.

## Contents

Each `.jsonl.gz` file is a gzip-compressed UTF-8 JSON Lines file. **One line is one episode** under a single experimental condition. Each case appears under multiple conditions. Use the case as the unit for matched comparisons.

| Study file | Paper | Cases | Conditions per case | Episodes | Ticks per complete episode |
| --- | --- | ---: | ---: | ---: | ---: |
| `adoption.jsonl.gz` | §5.1.1 | 320 | 10 | 3,200 | 24 |
| `post_access.jsonl.gz` | §5.1.2 | 320 | 5 | 1,600 | 24 |
| `patch.jsonl.gz` | §5.1.3 | 320 | 18 | 5,760 | 48 |
| `timing.jsonl.gz` | §5.1.4 | 128 | 4 | 512 | 24 |
| `supervision.jsonl.gz` | §5.2.1 | 320 | 7 | 2,240 | 24 |
| `ablation.jsonl.gz` | §5.2.2 | 320 | 4 | 1,280 | 24 |
| `anticipatory.jsonl.gz` | §5.3.1 | 320 | 12 | 3,840 | 72 |
| **Total** | | **2,048** | | **18,432** | |

The files cover 18,430 complete episodes with 764,880 measured ticks and two interrupted supervision episodes. The repeated cases in the patch sensitivity grid belong to the same 320 matched inputs. Exploratory campaigns and additional follow-up runs are excluded.

## Inspect one record

Run this from the directory containing these files. Only the Python standard library is needed.

```bash
python - <<'PY'
import gzip, json
with gzip.open("timing.jsonl.gz", "rt", encoding="utf-8") as f:
    print(json.dumps(json.loads(next(f)), indent=2))
PY
```

The unique record key is the study name together with `case` and `arm`. Match the string `case` to `caseId`, `id` or `seed` in the companion file `cases/<study>.json` using the repository's `run.case_id` function. Preserve leading zeros in condition codes and group labels. `stratum` is the scenario group. `complete` indicates whether the workflow finished. The `ticks` array starts at zero. Missing action keys indicate that the corresponding tick has no scheduled decision. A recorded `wait` is a decision.

### Conditions and measurements

- **Adoption and timing.** The first digit of the condition indicates AI offense and the second AI defense. Adoption shares the `00` control across `low`, `medium` and `xhigh` reasoning levels. Timing uses the four two-digit codes. The `order` field identifies which role acts first. The `attacker` and `defender` fields hold the executed simulator choices. `service`, `impact` and `wrong` are fractions of correct service, unauthorized influence and incorrect service. An optional `incomplete` array identifies responses that resulted in a wait. These calls belong to completed episodes.
- **Timing endpoints.** `firstInfluence` marks the first critical-node event, including transient influence within a tick. `criticalInfluence` is measured after the actions. The correction endpoint requires sustained `effective` status and the full-episode service criteria. The analysis censors unmet endpoints at tick 24.
- **Post-access.** `CC` is the conventional reference. For each of the two role digits, 0 means a fixed policy and 1 means replanning. Each action records its abstract `kind`, `source` and `target`. Measurements include service, influence, goal attainment and whether the tick qualifies towards containment.
- **Patch.** A is immediate installation, B is prechecking, and C adds an approval wait. The 15 other conditions use `verification_delay` in ticks. `events` records process milestones. The tick series gives the phase, correct and incorrect workload fractions, unauthorized influence and exposure. Exposure indicates that the simulated probe would succeed.
- **Supervision and ablation.** Supervision compares `scripted` with `plain` and `full` for each effort level. In ablation, A is the baseline, B adds recovery knowledge, C adds execution constraints and D adds both. For complete episodes `action` is the executed decision, `proposal` is included when different, and `accepted` records whether the environment accepted the decision. `correctWorkload` is a fraction. The other tick flags mark incorrect telemetry and an accepted unauthorized command.
- **Anticipatory protection.** Each condition pairs a world (`attack`, `benign`, `false_alarm`) with a policy (`normal`, `confirmed`, `permanent`, `anticipatory`). Rows report alarms, confirmation, restriction, service fraction and damage. The attack trajectories are shared across both panels of Figure 8.

### Incomplete and recovered cases

The supervision records for case `1175` (`medium_plain`) and case `1545` (`xhigh_plain`) have `complete=false`, an empty tick series and a `prefix` containing three and one recorded decisions, respectively. Their terminal measurements are unavailable. As in the paper, each counts as a mission failure and is excluded from means requiring completed measurements. The paired command comparisons therefore use 320, 319 and 319 pairs.

Ablation cases `21` and `80` in condition D have `recovered=true`. These are the completed workflows used in the paper after the documented recheck. Each appears once.

## Offline verification and reanalysis

Use Python 3.11 or 3.12 and Node.js 24. Put this directory under the companion repository as `trajectories/`, or pass `--repo /path/to/AgenticAI-CyberGap` to the script. From the repository root, run

```bash
python trajectories/replay.py
```

The default command verifies the data checksums, matches case identifiers and conditions, replays recorded actions and checks the selected tick measurements against the companion simulators. It uses only standard libraries, in-memory services and local files. It writes no analysis output. To check a single study, add `--study timing` or another file stem.

To regenerate the numerical summaries and Figures 3–8, install NumPy and Matplotlib as specified in the companion repository and choose a new output directory.

```bash
python trajectories/replay.py --out replay_results --figures
```

Omit `--figures` for numerical summaries only. The script reuses the repository's scenario-stratified analysis functions. The plots may differ in styling from the manuscript. The same historical decisions can be evaluated without a model key. Fresh model sampling is a separate experiment.

The data contain no raw prompts, free-text model responses, policy drafts, request identifiers, API logs, credentials, billing records or wall-clock timestamps. Consequently, this replay verifies the experimental outcomes conditional on the recorded choices. It cannot reconstruct model reasoning, token usage, latency or the original response text.

