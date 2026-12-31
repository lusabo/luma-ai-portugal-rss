import json
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path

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


def parse_iso(dt_str: str | None) -> datetime:
    if not dt_str:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)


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
        key=lambda e: parse_iso(e.get("event", {}).get("start_at")),
    )

    for entry in sorted_entries:
        ev = entry.get("event", {})
        api_id = ev.get("api_id") or entry.get("api_id", "")
        name = ev.get("name", "Evento sem título")
        slug = ev.get("url", "")
        event_url = f"https://lu.ma/{slug}" if slug and not slug.startswith("http") else (slug or "https://luma.com")
        start_at = ev.get("start_at")
        geo = ev.get("geo_address_info") or {}
        city = geo.get("city_state") or geo.get("city") or ""
        description_parts = []
        if start_at:
            description_parts.append(f"Data: {start_at}")
        if city:
            description_parts.append(f"Local: {city}")
        if entry.get("_queries"):
            description_parts.append(f"Queries: {', '.join(sorted(entry['_queries']))}")

        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = name
        ET.SubElement(item, "link").text = event_url
        ET.SubElement(item, "guid", isPermaLink="false").text = api_id or event_url
        ET.SubElement(item, "description").text = " | ".join(description_parts)
        ET.SubElement(item, "pubDate").text = format_datetime(parse_iso(start_at))

    ET.indent(rss, space="  ")
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def main() -> None:
    import urllib.parse  # noqa: F401 (usado em fetch_events)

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
    import urllib.parse
    main()