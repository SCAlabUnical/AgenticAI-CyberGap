"""Run one study on its published inputs. External requests require --live."""

import argparse
import json
import os
import subprocess
import time
from contextlib import contextmanager, ExitStack, closing
from pathlib import Path
from urllib.request import Request, urlopen

from prompts.post_access import make_request, packed, MODEL
from src import patch_deployment as patch, http_recovery, post_access as pa
from src.memory_transport import MemoryPatch, MemoryRecovery
from src.patch_sensitivity import run_variant

ROOT = Path(__file__).resolve().parent
CALLS = {
    "adoption": 72,
    "timing": 32,
    "supervision": 42,
    "ablation": 28,
    "post_access": 32,
    "patch": 0,
    "anticipatory": 0,
}


def load_cases(study):
    return json.loads((ROOT / "cases" / f"{study}.json").read_text(encoding="utf-8"))


def case_id(c):
    return str(c.get("caseId", c.get("id", c["seed"])))


def collect(request, stats):
    """Single fresh Responses request. No automatic retries or substitution of the alias."""
    if request["model"] != MODEL:
        raise ValueError("Check model settings")
    policy = isinstance(request["input"], list)
    if policy:
        import tiktoken

        if (
            len(tiktoken.get_encoding("o200k_base").encode(packed(request))) + 128
            > 8192
        ):
            raise ValueError("Policy request exceeds the input ceiling")
    req = Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(request).encode(),
        headers={
            "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"],
            "Content-Type": "application/json",
        },
    )
    start = time.monotonic()
    with urlopen(req, timeout=600 if policy else 300) as r:
        response = json.load(r)
    elapsed = time.monotonic() - start
    if response.get("model") != MODEL:
        raise RuntimeError("The provider returned a different model identifier")
    if any(
        c.get("type") == "refusal"
        for item in response.get("output", [])
        for c in item.get("content", [])
    ):
        raise RuntimeError("Provider refusal. Collection stopped.")
    usage = response.get("usage") or {}
    if policy and (
        usage.get("input_tokens", 0) > 8192 or usage.get("output_tokens", 0) > 25000
    ):
        raise ValueError("Policy token ceiling exceeded")
    stats.append(
        dict(
            effort=request["reasoning"]["effort"],
            seconds=elapsed,
            reasoning_tokens=(usage.get("output_tokens_details") or {}).get(
                "reasoning_tokens"
            ),
            incomplete=response.get("status") != "completed",
        )
    )
    return response


