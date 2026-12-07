"""Tableau de bord des films (Streamlit + Plotly)."""
import pandas as pd
import plotly.express as px
import psycopg2
import streamlit as st

REQUETE = """
SELECT fi.titre, d.date_complete, d.annee, g.nom_genre AS genre,
       c.certificat, s.libelle AS studio,
       f.budget_usd, f.recettes_usd, f.benefice_brut_usd,
       f.duree_minutes, f.oscars_gagnes
FROM dw.fait_film f
JOIN dw.dim_film fi      USING (film_key)
JOIN dw.dim_date d       USING (date_key)
JOIN dw.dim_genre g      USING (genre_key)
JOIN dw.dim_certificat c USING (certificat_key)
JOIN dw.dim_studio s     USING (studio_key)
"""

# libellé affiché -> colonne (None = nombre de films)
MESURES = {
    "Recettes ($)": "recettes_usd",
    "Budget ($)": "budget_usd",
    "Bénéfice brut ($)": "benefice_brut_usd",
    "Oscars gagnés": "oscars_gagnes",
    "Nombre de films": None,
}
AXES = {"Genre": "genre", "Studio": "studio", "Certification": "certificat"}


# ------------------------------------------------------------------- Données
def charger_donnees(parametres):
    connexion = psycopg2.connect(client_encoding="utf8", connect_timeout=10,
                                 **parametres)
    try:
        with connexion.cursor() as curseur:
            curseur.execute(REQUETE)
            colonnes = [c[0] for c in curseur.description]
            return pd.DataFrame(curseur.fetchall(), columns=colonnes)
    finally:
        connexion.close()


def agreger(df, par, colonne):
    """Somme par groupe ; un groupe sans aucune valeur connue reste vide."""
    if colonne is None:
        resultat = df.groupby(par).size()
    else:
        resultat = df.groupby(par)[colonne].sum(min_count=1)
    return resultat.rename("valeur").reset_index().dropna()


def montant(serie):
    if serie.notna().sum() == 0:
        return "Inconnu"
    return f"{serie.sum() / 1e9:,.2f} Md $".replace(",", " ")


# ----------------------------------------------------------------- Affichage
def afficher_tableau(df):
    st.sidebar.header("Filtres")
    debut, fin = int(df["annee"].min()), int(df["annee"].max())
    if debut < fin:
        debut, fin = st.sidebar.slider("Période", debut, fin, (debut, fin))
    genres = st.sidebar.multiselect("Genres (vide = tous)",
                                    sorted(df["genre"].unique()))
    certificats = st.sidebar.multiselect("Certifications (vide = toutes)",
                                         sorted(df["certificat"].unique()))

    df = df[df["annee"].between(debut, fin)]
    if genres:
        df = df[df["genre"].isin(genres)]
    if certificats:
        df = df[df["certificat"].isin(certificats)]
    if df.empty:
        st.warning("Aucun film ne correspond à ces filtres.")
        return

    # Indicateurs clés
    c = st.columns(3) + st.columns(3)   # deux lignes : montants lisibles
    c[0].metric("Films", len(df))
    c[1].metric("Budgets connus", montant(df["budget_usd"]))
    c[2].metric("Recettes connues", montant(df["recettes_usd"]))
    c[3].metric("Bénéfice brut", montant(df["benefice_brut_usd"]))
    c[4].metric("Oscars gagnés", int(df["oscars_gagnes"].sum()))
    complets = int(df["benefice_brut_usd"].notna().sum())
    st.caption(f"Bénéfice brut = recettes − budget, calculé sur les {complets} "
               f"films (sur {len(df)}) dont les deux valeurs sont connues.")

    libelle = st.selectbox("Mesure à analyser", list(MESURES))
    colonne = MESURES[libelle]
    noms = {"valeur": libelle, "annee": "Année"}

    # 1. Courbe
    st.subheader("Évolution par année")
    st.plotly_chart(px.line(agreger(df, "annee", colonne), x="annee",
                            y="valeur", markers=True, labels=noms))

    # 2. Diagramme à barres
    st.subheader("Comparaison (10 premiers)")
    axe = st.radio("Comparer par", list(AXES), horizontal=True)
    top = agreger(df, AXES[axe], colonne).nlargest(10, "valeur")
    figure = px.bar(top, x="valeur", y=AXES[axe], orientation="h",
                    labels={**noms, AXES[axe]: axe})
    figure.update_yaxes(autorange="reversed", type="category")
    st.plotly_chart(figure)

    gauche, droite = st.columns(2)
    # 3. Histogramme
    with gauche:
        st.subheader("Distribution des durées")
        figure = px.histogram(df, x="duree_minutes", nbins=30,
                              labels={"duree_minutes": "Durée (minutes)"})
        figure.update_yaxes(title="Nombre de films")
        st.plotly_chart(figure)
    # 4. Nuage de points
    with droite:
        st.subheader("Budget et recettes")
        points = df.dropna(subset=["budget_usd", "recettes_usd"])
        st.plotly_chart(px.scatter(
            points, x="budget_usd", y="recettes_usd", hover_name="titre",
            labels={"budget_usd": "Budget ($)", "recettes_usd": "Recettes ($)"}))

    st.subheader("10 films aux plus grandes recettes")
    colonnes = ["titre", "annee", "genre", "budget_usd", "recettes_usd",
                "oscars_gagnes"]
    st.dataframe(df.dropna(subset=["recettes_usd"])
                 .nlargest(10, "recettes_usd")[colonnes], hide_index=True)


def main():
    st.set_page_config(page_title="Analyse des films", layout="wide")
    st.title("🎬 Performance commerciale et artistique des films")

    with st.sidebar.form("connexion"):
        st.subheader("Connexion PostgreSQL")
        parametres = {
            "host": st.text_input("Hôte", "localhost"),
            "port": st.number_input("Port", 1, 65535, 5433),
            "dbname": st.text_input("Base", "films_dw"),
            "user": st.text_input("Utilisateur", "postgres"),
            "password": st.text_input("Mot de passe", type="password"),
        }
        envoyer = st.form_submit_button("Charger les données")

    if envoyer:
        st.session_state.pop("donnees", None)
        try:
            st.session_state["donnees"] = charger_donnees(parametres)
        except (psycopg2.Error, UnicodeDecodeError):
            st.error("Chargement impossible. Vérifiez que PostgreSQL est "
                     "démarré, puis le port, la base et le mot de passe.")

    donnees = st.session_state.get("donnees")
    if donnees is None:
        st.info("Remplissez le formulaire à gauche puis chargez les données.")
    elif donnees.empty:
        st.warning("L'entrepôt est vide : lancez d'abord l'ETL.")
    else:
        afficher_tableau(donnees)


if __name__ == "__main__":
    main()
