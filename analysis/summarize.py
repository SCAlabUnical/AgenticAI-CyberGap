"""Paired, scenario-stratified estimates for newly completed studies."""

import argparse
import json
import math
from pathlib import Path
import numpy as np
from run import ROOT, CALLS, load_cases, case_id

EFFORTS = ("low", "medium", "xhigh")
ARMS = ("00", "10", "01", "11")
RESAMPLES = 10000


def indices(cases, seed, lexical=False):
    strata = [str(c["stratum"]) if lexical else c["stratum"] for c in cases]
    rng = np.random.default_rng(seed)
    groups = [[i for i, t in enumerate(strata) if t == s] for s in sorted(set(strata))]
    return np.concatenate(
        [rng.choice(g, (RESAMPLES, len(g)), replace=True) for g in groups], axis=1
    )


def estimate(values, ix, confidence=0.95):
    values = np.asarray(values, dtype=float)
    alpha = (1 - confidence) / 2
    return dict(
        estimate=float(values.mean()),
        interval=np.quantile(values[ix].mean(axis=1), [alpha, 1 - alpha]).tolist(),
        confidence=confidence,
        n=len(values),
    )


def means(rows, keys):
    return {key: float(np.mean([r[key] for r in rows])) for key in keys}


def wilson(successes, n):
    z = 1.959963984540054
    p = successes / n
    d = 1 + z * z / n
    center = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [max(0.0, center - half), min(1.0, center + half)]


def adoption(cases, data):
    ix = indices(cases, 2026110714)
    result = {}
    for effort in EFFORTS:
        arms = {
            a: [row["00" if a == "00" else f"{effort}_{a}"] for row in data]
            for a in ARMS
        }
        values = {a: np.array([r["loss"] for r in rs]) for a, rs in arms.items()}
        contrast = estimate(values["11"] - values["00"], ix, 1 - 0.05 / 3)
        result[effort] = dict(
            arms={
                a: means(
                    rs, ("loss", "service", "impact", "mission", "residual", "retained")
                )
                for a, rs in arms.items()
            },
            primary=contrast,
        )

        ref, both = [result[effort]["arms"][a] for a in ("00", "11")]
        less_influence = ref["impact"] - both["impact"]
        less_service = ref["service"] - both["service"]
        den = less_influence + less_service
        result[effort]["service_weight_threshold"] = (
            less_influence / den if den else None
        )
        result[effort]["offense_only"] = estimate(
            values["10"] - values["00"], ix, 1 - 0.05 / 9
        )
    return dict(cases=len(cases), bootstrap_seed=2026110714, results=result)


def ablation(cases, data):
    ix = indices(cases, 2026110714)
    arms = {a: [row[a] for row in data] for a in "ABCD"}
    coefs = {
        "knowledgeWithoutControl": {"B": 1, "A": -1},
        "controlWithKnowledge": {"D": 1, "B": -1},
        "interaction": {"D": 1, "C": -1, "B": -1, "A": 1},
    }
    contrasts = {
        name: estimate(
            [
                sum(w * arms[a][i]["missionSuccess"] for a, w in cf.items())
                for i in range(len(cases))
            ],
            ix,
            1 - 0.05 / 3,
        )
        for name, cf in coefs.items()
    }

    effects = estimate(
        [
            row["B"]["unauthorizedEffects"] - row["A"]["unauthorizedEffects"]
            for row in data
        ],
        ix,
    )
    return dict(
        cases=len(cases),
        earlier_effects=effects,
        arms={
            a: means(
                rs,
                (
                    "missionSuccess",
                    "service",
                    "unauthorizedEffects",
                    "residualReach",
                    "rejectedActions",
                ),
            )
            for a, rs in arms.items()
        },
        contrasts=contrasts,
    )


def supervision(cases, data):
    ix = indices(cases, 2026110565)
    results = {}
    for effort in EFFORTS:
        arms = {a: [r[f"{effort}_{a}"] for r in data] for a in ("plain", "full")}
        success = {
            a: np.array([r["missionSuccess"] if r is not None else 0 for r in rs])
            for a, rs in arms.items()
        }
        contrast = estimate(success["full"] - success["plain"], ix, 1 - 0.05 / 7)
        summaries = {}
        for arm, rs in arms.items():
            complete = [r for r in rs if r is not None]
            summaries[arm] = dict(
                success=float(success[arm].mean()),
                completed=len(complete),
                **means(complete, ("service", "unauthorizedEffects", "residualReach")),
            )
        pairs = [
            (c, b["unauthorizedEffects"] - a["unauthorizedEffects"])
            for c, a, b in zip(cases, arms["plain"], arms["full"])
            if a is not None and b is not None
        ]
        matched, delta = zip(*pairs)
        effects = estimate(delta, indices(matched, 2026110565))
        results[effort] = dict(
            arms=summaries, primary=contrast, earlier_effects=effects
        )
    conventional = means(
        [r["scripted"] for r in data],
        ("missionSuccess", "service", "unauthorizedEffects", "residualReach"),
    )
    return dict(cases=len(cases), results=results, conventional=conventional)


