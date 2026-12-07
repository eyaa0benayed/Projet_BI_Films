import streamlit as st
import pandas as pd
import psycopg2
import os
import plotly.express as px

# Import de vos modules existants
import etl
import olap
import tableau_de_bord
import ml

# Configuration de la page Streamlit
st.set_page_config(page_title="Interface BI - Films", layout="wide")

st.title("🎬 Automatisation du processus BI")

# --- Barre latérale : Configuration ---
st.sidebar.header("1. Configuration PostgreSQL")
host = st.sidebar.text_input("Hôte", "localhost")
port = st.sidebar.number_input("Port", 1, 65535, 5433)
dbname = st.sidebar.text_input("Base", "films_dw")
user = st.sidebar.text_input("Utilisateur", "postgres")
password = st.sidebar.text_input("Mot de passe", type="password")

params_bd = {"host": host, "port": port, "dbname": dbname, "user": user, "password": password}

if st.sidebar.button("Tester la connexion"):
    try:
        conn = psycopg2.connect(client_encoding="utf8", connect_timeout=5, **params_bd)
        conn.close()
        st.sidebar.success("✅ Connexion réussie !")
    except Exception as e:
        st.sidebar.error(f"❌ Erreur de connexion : {e}")

st.sidebar.header("2. Sources de données")
chemin_fichier = st.sidebar.text_input("Chemin du fichier Excel", etl.FICHIER_DEFAUT)

# --- Organisation en Onglets ---
onglet_dashboard, onglet_olap, onglet_etl, onglet_auto, onglet_ml = st.tabs(
    ["📊 Tableau de bord", "🧊 Analyse OLAP", "🔄 ETL", "🤖 Automatisation", "🔮 Prévision (Bonus)"]
)

# 1. Onglet Tableau de bord
with onglet_dashboard:
    st.info("💡 Le tableau de bord se chargera ici. (Assurez-vous d'avoir lancé l'ETL).")
    if st.button("Afficher / Actualiser le tableau de bord"):
        try:
            df = tableau_de_bord.charger_donnees(params_bd)
            tableau_de_bord.afficher_tableau(df)
        except Exception as e:
            st.error(f"Erreur lors du chargement des données : {e}")

# 2. Onglet OLAP
with onglet_olap:
    st.header("Analyse OLAP (Moteur Pandas)")
    
    if st.button("Initialiser le cube OLAP"):
        with st.spinner("Chargement des données..."):
            try:
                df_olap = olap.charger_donnees(params_bd)
                moteur, message = olap.creer_moteur(df_olap, prefere="pandas")
                st.session_state['moteur_olap'] = moteur
                st.success("Cube OLAP initialisé avec succès !")
            except Exception as e:
                st.error(f"Erreur OLAP : {e}")
                
    if 'moteur_olap' in st.session_state:
        st.subheader("Opérations")
        col1, col2 = st.columns(2)
        
        mesure = col1.selectbox("Mesure", list(olap.MESURES.keys()))
        dim_nom = col2.selectbox("Dimension (lignes)", list(olap.DIMENSIONS.keys()))
        
        if st.button("Générer le tableau croisé"):
            try:
                niveau = olap.DIMENSIONS[dim_nom][0] 
                vue = olap.VueOlap(mesure=mesure, lignes=(niveau,))
                res = olap.tableau_croise(st.session_state['moteur_olap'], vue)
                st.dataframe(res, use_container_width=True)
            except Exception as e:
                st.error(f"Erreur lors du calcul OLAP : {e}")

# 3. Onglet ETL
with onglet_etl:
    st.header("Processus ETL")
    st.write(f"Fichier source configuré : `{chemin_fichier}`")
    
    if st.button("Lancer l'ETL (pygrametl)"):
        barre = st.progress(0)
        statut = st.empty()
        try:
            statut.text("Extraction et transformation en cours...")
            barre.progress(30)
            
            resultat = etl.lancer_etl(chemin_fichier, params_bd)
            
            barre.progress(100)
            statut.text("ETL terminé avec succès !")
            st.success("Données chargées dans PostgreSQL.")
            st.json(resultat)
        except Exception as e:
            barre.progress(100)
            st.error(f"Échec de l'ETL : {e}")

# 4. Onglet Automatisation
with onglet_auto:
    st.header("Exécuter tout le processus")
    st.write("Cette action va : Tester la connexion, lancer l'ETL, et préparer le tableau de bord.")
    
    if st.button("▶️ Exécuter tout le processus"):
        try:
            with st.spinner("Exécution en cours..."):
                conn = psycopg2.connect(client_encoding="utf8", **params_bd)
                conn.close()
                etl.lancer_etl(chemin_fichier, params_bd)
                st.success("✅ Processus complet terminé avec succès ! Allez dans l'onglet Tableau de bord pour voir les résultats actualisés.")
        except Exception as e:
            st.error(f"Erreur durant le processus : {e}")

# 5. Onglet Machine Learning (Bonus)
with onglet_ml:
    st.header("🔮 Prévision des recettes (Machine Learning)")
    st.write("Ce module utilise une régression linéaire pour prévoir les recettes d'un film en fonction de son budget.")
    
    if st.button("Entraîner le modèle"):
        try:
            with st.spinner("Entraînement du modèle en cours..."):
                df = tableau_de_bord.charger_donnees(params_bd)
                
                # On récupère les variables depuis ml.py
                modele, resultats, mse, r2, donnees_brutes = ml.entrainer_modele(df)
                st.success(f"Modèle entraîné avec succès ! (R² = {float(r2):.2f})")
                st.info(f"Le modèle explique {float(r2)*100:.1f}% de la variance des recettes.")
                st.subheader("Valeurs réelles vs Valeurs prévues")
                
                # C'est ici qu'était l'erreur, on utilise bien "resultats"
                fig = px.scatter(resultats, x="Budget", y="Recettes réelles", 
                                 color_discrete_sequence=['blue'], opacity=0.6, 
                                 title="Prévision des recettes par rapport au budget")
                                 
                fig.add_scatter(x=resultats["Budget"], y=resultats["Recettes prévues"], 
                                mode='markers', marker=dict(color='red', symbol='x'), name="Prédictions du modèle")
                
                st.plotly_chart(fig, use_container_width=True)
                
        except Exception as e:
            st.error(f"Erreur lors de l'entraînement : {e}")