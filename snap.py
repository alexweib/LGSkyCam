import asyncio
import json
import math
import os
import socket
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from aiohttp import ClientSession, ClientTimeout, TCPConnector
from blinkpy.blinkpy import Blink
from blinkpy.auth import Auth
from PIL import Image, ImageDraw, ImageFont

LAT = 43.956
LON = -84.948

def deg_to_compass(deg):
    dirs = ("N","NNE","NE","ENE","E","ESE","SE","SSE","S","SSW","SW","WSW","W","WNW","NW","NNW")
    return dirs[round(deg / 22.5) % 16]

def load_font(size):
    paths = (
        "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    )
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def classify_precip(code, cur_precip, rain_1h):
    if code in (56, 57, 66, 67):
        return "FRZ RAIN", max(cur_precip, rain_1h)
    if code in (71, 73, 75, 77, 85, 86):
        return "SNOW", max(cur_precip, rain_1h)
    if code in (95, 96, 99):
        return "STORM", max(cur_precip, rain_1h)
    if code in (51, 53, 55, 61, 63, 65, 80, 81, 82) or cur_precip > 0:
        return "RAIN", max(cur_precip, rain_1h)
    return None, 0.0

async def fetch_weather():
    base_url = "https://" + "api.open-meteo.com" + "/v1/forecast"
    params = {
        "latitude": LAT,
        "longitude": LON,
        "current": "temperature_2m,apparent_temperature,precipitation,weather_code,cloud_cover,pressure_msl,wind_speed_10m,wind_direction_10m,wind_gusts_10m,is_day",
        "hourly": "wind_gusts_10m,precipitation",
        "past_days": 1,
        "forecast_days": 1,
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "America/Detroit",
    }

    connector = TCPConnector(family=socket.AF_INET)
    timeout = ClientTimeout(total=12)

    try:
        async with ClientSession(connector=connector, timeout=timeout) as wx_session:
            async with wx_session.get(base_url, params=params) as resp:
                data = await resp.json()

        cur = data.get("current", {})
        hourly = data.get("hourly", {})
        now_hour = str(cur.get("time", ""))[:13]
        times = hourly.get("time", [])
        idx = next((i for i, t in enumerate(times) if t.startswith(now_hour)), max(0, len(times) - 1))

        start_24 = max(0, idx - 23)
        all_gusts = hourly.get("wind_gusts_10m", [])
        all_rain = hourly.get("precipitation", [])

        gusts_24 = [v for v in all_gusts[start_24:idx + 1] if v is not None]
        gusts_1h = [v for v in all_gusts[max(0, idx - 1):idx + 1] if v is not None]
        rain_1h = float(all_rain[idx] or 0) if idx < len(all_rain) else 0.0

        temp = round(cur.get("temperature_2m", 0))
        feels = round(cur.get("apparent_temperature", temp))
        wind_dir = deg_to_compass(cur.get("wind_direction_10m", 0))
        wind_spd = round(cur.get("wind_speed_10m", 0))
        cur_gust = round(cur.get("wind_gusts_10m", 0))
        gust_1h = round(max(gusts_1h)) if gusts_1h else cur_gust
        gust_24h = round(max(gusts_24)) if gusts_24 else cur_gust
        baro_inhg = float(cur.get("pressure_msl", 1013.25)) * 0.02953
        code = int(cur.get("weather_code", 0))
        cloud_cover = int(cur.get("cloud_cover", 0))
        is_day = int(cur.get("is_day", 1))
        cur_precip = float(cur.get("precipitation", 0) or 0)

        parts = [f"TEMP: {temp}°"]

        if abs(feels - temp) >= 2:
            label = "WIND CHILL" if (temp <= 50 and feels < temp) else "FEELS LIKE"
            parts.append(f"{label}: {feels}°")

        parts.append(f"WIND: {wind_dir} {wind_spd}")
        parts.append(f"GUST 1H: {gust_1h}")
        parts.append(f"GUST 24H: {gust_24h}")

        precip_type, precip_amt = classify_precip(code, cur_precip, rain_1h)
        if precip_type:
            if precip_amt > 0:
                parts.append(f"{precip_type}: {precip_amt:.2f}\"")
            else:
                parts.append(f"PRECIP: {precip_type}")

        parts.append(f"BARO: {baro_inhg:.2f}\"")

        return {
            "ticker": "  |  ".join(parts),
            "cloud_cover": cloud_cover,
            "code": code,
            "is_day": is_day,
        }
    except Exception as e:
        print("Weather API warning (using fallback):", repr(e))
        return {
            "ticker": "TEMP: --°  |  WIND: --  |  GUST 1H: --  |  GUST 24H: --  |  BARO: --\"",
            "cloud_cover": 50,
            "code": 2,
            "is_day": 1,
        }

def draw_weather_icon(draw, x, y, size, cloud_cover, code, is_day):
    is_snow = code in (71, 73, 75, 77, 85, 86)
    is_storm = code in (95, 96, 99)
    is_rain = code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82)

    cx, cy = x + size // 2, y + size // 2

    if not (is_snow or is_storm or is_rain) and cloud_cover < 25:
        if is_day:
            r = size // 4
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(250, 204, 21, 255))
            for a in range(0, 360, 45):
                rad = math.radians(a)
                x1, y1 = cx + int((r + 3) * math.cos(rad)), cy + int((r + 3) * math.sin(rad))
                x2, y2 = cx + int((r + 7) * math.cos(rad)), cy + int((r + 7) * math.sin(rad))
                draw.line(((x1, y1), (x2, y2)), fill=(250, 204, 21, 255), width=2)
        else:
            r = size // 3
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(226, 232, 240, 255))
            draw.ellipse((cx - r + 7, cy - r - 4, cx + r + 7, cy + r - 4), fill=(10, 12, 16, 255))
        return

    if not (is_snow or is_storm or is_rain) and cloud_cover < 70:
        sr = size // 5
        sx, sy = x + size // 3, y + size // 3
        sun_color = (250, 204, 21, 255) if is_day else (203, 213, 225, 255)
        draw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=sun_color)

    cloud_color = (148, 163, 184, 255) if (is_storm or is_rain) else (241, 245, 249, 255)
    cy_base = y + int(size * 0.56)
    draw.ellipse((x + 4, cy_base - 8, x + 20, cy_base + 8), fill=cloud_color)
    draw.ellipse((x + 11, cy_base - 14, x + 29, cy_base + 6), fill=cloud_color)
    draw.ellipse((x + 21, cy_base - 9, x + 36, cy_base + 8), fill=cloud_color)
    draw.rectangle((x + 11, cy_base - 2, x + 29, cy_base + 8), fill=cloud_color)

    if is_rain:
        for rx in (x + 12, x + 20, x + 28):
            draw.line(((rx, cy_base + 10), (rx - 2, cy_base + 16)), fill=(56, 189, 248, 255), width=2)
    elif is_snow:
        for sx in (x + 12, x + 20, x + 28):
            draw.ellipse((sx - 2, cy_base + 11, sx + 2, cy_base + 15), fill=(255, 255, 255, 255))
    elif is_storm:
        bolt = [(x + 21, cy_base + 8), (x + 16, cy_base + 14), (x + 20, cy_base + 14), (x + 17, cy_base + 20)]
        draw.line(bolt, fill=(250, 204, 21, 255), width=2)

