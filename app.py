"""Interface graphique d'automatisation du processus BI (Streamlit).

Aucune logique métier ici : l'interface pilote etl.py, olap.py,
tableau_de_bord.py et ml.py.
"""
import os
import time
from dataclasses import replace
from datetime import datetime

import pandas as pd
import plotly.express as px
import psycopg2
import streamlit as st

import etl
import ml
import olap
import tableau_de_bord

st.set_page_config(page_title="Interface BI - Films", layout="wide")
st.title("🎬 Automatisation du processus BI")


def message_erreur(e):
    """Traduit une exception en message compréhensible par le décideur."""
    if isinstance(e, UnicodeDecodeError):
        return ("connexion refusée : vérifiez le mot de passe, le port "
                "et le nom de la base.")
    if isinstance(e, FileNotFoundError):
        return f"fichier introuvable : {getattr(e, 'filename', None) or chemin_fichier}"
    return str(e)


# ------------------------------------------------ 1. Configuration PostgreSQL
st.sidebar.header("1. Configuration PostgreSQL")
host = st.sidebar.text_input("Hôte", "localhost")
port = st.sidebar.number_input("Port", 1, 65535, 5433)
dbname = st.sidebar.text_input("Base", "films_dw")
user = st.sidebar.text_input("Utilisateur", "postgres")
password = st.sidebar.text_input("Mot de passe", type="password")
params_bd = {"host": host, "port": port, "dbname": dbname,
             "user": user, "password": password}


def tester_connexion():
    psycopg2.connect(client_encoding="utf8", connect_timeout=5, **params_bd).close()


if st.sidebar.button("Tester la connexion"):
    try:
        tester_connexion()
        st.sidebar.success("✅ Connexion réussie !")
    except Exception as e:
        st.sidebar.error(f"❌ Connexion impossible : {message_erreur(e)}")

st.sidebar.header("2. Sources de données")
chemin_fichier = st.sidebar.text_input("Chemin du fichier source (Projet11.xlsx)",
                                       etl.FICHIER_DEFAUT)


# ---------------------------------------------------------------- Utilitaires
@st.cache_data(show_spinner=False)
def lire_excel(chemin, horodatage):
    return pd.read_excel(chemin, sheet_name=None)


def fermer_olap():
    moteur = st.session_state.pop("moteur_olap", None)
    if moteur:
        try:
            moteur.fermer()
        except Exception:
            pass   # le serveur atoti est peut-être déjà arrêté


def invalider_resultats():
    """Après un nouvel ETL, les résultats déjà chargés sont périmés."""
    fermer_olap()
    for cle in ("df_dash", "df_olap", "vue"):
        st.session_state.pop(cle, None)


def executer_etl(barre, journal):
    """Lance l'ETL en alimentant la barre de progression et le journal."""
    lignes, debut = [], time.perf_counter()

    def ecrire(texte):
        lignes.append(f"[{time.strftime('%H:%M:%S')}] {texte}")
        journal.code("\n".join(lignes), language=None)

    def rapport(pourcentage, texte):
        barre.progress(pourcentage)
        ecrire(texte)

    bilan, erreur = None, None
    try:
        bilan = etl.lancer_etl(chemin_fichier, params_bd, rapport=rapport)
        invalider_resultats()
    except Exception as e:
        erreur = message_erreur(e)
        ecrire(f"ERREUR : {erreur}")
        ecrire("Transaction annulée : l'entrepôt est resté inchangé.")
    st.session_state.setdefault("historique", []).append({
        "Date": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "Statut": "Succès" if erreur is None else "Échec",
        "Films chargés": bilan["films"] if bilan else None,
        "Durée (s)": round(time.perf_counter() - debut, 2),
        "Détail": erreur or "",
    })
    return bilan, erreur


