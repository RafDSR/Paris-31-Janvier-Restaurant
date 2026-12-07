import sqlite3
import pandas as pd
import streamlit as st

DB_PATH = "menus_31_decembre.db"

st.set_page_config(
    page_title="Menus du 31 Décembre — Paris & Île-de-France",
    page_icon="🥂",
    layout="wide",
)

st.title("🥂 Menus du 31 Décembre — Paris & Île-de-France")
st.caption("Recherchez par mot-clé, catégorie ou zone et triez les menus collectés.")


@st.cache_data(ttl=60)
def charger_menus() -> pd.DataFrame:
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query("SELECT * FROM menus ORDER BY id DESC", conn)
    conn.close()
    return df


if st.button("🔄 Actualiser les données"):
    st.cache_data.clear()
    st.rerun()

try:
    df = charger_menus()
except Exception as e:
    st.error(f"Impossible de lire la base de données ({DB_PATH}) : {e}")
    st.stop()

if df.empty:
    st.info("Aucun menu enregistré pour le moment. Lancez ou attendez la fin de la collecte.")
    st.stop()

if "note" not in df.columns:
    df["note"] = ""

texte_global = (
    df.get("restaurant", "").fillna("")
    + " "
    + df.get("zone", "").fillna("")
    + " "
    + df.get("note", "").fillna("")
    + " "
    + df.get("plats_principaux", "").fillna("")
    + " "
    + df.get("resume_menu", "").fillna("")
).str.lower()

CATEGORIES = {
    "Toutes les catégories": [],
    "À volonté": [
        "à volonté", "a volonte", "volonté", "volonte",
        "buffet à volonté", "open bar", "tout compris"
    ],
    "Italien": [
        "italien", "italienne", "trattoria", "osteria", "pizzeria",
        "pâtes", "pates", "risotto", "tiramisu", "burrata",
        "antipasti", "gnocchi", "osso buco", "parmigiano", "spritz"
    ],
    "Fruits de mer & Huîtres": [
        "huître", "huitre", "fruits de mer", "homard", "crabe",
        "saint-jacques", "saumon", "langoustine", "caviar", "bar", "turbot"
    ],
    "Gastronomique & Palace": [
        "gastronomique", "étoilé", "etoile", "palace", "hôtel", "hotel",
        "dégustation", "degustation", "accord mets", "grand cru", "truffe"
    ],
    "Bistrot & Brasserie": [
        "brasserie", "bistro", "bistrot", "terroir", "canard",
        "bourgogne", "escargot", "soupe à l'oignon", "choucroute", "bouillon"
    ],
    "Japonais & Asiatique": [
        "japonais", "japonaise", "sushi", "sashimi", "ramen", "gyoza",
        "asiatique", "thaï", "thai", "chinois", "chinoise", "wagyu", "mochi"
    ],
    "Viande & Grillades": [
        "viande", "bœuf", "boeuf", "entrecôte", "entrecote", "agneau",
        "chapon", "canard", "grillade", "rôti", "roti", "filet"
    ],
    "Végétarien & Veggie": [
        "végétarien", "vegetarien", "veggie", "vegan",
        "sans viande", "plante", "légumes", "legumes"
    ],
    "Festif, DJ & Cabaret": [
        "dj", "soirée", "soiree", "dansant", "cabaret", "spectacle",
        "live", "musique", "festif", "clubbing", "cotillons"
    ],
    "Croisière & Vue": [
        "croisière", "croisiere", "bateau", "seine", "péniche", "peniche",
        "rooftop", "vue", "tour eiffel", "panorama"
    ],
}

col1, col2, col3, col4 = st.columns([2.2, 2.2, 1.6, 1.6])

with col1:
    mot_cle = st.text_input(
        "🔍 Mot-clé libre",
        placeholder="Ex. à volonté, italien, homard, vegan...",
    ).strip().lower()

with col2:
    categorie = st.selectbox("🏷️ Catégorie", list(CATEGORIES.keys()))

with col3:
    zones_dispos = sorted(df["zone"].dropna().unique().tolist()) if "zone" in df.columns else []
    zone_filtre = st.selectbox("📍 Zone", ["Toutes"] + zones_dispos)

with col4:
    tri = st.selectbox(
        "↕️ Trier par",
        ["Plus récents", "Prix croissant", "Prix décroissant", "Meilleure note", "Nom (A → Z)"],
    )

masque = pd.Series(True, index=df.index)

if mot_cle:
    for terme in mot_cle.split():
        masque &= texte_global.str.contains(terme, regex=False, na=False)

if categorie != "Toutes les catégories":
    mots_cat = CATEGORIES[categorie]
    masque_cat = pd.Series(False, index=df.index)
    for m in mots_cat:
        masque_cat |= texte_global.str.contains(m, regex=False, na=False)
    masque &= masque_cat

if zone_filtre != "Toutes" and "zone" in df.columns:
    masque &= df["zone"] == zone_filtre

resultat = df[masque].copy()

if tri == "Prix croissant" and "prix" in resultat.columns:
    resultat = resultat.sort_values(by="prix", ascending=True, na_position="last")
elif tri == "Prix décroissant" and "prix" in resultat.columns:
    resultat = resultat.sort_values(by="prix", ascending=False, na_position="last")
elif tri == "Meilleure note" and "note" in resultat.columns:
    note_num = (
        resultat["note"]
        .astype(str)
        .str.extract(r"(\d+(?:[.,]\d+)?)")[0]
        .str.replace(",", ".", regex=False)
    )
    resultat["_note_tri"] = pd.to_numeric(note_num, errors="coerce")
    resultat = resultat.sort_values(by="_note_tri", ascending=False, na_position="last").drop(
        columns=["_note_tri"]
    )
elif tri == "Nom (A → Z)" and "restaurant" in resultat.columns:
    resultat = resultat.sort_values(by="restaurant", ascending=True, na_position="last")

st.markdown(f"**{len(resultat)}** menu(s) trouvé(s) sur **{len(df)}** en base.")

colonnes_affichage = [
    c for c in ["restaurant", "zone", "prix", "note", "plats_principaux", "resume_menu", "url"]
    if c in resultat.columns
]

st.dataframe(
    resultat[colonnes_affichage],
    use_container_width=True,
    hide_index=True,
    column_config={
        "prix": st.column_config.NumberColumn("Prix (€)", format="%.2f €"),
        "note": st.column_config.TextColumn("Note"),
        "url": st.column_config.LinkColumn("Lien du menu"),
    },
)
