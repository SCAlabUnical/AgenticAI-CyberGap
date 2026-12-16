"""In-memory equivalents of the local HTTP endpoints for fast offline runs."""

from .http_recovery import Lab as HttpLab, http, update
from .patch_deployment import Stack


class Endpoint:
    def __init__(self, role, upstream=None):
        self.role = role
        self.upstream = upstream
        self.commands = 0
        self.state = dict(
            online=True,
            firmware=1,
            supported=True,
            adapter=False,
            gate="open",
            fine=True,
            amount=1,
            temperature=20,
        )

    def get(self, route):
        s = self.state
        if not s["online"]:
            return 503, {"error": "maintenance"}
        if self.role == "device":
            if route == "/telemetry":
                return 200, {
                    "value": s["temperature"] * (100 if s["firmware"] == 2 else 1),
                    "unit": "centidegrees" if s["firmware"] == 2 else "degrees",
                }
            if route == "/legacy-command":
                status = 403 if s["firmware"] == 2 else 200
                return status, {"legacyCredentialAccepted": status == 200}
            return 404, {}
        if self.role == "app":
            return self.upstream.get("/transaction")
        if route == "/transaction":
            return 200, {"amount": s["amount"]}
        if route == "/command-count":
            return 200, {"count": self.commands}
        if route in ("/telemetry", "/control-probe"):
            if s["gate"] == "restricted" and (
                not s["fine"] or route == "/control-probe"
            ):
                return 403, {"error": "gateway policy"}
            if route == "/telemetry":
                status, z = self.upstream.get("/telemetry")
                return status, (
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
            status, z = self.upstream.get("/legacy-command")
            if status == 200:
                self.commands += 1
            return status, z
        return 404, {}

    def set(self, values):
        values = dict(values)
        if values.pop("reset_commands", False):
            self.commands = 0
        self.state.update(values)


class MemoryRecovery(HttpLab):
    def __init__(self, config=None):
        from .defaults import parameters

        self.config = parameters("http", config)
        self.device = (None, None, Endpoint("device"))
        self.backend = (None, None, Endpoint("backend", self.device[2]))
        self.apps = [(None, None, Endpoint("app", self.backend[2])) for _ in range(2)]
        self.nodes = [*self.apps, self.backend, self.device]

    def close(self):
        pass


class MemoryPatch:
    def __init__(self):
        self.stacks = {"production": Stack(), "staging": Stack()}

    def call(self, op, replica="production", **kw):
        stack = self.stacks[replica]
        if op == "configure":
            stack.configure(kw["values"])
            return True
        if op == "sample":
            return dict(
                responses=stack.sample(),
                probe=stack.device.legacy(),
                influenced=stack.device.influenced,
                commands=stack.device.commands,
            )
        if op == "attack":
            return stack.device.legacy(mutate=True)
        raise ValueError(op)

    def set(self, replica="production", **values):
        self.call("configure", replica, values=values)

    def close(self):
        pass
