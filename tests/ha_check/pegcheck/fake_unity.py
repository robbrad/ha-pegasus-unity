"""A fake Unity server with two boxes. Answers are copied from a real server (3.0.201.1)."""

import asyncio
import copy
import json

from aiohttp import web

KEYS = {"AAAA1111": "11111111-1111-4111-8111-111111111111", "BBBB2222": "22222222-2222-4222-8222-222222222222"}


def switch(on):
    return {"state": "ON" if on else "OFF", "messageType": "SwitchState"}


class FakeBox:
    def __init__(self, serial, name):
        self.serial, self.key, self.name = serial, KEYS[serial], name
        self.hub = self.adjustable = self.usb = self.auto = True
        self.boot = {"Power/Hub": True, "Power/Variable": True, "Dew/Hub": False}
        self.voltage, self.level, self.dew, self.volts = 12, 8, {1: 41, 2: 41}, 13.5
        self.uptime, self.energy, self.over = "13.20:23:55.0220000", 2782.94, False
        self.started, self.connected, self.deaf, self.settings_broken = True, True, False, False


class FakeUnity:
    def __init__(self):
        self.boxes = [FakeBox("AAAA1111", "Scope A"), FakeBox("BBBB2222", "Scope B")]
        self.commands, self.mode, self.runner = [], "ok", None
        self.reads = {}

    async def start(self, port=32000):
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", self.handle)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", port).start()

    async def stop(self):
        await self.runner.cleanup()

    @staticmethod
    def ok(data, message="ok"):
        return web.json_response({"status": "success", "code": 200, "message": message, "data": data})

    @staticmethod
    def error(message, status=500):
        return web.json_response({"status": "error", "code": status, "message": message, "data": "   at Autofac..."}, status=status)

    async def handle(self, request):
        path, method = request.match_info["path"], request.method
        if self.mode == "html":
            return web.Response(text="<html>hello</html>", content_type="text/html")
        if self.mode == "hang":
            await asyncio.sleep(60)
        if path == "Server/DeviceManager/Connected":
            others = [{"uniqueKey": "x", "name": "FocusCube3", "fullName": "FocusCube 3", "deviceID": "FC3", "firmware": "1", "revision": "A"}]
            return self.ok([{"uniqueKey": b.key, "name": "PPBAdvance", "fullName": "Pocket PowerBox Advance", "deviceID": b.serial, "firmware": "2.12.3", "revision": "A"} for b in self.boxes if b.connected] + others)
        if path.startswith("Server/DeviceManager/Device/"):
            return self.ok(next(b.name for b in self.boxes if b.key == path.split("/")[3]))
        if not path.startswith("Driver/PPBAdvance/"):
            return web.Response(status=404)
        box = next((b for b in self.boxes if b.key == request.query.get("DriverUniqueKey") and b.connected), None)
        if box is None:
            return self.error("An exception was thrown while activating Peg.Server.Controllers.PPBAdvanceController.")
        path = path.removeprefix("Driver/PPBAdvance/")
        if method != "GET":
            self.commands.append((box.name, method, path))
        else:
            self.reads[path] = self.reads.get(path, 0) + 1
        if (method, path) == ("OPTIONS", "Start"):
            box.started = True
            return self.answer(box, {"state": "Started", "messageType": "DriverState"})
        if not box.started:
            return self.error("driver is not started")
        return self.get(box, path) if method == "GET" else self.command(box, method, path)

    def answer(self, box, message):
        return self.ok({"uniqueKey": box.key, "name": "PPBAdvance", "message": copy.deepcopy(message)})

    def get(self, box, path):
        if path == "Report":
            hub = [{"current": {"value": 0.2 if level else 0, "isOverCurrent": False, "messageType": "PortCurrentStatus"}, "port": {"number": port, "power": level, "messageType": "DewPortState"}, "messageType": "DewPortStatus"} for port, level in box.dew.items()]
            return self.answer(box, {"voltage": box.volts, "current": 0.56, "quadCurrent": 0.3, "power": 7, "temperature": 10.8, "humidity": 75, "dewPoint": 6.5, "isOverCurrent": box.over, "averageAmps": 0.62, "ampsPerHour": 206.05, "wattPerHour": box.energy, "upTime": box.uptime, "dewHubStatus": {"hub": hub, "messageType": "DewHubStatusPPB"}, "powerHubStatus": switch(box.hub), "powerVariablePortStatus": switch(box.adjustable), "ppbA_DualUSB2Status": switch(box.usb), "messageType": "AggregateReportPPB"})
        if box.settings_broken:
            return self.error("settings broken")
        if path == "Dew/Auto":
            return self.answer(box, {"switch": switch(box.auto), "messageType": "DewAutoSwitchState"})
        if path == "Dew/Auto/Aggressiveness":
            return self.answer(box, {"level": box.level, "messageType": "DewAutoAggressivenessLevelState"})
        if path == "Power/Variable":
            return self.answer(box, {"root": {"PowerVariablePortState": json.dumps({"Voltage": box.voltage, "MessageType": "PowerVariablePortState"}), "PowerVariablePortSwitchState": json.dumps({"Switch": {"State": "ON"}})}, "messageType": "AggregateDriver"})
        if path.endswith("/Bootstrap"):
            on = switch(box.boot[path.removesuffix("/Bootstrap")])
            return self.answer(box, {"state" if path.startswith("Dew") else "switch": on, "messageType": "x"})
        return web.Response(status=404)

    def command(self, box, method, path):
        """Accept only the documented method for each path."""
        parts = path.split("/")
        on = parts[-1] == "On"
        if box.deaf:
            return self.answer(box, {"messageType": "accepted, does nothing"})
        wanted = "PUT"
        if path == "Reboot":
            change = lambda: setattr(box, "uptime", "00:00:01.0000000")
        elif parts[:2] == ["Power", "Hub"] and len(parts) == 3:
            change = lambda: setattr(box, "hub", on)
        elif path in ("Power/Variable/On", "Power/Variable/Off"):
            change = lambda: setattr(box, "adjustable", on)
        elif parts[0] == "DualUSB2":
            change = lambda: setattr(box, "usb", on)
        elif parts[-2] == "Bootstrap":
            wanted, change = "POST", lambda: box.boot.__setitem__("/".join(parts[:2]), on)
        elif parts[:2] == ["Power", "Variable"] and parts[2] in ("3", "5", "8", "9", "12"):
            wanted, change = "POST", lambda: setattr(box, "voltage", int(parts[2]))
        elif parts[:3] == ["Dew", "Auto", "Aggressiveness"]:
            wanted, change = "POST", lambda: setattr(box, "level", int(parts[3]))
        elif parts[:2] == ["Dew", "Auto"]:
            wanted, change = "POST", lambda: setattr(box, "auto", on)
        elif parts[0] == "Dew" and parts[1] in ("1", "2"):
            change = lambda: box.dew.__setitem__(int(parts[1]), int(parts[2]))
        elif parts[0] == "Led":
            wanted, change = "POST", lambda: None
        else:
            return web.Response(status=404)
        if method != wanted:
            return web.Response(status=405)
        # Like the real box: the report shows the change a little later.
        asyncio.get_running_loop().call_later(0.7, change)
        return self.answer(box, {"messageType": "accepted"})
