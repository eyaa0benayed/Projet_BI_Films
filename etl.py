"""ETL : classeur Excel des films -> entrepôt PostgreSQL (pygrametl)."""
import argparse
import getpass
import itertools
import os
import time

import pandas as pd
import psycopg2
import pygrametl
from pygrametl.tables import CachedDimension, FactTable

FICHIER_DEFAUT = r"C:\TeraBoxDownload\Projet11.xlsx"
MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet",
        "Août", "Septembre", "Octobre", "Novembre", "Décembre"]
# colonne source -> colonne de la table des faits
MESURES = {
    "BudgetDollars": "budget_usd",
    "BoxOfficeDollars": "recettes_usd",
    "RunTimeMinutes": "duree_minutes",
    "OscarNominations": "nominations_oscar",
    "OscarWins": "oscars_gagnes",
}


# ---------------------------------------------------------------- Extraction
def extraire(chemin):
    feuilles = pd.read_excel(chemin, sheet_name=None)
    manquantes = {"Films", "Genre", "Certificate"} - set(feuilles)
    if manquantes:
        raise ValueError(f"Feuilles introuvables : {sorted(manquantes)}")
    return feuilles["Films"], feuilles["Genre"], feuilles["Certificate"]


# ------------------------------------------------------------ Transformation
def en_entiers(serie):
    """Convertit en entiers ; les valeurs vides restent vides."""
    return pd.to_numeric(serie, errors="raise").astype("Int64")


def transformer(films, genres, certificats):
    films = films.drop(columns="Review", errors="ignore").copy()
    genres, certificats = genres.copy(), certificats.copy()

    for col in ["FilmID", "DirectorID", "StudioID", "CountryID",
                "LanguageID", "GenreID", "CertificateID", *MESURES]:
        films[col] = en_entiers(films[col])
    genres["GenreID"] = en_entiers(genres["GenreID"])
    certificats["CertificateID"] = en_entiers(certificats["CertificateID"])

    films["ReleaseDate"] = pd.to_datetime(films["ReleaseDate"], errors="raise")

    # Contrôles bloquants
    obligatoires = ["FilmID", "Title", "ReleaseDate", "DirectorID",
                    "StudioID", "LanguageID", "GenreID", "CertificateID"]
    vides = films[obligatoires].isna().sum()
    if vides.any():
        raise ValueError(f"Valeurs obligatoires vides : {vides[vides > 0].to_dict()}")
    if films["FilmID"].duplicated().any():
        raise ValueError("Des FilmID sont répétés.")
    for col, reference in [("GenreID", genres), ("CertificateID", certificats)]:
        absents = set(films[col]) - set(reference[col])
        if absents:
            raise ValueError(f"{col} sans correspondance : {sorted(absents)}")

    # Pays absent -> membre « Pays inconnu »
    films["CountryID"] = films["CountryID"].fillna(-1)
    films["Title"] = films["Title"].astype(str).str.strip()
    return films, genres, certificats


def valeur(x):
    """Valeur vide -> None (NULL), sinon entier Python."""
    return None if pd.isna(x) else int(x)


# ---------------------------------------------------------------- Chargement
def dimension(nom, cle, attributs, naturelle):
    compteur = itertools.count(1)
    return CachedDimension(
        name=nom, key=cle, attributes=attributs, lookupatts=[naturelle],
        idfinder=lambda ligne, correspondance: next(compteur),
        prefill=False)


