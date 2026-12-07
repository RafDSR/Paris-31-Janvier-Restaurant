import json
import os
import re
import sqlite3
import time
from datetime import datetime
from typing import List, Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from ddgs import DDGS
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

DB_PATH = "menus_31_decembre.db"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = "gemini-3.5-flash-lite"

REQUETES = [
    '"menu 31 décembre 2026" restaurant Paris',
    "menu saint-sylvestre 2026 restaurant Paris",
    '"réveillon 31 décembre 2026" menu restaurant Paris',
    "menu 31 décembre restaurant Paris",
    "menu saint-sylvestre restaurant Paris",
    "menu réveillon nouvel an restaurant Paris",
    "dîner 31 décembre carte menu restaurant Paris",
    "menu de fête 31 décembre restaurant Paris",
    "menu 31 décembre restaurant Paris 1er 2e 3e 4e",
    "menu 31 décembre restaurant Paris 5e 6e 7e",
    "menu 31 décembre restaurant Paris 8e 9e 16e 17e",
    "menu 31 décembre restaurant Paris 10e 11e 12e 18e 19e 20e",
    "menu 31 décembre restaurant Paris 13e 14e 15e",
    "brasserie bistro menu réveillon 31 décembre Paris",
    "hôtel restaurant menu saint-sylvestre 31 décembre Paris",
    "restaurant gastronomique menu nouvel an 31 décembre Paris",
    "restaurant fruits de mer huîtres champagne menu 31 décembre Paris",
    "restaurant italien trattoria menu réveillon 31 décembre Paris",
    "menu à volonté 31 décembre restaurant Paris Île-de-France",
    "sélection restaurants menu 31 décembre Paris",
    "menu 31 décembre restaurant Île-de-France",
    "menu saint-sylvestre restaurant Hauts-de-Seine 92",
    "menu saint-sylvestre restaurant Val-de-Marne 94 Seine-Saint-Denis 93",
    "menu réveillon 31 décembre Yvelines 78 Essonne 91 Val-d'Oise 95 Seine-et-Marne 77",
]

MOTS_CLES_31 = [
    "31 décembre",
    "31 decembre",
    "31/12",
    "saint-sylvestre",
    "saint sylvestre",
    "nouvel an",
    "réveillon",
    "reveillon",
]


class MenuExtrait(BaseModel):
    est_menu_31_decembre: bool = Field(
        description="Vrai uniquement si la page concerne un menu, une annonce ou un dîner du soir du 31 décembre / Saint-Sylvestre / Nouvel An."
    )
    restaurant: str = Field(
        description="Nom exact du restaurant ou de l'établissement."
    )
    zone: str = Field(
        description="Arrondissement de Paris (ex. 'Paris 8e') ou commune/département d'Île-de-France (ex. 'Boulogne-Billancourt (92)')."
    )
    prix: Optional[float] = Field(
        default=None,
        description="Prix exact du menu principal par personne en euros (nombre uniquement, ex. 145.0). Null si non précisé.",
    )
    note: Optional[str] = Field(
        default=None,
        description="Note du restaurant si explicitement visible sur la page (ex. '4.6/5 Google', '8.9/10 TheFork', '4.5/5 TripAdvisor'). Null si absente.",
    )
    plats_principaux: List[str] = Field(
        default_factory=list,
        description="Liste concise des entrées, plats et desserts phares mentionnés dans le menu.",
    )
    resume_menu: str = Field(
        description="Résumé court (1 à 2 phrases) du menu, de l'ambiance ou des options (accord mets-vins, végétarien)."
    )


