import asyncio
import json
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from aiohttp import ClientSession
from blinkpy.blinkpy import Blink
from blinkpy.auth import Auth
from PIL import Image, ImageDraw, ImageFont

LAT = 43.956
LON = -84.948

def deg_to_compass(deg):
    dirs = ["N","NNE","NE","ENE","E","ESE","SE","SSE","S","SSW","SW","WSW","W","WNW","NW","NNW"]
    return dirs[round(deg / 22.5) % 16]

def load_font(size, bold=True):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

async def fetch_weather(session):
    url = (
        f"https://open-meteo.com{LAT}&longitude={LON}"
        f"&current=temperature_2m,dew_point_2m,wind_speed_10m,wind_direction_10m,wind_gusts_10m"
        f"&hourly=wind_gusts_10m,precipitation&past_days=1&forecast_days=1"
        f"&temperature_unit=fahrenheit&wind_speed_unit=mph&precipitation_unit=inch&timezone=America%2FDetroit"
    )
    async with session.get(url) as resp:
        data = await resp.json()

    cur = data["current"]
    now_hour = cur["time"][:13]
    times = data["hourly"]["time"]
    idx = next((i for i, t in enumerate(times) if t.startswith(now_hour)), len(times) - 1)

    start_24 = max(0, idx - 23)
    gusts_24 = [v for v in data["hourly"]["wind_gusts_10m"][start_24:idx + 1] if v is not None]
    gusts_1h = [v for v in data["hourly"]["wind_gusts_10m"][max(0, idx - 1):idx + 1] if v is not None]
    rain_24 = sum(v or 0 for v in data["hourly"]["precipitation"][start_24:idx + 1])

    return {
        "temp": round(cur["temperature_2m"]),
        "dp": round(cur["dew_point_2m"]),
        "wind": f"{deg_to_compass(cur['wind_direction_10m'])} {round(cur['wind_speed_10m'])}",
        "gust": round(cur["wind_gusts_10m"]),
        "gust1h": round(max(gusts_1h)) if gusts_1h else round(cur["wind_gusts_10m"]),
        "gust24h": round(max(gusts_24)) if gusts_24 else round(cur["wind_gusts_10m"]),
        "rain": f"{rain_24:.2f}\"",
    }

