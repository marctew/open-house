"""List the music providers Alexa offers this account (looking for the Open House music skill)."""
import asyncio
import json

from alexapy import AlexaAPI

import trigger


async def main():
    login = await trigger.get_login()
    try:
        r = await AlexaAPI._static_request("get", login, "/api/behaviors/entities?skillId=amzn1.ask.1p.music")
        data = await r.json(content_type=None)
        (trigger.LOGS / "providers.json").write_text(json.dumps(data, indent=2))
        for p in data if isinstance(data, list) else data.get("entities", data):
            if isinstance(p, dict):
                print(p.get("id"), "|", p.get("displayName"), "|", p.get("availability"),
                      "|", p.get("supportedOperations") or p.get("supportedProperties"))
    finally:
        await login.close()


asyncio.run(main())
