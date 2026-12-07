import sqlite3
import pandas as pd
import streamlit as st

DB_PATH = "menus_31_decembre.db"

st.set_page_config(page_title="Menus du 31 Décembre - Paris & Alentours", layout="wide")
st.title("🥂 Recensement Automatique des Menus du 31 Décembre — Paris & Île-de-France")
st.caption("Les menus s'ajoutent automatiquement au fil des collectes.")

try:
    conn = sqlite3.connect(DB_PATH)
    colonnes = [row[1] for row in conn.execute("PRAGMA table_info(menus)").fetchall()]
    select_plats = "plats_principaux" if "plats_principaux" in colonnes else "'' AS plats_principaux"
    df = pd.read_sql_query(
        f"SELECT restaurant, zone, prix, {select_plats}, resume_menu, url, date_ajout, derniere_verif FROM menus ORDER BY date_ajout DESC",
        conn,
    )
    conn.close()
except Exception:
    df = pd.DataFrame(
        columns=["restaurant", "zone", "prix", "plats_principaux", "resume_menu", "url", "date_ajout", "derniere_verif"]
    )

col1, col2, col3 = st.columns([2, 1, 1])
with col1:
    recherche = st.text_input("🔍 Rechercher un restaurant, un plat ou un ingrédient", "")
with col2:
    zones = ["Toutes"] + sorted(df["zone"].dropna().unique().tolist()) if not df.empty else ["Toutes"]
    filtre_zone = st.selectbox("📍 Zone", zones)
with col3:
    budget_max = st.number_input("💶 Budget max (€)", min_value=0, value=500, step=10)

if not df.empty:
    df_filtre = df.copy()
    if recherche:
        masque = (
            df_filtre["restaurant"].str.contains(recherche, case=False, na=False)
            | df_filtre["plats_principaux"].str.contains(recherche, case=False, na=False)
            | df_filtre["resume_menu"].str.contains(recherche, case=False, na=False)
        )
        df_filtre = df_filtre[masque]
    if filtre_zone != "Toutes":
        df_filtre = df_filtre[df_filtre["zone"] == filtre_zone]
    df_filtre = df_filtre[(df_filtre["prix"].isna()) | (df_filtre["prix"] <= budget_max)]

    st.metric("Menus recensés affichés", len(df_filtre))
    st.dataframe(
        df_filtre,
        column_config={
            "restaurant": "Restaurant",
            "zone": "Zone",
            "prix": st.column_config.NumberColumn("Prix (€)", format="%.0f €"),
            "plats_principaux": "Plats principaux",
            "resume_menu": "Résumé",
            "url": st.column_config.LinkColumn("Lien source"),
            "date_ajout": "Ajouté le",
            "derniere_verif": "Vérifié le",
        },
        use_container_width=True,
        hide_index=True,
    )

    csv = df_filtre.to_csv(index=False).encode("utf-8")
    st.download_button(
        "📥 Exporter la sélection (CSV)",
        data=csv,
        file_name="menus_31_decembre_paris.csv",
        mime="text/csv",
    )
else:
    st.info("Aucun menu enregistré pour le moment. La collecte automatique remplira la base dès que l'action GitHub aura tourné.")
