import os
import re
import json
from datetime import datetime

import requests

# 1. Konfigurasjon
APIFY_API_TOKEN = os.environ.get("APIFY_API_TOKEN", "DIN_APIFY_API_NOKKEL")
ACTOR_ID = "apify~facebook-events-scraper"
OUTPUT_FIL = "kulturkalender.json"

# 2. Fast liste over arrangørsider i regionen
# Legg inn full URL til /events for hver scene, kulturhus, museum eller arrangør.
ARRANGOERSIDER = [
    "https://www.facebook.com/grieghallen/events",
    "https://www.facebook.com/bergenkunsthall/events",
    "https://www.facebook.com/kodenorge/events",
    "https://www.facebook.com/ostrebergen/events",
    "https://www.facebook.com/litthusbergen/events",
    # Legg til flere arrangører under:
    # "https://www.facebook.com/navn-paa-arrangor/events",
]

# 3. Kategori- og sjangerregler (nøkkelord -> kategori)
# Rekkefølgen betyr noe: første treff vinner dersom flere ord matcher.
KATEGORI_REGLER = {
    "Klubb": [
        r"\bklubb\b", r"\bklubbklubb\b", r"\bdj\b", r"\bvinyl\b", r"\btechno\b",
        r"\bhouse\b", r"\belektronisk\b", r"\brave\b", r"\bnattklubb\b", r"\bclub\b"
    ],
    "Konsert": [
        r"\bkonsert\b", r"\blivemusikk\b", r"\bband\b", r"\bartist\b", r"\btrio\b",
        r"\bkvartett\b", r"\bkammermusikk\b", r"\bfilharmonisk\b", r"\bjazz\b",
        r"\bmetal\b", r"\brock\b", r"\bpunk\b", r"\bindie\b", r"\bpop\b", r"\bsynth\b"
    ],
    "Teater": [
        r"\bteater\b", r"\bscenekunst\b", r"\bforestilling\b", r"\bpremiere\b",
        r"\bdans\b", r"\bopera\b", r"\bstandup\b", r"\bkomedie\b", r"\brevy\b"
    ],
    "Utstilling": [
        r"\butstilling\b", r"\bvernissage\b", r"\bkunsthall\b", r"\bgalleri\b",
        r"\bomvisning\b", r"\bfotokunst\b", r"\bskulptur\b", r"\bvisning\b", r"\bmuseum\b"
    ],
    "Litteratur": [
        r"\blitteratur\b", r"\bforfatter\b", r"\bopplesning\b", r"\bbokbad\b",
        r"\bsamtale\b", r"\bpoesi\b", r"\blyrikk\b"
    ],
}

# Valgfritt: filtrer kun ut bestemte kategorier (sett til None for å beholde alle)
TILLATTE_KATEGORIER = None  # Eksempel: {"Konsert", "Klubb", "Utstilling", "Teater"}

# Valgfritt: ord som gjør at et arrangement filtreres bort
EKSKLUDER_NOEKKEWORD = [
    # r"\bavlyst\b",
]


def bestem_kategori(event: dict) -> str:
    """Klassifiserer arrangementet basert på tittel, beskrivelse og sted."""
    tekst = " ".join([
        str(event.get("name") or ""),
        str(event.get("description") or ""),
        str((event.get("location") or {}).get("name") or ""),
    ]).lower()

    for kategori, moenstre in KATEGORI_REGLER.items():
        for moenster in moenstre:
            if re.search(moenster, tekst, flags=re.IGNORECASE):
                return kategori

    return "Annet"


def skal_ekskluderes(event: dict) -> bool:
    """Avgjør om arrangementet skal hoppes over."""
    if event.get("isCanceled"):
        return True

    tekst = " ".join([
        str(event.get("name") or ""),
        str(event.get("description") or ""),
    ]).lower()

    for ord_moenster in EKSKLUDER_NOEKKEWORD:
        if re.search(ord_moenster, tekst, flags=re.IGNORECASE):
            return True

    return False


def hent_og_kompiler_arrangementer():
    if not ARRANGOERSIDER:
        raise ValueError("ARRANGOERSIDER er tom. Legg til minst én Facebook /events-lenke.")

    url = f"https://api.apify.com/v2/acts/{ACTOR_ID}/run-sync-get-dataset-items?token={APIFY_API_TOKEN}"

    payload = {
        "startUrls": [{"url": side} for side in ARRANGOERSIDER],
        "maxEvents": 200,
    }

    print(f"Henter arrangementer fra {len(ARRANGOERSIDER)} arrangørsider...")
    response = requests.post(url, json=payload, timeout=180)
    response.raise_for_status()
    raa_data = response.json()

    strukturert_kalender = []
    sedde_ider = set()

    for event in raa_data:
        if skal_ekskluderes(event):
            continue

        event_id = event.get("id")
        if event_id and event_id in sedde_ider:
            continue
        if event_id:
            sedde_ider.add(event_id)

        kategori = bestem_kategori(event)
        if TILLATTE_KATEGORIER is not None and kategori not in TILLATTE_KATEGORIER:
            continue

        beskrivelse_ra = str(event.get("description") or "").strip()
        kort_beskrivelse = (
            beskrivelse_ra[:300].rstrip() + "..."
            if len(beskrivelse_ra) > 300
            else beskrivelse_ra
        )

        location = event.get("location") or {}
        tickets = event.get("ticketsInfo") or {}

        renset_event = {
            "id": event_id,
            "tittel": event.get("name"),
            "kategori": kategori,
            "beskrivelse": kort_beskrivelse,
            "starttid": event.get("utcStartDate"),
            "visningsdato": event.get("dateTimeSentence"),
            "sted": location.get("name"),
            "adresse": event.get("address"),
            "bilde_url": event.get("imageUrl"),
            "facebook_lenke": event.get("url"),
            "billett_lenke": tickets.get("buyUrl"),
        }
        strukturert_kalender.append(renset_event)

    # Sorter kronologisk (arrangementer uten starttid legges til slutt)
    strukturert_kalender.sort(
        key=lambda x: x["starttid"] or "9999-12-31T23:59:59Z"
    )

    kategorier_funnet = sorted(
        {e["kategori"] for e in strukturert_kalender if e.get("kategori")}
    )

    sluttprodukt = {
        "sist_oppdatert": datetime.now().isoformat(),
        "antall_arrangementer": len(strukturert_kalender),
        "kategorier": kategorier_funnet,
        "arrangementer": strukturert_kalender,
    }

    with open(OUTPUT_FIL, "w", encoding="utf-8") as f:
        json.dump(sluttprodukt, f, ensure_ascii=False, indent=2)

    print(f"Ferdig! Lagret {len(strukturert_kalender)} arrangementer i {OUTPUT_FIL}.")


if __name__ == "__main__":
    hent_og_kompiler_arrangementer()