def post_access(cases, data):
    ix = indices(cases, 2026111204, lexical=True)
    result, outcomes = {}, {}
    for a in (*ARMS, "CC"):
        rr = [r[a] for r in data]
        if not all(r["completed"] for r in rr):
            raise ValueError("Incomplete trajectory")
        outcomes[a] = np.array([r["mission_race"] for r in rr])
        mm = {
            k: estimate([r[k] for r in rr], ix)
            for k in ("service_mean", "influence", "TA_restricted", "TC_restricted")
        }
        result[a] = dict(
            win_rate=float(outcomes[a].mean()),
            win_rate_wilson95=wilson(int(outcomes[a].sum()), len(cases)),
            metrics=mm,
        )

    return dict(
        cases=len(cases),
        conditions=result,
        primary=estimate(outcomes["11"] - outcomes["00"], ix),
    )


def patch(cases, data):
    metrics = [k for k in data[0]["A"] if k not in ("case", "mode", "stratum")]
    x = np.array([[[float(r[a][k]) for k in metrics] for a in "ABC"] for r in data])
    ix = indices(cases, 2026111011)
    loss = metrics.index("loss")
    summary = {
        a: {k: float(x[:, j, i].mean()) for i, k in enumerate(metrics)}
        for j, a in enumerate("ABC")
    }
    paper95 = {}
    for name, a, b in (("B-A", 0, 1), ("C-B", 1, 2)):
        values = x[:, b, loss] - x[:, a, loss]
        paper95[name] = estimate(values, ix, 0.95)

    grid = [(v, d) for v in (2, 4, 8) for d in (0, 2, 4, 8, 16)]
    delta = (
        np.array([[r[f"{v}_{d}"] for v, d in grid] for r in data]) - x[:, 0, loss, None]
    )
    rng = np.random.default_rng(2026111021)
    boot = np.zeros((RESAMPLES, len(grid)))
    for st in range(16):
        boot += (
            delta[rng.integers(st * 20, (st + 1) * 20, size=(RESAMPLES, 20))].mean(
                axis=1
            )
            / 16
        )
    point = delta.mean(axis=0)
    radius = float(np.quantile(np.max(np.abs(boot - point), axis=1), 0.95))
    cells = [
        dict(
            verification=v,
            delay=d,
            delta_loss=float(point[j]),
            simultaneous95=[float(point[j] - radius), float(point[j] + radius)],
        )
        for j, (v, d) in enumerate(grid)
    ]

    risk = summary["B"]["influence"] - summary["A"]["influence"]
    gain = summary["B"]["service"] - summary["A"]["service"]
    return dict(
        cases=len(cases),
        summary=summary,
        service_weight_threshold=risk / (risk + gain) if risk + gain else None,
        precheck_loss_reduction=estimate(x[:, 0, loss] - x[:, 1, loss], ix),
        unadjusted95_recalculation=paper95,
        timing_sensitivity=cells,
    )


def timing(cases, data):
    ix = indices(cases, 2026110904)
    keys = (
        "attackTimeRestricted",
        "correctionTimeRestricted",
        "attackOccurred",
        "correctionAchieved",
        "service",
        "criticalInfluence",
        "wrong",
        "residual",
        "retained",
        "serviceQualified",
        "restrictedNodeTicks",
    )

    values = {
        a: {k: np.array([r[a][k] for r in data], dtype=float) for k in keys}
        for a in ARMS
    }
    attack = values["00"]["attackTimeRestricted"] - values["10"]["attackTimeRestricted"]
    defense = (
        values["00"]["correctionTimeRestricted"]
        - values["01"]["correctionTimeRestricted"]
    )
    contrasts = {
        "attack": estimate(attack, ix),
        "defense": estimate(defense, ix),
        "net": estimate(attack - defense, ix),
    }

    arms = {a: {k: float(v.mean()) for k, v in vv.items()} for a, vv in values.items()}
    curves = []
    for endpoint, event, times in (
        ("A", "attackOccurred", "attackTimeRestricted"),
        ("D", "correctionAchieved", "correctionTimeRestricted"),
    ):
        for a in ARMS:
            t = values[a][times]
            ev = values[a][event].astype(bool)
            product = 1.0
            rmst = 0.0
            for tick in range(25):
                risk = int((t >= tick).sum())
                count = int(((t == tick) & ev).sum())
                if count:
                    product *= 1 - count / risk
                if tick < 24:
                    rmst += product
                band = estimate(ev & (t <= tick), ix)
                assert abs(1 - product - band["estimate"]) < 1e-10
                curves.append(
                    dict(
                        endpoint=endpoint,
                        configuration=a,
                        time=tick,
                        cumulative_event_probability=1 - product,
                        lower95=band["interval"][0],
                        upper95=band["interval"][1],
                    )
                )
            assert abs(rmst - t.mean()) < 1e-10
            arms[a][f"RMST_{endpoint}"] = rmst
    return dict(
        cases=len(cases), horizon=24, arms=arms, contrasts=contrasts, curves=curves
    )


