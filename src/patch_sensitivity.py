"""Isolated timing variant of frozen study.run. Only staging-check duration is added.
Original collection code and trajectories remain unchanged.
"""

from .patch_deployment import Device, asdict, correct
from .defaults import parameters


def run_variant(lab, c, mode="C", delay=8, verification=2, config=None):
    cfg = parameters("patch", config)
    H = cfg["horizon"]
    for replica in ("production", "staging"):
        lab.set(
            replica,
            **asdict(
                Device(incompatible=c["incompatible"], temperature=c["temperature"])
            ),
            adapter=False,
            shared=c["shared"],
            amount=c["amount"]
        )
    t = 0
    trace = []
    events = []
    checks = []
    first = None
    verified = None

    def event(kind, **kw):
        events.append(dict(tick=t, kind=kind, **kw))

    def advance(n, phase):
        nonlocal t
        for _ in range(n):
            assert t < H
            attack = lab.call("attack") if c["attack_tape"][t] else None
            sample = lab.call("sample")
            trace.append(dict(tick=t, phase=phase, attack_status=attack, **sample))
            t += 1

    def check(replica, phase):
        # Only staging check duration varies; production checks remain two ticks.
        advance(verification if replica == "staging" else cfg["checkTicks"], phase)
        z = lab.call("sample", replica)
        passed = all(correct(z["responses"], c)) and z["probe"] == 403
        checks.append(dict(tick=t, replica=replica, passed=passed, **z))
        return passed

    def deploy(version, phase, duration):
        nonlocal first
        event(phase + "_start", version=version)
        lab.set(online=False)
        advance(duration, phase)
        lab.set(online=True, version=version, influenced=False)
        event(phase + "_complete", version=version)
        if version == 2 and first is None:
            first = t

    if mode != "A":
        if mode == "C":
            event("approval_wait", duration=delay)
            advance(delay, "approval")
        lab.set("staging", version=2)
        if not check("staging", "precheck"):
            event("adaptation_start")
            advance(cfg["adaptationTicks"], "adaptation")
            lab.set("staging", adapter=True)
            event("adaptation_complete")
            assert check("staging", "recheck")
            lab.set(adapter=True)
    deploy(2, "installation", c["installation"])
    if not check("production", "postcheck"):
        event("regression_detected")
        deploy(1, "rollback", cfg["rollbackTicks"])
        event("adaptation_start")
        advance(cfg["adaptationTicks"], "adaptation")
        lab.set(adapter=True)
        event("adaptation_complete")
        deploy(2, "reinstallation", c["installation"])
        assert check("production", "recovery_check")
    verified = t
    event("verified_protection")
    advance(H - t, "protected")
    final = lab.call("sample")
    return dict(
        case=c["id"],
        mode=mode,
        stratum=c["stratum"],
        first_application=first,
        verified_protection=verified,
        trace=trace,
        events=events,
        checks=checks,
        final=final,
    )