# --------------------------------------------------------------- Opérations OLAP
# Les callbacks lisent les widgets dans st.session_state (et non dans des
# arguments figés à l'affichage) : l'opération porte toujours sur ce que
# l'utilisateur voit à l'écran.
def appliquer(libelle, operation, *arguments):
    """Applique une opération OLAP à la vue courante et mémorise le résultat."""
    try:
        st.session_state["vue"] = operation(st.session_state["vue"], *arguments)
        st.session_state["olap_alerte"] = None
        st.session_state["olap_dernier"] = f"✅ {libelle} appliqué."
    except ValueError as e:
        st.session_state["olap_alerte"] = str(e)
        st.session_state["olap_dernier"] = None


def action_drill_down():
    appliquer("Drill-down", olap.drill_down, st.session_state["olap_dim"])


def action_roll_up():
    appliquer("Roll-up", olap.roll_up, st.session_state["olap_dim"])


def action_slice():
    niveau = st.session_state["slice_niveau"]
    appliquer(f"Slice sur « {niveau} »", olap.slice_, niveau,
              st.session_state[f"slice_valeur_{niveau}"])


def action_dice():
    niveau = st.session_state["dice_niveau"]
    appliquer(f"Dice sur « {niveau} »", olap.dice,
              {niveau: st.session_state[f"dice_valeurs_{niveau}"]})


def action_retirer():
    cle = "retrait_" + "|".join(st.session_state["vue"].filtres)
    appliquer("Retrait du filtre", olap.retirer_filtre, st.session_state[cle])


def reinitialiser_vue():
    st.session_state["vue"] = olap.VueOlap()
    st.session_state["olap_alerte"] = None
    st.session_state["olap_dernier"] = "✅ Vue réinitialisée."


def afficher_olap():
    df, vue = st.session_state["df_olap"], st.session_state["vue"]
    st.info(st.session_state["olap_info"])
    if st.session_state.get("olap_alerte"):
        st.warning(st.session_state["olap_alerte"])

    gauche, droite = st.columns(2)
    mesure = gauche.selectbox("Mesure", list(olap.MESURES), key="olap_mesure")
    colonne = droite.selectbox("Niveau en colonnes (tableau croisé)",
                               ["(aucun)"] + olap.NIVEAUX, key="olap_col")
    colonnes = () if colonne == "(aucun)" or colonne in vue.lignes else (colonne,)
    vue = replace(vue, mesure=mesure, colonnes=colonnes)
    st.session_state["vue"] = vue

    st.markdown("**Roll-up / Drill-down** (naviguer dans la hiérarchie)")
    c1, c2, c3 = st.columns([2, 1, 1])
    c1.selectbox("Dimension", list(olap.DIMENSIONS), key="olap_dim")
    c2.button("⬇️ Drill-down", on_click=action_drill_down, use_container_width=True)
    c3.button("⬆️ Roll-up", on_click=action_roll_up, use_container_width=True)

    st.markdown("**Slice** (une valeur) et **Dice** (plusieurs valeurs)")
    s1, s2, s3 = st.columns([2, 2, 1])
    niveau_s = s1.selectbox("Niveau (slice)", olap.NIVEAUX, key="slice_niveau")
    s2.selectbox("Valeur", sorted(df[niveau_s].dropna().unique()),
                 key=f"slice_valeur_{niveau_s}")
    s3.button("Slice", on_click=action_slice, use_container_width=True)
    d1, d2, d3 = st.columns([2, 2, 1])
    niveau_d = d1.selectbox("Niveau (dice)", olap.NIVEAUX, key="dice_niveau")
    d2.multiselect("Valeurs", sorted(df[niveau_d].dropna().unique()),
                   key=f"dice_valeurs_{niveau_d}")
    d3.button("Dice", on_click=action_dice, use_container_width=True)

    r1, r2, r3 = st.columns([2, 1, 1])
    if vue.filtres:
        r1.selectbox("Filtre à retirer", list(vue.filtres),
                     key="retrait_" + "|".join(vue.filtres))
        r2.button("Retirer le filtre", on_click=action_retirer,
                  use_container_width=True)
    r3.button("Réinitialiser la vue", on_click=reinitialiser_vue,
              use_container_width=True)

    filtres = "; ".join(f"{n} = {', '.join(map(str, v))}" for n, v in vue.filtres.items())
    st.caption(f"Mesure : {mesure} | Lignes : {' > '.join(vue.lignes) or '(total)'} | "
               f"Colonnes : {', '.join(vue.colonnes) or '(aucune)'} | "
               f"Filtres : {filtres or '(aucun)'}")
    if st.session_state.get("olap_dernier"):
        st.caption(f"Dernière opération : {st.session_state['olap_dernier']}")
    try:
        resultat = olap.tableau_croise(st.session_state["moteur_olap"], vue)
        st.dataframe(resultat, use_container_width=True)
        st.download_button("⬇️ Exporter en CSV", resultat.to_csv().encode("utf-8-sig"),
                           "analyse_olap.csv", "text/csv")
    except Exception as e:
        moteur = st.session_state["moteur_olap"]
        if moteur.nom == "atoti":
            # Le serveur atoti ne répond plus : repli automatique sur pandas
            try:
                moteur.fermer()
            except Exception:
                pass
            st.session_state["moteur_olap"] = olap.MoteurPandas(df)
            st.session_state["olap_info"] = (
                f"Le cube atoti ne répond plus ({type(e).__name__}) : bascule "
                "automatique sur pandas. Cliquez sur « Initialiser le cube OLAP » "
                "pour relancer atoti.")
            st.rerun()
        st.error(f"Erreur lors du calcul OLAP : {message_erreur(e)}")