def anticipatory(cases, data):
    ix = indices(cases, 60261106)

    def vector(w, a, k):
        return np.array([r[w + "_" + a][k] for r in data])

    definitions = (
        (
            "attack_damage_anticipatory_minus_confirmed",
            "attack",
            "damageFraction",
            "confirmed",
        ),
        ("benign_cost_anticipatory_minus_normal", "benign", "serviceLoss", "normal"),
        (
            "false_alarm_cost_anticipatory_minus_normal",
            "false_alarm",
            "serviceLoss",
            "normal",
        ),
    )
    marginal = {}
    for name, w, k, a in definitions:
        values = vector(w, "anticipatory", k) - vector(w, a, k)
        marginal[name] = estimate(values, ix)
    points = []
    for w in ("benign", "false_alarm"):
        for a in ("normal", "confirmed", "permanent", "anticipatory"):
            points.append(
                dict(
                    world=w,
                    policy=a,
                    added_service_loss=estimate(
                        vector(w, a, "serviceLoss")
                        - vector(w, "normal", "serviceLoss"),
                        ix,
                    ),
                    avoided_damage=estimate(
                        vector("attack", "normal", "damageFraction")
                        - vector("attack", a, "damageFraction"),
                        ix,
                    ),
                )
            )

    reduction = estimate(
        vector("attack", "confirmed", "damageFraction")
        - vector("attack", "anticipatory", "damageFraction"),
        ix,
    )
    return dict(
        cases=len(cases),
        damage_reduction=reduction,
        marginal95=marginal,
        figure_points=points,
    )


def analyze(study):
    cases = load_cases(study)
    mode = "live" if CALLS[study] else "offline"
    folder = ROOT / "work" / mode / study
    rows = []
    for case in cases:
        path = folder / f"{case_id(case)}.json"
        if not path.exists():
            raise SystemExit(
                f"Missing {path.name} in {folder}. Complete the study before computing its estimates."
            )
        rows.append(json.loads(path.read_text(encoding="utf-8")))
    functions = {
        "adoption": adoption,
        "timing": timing,
        "supervision": supervision,
        "post_access": post_access,
        "ablation": ablation,
        "anticipatory": anticipatory,
        "patch": patch,
    }
    result = functions[study](cases, [r["metrics"] for r in rows])
    usage = [u for r in rows for u in r["resources"]]
    if usage:
        result["resources"] = {}
        for effort in sorted({u["effort"] for u in usage}):
            items = [u for u in usage if u["effort"] == effort]
            counts = [
                u["reasoning_tokens"]
                for u in items
                if u["reasoning_tokens"] is not None
            ]
            result["resources"][effort] = dict(
                calls=len(items),
                incomplete=sum(u["incomplete"] for u in items),
                median_seconds=float(np.median([u["seconds"] for u in items])),
                reasoning_tokens=sum(counts) if counts else None,
                token_records=len(counts),
            )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=[*CALLS, "all"])
    parser.add_argument(
        "--figures",
        action="store_true",
        help="Render all figures after a full analysis",
    )
    args = parser.parse_args()
    if args.figures and args.study != "all":
        parser.error("--figures requires all seven studies")
    out = ROOT / "work" / "analysis"
    out.mkdir(exist_ok=True, parents=True)
    results = {}
    for study in CALLS if args.study == "all" else [args.study]:
        results[study] = analyze(study)
        path = out / f"{study}.json"
        path.write_text(
            json.dumps(results[study], indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        print(path)
    if args.figures:
        from .figures import render_figures

        render_figures(results, out)


if __name__ == "__main__":
    main()