def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS menus (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            restaurant TEXT NOT NULL,
            zone TEXT NOT NULL,
            prix REAL,
            note TEXT,
            plats_principaux TEXT,
            resume_menu TEXT,
            url TEXT UNIQUE,
            date_ajout TEXT NOT NULL,
            derniere_verif TEXT NOT NULL
        )
    """)
    colonnes = [row[1] for row in c.execute("PRAGMA table_info(menus)").fetchall()]
    if "plats_principaux" not in colonnes:
        c.execute("ALTER TABLE menus ADD COLUMN plats_principaux TEXT")
    if "note" not in colonnes:
        c.execute("ALTER TABLE menus ADD COLUMN note TEXT")
    conn.commit()
    conn.close()


def rechercher_urls_web(requete, max_resultats=10):
    urls = []
    with DDGS() as ddgs:
        resultats = ddgs.text(requete, region="fr-fr", max_results=max_resultats)
        for r in resultats:
            lien = r.get("href")
            if lien:
                urls.append(lien)
    return urls


def nettoyer_texte_page(html_text: str, max_chars: int = 12000) -> str:
    soup = BeautifulSoup(html_text, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "footer", "nav"]):
        tag.decompose()
    texte = soup.get_text(" ", strip=True)
    texte = re.sub(r"\s+", " ", texte)
    return texte[:max_chars]


def extraire_menu_avec_llm(url: str, titre_page: str, texte_page: str) -> Optional[dict]:
    if not GEMINI_API_KEY:
        raise ValueError("Clé GEMINI_API_KEY manquante.")

    client = genai.Client(api_key=GEMINI_API_KEY)
    prompt = (
        "Analyse cette page web et extrais les informations du menu ou de l'annonce du réveillon du 31 décembre "
        "(Paris et alentours / Île-de-France).\n"
        f"URL : {url}\n"
        f"Titre HTML : {titre_page}\n"
        f"Contenu : {texte_page}"
    )

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=(
                "Tu es un extracteur de données précis pour des menus de restaurants du 31 décembre. "
                "Ne devine pas un prix ou une note absents : mets null si aucune donnée claire n'est indiquée. "
                "Reste factuel et concis."
            ),
            response_mime_type="application/json",
            response_schema=MenuExtrait,
            temperature=0.1,
        ),
    )

    if not response.text:
        return None

    data = json.loads(response.text)
    if not data.get("est_menu_31_decembre"):
        return None

    plats = data.get("plats_principaux") or []
    return {
        "restaurant": (data.get("restaurant") or titre_page)[:120],
        "zone": data.get("zone") or "Paris / Île-de-France",
        "prix": data.get("prix"),
        "note": data.get("note"),
        "plats_principaux": ", ".join(plats[:12]),
        "resume_menu": data.get("resume_menu") or "",
        "url": url,
    }


def extraire_menu_depuis_url(url: str) -> Optional[dict]:
    headers = {"User-Agent": "Mozilla/5.0 (compatible; AutoMenus31/2.0)"}
    resp = requests.get(url, headers=headers, timeout=12)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    titre = (
        soup.title.string.strip()
        if soup.title and soup.title.string
        else urlparse(url).netloc
    )
    texte_propre = nettoyer_texte_page(resp.text)

    if not any(mot in texte_propre.lower() for mot in MOTS_CLES_31):
        return None

    return extraire_menu_avec_llm(url, titre, texte_propre)


def enregistrer_menu(item: dict):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    maintenant = datetime.now().strftime("%Y-%m-%d %H:%M")
    c.execute(
        """
        INSERT INTO menus (
            restaurant, zone, prix, note, plats_principaux, resume_menu, url, date_ajout, derniere_verif
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(url) DO UPDATE SET
            restaurant = excluded.restaurant,
            zone = excluded.zone,
            prix = COALESCE(excluded.prix, menus.prix),
            note = COALESCE(NULLIF(excluded.note, ''), menus.note),
            plats_principaux = COALESCE(NULLIF(excluded.plats_principaux, ''), menus.plats_principaux),
            resume_menu = COALESCE(NULLIF(excluded.resume_menu, ''), menus.resume_menu),
            derniere_verif = excluded.derniere_verif
    """,
        (
            item["restaurant"],
            item["zone"],
            item["prix"],
            item["note"],
            item["plats_principaux"],
            item["resume_menu"],
            item["url"],
            maintenant,
            maintenant,
        ),
    )
    conn.commit()
    conn.close()


def executer_collecte():
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Démarrage de la collecte large (archives + nouveautés)...")
    urls_vues = set()
    ajoutes = 0

    for req in REQUETES:
        try:
            urls = rechercher_urls_web(req, max_resultats=10)
            time.sleep(2)
            for u in urls:
                if u in urls_vues:
                    continue
                urls_vues.add(u)
                try:
                    item = extraire_menu_depuis_url(u)
                    if item:
                        enregistrer_menu(item)
                        ajoutes += 1
                        print(f"  [OK] {item['restaurant']} ({item['zone']}) - {item['prix']} €")
                    time.sleep(1)
                except Exception as e_page:
                    print(f"  [Ignoré] {u} ({e_page})")
        except Exception as e_req:
            print(f"  [Erreur requête] '{req}' : {e_req}")

    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Collecte terminée : {ajoutes} menu(s) traité(s).")


if __name__ == "__main__":
    init_db()
    executer_collecte()
    init_db()
    executer_collecte()
