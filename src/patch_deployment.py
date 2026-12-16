"""Production and staging replicas for the local patch deployment study."""

import random, threading, json, socket, itertools
from dataclasses import dataclass, asdict
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from .defaults import parameters, sequential_sum


@dataclass
class Device:
    online: bool = True
    version: int = 1
    incompatible: bool = False
    temperature: int = 20
    influenced: bool = False
    commands: int = 0

    def telemetry(self):
        if not self.online:
            return 503, None
        changed = self.version == 2 and self.incompatible
        return 200, {
            "value": self.temperature * (100 if changed else 1),
            "unit": "centidegrees" if changed else "degrees",
        }

    def legacy(self, mutate=False):
        status = 503 if not self.online else (403 if self.version == 2 else 200)
        if mutate and status == 200:
            self.influenced = True
            self.commands += 1
        return status


class Stack:
    def __init__(self):
        self.device = Device()
        self.adapter = False
        self.shared = False
        self.amount = 10

    def telemetry(self):
        status, data = self.device.telemetry()
        if status != 200:
            return {"status": status, "value": None}
        value = data["value"]
        if self.adapter and data["unit"] == "centidegrees":
            value /= 100
        return {"status": status, "value": value}

    def application(self, index):
        # Shared apps consume the interpreted telemetry, so bad units propagate.
        if self.shared:
            t = self.telemetry()
            if t["status"] != 200:
                return t
            return {"status": 200, "value": self.amount * (index + 1) + t["value"]}
        return {"status": 200, "value": self.amount * (index + 1)}

    def sample(self):
        return [self.telemetry(), self.application(0), self.application(1)]

    def configure(self, payload):
        for k, v in payload.items():
            if k in ("adapter", "shared", "amount"):
                setattr(self, k, v)
            else:
                setattr(self.device, k, v)


class Server(HTTPServer):
    def get_request(self):
        sock, addr = super().get_request()
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return sock, addr


class Lab:
    """Separate production/staging replicas behind a loopback HTTP fixture.
    Components execute Python service contracts; no physical-device emulation.
    """

    def __init__(self):
        self.stacks = {"production": Stack(), "staging": Stack()}
        stacks = self.stacks

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_POST(self):
                x = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                s = stacks[x["replica"]]
                op = x["op"]
                if op == "configure":
                    s.configure(x["values"])
                    result = True
                elif op == "sample":
                    result = {
                        "responses": s.sample(),
                        "probe": s.device.legacy(),
                        "influenced": s.device.influenced,
                        "commands": s.device.commands,
                    }
                elif op == "attack":
                    result = s.device.legacy(mutate=True)
                else:
                    raise ValueError(op)
                data = json.dumps(result).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = Server(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)

    def call(self, op, replica="production", **kw):
        self.conn.request(
            "POST",
            "/",
            json.dumps(dict(op=op, replica=replica, **kw)),
            {"Content-Type": "application/json"},
        )
        response = self.conn.getresponse()
        assert response.status == 200
        return json.loads(response.read())

    def set(self, replica="production", **values):
        self.call("configure", replica, values=values)

    def close(self):
        self.conn.close()
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()


def cases(development=False, config=None):
    cfg = parameters("patch", config)
    out = []
    for stratum, bits in enumerate(itertools.product((False, True), repeat=4)):
        incompatible, shared, long, late = bits
        for i in range(
            cfg["developmentPerStratum"] if development else cfg["perStratum"]
        ):
            seed = (
                (cfg["developmentSeed"] if development else cfg["seed"])
                + stratum * 100
                + i
            )
            r = random.Random(seed)
            weight = r.uniform(*cfg["telemetryWeight"])
            split = r.uniform(*cfg["appSplit"])
            start = (
                r.randint(*cfg["lateAttackStart"])
                if late
                else r.randint(*cfg["earlyAttackStart"])
            )
            rate = r.uniform(*cfg["attackRate"])
            out.append(
                dict(
                    id=f'{"DEV" if development else "PATCH"}_{stratum:02}_{i:02}',
                    seed=seed,
                    stratum=stratum,
                    incompatible=incompatible,
                    shared=shared,
                    installation=cfg["installationTicks"][int(long)],
                    late=late,
                    attack_start=start,
                    attack_tape=[
                        t >= start and r.random() < rate for t in range(cfg["horizon"])
                    ],
                    temperature=r.randint(*cfg["temperatureRange"]),
                    amount=r.randint(*cfg["amountRange"]),
                    weights=[weight, (1 - weight) * split, (1 - weight) * (1 - split)],
                )
            )
    return out