# ------------------------------------------------------------------- Onglets
(onglet_sources, onglet_etl, onglet_dashboard,
 onglet_olap, onglet_auto, onglet_ml) = st.tabs(
    ["📁 Sources", "🔄 ETL", "📊 Tableau de bord", "🧊 Analyse OLAP",
     "🤖 Automatisation", "🔮 Prévision (Bonus)"])

# Sources de données
with onglet_sources:
    st.header("Sources de données")
    if not os.path.isfile(chemin_fichier):
        st.error(f"Fichier introuvable : `{chemin_fichier}`. "
                 "Corrigez le chemin dans la barre latérale.")
    else:
        try:
            feuilles = lire_excel(chemin_fichier, os.path.getmtime(chemin_fichier))
            for nom, feuille in feuilles.items():
                st.subheader(f"Feuille « {nom} »")
                st.caption(f"{feuille.shape[0]} lignes × {feuille.shape[1]} colonnes")
                st.dataframe(feuille.head(10), hide_index=True)
        except Exception as e:
            st.error(f"Lecture impossible : {message_erreur(e)}")

# ETL
with onglet_etl:
    st.header("Processus ETL (pygrametl)")
    st.write(f"Source : `{chemin_fichier}`")
    if st.button("Lancer l'ETL"):
        barre, journal = st.progress(0), st.empty()
        bilan, erreur = executer_etl(barre, journal)
        if erreur:
            st.error(f"Échec de l'ETL : {erreur}")
        else:
            st.success("Données chargées dans PostgreSQL.")
            m = st.columns(5)
            m[0].metric("Films", bilan["films"])
            m[1].metric("Budget total", f"{bilan['budget_total'] / 1e9:,.2f} Md $")
            m[2].metric("Recettes totales", f"{bilan['recettes_totales'] / 1e9:,.2f} Md $")
            m[3].metric("Oscars", bilan["oscars"])
            m[4].metric("Durée", f"{bilan['duree_s']} s")
    if st.session_state.get("historique"):
        st.subheader("Historique des exécutions")
        st.dataframe(pd.DataFrame(st.session_state["historique"]).iloc[::-1],
                     hide_index=True)

# Automatisation (placée avant le tableau de bord pour l'actualiser dans le même passage)
with onglet_auto:
    st.header("Exécuter tout le processus")
    st.write("Enchaîne : 1) test de connexion, 2) ETL, 3) actualisation du tableau de bord.")
    if st.button("▶️ Exécuter tout le processus"):
        barre, journal = st.progress(0), st.empty()
        try:
            tester_connexion()
        except Exception as e:
            st.error(f"Étape 1/3 en échec (connexion) : {message_erreur(e)}")
        else:
            st.success("Étape 1/3 : connexion réussie.")
            bilan, erreur = executer_etl(barre, journal)
            if erreur:
                st.error(f"Étape 2/3 en échec (ETL) : {erreur}")
            else:
                st.success(f"Étape 2/3 : ETL terminé ({bilan['films']} films, "
                           f"{bilan['duree_s']} s).")
                try:
                    st.session_state["df_dash"] = tableau_de_bord.charger_donnees(params_bd)
                    st.success("Étape 3/3 : tableau de bord actualisé. "
                               "Ouvrez l'onglet « Tableau de bord ».")
                except Exception as e:
                    st.error(f"Étape 3/3 en échec : {message_erreur(e)}")

