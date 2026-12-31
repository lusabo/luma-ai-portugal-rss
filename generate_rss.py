import json
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

QUERIES = [
    "Portugal",
    "Lisboa",
    "Porto",
    "Braga",
    "Coimbra",
    "Aveiro",
    "Faro",
]

BASE_URL = "https://api.luma.com/discover/get-paginated-events?discover_category_api_id=cat-ai&query={query}"
OUTPUT_FILE = Path("feed.xml")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; LumaRSSBot/1.0)",
    "Accept": "application/json",
}


def fetch_events(query: str) -> list[dict]:
    url = BASE_URL.format(query=urllib.parse.quote(query))
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data.get("entries", [])


DEFAULT_TZ = "Europe/Lisbon"
FAR_FUTURE = datetime.max.replace(tzinfo=timezone.utc)


def parse_iso(dt_str: str | None) -> datetime | None:
    if not dt_str:
        return None
    try:
        return datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    except ValueError:
        return None


def event_tz(ev: dict) -> ZoneInfo:
    try:
        return ZoneInfo(ev.get("timezone") or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TZ)


def local_iso(dt: datetime, tz: ZoneInfo) -> str:
    # Hora local do evento com offset explícito (ex.: 2027-07-01T18:00:00+01:00)
    return dt.astimezone(tz).isoformat(timespec="seconds")


def build_description(ev: dict) -> str:
    tz = event_tz(ev)
    start = parse_iso(ev.get("start_at"))
    end = parse_iso(ev.get("end_at"))
    geo = ev.get("geo_address_info") or {}
    localized = (geo.get("localized") or {}).get("pt-PT") or {}

    if ev.get("location_type") == "online":
        city = "Online"
    else:
        city = localized.get("city") or geo.get("city") or ""
    venue = localized.get("address") or geo.get("address") or ""
    address = localized.get("full_address") or geo.get("full_address") or ""

    parts = []
    if start:
        parts.append(f"Início: {local_iso(start, tz)}")
    if end:
        parts.append(f"Fim: {local_iso(end, tz)}")
    if start or end:
        parts.append(f"Fuso horário: {tz.key}")
    if city:
        parts.append(f"Cidade: {city}")
    if venue:
        parts.append(f"Local: {venue}")
    if address and address != venue:
        parts.append(f"Morada: {address}")
    return " | ".join(parts)


def build_rss(entries_by_id: dict[str, dict]) -> bytes:
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")

    ET.SubElement(channel, "title").text = "Eventos de IA no Luma — Portugal"
    ET.SubElement(channel, "link").text = "https://luma.com/discover/ai"
    ET.SubElement(channel, "description").text = (
        "Agregado automático de eventos de IA no Luma (Portugal, Lisboa, Porto, Braga, Coimbra, Aveiro, Faro)."
    )
    ET.SubElement(channel, "language").text = "pt-PT"
    ET.SubElement(channel, "lastBuildDate").text = format_datetime(datetime.now(timezone.utc))

    # Ordena do evento mais próximo para o mais distante
    sorted_entries = sorted(
        entries_by_id.values(),
        key=lambda e: parse_iso(e.get("event", {}).get("start_at")) or FAR_FUTURE,
    )

    for entry in sorted_entries:
        ev = entry.get("event", {})
        api_id = ev.get("api_id") or entry.get("api_id", "")
        name = ev.get("name", "Evento sem título")
        slug = ev.get("url", "")
        event_url = f"https://lu.ma/{slug}" if slug and not slug.startswith("http") else (slug or "https://luma.com")
        start = parse_iso(ev.get("start_at"))

        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = name
        ET.SubElement(item, "link").text = event_url
        ET.SubElement(item, "guid", isPermaLink="false").text = api_id or event_url
        ET.SubElement(item, "description").text = build_description(ev)
        if start:
            ET.SubElement(item, "pubDate").text = format_datetime(start)

    ET.indent(rss, space="  ")
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def main() -> None:
    entries_by_id: dict[str, dict] = {}
    for q in QUERIES:
        try:
            entries = fetch_events(q)
        except Exception as exc:
            print(f"[aviso] Falha ao buscar '{q}': {exc}")
            continue

        for entry in entries:
            ev = entry.get("event", {})
            key = ev.get("api_id") or entry.get("api_id") or ev.get("url")
            if not key:
                continue
            if key not in entries_by_id:
                entry["_queries"] = {q}
                entries_by_id[key] = entry
            else:
                entries_by_id[key]["_queries"].add(q)

    OUTPUT_FILE.write_bytes(build_rss(entries_by_id))
    print(f"Gerado {OUTPUT_FILE} com {len(entries_by_id)} eventos únicos.")


if __name__ == "__main__":
    main()