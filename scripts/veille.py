#!/usr/bin/env python3
"""
Veille technologique automatisée.

Trois étapes :
  1. COLLECTE    : on télécharge des flux RSS (Google Actualités + sites spécialisés)
  2. TRI         : on garde les articles qui parlent du thème, récents, sans doublons
  3. PUBLICATION : on écrit data/veille.json, que js/veille.js affiche sur le portfolio

Seule la bibliothèque standard de Python est utilisée : rien à installer.
"""
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path

# =============================== RÉGLAGES ===============================
# Pour changer de sujet de veille, il suffit de modifier cette partie.

THEME = "L'IA générative face au droit d'auteur"


def google_actualites(recherche):
    """Construit l'adresse du flux RSS de Google Actualités pour une recherche."""
    q = urllib.parse.quote(recherche)
    return f"https://news.google.com/rss/search?q={q}&hl=fr&gl=FR&ceid=FR:fr"


# Flux issus d'une recherche : Google a déjà filtré par mots-clés.
FLUX_RECHERCHE = [
    google_actualites("IA générative droit d'auteur"),
    google_actualites("intelligence artificielle copyright procès"),
    google_actualites("Midjourney OR \"Stability AI\" OR OpenAI droit d'auteur"),
]

# Flux de sites : on les filtre nous-mêmes avec les deux listes ci-dessous.
FLUX_SITES = [
    ("Siècle Digital", "https://siecledigital.fr/feed/"),
    ("Numerama", "https://www.numerama.com/feed/"),
    ("Next", "https://next.ink/feed/"),
]

# Un article de site est gardé s'il contient AU MOINS un mot de CHAQUE liste.
MOTS_IA = [r"\bia\b", r"intelligence artificielle", r"\bchatgpt\b", r"\bopenai\b",
           r"midjourney", r"stability ai", r"génératif", r"générative"]
MOTS_DROIT = [r"droits? d.auteur", r"copyright", r"contrefa", r"propriété intellectuelle",
              r"procès", r"plainte", r"tribunal", r"\bjustice\b"]

MAX_ARTICLES = 12      # nombre d'articles affichés
MAX_AGE_JOURS = 90     # on oublie les articles plus vieux que ça

SORTIE = Path(__file__).resolve().parent.parent / "data" / "veille.json"

# ============================== COLLECTE ===============================


def telecharger(url):
    requete = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (veille-portfolio)"})
    with urllib.request.urlopen(requete, timeout=20) as reponse:
        return reponse.read()


def nettoyer(texte):
    """Enlève les balises HTML et les espaces en trop."""
    texte = re.sub(r"<[^>]+>", " ", texte or "")
    return re.sub(r"\s+", " ", unescape(texte)).strip()


def lire_date(texte):
    """Convertit une date RSS ou Atom en datetime UTC (ou None si illisible)."""
    if not texte:
        return None
    try:
        date = parsedate_to_datetime(texte)             # format RSS : "Tue, 03 Dec 2026 ..."
    except (TypeError, ValueError):
        try:
            date = datetime.fromisoformat(texte.strip().replace("Z", "+00:00"))  # format Atom
        except ValueError:
            return None
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    return date.astimezone(timezone.utc)


def enfant(element, nom):
    """Première balise <nom> à l'intérieur de element (on ignore l'espace de noms XML)."""
    for e in element:
        if e.tag.split("}")[-1] == nom:
            return e
    return None


def texte_de(element, *noms):
    for nom in noms:
        e = enfant(element, nom)
        if e is not None and (e.text or "").strip():
            return e.text.strip()
    return ""


def lire_flux(contenu, source_par_defaut):
    """Transforme un flux RSS (<item>) ou Atom (<entry>) en liste d'articles."""
    articles = []
    for noeud in ET.fromstring(contenu).iter():
        if noeud.tag.split("}")[-1] not in ("item", "entry"):
            continue
        lien_el = enfant(noeud, "link")
        lien = ""
        if lien_el is not None:
            lien = (lien_el.text or "").strip() or lien_el.get("href", "")
        date = lire_date(texte_de(noeud, "pubDate", "published", "updated"))
        source_el = enfant(noeud, "source")
        source = (nettoyer(source_el.text) if source_el is not None else "") or source_par_defaut
        titre = nettoyer(texte_de(noeud, "title"))
        if source and titre.endswith(" - " + source):   # Google ajoute " - Nom du site" au titre
            titre = titre[: -len(source) - 3]
        if not (titre and lien.startswith("http") and date):
            continue
        articles.append({
            "title": titre,
            "link": lien,
            "source": source,
            "date": date.isoformat(timespec="seconds"),
            "_resume": nettoyer(texte_de(noeud, "description", "summary")),
        })
    return articles


# ================================ TRI ==================================


def parle_du_theme(article):
    texte = (article["title"] + " " + article["_resume"]).lower()
    return (any(re.search(m, texte) for m in MOTS_IA)
            and any(re.search(m, texte) for m in MOTS_DROIT))


def cle(article):
    """Deux articles au même titre (à la ponctuation et aux accents près) sont des doublons."""
    sans_accents = unicodedata.normalize("NFD", article["title"].lower())
    return re.sub(r"[^a-z0-9]", "", sans_accents)


def selectionner(nouveaux, anciens, maintenant=None):
    maintenant = maintenant or datetime.now(timezone.utc)
    limite = maintenant - timedelta(days=MAX_AGE_JOURS)
    vus, retenus = set(), []
    for a in nouveaux + anciens:                        # les nouveaux passent en premier
        a = {k: v for k, v in a.items() if not k.startswith("_")}
        date = lire_date(a["date"])
        if date is None or date < limite or date > maintenant + timedelta(days=1):
            continue
        if cle(a) in vus or a["link"] in vus:
            continue
        vus.update([cle(a), a["link"]])
        retenus.append(a)
    retenus.sort(key=lambda a: a["date"], reverse=True)
    return retenus[:MAX_ARTICLES]


# ============================ PUBLICATION ==============================


def charger_existant():
    try:
        return json.loads(SORTIE.read_text(encoding="utf-8")).get("articles", [])
    except (OSError, ValueError):
        return []


def main():
    nouveaux, flux_ok = [], 0
    for url in FLUX_RECHERCHE:
        try:
            nouveaux += lire_flux(telecharger(url), "Google Actualités")
            flux_ok += 1
        except Exception as erreur:
            print(f"[avertissement] flux ignoré ({url[:70]}…) : {erreur}", file=sys.stderr)
    for nom, url in FLUX_SITES:
        try:
            nouveaux += [a for a in lire_flux(telecharger(url), nom) if parle_du_theme(a)]
            flux_ok += 1
        except Exception as erreur:
            print(f"[avertissement] flux ignoré ({nom}) : {erreur}", file=sys.stderr)

    if flux_ok == 0:
        print("Aucun flux accessible : le fichier n'est pas modifié.", file=sys.stderr)
        return 1

    anciens = charger_existant()
    articles = selectionner(nouveaux, anciens)
    print(f"{flux_ok} flux lus, {len(nouveaux)} articles trouvés, {len(articles)} conservés.")

    if articles == anciens:
        print("Rien de nouveau.")
        return 0
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    SORTIE.write_text(json.dumps({
        "theme": THEME,
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "articles": articles,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