# Tableau de bord
with onglet_dashboard:
    if st.button("Afficher / Actualiser le tableau de bord"):
        try:
            st.session_state["df_dash"] = tableau_de_bord.charger_donnees(params_bd)
        except Exception as e:
            st.error(f"Erreur lors du chargement des données : {message_erreur(e)}")
    if "df_dash" in st.session_state:
        if st.session_state["df_dash"].empty:
            st.warning("L'entrepôt est vide : lancez d'abord l'ETL.")
        else:
            tableau_de_bord.afficher_tableau(st.session_state["df_dash"])
    else:
        st.info("Cliquez sur le bouton pour charger le tableau de bord "
                "(l'ETL doit avoir été exécuté).")

# Analyse OLAP
with onglet_olap:
    st.header("Analyse OLAP")
    moteur_choisi = st.radio("Moteur", ["atoti", "pandas"], horizontal=True,
                             help="Atoti bascule automatiquement sur Pandas s'il ne démarre pas.")
    if st.button("Initialiser le cube OLAP"):
        try:
            with st.spinner("Chargement du cube..."):
                fermer_olap()
                df_olap = olap.charger_donnees(params_bd)
                moteur, message = olap.creer_moteur(df_olap, prefere=moteur_choisi)
                st.session_state.update(df_olap=df_olap, moteur_olap=moteur,
                                        olap_info=message, vue=olap.VueOlap(),
                                        olap_alerte=None, olap_dernier=None)
        except Exception as e:
            st.error(f"Erreur OLAP : {message_erreur(e)}")
    if "moteur_olap" in st.session_state:
        afficher_olap()

# Prévision (bonus)
with onglet_ml:
    st.header("🔮 Prévision des recettes (régression linéaire)")
    st.write("Le modèle prévoit les recettes d'un film à partir de son budget.")
    if st.button("Entraîner le modèle"):
        try:
            with st.spinner("Entraînement en cours..."):
                st.session_state["ml"] = ml.entrainer_modele(
                    tableau_de_bord.charger_donnees(params_bd))
        except Exception as e:
            st.error(f"Erreur lors de l'entraînement : {message_erreur(e)}")
    if "ml" in st.session_state:
        modele, resultats, mse, r2, donnees = st.session_state["ml"]
        m = st.columns(3)
        m[0].metric("R² (jeu de test)", f"{float(r2):.2f}")
        m[1].metric("RMSE", f"{mse ** 0.5 / 1e6:,.0f} M$")
        m[2].metric("Films utilisés", len(donnees))
        st.info(f"Le modèle explique {float(r2) * 100:.1f} % de la variance des recettes : "
                f"1 $ de budget supplémentaire est associé à {modele.coef_[0]:.2f} $ "
                "de recettes en plus.")
        st.subheader("Valeurs réelles vs valeurs prévues")
        figure = px.scatter(resultats, x="Budget", y="Recettes réelles",
                            color_discrete_sequence=["blue"], opacity=0.6,
                            title="Prévision des recettes par rapport au budget")
        figure.add_scatter(x=resultats["Budget"], y=resultats["Recettes prévues"],
                           mode="markers", marker=dict(color="red", symbol="x"),
                           name="Prédictions du modèle")
        st.plotly_chart(figure, use_container_width=True)
        budget = st.number_input("Estimer les recettes pour un budget (en M$)",
                                 1, 1000, 100, step=10)
        prevision = modele.predict(pd.DataFrame({"budget_usd": [budget * 1e6]}))[0]
        st.metric("Recettes prévues", f"{prevision / 1e6:,.0f} M$")