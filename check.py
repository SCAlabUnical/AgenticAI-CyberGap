"""Verify the case sets and rebuild the nine initial requests offline."""

from collections import Counter
import json
import subprocess
import os
from src import patch_deployment, post_access
from run import ROOT, CALLS, case_id, load_cases, runner

# Study, case identifier and expected request files. The simulator receives
# neutral test choices only, and writes nothing to the experiment directory.
EXAMPLES = {
    "adoption": {"63": ["defender"]},
    "timing": {"61": ["attacker"], "110": ["defender"]},
    "supervision": {"1117": ["standard"], "194": ["variant"]},
    "ablation": {"251": ["basic", "with_advice"]},
    "post_access": {"PA2026111201_03_01": ["attacker", "defender"]},
}


def check():
    subprocess.run(
        ["node", str(ROOT / "src/design.mjs")],
        check=True,
        env={k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"},
    )
    assert load_cases("patch") == patch_deployment.cases()
    assert load_cases("post_access") == post_access.generate_cases(2026111201)
    count = 0
    for study, calls in CALLS.items():
        cases = load_cases(study)
        groups = Counter(c["stratum"] for c in cases)
        size = 8 if study == "timing" else 20
        assert len(groups) == 16 and set(groups.values()) == {size}, study
        index = {case_id(c): c for c in cases}
        assert len(index) == len(cases)
        if study == "timing":
            assert set(Counter((c["stratum"], c["order"]) for c in cases).values()) == {
                4
            }
        with runner(study) as execute:
            if not calls:
                assert len(execute(cases[0], None)) == (18 if study == "patch" else 12)
            for identity, names in EXAMPLES.get(study, {}).items():
                requests = []

                def mock(body):
                    requests.append(body)
                    reply = (
                        {"rules": []}
                        if isinstance(body["input"], list)
                        else {"action": "wait", "reason": "test"}
                    )
                    return {
                        "status": "completed",
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [
                                    {"type": "output_text", "text": json.dumps(reply)}
                                ],
                            }
                        ],
                    }

                execute(index[identity], mock)
                assert len(requests) == calls, (study, len(requests))
                for name in names:
                    path = ROOT / "prompts" / "initial" / f"{study}_{name}.json"
                    assert (
                        json.loads(path.read_text(encoding="utf-8")) in requests
                    ), path
                    count += 1
        print(f"{study}: {len(cases)} cases checked")
    assert count == len(list((ROOT / "prompts/initial").glob("*.json")))
    print(f"{count} initial requests matched. No API calls.")


if __name__ == "__main__":
    check()