def burn_overlay(image_path, wx, dt_local):
    img = Image.open(image_path).convert("RGBA")
    img = img.resize((1280, 720), Image.Resampling.LANCZOS)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    W, H = img.size

    # 1. Top White Broadcast Banner
    bx1, by1, bx2, by2 = 20, 18, W - 20, 108
    draw.rectangle((bx1, by1, bx2, by2), fill=(255, 255, 255, 240))

    # Left Brand Logo (WWNLogo.png) + WEIBEL WEATHER NETWORK Text
    left_x = bx1 + 14
    if os.path.exists("WWNLogo.png"):
        llogo = Image.open("WWNLogo.png").convert("RGBA")
        lh = 74
        lw = int(llogo.width * (lh / llogo.height))
        llogo = llogo.resize((lw, lh), Image.Resampling.LANCZOS)
        overlay.paste(llogo, (left_x, by1 + 8), llogo)
        left_x += lw + 12

    f_brand = load_font(44)
    f_sub = load_font(17)
    draw.text((left_x, by1 + 12), "WEIBEL", fill=(105, 18, 22, 255), font=f_brand)
    draw.text((left_x + 2, by1 + 60), "WEATHER NETWORK", fill=(15, 23, 42, 255), font=f_sub)

    # Vertical Dividers
    div1_x = 365
    div2_x = W - 175
    draw.line(((div1_x, by1 + 10), (div1_x, by2 - 10)), fill=(180, 188, 200, 255), width=2)
    draw.line(((div2_x, by1 + 10), (div2_x, by2 - 10)), fill=(180, 188, 200, 255), width=2)

    # Center Title: LAKE GEORGE
    f_title = load_font(56)
    title_text = "LAKE GEORGE"
    tw = int(draw.textlength(title_text, font=f_title))
    tx = div1_x + ((div2_x - div1_x) - tw) // 2
    draw.text((tx, by1 + 15), title_text, fill=(10, 14, 22, 255), font=f_title)

    # Right Logo: LGPOA-50-logo.png
    if os.path.exists("LGPOA-50-logo.png"):
        rlogo = Image.open("LGPOA-50-logo.png").convert("RGBA")
        rh = 80
        rw = int(rlogo.width * (rh / rlogo.height))
        rlogo = rlogo.resize((rw, rh), Image.Resampling.LANCZOS)
        rx = div2_x + ((bx2 - div2_x) - rw) // 2
        overlay.paste(rlogo, (rx, by1 + 5), rlogo)

    # 2. Black Telemetry Ticker Bar + Dynamic Cloud/Weather Icon
    tx1, ty1, tx2, ty2 = 35, 108, W - 175, 146
    draw.rectangle((tx1, ty1, tx2, ty2), fill=(10, 12, 16, 238))

    draw_weather_icon(draw, tx1 + 10, ty1 + 1, 36, wx["cloud_cover"], wx["code"], wx["is_day"])

    f_ticker = load_font(18)
    draw.text((tx1 + 52, ty1 + 9), wx["ticker"], fill=(255, 255, 255, 255), font=f_ticker)

    # 3. Top-Right Timestamp Box
    ts_x1, ts_y1, ts_x2, ts_y2 = W - 175, 108, W - 20, 152
    draw.rectangle((ts_x1, ts_y1, ts_x2, ts_y2), fill=(15, 23, 42, 235))
    f_ts = load_font(14)
    date_line = dt_local.strftime("%-m/%-d/%Y %-I:%M %p")
    day_line = dt_local.strftime("%a %-I:%M %p").upper()
    draw.text((ts_x1 + 10, ts_y1 + 4), date_line, fill=(255, 255, 255, 255), font=f_ts)
    draw.text((ts_x1 + 42, ts_y1 + 22), day_line, fill=(255, 255, 255, 255), font=f_ts)

    # 4. LIVE Pill Badge
    lx1, ly1, lx2, ly2 = W - 135, 160, W - 20, 198
    draw.rectangle((lx1, ly1, lx2, ly2), fill=(135, 24, 28, 230), outline=(255, 255, 255, 80), width=1)
    draw.ellipse((lx1 + 12, ly1 + 10, lx1 + 30, ly1 + 28), fill=(255, 255, 255, 255), outline=(220, 38, 38, 255), width=3)
    f_live = load_font(22)
    draw.text((lx1 + 38, ly1 + 6), "LIVE", fill=(255, 255, 255, 255), font=f_live)

    final_img = Image.alpha_composite(img, overlay).convert("RGB")
    final_img.save(image_path, "JPEG", quality=92)


async def capture_sky():
    token_data = json.loads(os.environ["BLINK_TOKEN_JSON"])
    camera_name = os.environ["BLINK_CAMERA_NAME"]

    session = ClientSession()
    try:
        blink = Blink(session=session)
        blink.auth = Auth(token_data, no_prompt=True, session=session)
        await blink.start()

        if camera_name not in blink.cameras:
            available = list(blink.cameras.keys())
            raise ValueError(f"Camera '{camera_name}' not found. Available: {available}")

        camera = blink.cameras[camera_name]
        await camera.snap_picture()
        await blink.refresh(force=True)
        await camera.image_to_file("skycam.jpg")

        wx = await fetch_weather()
        now_utc = datetime.now(timezone.utc)
        now_detroit = now_utc.astimezone(ZoneInfo("America/Detroit"))

        burn_overlay("skycam.jpg", wx, now_detroit)

        with open("status.json", "w") as f:
            json.dump({"updated_utc": now_utc.isoformat()}, f)

        print("Snapshot with updated broadcast telemetry saved successfully!")
    finally:
        await session.close()


if __name__ == "__main__":
    asyncio.run(capture_sky())

if __name__ == "__main__":
    asyncio.run(capture_sky())
