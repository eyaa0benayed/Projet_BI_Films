"""Analyse OLAP du cube des films : roll-up, drill-down, slice et dice.

Deux moteurs partagent la même interface `requete(mesure, niveaux, filtres)` :
  - MoteurAtoti  : vrai cube atoti (moteur demandé par le sujet) ;
  - MoteurPandas : même calcul avec pandas, utilisé si atoti ne démarre pas.
Les opérations OLAP agissent sur une `VueOlap` et ne dépendent pas du moteur.
"""
from dataclasses import dataclass, field, replace

import pandas as pd
import psycopg2

# Hiérarchies : du niveau le plus général au plus détaillé
DIMENSIONS = {
    "Temps": ["annee", "trimestre", "mois"],
    "Genre": ["genre"],
    "Certification": ["certificat"],
    "Studio": ["studio"],
    "Réalisateur": ["realisateur"],
    "Pays": ["pays"],
    "Langue": ["langue"],
}
NIVEAUX = [n for niveaux in DIMENSIONS.values() for n in niveaux]
DIMENSION_DU_NIVEAU = {n: d for d, ns in DIMENSIONS.items() for n in ns}

# libellé affiché -> (colonne, agrégat)
MESURES = {
    "Recettes ($)": ("recettes_usd", "sum"),
    "Budget ($)": ("budget_usd", "sum"),
    "Bénéfice brut ($)": ("benefice_brut_usd", "sum"),
    "Oscars gagnés": ("oscars_gagnes", "sum"),
    "Nominations aux Oscars": ("nominations_oscar", "sum"),
    "Durée moyenne (min)": ("duree_minutes", "mean"),
    "Nombre de films": ("film_id", "count"),
}

REQUETE = """
SELECT fi.film_id,
       d.annee::text                                         AS annee,
       d.annee::text || '-T' || d.trimestre                  AS trimestre,
       d.annee::text || '-' || LPAD(d.mois::text, 2, '0')    AS mois,
       g.nom_genre AS genre, c.certificat,
       s.libelle AS studio, r.libelle AS realisateur,
       p.libelle AS pays, l.libelle AS langue,
       f.budget_usd, f.recettes_usd, f.benefice_brut_usd,
       f.duree_minutes, f.nominations_oscar, f.oscars_gagnes
FROM dw.fait_film f
JOIN dw.dim_film fi         USING (film_key)
JOIN dw.dim_date d          USING (date_key)
JOIN dw.dim_genre g         USING (genre_key)
JOIN dw.dim_certificat c    USING (certificat_key)
JOIN dw.dim_studio s        USING (studio_key)
JOIN dw.dim_realisateur r   USING (realisateur_key)
JOIN dw.dim_pays p          USING (pays_key)
JOIN dw.dim_langue l        USING (langue_key)
"""


def charger_donnees(parametres):
    """Lit les faits et leurs dimensions dans l'entrepôt."""
    connexion = psycopg2.connect(client_encoding="utf8", connect_timeout=10,
                                 **parametres)
    try:
        with connexion.cursor() as curseur:
            curseur.execute(REQUETE)
            colonnes = [c[0] for c in curseur.description]
            return pd.DataFrame(curseur.fetchall(), columns=colonnes)
    finally:
        connexion.close()


# ------------------------------------------------------------------- Moteurs
def _appliquer_filtres(df, filtres):
    for niveau, valeurs in filtres.items():
        df = df[df[niveau].isin(valeurs)]
    return df


class MoteurPandas:
    nom = "pandas"

    def __init__(self, df):
        self.df = df

    def requete(self, mesure, niveaux, filtres):
        colonne, agregat = MESURES[mesure]
        df = _appliquer_filtres(self.df, filtres)
        if agregat == "count":
            serie = (df.groupby(niveaux)[colonne].nunique() if niveaux
                     else pd.Series([df[colonne].nunique()]))
        elif agregat == "mean":
            serie = (df.groupby(niveaux)[colonne].mean() if niveaux
                     else pd.Series([df[colonne].mean()]))
        else:  # somme : un groupe sans aucune valeur connue reste vide
            serie = (df.groupby(niveaux)[colonne].sum(min_count=1) if niveaux
                     else pd.Series([df[colonne].sum(min_count=1)]))
        resultat = serie.rename("valeur").reset_index()
        return resultat.drop(columns="index", errors="ignore")

    def fermer(self):
        pass


