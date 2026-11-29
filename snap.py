import asyncio
import json
import os
from datetime import datetime, timezone
from aiohttp import ClientSession
from blinkpy.blinkpy import Blink
from blinkpy.auth import Auth
from blinkpy.helpers.util import json_load

async def capture_sky():
    token_data = json.loads(os.environ["BLINK_TOKEN_JSON"])
    camera_name = os.environ["Lake George Sky Cam"]

    session = ClientSession()
    blink = Blink(session=session)
    auth = Auth(token_data, no_prompt=True)
    blink.auth = auth
    await blink.start()

    if camera_name not in blink.cameras:
        available = list(blink.cameras.keys())
        await session.close()
        raise ValueError(f"Camera '{camera name}' not found. Available: {available}")

    camera = blink.cameras[camera name]
    await camera.snap_picture()
    await blink.refresh(force=True)
    await camera.image_to_file("skycam.jpg")

    # Save timestamp for the web app
    with open("status.json", "w") as f:
        json.dump({"updated_utc": datetime.now(timezone.utc).isoformat()}, f)

    await session.close()
    print("Snapshot saved successfully!")

if __name__ == "__main__":
    asyncio.run(capture_sky())
