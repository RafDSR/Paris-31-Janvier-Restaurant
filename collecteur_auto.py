import json
import os
import re
import sqlite3
from datetime import datetime
from typing import List, Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

DB_PATH = "menus_31_decembre.db"

BRAVE_API_KEY = os.getenv("BRAVE_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

REQUETES = [
    '"menu 31 décembre" restaurant Paris',
    '"menu saint-sylvestre" restaurant Paris',
    '"réveillon 31 décembre" menu restaurant Paris',
    '"menu 31 décembre" restaurant Île-de-France',
    '"menu saint-sylvestre" restaurant Hauts-de-Seine OR Val-de-Marne OR Seine-Saint-Denis',
]

MOTS_CLES_31 = [
    "31 décembre",
    "31 decembre",
    "saint-sylvestre",
    "saint sylvestre",
    "nouvel an",
    "réveillon",
]


class MenuExtrait(BaseModel):
    est_menu_31_decembre: bool = Field(
        description="Vrai uniquement si la page concerne un menu ou dîner du soir du 31 décembre / Saint-Sylvestre / Nouvel An."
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
    conn.commit()
    conn.close()


def rechercher_urls_web(requete, max_resultats=10):
    if not BRAVE_API_KEY:
        raise ValueError("Clé BRAVE_API_KEY manquante.")

    url = "https://api.search.brave.com/res/v1/web/search"
    headers = {
        "Accept": "application/json",
        "X-Subscription-Token": BRAVE_API_KEY,
    }
    params = {
        "q": requete,
        "count": max_resultats,
        "country": "FR",
        "search_lang": "fr",
        "freshness": "pw",
    }
    resp = requests.get(url, headers=headers, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    resultats = data.get("web", {}).get("results", [])
    return [r.get("url") for r in resultats if r.get("url")]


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
        "Analyse cette page web et extrais les informations du menu du réveillon du 31 décembre "
        "(Paris et alentours / Île-de-France).\n"
        f"URL : {url}\n"
        f"Titre HTML : {titre_page}\n"
        f"Contenu : {texte_page}"
    )

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=(