def charger(connexion, films, genres, certificats):
    entrepot = pygrametl.ConnectionWrapper(connection=connexion)
    entrepot.setasdefault()

    # Rechargement complet : on vide puis on remplit, dans la même transaction
    entrepot.execute(
        "TRUNCATE fait_film, dim_date, dim_film, dim_genre, dim_certificat, "
        "dim_realisateur, dim_studio, dim_pays, dim_langue")
    entrepot.execute(
        "INSERT INTO dim_pays (pays_key, pays_id, libelle) "
        "VALUES (-1, -1, 'Pays inconnu')")

    dim_date = CachedDimension(
        name="dim_date", key="date_key",
        attributes=["date_complete", "jour", "mois", "nom_mois",
                    "trimestre", "annee"],
        lookupatts=["date_complete"], prefill=False)
    dim_film = dimension("dim_film", "film_key", ["film_id", "titre"], "film_id")
    dim_genre = dimension("dim_genre", "genre_key",
                          ["genre_id", "nom_genre"], "genre_id")
    dim_certificat = dimension("dim_certificat", "certificat_key",
                               ["certificat_id", "certificat"], "certificat_id")

    # Dimensions décrites seulement par un code dans la source
    codes = {}
    for nom, source, prefixe in [
            ("realisateur", "DirectorID", "Réalisateur"),
            ("studio", "StudioID", "Studio"),
            ("pays", "CountryID", "Pays"),
            ("langue", "LanguageID", "Langue")]:
        codes[nom] = (source, prefixe, dimension(
            f"dim_{nom}", f"{nom}_key", [f"{nom}_id", "libelle"], f"{nom}_id"))

    cles_genre = {
        int(r.GenreID): dim_genre.ensure(
            {"genre_id": int(r.GenreID), "nom_genre": str(r.Genre).strip()})
        for r in genres.itertuples()}
    cles_certificat = {
        int(r.CertificateID): dim_certificat.ensure(
            {"certificat_id": int(r.CertificateID),
             "certificat": str(r.Certificate).strip()})
        for r in certificats.itertuples()}

    faits = FactTable(
        name="fait_film",
        keyrefs=["film_key", "date_key", "genre_key", "certificat_key",
                 "realisateur_key", "studio_key", "pays_key", "langue_key"],
        measures=list(MESURES.values()))

    for film in films.to_dict("records"):
        jour = film["ReleaseDate"].date()
        date_key = int(jour.strftime("%Y%m%d"))
        ligne = {
            "date_key": dim_date.ensure({
                "date_key": date_key, "date_complete": jour, "jour": jour.day,
                "mois": jour.month, "nom_mois": MOIS[jour.month - 1],
                "trimestre": (jour.month - 1) // 3 + 1, "annee": jour.year}),
            "film_key": dim_film.ensure(
                {"film_id": int(film["FilmID"]), "titre": film["Title"]}),
            "genre_key": cles_genre[int(film["GenreID"])],
            "certificat_key": cles_certificat[int(film["CertificateID"])],
        }
        for nom, (source, prefixe, dim) in codes.items():
            code = int(film[source])
            if nom == "pays" and code == -1:
                ligne["pays_key"] = -1
            else:
                ligne[f"{nom}_key"] = dim.ensure(
                    {f"{nom}_id": code, "libelle": f"{prefixe} {code}"})
        for source, cible in MESURES.items():
            ligne[cible] = valeur(film[source])
        faits.insert(ligne)
    return entrepot


def controler(entrepot, films):
    """Compare l'entrepôt à la source avant de valider la transaction."""
    entrepot.execute(
        "SELECT COUNT(*), COALESCE(SUM(budget_usd), 0), "
        "COALESCE(SUM(recettes_usd), 0), COALESCE(SUM(oscars_gagnes), 0) "
        "FROM fait_film")
    obtenu = tuple(int(v) for v in entrepot.fetchonetuple())
    attendu = (len(films), int(films["BudgetDollars"].sum()),
               int(films["BoxOfficeDollars"].sum()), int(films["OscarWins"].sum()))
    if obtenu != attendu:
        raise ValueError(f"Contrôle échoué : attendu {attendu}, obtenu {obtenu}")
    return dict(zip(["films", "budget_total", "recettes_totales", "oscars"], obtenu))


def lancer_etl(chemin, parametres, rapport=None):
    """Exécute tout l'ETL. Réutilisable depuis l'interface Streamlit.

    `rapport(pourcentage, message)` (facultatif) permet de suivre l'avancement.
    """
    def etape(pourcentage, message):
        if rapport:
            rapport(pourcentage, message)

    debut = time.perf_counter()
    etape(5, f"Lecture du fichier Excel : {chemin}")
    sources = extraire(chemin)
    etape(25, f"Feuilles lues : Films ({len(sources[0])} lignes), "
              f"Genre ({len(sources[1])}), Certificate ({len(sources[2])})")
    donnees = transformer(*sources)
    etape(45, "Transformation et contrôles qualité réussis")
    etape(50, "Connexion à PostgreSQL")
    connexion = psycopg2.connect(options="-c search_path=dw",
                                 client_encoding="utf8", **parametres)
    try:
        etape(60, "Chargement des dimensions et de la table des faits (pygrametl)")
        entrepot = charger(connexion, *donnees)
        etape(85, "Contrôle de cohérence entre l'entrepôt et la source")
        bilan = controler(entrepot, donnees[0])
        entrepot.commit()
        bilan["duree_s"] = round(time.perf_counter() - debut, 2)
        etape(100, f"Transaction validée : {bilan['films']} films chargés "
                   f"en {bilan['duree_s']} s")
        return bilan
    except Exception:
        connexion.rollback()   # en cas d'erreur, la base reste inchangée
        raise
    finally:
        connexion.close()


if __name__ == "__main__":
    options = argparse.ArgumentParser(description="ETL des films")
    options.add_argument("--fichier", default=FICHIER_DEFAUT)
    options.add_argument("--hote", default="localhost")
    options.add_argument("--port", type=int, default=5433)
    options.add_argument("--base", default="films_dw")
    options.add_argument("--utilisateur", default="postgres")
    a = options.parse_args()
    mot_de_passe = os.environ.get("PGPASSWORD")
    if mot_de_passe is None:
        mot_de_passe = getpass.getpass("Mot de passe PostgreSQL (invisible) : ")

    print("ETL en cours...")
    resultat = lancer_etl(a.fichier, {
        "host": a.hote, "port": a.port, "dbname": a.base,
        "user": a.utilisateur, "password": mot_de_passe},
        rapport=lambda p, m: print(f"  [{p:3d} %] {m}"))
    print("ETL terminé avec succès.")
    for nom, v in resultat.items():
        print(f"  {nom} : {v}")