def burn_overlay(image_path, wx, dt_local):
    img = Image.open(image_path).convert("RGBA")
    # Standardize to 1280x720 16:9 broadcast canvas for crisp text
    img = img.resize((1280, 720), Image.Resampling.LANCZOS)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    W, H = img.size

    # 1. Top White Broadcast Banner
    bx1, by1, bx2, by2 = 20, 18, W - 20, 108
    draw.rectangle([bx1, by1, bx2, by2], fill=(255, 255, 255, 240))

    # Left Logo & WEIBEL WEATHER NETWORK
    left_x = bx1 + 14
    if os.path.exists("weibel-logo.png"):
        logo = Image.open("weibel-logo.png").convert("RGBA")
        lh = 74
        lw = int(logo.width * (lh / logo.height))
        logo = logo.resize((lw, lh), Image.Resampling.LANCZOS)
        overlay.paste(logo, (left_x, by1 + 8), logo)
        left_x += lw + 12

    f_brand = load_font(44, bold=True)
    f_sub = load_font(17, bold=True)
    draw.text((left_x, by1 + 12), "WEIBEL", fill=(105, 18, 22, 255), font=f_brand)
    draw.text((left_x + 2, by1 + 60), "WEATHER NETWORK", fill=(15, 23, 42, 255), font=f_sub)

    # Vertical Dividers
    div1_x = 365
    div2_x = W - 175
    draw.line([(div1_x, by1 + 10), (div1_x, by2 - 10)], fill=(180, 188, 200, 255), width=2)
    draw.line([(div2_x, by1 + 10), (div2_x, by2 - 10)], fill=(180, 188, 200, 255), width=2)

    # Center Title: LAKE GEORGE
    f_title = load_font(54, bold=True)
    title_text = "LAKE GEORGE"
    tb = draw.textbbox((0, 0), title_text, font=f_title)
    tw = tb[2] - tb[0]
    tx = div1_x + ((div2_x - div1_x) - tw) // 2
    draw.text((tx, by1 + 16), title_text, fill=(10, 14, 22, 255), font=f_title)

    # Right Logo: LGPOA
    if os.path.exists("lgpoa-logo.png"):
        rlogo = Image.open("lgpoa-logo.png").convert("RGBA")
        rh = 80
        rw = int(rlogo.width * (rh / rlogo.height))
        rlogo = rlogo.resize((rw, rh), Image.Resampling.LANCZOS)
        rx = div2_x + ((bx2 - div2_x) - rw) // 2
        overlay.paste(rlogo, (rx, by1 + 5), rlogo)

    # 2. Black Telemetry Ticker Bar
    tx1, ty1, tx2, ty2 = 112, 108, W - 175, 144
    draw.rectangle([tx1, ty1, tx2, ty2], fill=(10, 12, 16, 238))
    ticker_str = (
        f"TEMP: {wx['temp']}°   DP: {wx['dp']}°   WIND: {wx['wind']}   "
        f"GUST: {wx['gust']}   GUST 1H: {wx['gust1h']}   GUST 24H: {wx['gust24h']}   RAIN: {wx['rain']}"
    )
    f_ticker = load_font(21, bold=True)
    draw.text((tx1 + 14, ty1 + 6), ticker_str, fill=(255, 255, 255, 255), font=f_ticker)

    # 3. Top-Right Timestamp Box
    ts_x1, ts_y1, ts_x2, ts_y2 = W - 175, 108, W - 20, 152
    draw.rectangle([ts_x1, ts_y1, ts_x2, ts_y2], fill=(15, 23, 42, 235))
    f_ts = load_font(14, bold=True)
    date_line = dt_local.strftime("%-m/%-d/%Y %-I:%M %p")
    day_line = dt_local.strftime("%a %-I:%M %p").upper()
    draw.text((ts_x1 + 10, ts_y1 + 4), date_line, fill=(255, 255, 255, 255), font=f_ts)
    draw.text((ts_x1 + 42, ts_y1 + 22), day_line, fill=(255, 255, 255, 255), font=f_ts)

    # 4. LIVE Pill Badge
    lx1, ly1, lx2, ly2 = W - 135, 160, W - 20, 198
    draw.rounded_rectangle([lx1, ly1, lx2, ly2], radius=6, fill=(135, 24, 28, 230), outline=(255, 255, 255, 80), width=1)
    draw.ellipse([lx1 + 12, ly1 + 10, lx1 + 30, ly1 + 28], fill=(255, 255, 255, 255), outline=(220, 38, 38, 255), width=3)
    f_live = load_font(22, bold=True)
    draw.text((lx1 + 38, ly1 + 6), "LIVE", fill=(255, 255, 255, 255), font=f_live)

    final_img = Image.alpha_composite(img, overlay).convert("RGB")
    final_img.save(image_path, "JPEG", quality=92)

async def capture_sky():
    token_data = json.loads(os.environ["BLINK_TOKEN_JSON"])
    camera_name = os.environ["BLINK_CAMERA_NAME"]

    session = ClientSession()
    blink = Blink(session=session)
    blink.auth = Auth(token_data, no_prompt=True, session=session)
    await blink.start()

    if camera_name not in blink.cameras:
        available = list(blink.cameras.keys())
        await session.close()
        raise ValueError(f"Camera '{camera_name}' not found. Available: {available}")

    camera = blink.cameras[camera_name]
    await camera.snap_picture()
    await blink.refresh(force=True)
    await camera.image_to_file("skycam.jpg")

    wx = await fetch_weather(session)
    now_utc = datetime.now(timezone.utc)
    now_detroit = now_utc.astimezone(ZoneInfo("America/Detroit"))

    burn_overlay("skycam.jpg", wx, now_detroit)

    with open("status.json", "w") as f:
        json.dump({"updated_utc": now_utc.isoformat()}, f)

    await session.close()
    print("Snapshot with broadcast overlay saved successfully!")

if __name__ == "__main__":
    asyncio.run(capture_sky())
