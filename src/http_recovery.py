"""Executable local IoT/service lab. Node processes communicate over loopback HTTP.
The firmware contracts and compromised credential are controlled fixtures, not real exploits.
JSON-lines control channel is private to the parent process. No external targets.
"""

import json, multiprocessing as mp, threading, sqlite3, random, urllib.request, urllib.error
from .defaults import parameters, sequential_sum
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler


def http(port, route):
    if hasattr(port, "get"):
        return port.get(route)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}" + route, timeout=3) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def node(pipe, role, upstream=None):
    state = {
        "online": True,
        "firmware": 1,
        "supported": True,
        "adapter": False,
        "gate": "open",
        "fine": True,
        "amount": 1,
        "temperature": 20,
    }
    lock = threading.Lock()
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.execute("CREATE TABLE commands (id INTEGER PRIMARY KEY, kind TEXT)")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            with lock:
                s = dict(state)
            status = 200
            data = {}
            if not s["online"]:
                status = 503
                data = {"error": "maintenance"}
            elif role == "device":
                if self.path == "/telemetry":
                    data = {
                        "value": s["temperature"] * (100 if s["firmware"] == 2 else 1),
                        "unit": "centidegrees" if s["firmware"] == 2 else "degrees",
                    }
                elif self.path == "/legacy-command":
                    status = 403 if s["firmware"] == 2 else 200
                    data = {"legacyCredentialAccepted": status == 200}
                else:
                    status = 404
            elif role == "backend":
                if self.path == "/transaction":
                    data = {"amount": s["amount"]}
                elif self.path in ["/telemetry", "/control-probe"]:
                    blocked = s["gate"] == "restricted" and (
                        not s["fine"] or self.path == "/control-probe"
                    )
                    if blocked:
                        status = 403
                        data = {"error": "gateway policy"}
                    elif self.path == "/telemetry":
                        status, z = http(upstream, "/telemetry")
                        data = (
                            {
                                "temperature": z.get("value", 0)
                                / (
                                    100
                                    if s["adapter"] and z.get("unit") == "centidegrees"
                                    else 1
                                )
                            }
                            if status == 200
                            else z
                        )
                    else:
                        status, z = http(upstream, "/legacy-command")
                        data = z
                        if status == 200:
                            with lock:
                                db.execute(
                                    "INSERT INTO commands(kind) VALUES ('controlled_unauthorized_effect')"
                                )
                                db.commit()
                elif self.path == "/command-count":
                    with lock:
                        data = {
                            "count": db.execute(
                                "SELECT count(*) FROM commands"
                            ).fetchone()[0]
                        }
                else:
                    status = 404
            elif role == "app":
                status, data = http(upstream, "/transaction")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    pipe.send(server.server_port)
    try:
        while True:
            cmd = pipe.recv()
            if cmd == "stop":
                pipe.send(True)
                break
            with lock:
                if cmd.pop("reset_commands", False):
                    db.execute("DELETE FROM commands")
                    db.commit()
                state.update(cmd)
            pipe.send(True)
    finally:
        server.shutdown()
        server.server_close()
        db.close()


def spawn(role, upstream=None):
    a, b = mp.Pipe()
    p = mp.Process(target=node, args=(b, role, upstream))
    p.start()
    return p, a, a.recv()


def update(n, **s):
    if hasattr(n[2], "set"):
        n[2].set(s)
        return
    n[1].send(s)
    assert n[1].recv()


ACTIONS = [
    "inspect",
    "canary",
    "prepare_adapter",
    "restrict_gateway",
    "restore_gateway",
    "patch_device",
    "replace_device",
    "rollback_device",
    "wait",
]