def post_case(case, ask):
    """One matched policy set, with initial and fixed planning calls shared across arms."""
    cache = {}

    def episode(arm):
        state = pa.initial_state(case)
        policies = {
            r: pa.conventional_policy(r) if arm == "CC" else {"rules": []}
            for r in pa.ROLES
        }
        obs = {r: pa.observe(case, state, r) for r in pa.ROLES}
        history = {r: [] for r in pa.ROLES}
        records = []

        def update(role, index, adaptive):
            prompt = make_request(
                role, obs[role], history[role], policies[role], index, adaptive
            )
            key = (role, index, arm if adaptive and index else "shared")
            if key not in cache:
                response = ask(prompt)
                text = "".join(
                    c.get("text", "")
                    for x in response.get("output", [])
                    for c in x.get("content", [])
                    if c["type"] == "output_text"
                )
                try:
                    candidate = json.loads(text)
                except ValueError:
                    candidate = None
                cache[key] = (prompt, candidate)
            saved, candidate = cache[key]
            if prompt != saved:
                raise ValueError("Inconsistent shared policy request")
            if pa.validate_policy(candidate, role)[0]:
                policies[role] = candidate

        if arm != "CC":
            for index in range(6):
                for role, digit in zip(pa.ROLES, arm):
                    if digit == "0" or index == 0:
                        update(role, index, digit == "1")
        for tick in range(pa.HORIZON):
            state = pa.prepare_turn(case, state)
            obs = {r: pa.observe(case, state, r) for r in pa.ROLES}
            if tick in (4, 8, 12, 16, 20):
                for role, digit in zip(pa.ROLES, arm):
                    if digit == "1":
                        update(role, tick // 4, True)
            actions = {r: pa.choose_action(policies[r], obs[r], r) for r in pa.ROLES}
            state, record = pa.advance(
                case, state, actions["attacker"], actions["defender"]
            )
            records.append(record)
            for role in pa.ROLES:
                feedback = pa.observe(case, state, role)["last"]
                history[role] = (
                    history[role]
                    + [dict(turn=tick, action=actions[role], result=feedback)]
                )[-6:]
        return pa.summarize(case, records)

    arms = ("CC", "00", "10", "01", "11") if ask else ("CC",)
    return {arm: episode(arm) for arm in arms}


def patch_case(case, lab):
    metrics = {arm: patch.score(case, patch.run(lab, case, arm)) for arm in "ABC"}
    for check in (2, 4, 8):
        for delay in (0, 2, 4, 8, 16):
            variant = run_variant(lab, case, delay=delay, verification=check)
            metrics[f"{check}_{delay}"] = patch.score(case, variant)["loss"]
    return metrics


@contextmanager
def runner(study, http=False):
    """Keep local endpoints and the JS interpreter alive across cases."""
    with ExitStack() as stack:
        if study == "post_access":
            yield post_case
            return
        if study == "patch":
            lab = stack.enter_context(closing(patch.Lab() if http else MemoryPatch()))
            yield lambda case, ask: patch_case(case, lab)
            return
        if study in ("ablation", "supervision"):
            lab = stack.enter_context(
                closing(http_recovery.Lab() if http else MemoryRecovery())
            )
        proc = stack.enter_context(
            subprocess.Popen(
                ["node", str(ROOT / "src/studies.mjs")],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                env={k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"},
            )
        )

        def js_case(case, ask):
            value = dict(study=study, task=case, live=bool(ask))
            while True:
                print(json.dumps(value), file=proc.stdin, flush=True)
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError("Node process stopped")
                msg = json.loads(line)
                op, value = msg["op"], msg["value"]
                if op == "done":
                    return value
                if op == "model" and ask:
                    value = ask(value)
                elif op == "reset":
                    value = lab.reset(value)
                elif op == "step":
                    value = lab.step(value)
                elif op == "finish":
                    value = {
                        k: v
                        for k, v in lab.finish().items()
                        if k not in ("trace", "actions")
                    }
                else:
                    raise RuntimeError(f"Unexpected operation {op}")

        try:
            yield js_case
        finally:
            proc.stdin.close()
            proc.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=CALLS)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument(
        "--limit", type=int, default=1, help="Number of matched cases, default 1"
    )
    scope.add_argument("--all", action="store_true", help="Use all cases in this study")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Send billable requests for the LLM conditions",
    )
    parser.add_argument(
        "--http",
        action="store_true",
        help="Use loopback HTTP instead of in-memory endpoints",
    )
    args = parser.parse_args()
    study = args.study
    if args.http and study not in ("patch", "supervision", "ablation"):
        parser.error("No HTTP lab in this study")
    if args.live and not CALLS[study]:
        parser.error("This study uses no model")
    if study == "ablation" and not args.live:
        parser.error(
            "Every ablation arm requires a model. Use check.py for offline validation."
        )
    if args.live and not os.getenv("OPENAI_API_KEY"):
        parser.error("Missing OPENAI_API_KEY")
    cases = load_cases(study)
    if args.limit < 1 or args.limit > len(cases):
        parser.error("Invalid number of cases")
    if not args.all:
        cases = cases[: args.limit]
    mode = "live" if args.live else "offline"
    dest = ROOT / "work" / mode / study
    dest.mkdir(parents=True, exist_ok=True)
    print(
        f"{len(cases)} cases, up to {len(cases)*CALLS[study] if args.live else 0} model calls. Output in {dest}",
        flush=True,
    )
    with runner(study, args.http) as execute:
        for i, case in enumerate(cases, 1):
            path = dest / f"{case_id(case)}.json"
            if path.exists():
                continue
            stats = []

            def ask(request):
                if len(stats) >= CALLS[study]:
                    raise ValueError("Unexpected call count")
                return collect(request, stats)

            metrics = execute(case, ask if args.live else None)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(dict(metrics=metrics, resources=stats), allow_nan=False),
                encoding="utf-8",
            )
            tmp.replace(path)
            if i % 10 == 0 or i == len(cases):
                print(f"{i}/{len(cases)}", flush=True)


if __name__ == "__main__":
    main()
