"""A fake Alexa account that behaves like the real one did in the spike (F4-F11)."""
from __future__ import annotations

import asyncio
import copy
import json
import uuid

WHA = "A3C9PE6TNYLTCH"

ECHOS = [
    ("G8M2DB05423702EC", "Gaming Room Echo", "ASQZWP4GPYUT7"),
    ("G090XG1213760E00", "Upper Hallway Echo", "A1RABVCI4QCIKC"),
    ("G0922K0742550MC3", "Bedroom Echo", "A4ZXE0RM7LQ7A"),
    ("G8M2DB054237065H", "Kitchen Echo", "ASQZWP4GPYUT7"),
    ("G2A0P308814100W0", "Front Room Echo", "A7WXQPH584YP"),
    ("G090XG12137509UL", "Lower Hallway Echo", "A1RABVCI4QCIKC"),
    ("G0922K06243416DN", "Marc's 2nd Echo Dot", "A4ZXE0RM7LQ7A"),   # not multi-room (F15)
]
SPACE = "2f3dcbe6-e9f0-48be-9265-b949c5db0196"
ROOM_GROUP_ID = f"amzn1.HomeAutomation.ApplianceGroup.A1S55YQ6SGTZLU.{SPACE}"
HIDDEN = "077369e50eda4546b3be74a6afe36eca"
EVERYWHERE = "471691176b2146199426d69709ff0dde"
UPSTAIRS = "28c47399317e4d07927daabcbf1acdb2"


class FakeAlexa:
    def __init__(self) -> None:
        self.connected = False
        self.calls: list[tuple] = []
        all6 = sorted(s for s, n, _ in ECHOS if "2nd" not in n)
        self.groups = {
            EVERYWHERE: {"serial": EVERYWHERE, "name": "Everywhere", "members": all6, "category": "USER_CREATED_MRM"},
            UPSTAIRS: {"serial": UPSTAIRS, "name": "Upstairs", "category": "USER_CREATED_MRM",
                       "members": sorted(["G8M2DB05423702EC", "G090XG1213760E00", "G0922K0742550MC3",
                                          "G090XG12137509UL"])},
            HIDDEN: {"serial": HIDDEN, "name": "TestGroup", "category": "ROOM", "members": sorted(
                ["G090XG1213760E00", "G0922K0742550MC3", "G090XG12137509UL", "G2A0P308814100W0"])},
        }
        self.room = {
            "name": "TestGroup", "groupId": ROOM_GROUP_ID,
            "applianceIds": [json.dumps({"dsn": "G8M2DB05423702EC", "deviceType": "ASQZWP4GPYUT7"})],
            "defaults": [{"defaultType": "AUDIO", "endpointType": "MRMG",
                          "defaultId": {"__type": "AmazonBridgeIdentity", "deviceType": WHA,
                                        "deviceSerialNumber": HIDDEN}}],
            "implicitTargetingByType": {"audio": "OFF"},
        }
        self.extra_rooms: list[dict] = []   # more room groups (member launch mode tests)
        self.stick = True                 # set False to simulate writes that don't stick
        self.on_text_command = None       # async callback(device, text)
        self.created_at: dict[str, float] = {}

    async def connect(self):
        self.connected = True

    async def close(self):
        self.connected = False

    async def devices(self):
        out = [{"serial": s, "name": n, "type": t, "family": "ECHO", "online": True, "locale": "en-GB",
                "members": []} for s, n, t in ECHOS]
        out += [{"serial": g["serial"], "name": g["name"], "type": WHA, "family": "WHA", "online": True,
                 "locale": "en-GB", "members": g["members"]} for g in self.groups.values()]
        return out

    async def music_groups(self):
        return [copy.deepcopy(g) for g in self.groups.values()]

    async def room_groups(self):
        return [copy.deepcopy(r) for r in [self.room, *self.extra_rooms]]

    def add_room(self, name, serials, rid):
        self.extra_rooms.append({
            "name": name, "groupId": f"amzn1.HomeAutomation.ApplianceGroup.X.{rid}",
            "applianceIds": [json.dumps({"dsn": s, "deviceType": "X"}) for s in serials],
            "defaults": [], "implicitTargetingByType": {"audio": "OFF"}})
        return self.extra_rooms[-1]

    async def update_room_group(self, group_id, changes):
        self.calls.append(("update", copy.deepcopy(changes)) if group_id == self.room["groupId"]
                          else ("update", copy.deepcopy(changes), group_id))
        if not self.stick:
            return True
        room = next(r for r in [self.room, *self.extra_rooms] if r["groupId"] == group_id)
        if "defaults" in changes:
            room["defaults"] = copy.deepcopy(changes["defaults"])
            room["implicitTargetingByType"] = {"audio": "OFF"}       # F10
        if "implicitTargetingByType" in changes:
            room["implicitTargetingByType"] = copy.deepcopy(changes["implicitTargetingByType"])
        return True

    async def create_music_group(self, name, members, space_id):
        self.calls.append(("create", name, space_id))
        serial = uuid.uuid4().hex
        self.groups[serial] = {"serial": serial, "name": name, "members": sorted(m["dsn"] for m in members),
                               "category": "USER_CREATED_MRM"}
        return copy.deepcopy(self.groups[serial])

    async def delete_music_group(self, group_id):
        self.calls.append(("delete", group_id))
        return self.groups.pop(group_id, None) is not None

    async def text_command(self, device, text):
        self.calls.append(("say", device["serial"], text))
        if self.on_text_command:
            asyncio.get_running_loop().create_task(self.on_text_command(device, text))

    async def stop(self, device):
        self.calls.append(("stop", device["serial"]))

    async def set_volume(self, device, level):
        self.calls.append(("volume", device["serial"], level))

    async def set_volumes(self, devices, level):
        if len(devices) == 1:                       # as the real client: one Echo, plain call
            return await self.set_volume(devices[0], level[0] if isinstance(level, list) else level)
        self.calls.append(("volumes", tuple(d["serial"] for d in devices), level))

    # helpers for tests
    def pointed(self):
        d = next(x for x in self.room["defaults"] if x["defaultType"] == "AUDIO")
        return d["defaultId"]["deviceSerialNumber"], self.room["implicitTargetingByType"]["audio"]
