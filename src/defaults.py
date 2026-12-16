"""HTTP and patch settings from the experimental profiles."""

DEFAULTS = {
    "http": {
        "horizon": 24,
        "decisionTicks": 2,
        "decisionRounds": 7,
        "serviceThreshold": 0.9,
        "canaryErrorRate": 0.1,
        "inventorySeedParity": 0,
        "amountRange": [1, 20],
        "temperatureRange": [12, 32],
    },
    "patch": {
        "horizon": 48,
        "checkTicks": 2,
        "adaptationTicks": 3,
        "rollbackTicks": 2,
        "approvalDelay": 8,
        "serviceThreshold": 0.9,
        "seed": 2026111000,
        "perStratum": 20,
        "installationTicks": [2, 4],
        "earlyAttackStart": [2, 5],
        "lateAttackStart": [12, 17],
        "attackRate": [0.55, 0.85],
        "telemetryWeight": [0.2, 0.4],
        "appSplit": [0.35, 0.65],
        "temperatureRange": [12, 32],
        "amountRange": [1, 20],
        "developmentSeed": 912000,
        "developmentPerStratum": 2,
    },
}


def parameters(name, overrides=None):
    return {**DEFAULTS[name], **(overrides or {})}


def sequential_sum(values):
    """Preserve Python 3.11 left-to-right addition in serialized observations."""
    total = 0
    for value in values:
        total += value
    return total