class MoteurAtoti:
    """Cube atoti : une table, sept hiérarchies, sept mesures."""
    nom = "atoti"

    def __init__(self, df):
        import atoti as tt          # import tardif : atoti est lourd
        self.tt = tt
        self.session = tt.Session.start()
        try:
            table = self.session.read_pandas(
                df, table_name="films", keys={"film_id"})
            self.cube = self.session.create_cube(table, mode="manual")
            for dimension, niveaux in DIMENSIONS.items():
                self.cube.hierarchies[dimension] = [table[n] for n in niveaux]
            for libelle, (colonne, agregat) in MESURES.items():
                fonction = {"sum": tt.agg.sum, "mean": tt.agg.mean,
                            "count": tt.agg.count_distinct}[agregat]
                self.cube.measures[libelle] = fonction(table[colonne])
        except Exception:
            self.session.close()
            raise

    def requete(self, mesure, niveaux, filtres):
        cube = self.cube
        condition = None
        for niveau, valeurs in filtres.items():
            terme = cube.levels[niveau].isin(*valeurs)
            condition = terme if condition is None else condition & terme
        resultat = cube.query(
            cube.measures[mesure], levels=[cube.levels[n] for n in niveaux],
            filter=condition, mode="pretty")
        resultat = resultat.reset_index()
        return resultat.rename(columns={mesure: "valeur"})

    def fermer(self):
        self.session.close()


def creer_moteur(df, prefere="atoti"):
    """Retourne (moteur, message). Bascule sur pandas si atoti échoue."""
    if prefere == "atoti":
        try:
            moteur = MoteurAtoti(df)
            moteur.requete("Nombre de films", [], {})   # test de bon fonctionnement
            return moteur, "Moteur OLAP : cube atoti."
        except Exception as erreur:   # licence, réseau, Java, version...
            return MoteurPandas(df), (
                "atoti n'a pas pu démarrer "
                f"({type(erreur).__name__}) : calcul avec pandas à la place.")
    return MoteurPandas(df), "Moteur OLAP : pandas."


# -------------------------------------------------------- Vue et opérations
@dataclass(frozen=True)
class VueOlap:
    mesure: str = "Recettes ($)"
    lignes: tuple = ("annee",)
    colonnes: tuple = ()
    filtres: dict = field(default_factory=dict)   # niveau -> valeurs retenues


def roll_up(vue, dimension):
    """Remonte d'un niveau dans la hiérarchie (moins de détail)."""
    presents = [n for n in DIMENSIONS[dimension] if n in vue.lignes]
    if not presents:
        raise ValueError(f"« {dimension} » n'est pas affichée : rien à agréger.")
    retire = presents[-1]
    return replace(vue, lignes=tuple(n for n in vue.lignes if n != retire))


def drill_down(vue, dimension):
    """Descend d'un niveau dans la hiérarchie (plus de détail)."""
    niveaux = DIMENSIONS[dimension]
    presents = [n for n in niveaux if n in vue.lignes]
    if len(presents) == len(niveaux):
        raise ValueError(f"« {dimension} » est déjà au niveau le plus détaillé.")
    return replace(vue, lignes=vue.lignes + (niveaux[len(presents)],))


def slice_(vue, niveau, valeur):
    """Fixe un niveau à une seule valeur."""
    return replace(vue, filtres={**vue.filtres, niveau: [valeur]})


def dice(vue, selections):
    """Retient plusieurs valeurs sur un ou plusieurs niveaux."""
    vides = [n for n, v in selections.items() if not v]
    if vides:
        raise ValueError(f"Aucune valeur choisie pour : {', '.join(vides)}.")
    return replace(vue, filtres={**vue.filtres, **selections})


def retirer_filtre(vue, niveau):
    return replace(vue, filtres={n: v for n, v in vue.filtres.items()
                                 if n != niveau})


def tableau_croise(moteur, vue):
    """Exécute la vue : tableau croisé (lignes x colonnes) de la mesure."""
    niveaux = list(vue.lignes) + [c for c in vue.colonnes if c not in vue.lignes]
    resultat = moteur.requete(vue.mesure, niveaux, vue.filtres)
    if resultat.empty:
        return resultat
    if vue.colonnes and vue.lignes:
        return resultat.pivot_table(index=list(vue.lignes),
                                    columns=list(vue.colonnes),
                                    values="valeur", aggfunc="sum")
    if niveaux:
        return resultat.set_index(niveaux).sort_index()
    return resultat