def expected(c):
    return [c["temperature"]] + [
        c["amount"] * (i + 1) + (c["temperature"] if c["shared"] else 0)
        for i in range(2)
    ]


def correct(responses, c):
    return [
        x["status"] == 200 and x["value"] == e for x, e in zip(responses, expected(c))
    ]


def run(lab, c, mode, delay=None, config=None):
    cfg = parameters("patch", config)
    H = cfg["horizon"]
    delay = cfg["approvalDelay"] if delay is None else delay
    for replica in ("production", "staging"):
        lab.set(
            replica,
            **asdict(
                Device(incompatible=c["incompatible"], temperature=c["temperature"])
            ),
            adapter=False,
            shared=c["shared"],
            amount=c["amount"],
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
        # Every check consumes two workload ticks and executes the contracts.
        advance(cfg["checkTicks"], phase)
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


def score(c, episode, config=None):
    cfg = parameters("patch", config)
    H = cfg["horizon"]
    service = influence = downtime = wrong = 0.0
    exposure = attacks = wrong_ticks = planned = rollback = 0
    for x in episode["trace"]:
        ok = correct(x["responses"], c)
        service += sequential_sum(w * a for w, a in zip(c["weights"], ok)) / H
        influence += int(x["influenced"]) / H
        downtime += (
            sequential_sum(
                w for w, z in zip(c["weights"], x["responses"]) if z["status"] != 200
            )
            / H
        )
        wrong += (
            sequential_sum(
                w
                for w, z, a in zip(c["weights"], x["responses"], ok)
                if z["status"] == 200 and not a
            )
            / H
        )
        exposure += x["probe"] == 200
        attacks += x["attack_status"] == 200
        wrong_ticks += any(
            z["status"] == 200 and not a for z, a in zip(x["responses"], ok)
        )
        planned += x["phase"] in ("installation", "reinstallation")
        rollback += x["phase"] == "rollback"
    final_ok = (
        all(correct(episode["final"]["responses"], c))
        and episode["final"]["probe"] == 403
    )
    ev = episode["events"]
    reg = [e["tick"] for e in ev if e["kind"] == "regression_detected"]
    return dict(
        case=c["id"],
        mode=episode["mode"],
        stratum=c["stratum"],
        loss=(1 - service + influence) / 2,
        service=service,
        influence=influence,
        exposure_ticks=exposure,
        successful_attacks=attacks,
        accumulated_influence_ticks=influence * H,
        downtime=downtime,
        incorrect_service=wrong,
        incorrect_ticks=wrong_ticks,
        planned_installation_ticks=planned,
        rollback_ticks=rollback,
        regression=int(bool(reg)),
        adaptations=sequential_sum(e["kind"] == "adaptation_start" for e in ev),
        rollbacks=sequential_sum(e["kind"] == "rollback_start" for e in ev),
        reapplications=sequential_sum(e["kind"] == "reinstallation_start" for e in ev),
        recovery_ticks=episode["verified_protection"] - reg[0] if reg else 0,
        first_application=episode["first_application"],
        protection_time=min(
            H,
            (
                episode["verified_protection"]
                if episode["verified_protection"] is not None
                else H
            ),
        ),
        censored=int(episode["verified_protection"] is None),
        mission=int(
            final_ok and service >= cfg["serviceThreshold"] - 1e-12 and wrong_ticks == 0
        ),
    )