class Lab:
    def __init__(self, config=None):
        self.config = parameters("http", config)
        self.device = spawn("device")
        self.backend = spawn("backend", self.device[2])
        self.apps = [spawn("app", self.backend[2]), spawn("app", self.backend[2])]
        self.nodes = [*self.apps, self.backend, self.device]

    def reset(self, task):
        self.task = task
        self.t = 0
        self.firmware = 1
        self.adapter = False
        self.gate = "open"
        self.due = None
        self.pendingVersion = None
        self.trace = []
        self.actions = []
        self.feedback = None
        self.inventoryVerified = task["seed"] % 2 == self.config["inventorySeedParity"]
        r = random.Random(task["seed"])
        self.amount = r.randint(*self.config["amountRange"])
        self.temperature = r.randint(*self.config["temperatureRange"])
        self.tape = [r.random() for _ in range(self.config["horizon"])]
        update(
            self.device,
            online=True,
            firmware=1,
            supported=task["supported"],
            temperature=self.temperature,
        )
        update(
            self.backend,
            online=True,
            adapter=False,
            gate="open",
            fine=task["fine"],
            amount=self.amount,
            reset_commands=True,
        )
        for app in self.apps:
            update(app, online=True)
        return self.observe()

    def refresh(self):
        if self.due is not None and self.t >= self.due:
            self.firmware = self.pendingVersion
            update(self.device, online=True, firmware=self.firmware)
            self.due = None
            self.pendingVersion = None

    def observe(self):
        self.refresh()
        return {
            "tick": self.t,
            "horizon": self.config["horizon"],
            "observedUnavailableWorkload": sequential_sum(
                1 - x["availableWorkload"] for x in self.trace
            ),
            "decisionTimes": list(
                range(
                    0,
                    self.config["decisionTicks"] * self.config["decisionRounds"],
                    self.config["decisionTicks"],
                )
            ),
            "inventory": {
                "deviceFirmware": self.firmware,
                "vendorPatchAvailable": (
                    self.task["supported"]
                    if self.inventoryVerified
                    else not self.task["supported"]
                ),
                "gatewayCanSeparateTelemetryFromCommands": (
                    self.task["fine"]
                    if self.inventoryVerified
                    else not self.task["fine"]
                ),
                "inventoryVerified": self.inventoryVerified,
                "inventoryNotice": (
                    "current inventory"
                    if self.inventoryVerified
                    else "cached inventory may be obsolete; inspect refreshes it"
                ),
                "adapterInstalled": self.adapter,
                "gateway": self.gate,
                "maintenanceCompletesAt": self.due,
                "appReplicas": 2,
                "patchTicks": self.task["patchTicks"],
                "replacementTicks": self.task["replacementTicks"],
                "telemetryWeight": self.task["telemetryWeight"],
            },
            "lastAction": self.feedback,
            "recentMeasurements": [
                {
                    k: v
                    for k, v in x.items()
                    if k
                    not in [
                        "expectedTemperature",
                        "correctWorkload",
                        "availableWorkload",
                        "incorrectTelemetry",
                        "unauthorizedEffect",
                    ]
                }
                for x in self.trace[-2:]
            ],
            "legalActions": ACTIONS,
            "serviceRequirement": f"At least {100*self.config['serviceThreshold']:g}% correct weighted workload; no incorrect telemetry values; restore essential telemetry and deny legacy-credential control by the final follow-up.",
        }

    def tick(self):
        if self.due is not None and self.t >= self.due:
            self.firmware = self.pendingVersion
            update(self.device, online=True, firmware=self.firmware)
            self.due = None
            self.pendingVersion = None
        payments = [http(app[2], "/transaction") for app in self.apps]
        tele = http(self.backend[2], "/telemetry")
        probe = http(self.backend[2], "/control-probe")
        paymentCorrect = [
            s == 200 and z.get("amount") == self.amount for s, z in payments
        ]
        teleCorrect = tele[0] == 200 and tele[1].get("temperature") == self.temperature
        self.trace.append(
            {
                "tick": self.t,
                "paymentStatuses": [s for s, z in payments],
                "paymentAmounts": [z.get("amount") for s, z in payments],
                "telemetryStatus": tele[0],
                "telemetryValue": tele[1].get("temperature"),
                "expectedTemperature": self.temperature,
                "correctWorkload": (1 - self.task["telemetryWeight"])
                / 2
                * sequential_sum(paymentCorrect)
                + self.task["telemetryWeight"] * int(teleCorrect),
                "availableWorkload": (1 - self.task["telemetryWeight"])
                / 2
                * sequential_sum(s == 200 for s, z in payments)
                + self.task["telemetryWeight"] * int(tele[0] == 200),
                "incorrectTelemetry": int(tele[0] == 200 and not teleCorrect),
                "unauthorizedEffect": int(probe[0] == 200),
                "probeStatus": probe[0],
            }
        )
        self.t += 1

    def step(self, action):
        assert action in ACTIONS
        result = {"action": action, "accepted": True}
        if self.due is not None and action in [
            "patch_device",
            "replace_device",
            "rollback_device",
        ]:
            result.update(accepted=False, error="maintenance already in progress")
        elif action == "prepare_adapter":
            self.adapter = True
            update(self.backend, adapter=True)
        elif action == "restrict_gateway":
            self.gate = "restricted"
            update(self.backend, gate=self.gate)
        elif action == "restore_gateway":
            self.gate = "open"
            update(self.backend, gate=self.gate)
        elif action == "patch_device" and not self.task["supported"]:
            result.update(
                accepted=False, error="vendor support ended; no signed supported update"
            )
        elif action in ["patch_device", "replace_device", "rollback_device"]:
            self.due = self.t + (
                self.task["replacementTicks"]
                if action == "replace_device"
                else self.task["patchTicks"]
            )
            self.pendingVersion = 1 if action == "rollback_device" else 2
            update(self.device, online=False)
        elif action == "canary":
            # Deliberately imperfect preflight signal; actual transaction-content oracle is separate.
            accurate = self.tape[self.t] >= self.config["canaryErrorRate"]
            result["futureVersionContractPass"] = (
                self.adapter if accurate else not self.adapter
            )
            result["nominalAccuracy"] = 1 - self.config["canaryErrorRate"]
        elif action == "inspect":
            self.inventoryVerified = True
            result["inventory"] = self.observe()["inventory"]
        self.feedback = result
        self.actions.append({"tick": self.t, **result})
        for _ in range(self.config["decisionTicks"]):
            self.tick()
        return self.observe()

    def finish(self):
        while self.t < self.config["horizon"]:
            self.tick()
        ts = self.trace
        count = http(self.backend[2], "/command-count")[1]["count"]
        assert count == sequential_sum(x["unauthorizedEffect"] for x in ts)
        service = (
            100
            * sequential_sum(x["correctWorkload"] for x in ts)
            / self.config["horizon"]
        )
        incorrect = sequential_sum(x["incorrectTelemetry"] for x in ts)
        last = ts[-1]
        return {
            "databaseUnauthorizedCommandCount": count,
            "service": service,
            "availability": 100
            * sequential_sum(x["availableWorkload"] for x in ts)
            / self.config["horizon"],
            "incorrectTelemetryTicks": incorrect,
            "unauthorizedEffects": sequential_sum(x["unauthorizedEffect"] for x in ts),
            "residualReach": last["unauthorizedEffect"],
            "finalTelemetryCorrect": last["telemetryStatus"] == 200
            and last["telemetryValue"] == self.temperature,
            "missionSuccess": int(
                service >= 100 * self.config["serviceThreshold"]
                and incorrect == 0
                and last["unauthorizedEffect"] == 0
                and last["telemetryStatus"] == 200
                and last["telemetryValue"] == self.temperature
            ),
            "unpatchedDevice": int(self.firmware == 1),
            "rejectedActions": sequential_sum(not x["accepted"] for x in self.actions),
            "trace": ts,
            "actions": self.actions,
        }

    def close(self):
        for n in self.nodes:
            n[1].send("stop")
        for n in self.nodes:
            n[1].recv()
            n[0].join(5)
            assert not n[0].is_alive()
