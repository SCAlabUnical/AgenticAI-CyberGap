"""Replay the released trajectories with the companion repository. No API calls."""

import argparse
from contextlib import closing, contextmanager
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
EFFORTS = ("low", "medium", "xhigh")
BOTH = ("00", "01", "10", "11")
ARMS = {
    "adoption": ["00"] + [f"{e}_{a}" for e in EFFORTS for a in BOTH[1:]],
    "post_access": [*BOTH, "CC"],
    "patch": [*"ABC"] + [f"{v}_{d}" for v in (2, 4, 8) for d in (0, 2, 4, 8, 16)],
    "timing": BOTH,
    "supervision": ["scripted"] + [f"{e}_{a}" for e in EFFORTS for a in ("plain", "full")],
    "ablation": list("ABCD"),
    "anticipatory": [f"{w}_{a}" for w in ("attack", "benign", "false_alarm")
                     for a in ("normal", "confirmed", "permanent", "anticipatory")],
}
PARTIAL = {("1175", "medium_plain"): 3, ("1545", "xhigh_plain"): 1}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def verify_files():
    for line in (HERE / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        actual = hashlib.sha256((HERE / name).read_bytes()).hexdigest()
        check(actual == digest, f"Checksum mismatch for {name}")


def post_access(case, episode):
    from src import post_access as sim

    state, records = sim.initial_state(case), []
    for z in episode["ticks"]:
        state = sim.prepare_turn(case, state)
        state, row = sim.advance(case, state, z["attacker"], z["defender"])
        check(row["actions"] == {k: z[k] for k in ("attacker", "defender")}, "Action mismatch")
        for key in ("service", "influence", "goal_event", "qualified"):
            check(row["metrics"][key] == z[key], f"{key} mismatch at tick {z['tick']}")
        records.append(row)
    return sim.summarize(case, records)


def patch(case, episode, lab):
    from src import patch_deployment as sim
    from src.patch_sensitivity import run_variant
    from src.defaults import sequential_sum

    arm = episode["arm"]
    if arm in ("A", "B", "C"):
        actual = sim.run(lab, case, arm)
    else:
        verify, delay = map(int, arm.split("_"))
        actual = run_variant(lab, case, verification=verify, delay=delay)
    events = [dict(tick=x["tick"], kind=x["kind"]) for x in actual["events"]]
    check(events == episode["events"], "Patch events differ")
    for x, z in zip(actual["trace"], episode["ticks"], strict=True):
        ok = sim.correct(x["responses"], case)
        service = sequential_sum(w * a for w, a in zip(case["weights"], ok))
        wrong = sequential_sum(w for w, r, a in zip(case["weights"], x["responses"], ok)
                               if r["status"] == 200 and not a)
        row = dict(tick=x["tick"], phase=x["phase"], service=service, wrong=wrong,
                   influenced=x["influenced"], exposed=x["probe"] == 200)
        check(row == z, f"Patch state differs at tick {z['tick']}")
    metrics = sim.score(case, actual)
    return metrics if arm in ("A", "B", "C") else metrics["loss"]


def recovery(case, episode, lab):
    lab.reset(case)
    if not episode["complete"]:
        for decision in episode["prefix"]:
            lab.step(decision["action"])
        return None  # The paper counts a failed mission and omits the missing measurements.
    decisions = [x for x in episode["ticks"] if "action" in x]
    check([x["tick"] for x in decisions] == list(range(0, 14, 2)), "Missing decision")
    for z in decisions:
        lab.step(z["action"])
    result = lab.finish()
    for x, z in zip(result.pop("actions"), decisions, strict=True):
        check(all(x[k] == z[k] for k in ("tick", "action", "accepted")), "Action mismatch")
    for x, z in zip(result.pop("trace"), episode["ticks"], strict=True):
        for key in ("tick", "correctWorkload", "incorrectTelemetry", "unauthorizedEffect"):
            check(x[key] == z[key], f"{key} mismatch at tick {z['tick']}")
    return result


@contextmanager
def simulator(repo, study):
    from src.memory_transport import MemoryPatch, MemoryRecovery

    if study in ("adoption", "timing", "anticipatory"):
        with subprocess.Popen(["node", str(HERE / "replay.mjs"), str(repo), study],
                              text=True, encoding="utf-8", stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE) as proc:
            def replay_one(case, episode):
                print(json.dumps([case, episode]), file=proc.stdin, flush=True)
                reply = proc.stdout.readline()
                check(reply, "Node replay stopped")
                return json.loads(reply)

            yield replay_one
            proc.stdin.close()
            check(proc.wait() == 0, "Node returned a nonzero exit code")
    elif study == "post_access":
        yield post_access
    elif study == "patch":
        with closing(MemoryPatch()) as lab:
            yield lambda c, e: patch(c, e, lab)
    else:
        with closing(MemoryRecovery()) as lab:
            yield lambda c, e: recovery(c, e, lab)


def replay(repo, study):
    from run import load_cases, case_id

    cases = load_cases(study)
    by_id = {case_id(c): c for c in cases}
    check(len(cases) == len(by_id) == (128 if study == "timing" else 320), "Case count")
    rows = {key: {} for key in by_id}
    horizon = {"patch": 48, "anticipatory": 72}.get(study, 24)
    incomplete = count = steps = 0
    with simulator(repo, study) as execute, gzip.open(
        HERE / f"{study}.jsonl.gz", "rt", encoding="utf-8"
    ) as f:
        for line in f:
            e = json.loads(line)
            key, arm = e["case"], e["arm"]
            case = by_id[key]
            try:
                check(e["stratum"] == case["stratum"], "Group mismatch")
                check(arm in ARMS[study] and arm not in rows[key], "Unexpected or duplicate arm")
                partial = study == "supervision" and (key, arm) in PARTIAL
                check(e["complete"] is (not partial), "Completion status")
                if partial:
                    check(len(e["prefix"]) == PARTIAL[key, arm], "Prefix length")
                    incomplete += 1
                expected = 0 if partial else horizon
                check([z["tick"] for z in e["ticks"]] == list(range(expected)), "Tick sequence")
                rows[key][arm] = execute(case, e)
                count += 1
                steps += expected
            except Exception as exc:
                raise ValueError(f"{study}, case {key}, arm {arm}: {exc}") from exc
    check(all(set(v) == set(ARMS[study]) for v in rows.values()), "Missing episode")
    print(f"{study}: {count} episodes, {steps} ticks, {incomplete} incomplete", flush=True)
    return cases, [rows[case_id(c)] for c in cases]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=HERE.parent, help="Companion repository root")
    parser.add_argument("--study", choices=["all", *ARMS], default="all")
    parser.add_argument("--out", type=Path, help="Write new numerical summaries to a new directory")
    parser.add_argument("--figures", action="store_true", help="Also generate plots with --out")
    args = parser.parse_args()
    if args.figures and (not args.out or args.study != "all"):
        parser.error("--figures requires --out and all seven studies")
    if args.out and args.out.exists():
        parser.error("Choose a new output directory to avoid overwriting existing results")
    repo = args.repo.resolve()
    if not (repo / "src/graph.mjs").is_file() or not (repo / "run.py").is_file():
        parser.error("Set --repo to the root of AgenticAI-CyberGap")
    sys.path.insert(0, str(repo))
    verify_files()
    if args.out:
        from analysis import summarize
        if args.figures:
            from analysis.figures import render_figures

    summaries = {}
    for study in ARMS if args.study == "all" else [args.study]:
        cases, rows = replay(repo, study)
        if args.out:
            summaries[study] = getattr(summarize, study)(cases, rows)
    if args.out:
        args.out.mkdir(parents=True)
        for study, values in summaries.items():
            (args.out / f"{study}.json").write_text(
                json.dumps(values, indent=2, allow_nan=False) + "\n", encoding="utf-8"
            )
        if args.figures:
            render_figures(summaries, args.out)
    print("Offline verification passed.")


if __name__ == "__main__":
    main()

