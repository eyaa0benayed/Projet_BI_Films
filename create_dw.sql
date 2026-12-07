-- Entrepot de donnees Films (source : Projet11.xlsx) - schema en etoile
SET client_encoding = 'UTF8';
CREATE SCHEMA IF NOT EXISTS dw;
SET search_path TO dw;

CREATE TABLE IF NOT EXISTS dim_date (
    date_key        INTEGER PRIMARY KEY,          -- format AAAAMMJJ
    date_complete   DATE NOT NULL UNIQUE,
    jour            SMALLINT NOT NULL CHECK (jour BETWEEN 1 AND 31),
    mois            SMALLINT NOT NULL CHECK (mois BETWEEN 1 AND 12),
    nom_mois        VARCHAR(10) NOT NULL,
    trimestre       SMALLINT NOT NULL CHECK (trimestre BETWEEN 1 AND 4),
    annee           SMALLINT NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_film (
    film_key        INTEGER PRIMARY KEY,
    film_id         INTEGER NOT NULL UNIQUE,
    titre           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_genre (
    genre_key       INTEGER PRIMARY KEY,
    genre_id        INTEGER NOT NULL UNIQUE,
    nom_genre       VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_certificat (
    certificat_key  INTEGER PRIMARY KEY,
    certificat_id   INTEGER NOT NULL UNIQUE,
    certificat      VARCHAR(20) NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_realisateur (
    realisateur_key INTEGER PRIMARY KEY,
    realisateur_id  INTEGER NOT NULL UNIQUE,
    libelle         VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_studio (
    studio_key      INTEGER PRIMARY KEY,
    studio_id       INTEGER NOT NULL UNIQUE,
    libelle         VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_pays (
    pays_key        INTEGER PRIMARY KEY,
    pays_id         INTEGER NOT NULL UNIQUE,
    libelle         VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_langue (
    langue_key      INTEGER PRIMARY KEY,
    langue_id       INTEGER NOT NULL UNIQUE,
    libelle         VARCHAR(100) NOT NULL
);

-- Membre utilise quand le pays est absent dans la source
INSERT INTO dim_pays (pays_key, pays_id, libelle)
VALUES (-1, -1, 'Pays inconnu')
ON CONFLICT DO NOTHING;

-- Grain : une ligne par film
CREATE TABLE IF NOT EXISTS fait_film (
    film_key           INTEGER PRIMARY KEY REFERENCES dim_film,
    date_key           INTEGER NOT NULL REFERENCES dim_date,
    genre_key          INTEGER NOT NULL REFERENCES dim_genre,
    certificat_key     INTEGER NOT NULL REFERENCES dim_certificat,
    realisateur_key    INTEGER NOT NULL REFERENCES dim_realisateur,
    studio_key         INTEGER NOT NULL REFERENCES dim_studio,
    pays_key           INTEGER NOT NULL REFERENCES dim_pays,
    langue_key         INTEGER NOT NULL REFERENCES dim_langue,
    budget_usd         BIGINT CHECK (budget_usd >= 0),
    recettes_usd       BIGINT CHECK (recettes_usd >= 0),
    benefice_brut_usd  BIGINT GENERATED ALWAYS AS (recettes_usd - budget_usd) STORED,
    duree_minutes      SMALLINT CHECK (duree_minutes >= 0),
    nominations_oscar  SMALLINT CHECK (nominations_oscar >= 0),
    oscars_gagnes      SMALLINT CHECK (oscars_gagnes >= 0)
);

CREATE INDEX IF NOT EXISTS idx_fait_date       ON fait_film (date_key);
CREATE INDEX IF NOT EXISTS idx_fait_genre      ON fait_film (genre_key);
CREATE INDEX IF NOT EXISTS idx_fait_studio     ON fait_film (studio_key);

-- Metadonnees
COMMENT ON TABLE fait_film       IS 'Table des faits : une ligne par film';
COMMENT ON TABLE dim_date        IS 'Date de sortie : annee > trimestre > mois > jour';
COMMENT ON TABLE dim_film        IS 'Films';
COMMENT ON TABLE dim_genre       IS 'Genres';
COMMENT ON TABLE dim_certificat  IS 'Certifications';
COMMENT ON TABLE dim_realisateur IS 'Realisateurs identifies par leur code';
COMMENT ON TABLE dim_studio      IS 'Studios identifies par leur code';
COMMENT ON TABLE dim_pays        IS 'Pays identifies par leur code';
COMMENT ON TABLE dim_langue      IS 'Langues identifiees par leur code';

COMMENT ON COLUMN dim_date.date_key IS 'Cle primaire AAAAMMJJ';
COMMENT ON COLUMN dim_date.date_complete IS 'Date de sortie complete';
COMMENT ON COLUMN dim_date.jour IS 'Jour du mois';
COMMENT ON COLUMN dim_date.mois IS 'Numero du mois';
COMMENT ON COLUMN dim_date.nom_mois IS 'Nom du mois';
COMMENT ON COLUMN dim_date.trimestre IS 'Trimestre';
COMMENT ON COLUMN dim_date.annee IS 'Annee';
COMMENT ON COLUMN dim_film.film_key IS 'Cle primaire de substitution';
COMMENT ON COLUMN dim_film.film_id IS 'FilmID de la source';
COMMENT ON COLUMN dim_film.titre IS 'Titre du film';
COMMENT ON COLUMN dim_genre.genre_key IS 'Cle primaire de substitution';
COMMENT ON COLUMN dim_genre.genre_id IS 'GenreID de la source';
COMMENT ON COLUMN dim_genre.nom_genre IS 'Nom du genre';
COMMENT ON COLUMN dim_certificat.certificat_key IS 'Cle primaire de substitution';
COMMENT ON COLUMN dim_certificat.certificat_id IS 'CertificateID de la source';
COMMENT ON COLUMN dim_certificat.certificat IS 'Code de certification';
COMMENT ON COLUMN dim_realisateur.realisateur_key IS 'Cle primaire de substitution';
COMMENT ON COLUMN dim_realisateur.realisateur_id IS 'DirectorID de la source';
COMMENT ON COLUMN dim_realisateur.libelle IS 'Libelle construit a partir du code';
COMMENT ON COLUMN dim_studio.studio_key IS 'Cle primaire de substitution';
COMMENT ON COLUMN dim_studio.studio_id IS 'StudioID de la source';
COMMENT ON COLUMN dim_studio.libelle IS 'Libelle construit a partir du code';
COMMENT ON COLUMN dim_pays.pays_key IS 'Cle primaire de substitution, -1 si inconnu';
COMMENT ON COLUMN dim_pays.pays_id IS 'CountryID de la source, -1 si inconnu';
COMMENT ON COLUMN dim_pays.libelle IS 'Libelle construit a partir du code';
COMMENT ON COLUMN dim_langue.langue_key IS 'Cle primaire de substitution';
COMMENT ON COLUMN dim_langue.langue_id IS 'LanguageID de la source';
COMMENT ON COLUMN dim_langue.libelle IS 'Libelle construit a partir du code';
COMMENT ON COLUMN fait_film.film_key IS 'Cle primaire et reference vers dim_film';
COMMENT ON COLUMN fait_film.date_key IS 'Reference vers dim_date';
COMMENT ON COLUMN fait_film.genre_key IS 'Reference vers dim_genre';
COMMENT ON COLUMN fait_film.certificat_key IS 'Reference vers dim_certificat';
COMMENT ON COLUMN fait_film.realisateur_key IS 'Reference vers dim_realisateur';
COMMENT ON COLUMN fait_film.studio_key IS 'Reference vers dim_studio';
COMMENT ON COLUMN fait_film.pays_key IS 'Reference vers dim_pays';
COMMENT ON COLUMN fait_film.langue_key IS 'Reference vers dim_langue';
COMMENT ON COLUMN fait_film.budget_usd IS 'Budget en dollars, NULL si inconnu';
COMMENT ON COLUMN fait_film.recettes_usd IS 'Recettes en dollars, NULL si inconnu';
COMMENT ON COLUMN fait_film.benefice_brut_usd IS 'Recettes moins budget, NULL si une valeur manque';
COMMENT ON COLUMN fait_film.duree_minutes IS 'Duree en minutes, non additive : utiliser la moyenne';
COMMENT ON COLUMN fait_film.nominations_oscar IS 'Nominations aux Oscars';
COMMENT ON COLUMN fait_film.oscars_gagnes IS 'Oscars gagnes';
