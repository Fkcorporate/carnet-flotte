"""Contrôle de tout ce que le navigateur envoie : champs inconnus écartés, types vérifiés."""
import math
import re
from datetime import date
from .fiche import CHAMPS as FICHE, PNEUS
from .monnaie import DEVISES

CATS = ["Entretien", "Réparation", "Carburant", "Recharge", "Pneus", "Assurance", "Administratif",
        "Péage / parking", "Lavage", "Amende", "Relevé km", "Autre"]
ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class Invalide(Exception):
    pass


def txt(n=200, requis=False):
    def f(x):
        x = "" if x is None else x
        if not isinstance(x, str) or len(x) > n:
            raise Invalide("texte trop long ou invalide")
        if requis and not x.strip():
            raise Invalide("à remplir")
        return x.strip()
    return f


def nb(maxi=1e9):
    def f(x):
        if x is None or x == "":
            return None
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or not 0 <= x <= maxi:
            raise Invalide("nombre invalide")
        return x
    return f


def jour(requis=False):
    def f(x):
        if not x:
            if requis:
                raise Invalide("date à remplir")
            return ""
        try:
            d = date.fromisoformat(x)
        except (TypeError, ValueError):
            raise Invalide("date invalide")
        if not 1950 <= d.year <= 2150:
            raise Invalide("date invalide")
        return d.isoformat()
    return f


def choix(*v):
    def f(x):
        if x not in v:
            raise Invalide("choix invalide")
        return x
    return f


def option(*v):
    return lambda x: choix("", *v)(x or "")


def ident(requis=False):
    def f(x):
        if not x and not requis:
            return ""
        if not isinstance(x, str) or not ID.match(x):
            raise Invalide("référence invalide")
        return x
    return f


def annee(x):
    if x in (None, ""):
        return None
    if isinstance(x, bool) or not isinstance(x, (int, float)) or x != int(x) or not 1950 <= x <= 2150:
        raise Invalide("année invalide")
    return int(x)


def couleur(x):
    if x and not (isinstance(x, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", x)):
        raise Invalide("couleur invalide")
    return x or ""


TACHE = {"id": ident(True), "kind": choix("rev", "doc"), "name": txt(120, True), "km": nb(1e7), "months": nb(600),
         "lastDate": jour(), "lastKm": nb(1e7), "due": jour(), "rdv": jour(), "garage": txt(120), "price": nb()}


def taches(x):
    if not isinstance(x or [], list) or len(x or []) > 80:
        raise Invalide("80 échéances au maximum par véhicule")
    return [nettoyer(TACHE, t) for t in x or []]


def liste(schema, maxi):
    def f(x):
        if not isinstance(x or [], list) or len(x or []) > maxi:
            raise Invalide(f"{maxi} lignes au maximum")
        return [nettoyer(schema, t) for t in x or []]
    return f


PNEU = {"id": ident(True), "pos": txt(60, True), "type": option(*PNEUS), "marque": txt(60), "modele": txt(80), "dim": txt(40), "numero": txt(60), "dot": txt(20),
        "pose": jour(), "kmPose": nb(1e7), "prof": nb(50)}
INFO = {"nom": txt(80, True), "valeur": txt(300, True)}
GENRES = {"texte": lambda: txt(120), "nombre": lambda: nb(1e7), "argent": nb, "date": jour}
PAPIERS = ["Carte grise", "Patente", "Carte de stationnement", "Assurance", "Facture", "Constat", "Contrat", "Visite technique", "Vignette", "Carte de transport", "Dédouanement", "Garantie", "Bon de commande", "Autre"]
VUES = ("avant", "arriere", "gauche", "droite", "detail")


def photos(x):
    if not isinstance(x or {}, dict):
        raise Invalide("photos invalides")
    return {k: ident(True)(i) for k, i in (x or {}).items() if k in VUES and i}


def controle(x):
    if not isinstance(x or [], list) or len(x or []) > 60:
        raise Invalide("liste invalide")
    return [nettoyer({"name": txt(120, True), "etat": choix("Présent", "Manquant", "Abîmé")}, e) for e in x or []]


def delta(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or not 0 < abs(x) <= 1e6:
        raise Invalide("quantité invalide")
    return x


def coord(m):
    def f(x):
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not -m <= x <= m:
            raise Invalide("coordonnée invalide")
        return x
    return f


def heure(x):
    if x and not (isinstance(x, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", x)):
        raise Invalide("heure invalide")
    return x or ""


INDICATIFS = ("225", "33", "221", "223", "226", "227", "228", "229", "224", "237", "241", "242", "243", "212", "216", "32")
SCHEMAS = {
    "vehicles": {"name": txt(120, True), "plate": txt(20), "type": choix("Voiture", "Utilitaire", "Camion", "Moto", "Autre"),
                 "model": txt(120), "year": nb(2200), "fuel": choix("Essence", "Diesel", "Hybride", "Électrique", "GPL", "Autre"),
                 "driver": txt(120), "km": nb(1e7), "kmDate": jour(), "kmMonth": nb(1e5), "client": ident(),
                 "color": couleur, "value": nb(), "note": txt(2000), "tasks": taches,
                 "marque": txt(60), "serviceDate": jour(), "patente": txt(60), "patenteAn": annee, "station": txt(60), "stationAn": annee,
                 "parking": txt(120), "vin": txt(30), "carteGrise": txt(40), "buyDate": jour(), "buyPrice": nb(), "sellDate": jour(), "photo": ident(), "tank": nb(5000),
                 "nuit": choix("", "oui"), "decision": choix("", "À remettre en service", "À louer", "À vendre", "En réserve"), "decisionLe": jour(), "rappelLe": jour(),
                 "pneus": liste(PNEU, 40), "infos": liste(INFO, 60), **{k: option(*c[2]) if isinstance(c[2], list) else GENRES[c[2]]() for k, c in FICHE.items()}},
    "clients": {"wa": choix("", "oui"), "name": txt(120, True), "contact": txt(120), "phone": txt(40), "email": txt(200), "note": txt(2000)},
    "entries": {"v": ident(True), "date": jour(True), "cat": choix(*CATS), "label": txt(200), "cost": nb(), "km": nb(1e7),
                "qty": nb(1e6), "garage": txt(120), "note": txt(2000), "pieces": txt(1000), "photo": ident(), "photoKm": ident(), "rp": txt(60), "rpos": txt(80), "rnb": nb(1000), "rref": txt(120)},
    "amendes": {"v": ident(True), "jour": jour(True), "heure": heure, "recue": jour(), "limite": jour(), "motif": txt(200, True), "lieu": txt(200), "numero": txt(80), "montant": nb(), "who": txt(120),
                "charge": choix("Entreprise", "Conducteur"), "statut": choix("À payer", "Payée", "Contestée", "Annulée"), "payeLe": jour(), "payePar": choix("", "Entreprise", "Conducteur"), "reference": txt(120), "rembourse": nb(), "file": ident(), "note": txt(1000)},
    "bookings": {"v": ident(True), "who": txt(120, True), "from": jour(True), "to": jour(True), "why": txt(200)},
    "issues": {"v": ident(True), "what": txt(200, True), "sev": choix("À surveiller", "À réparer vite", "Immobilisé"),
               "date": jour(True), "who": txt(120), "note": txt(2000), "done": jour(), "pieces": txt(1000)},
    "equipements": {"v": ident(True), "name": txt(120, True), "qty": nb(1e4), "serial": txt(80), "expire": jour(), "note": txt(500)},
    "sejours": {"v": ident(True), "garage": txt(120, True), "motif": txt(300), "debut": jour(True), "prevu": jour(), "fin": jour(), "note": txt(1000), "auto": choix("", "oui")},
    "lieux": {"name": txt(120, True), "genre": choix("Parking", "Garage", "Site", "Autre"), "lat": coord(90), "lon": coord(180), "rayon": nb(5000)},
    "affectations": {"v": ident(True), "lieu": txt(160, True), "who": txt(120), "date": jour(True), "note": txt(500)},
    "papiers": {"v": ident(True), "name": txt(160, True), "cat": choix(*PAPIERS), "file": ident(True), "file2": ident(), "date": jour(), "expire": jour(), "numero": txt(80), "note": txt(500)},
    "remises": {"v": ident(True), "sens": choix("depart", "retour"), "who": txt(120, True), "km": nb(1e7), "energie": nb(100), "note": txt(2000),
                "mission": txt(200), "prevu": jour(), "parking": txt(120), "photos": photos, "sign": ident(True), "equip": controle},
    "pieces": {"name": txt(120, True), "ref": txt(80), "seuil": nb(1e6), "price": nb(), "place": txt(120)},
    "mouvements": {"p": ident(True), "delta": delta, "date": jour(True), "v": ident(), "why": txt(200)},
    "campagnes": {"name": txt(120, True), "client": ident(), "done": jour()},
    "scans": {"c": ident(True), "v": ident(True), "etat": choix("ok", "anomalie"), "lieu": txt(120), "note": txt(500)},
    "zones": {"name": txt(120, True), "v": ident(), "lat": coord(90), "lon": coord(180), "rayon": nb(1e6)},
    "settings": {"gpsDe": heure, "gpsA": heure, "gpsWe": choix("", "oui"), "brand": txt(120), "cur": choix(*DEVISES), "days": nb(365), "mailClients": choix("", "oui"),
                 "demo": choix("", "oui"), "simple": choix("", "oui"), "autoRelance": choix("oui", "non"), "autoRapport": choix("", "oui"), "autoAudit": choix("", "oui"), "autoGarage": choix("oui", "non"), "relKm": nb(365), "dortJ": nb(365), "autoNuit": choix("gps", "tous", "non"), "alVt": nb(365), "alAss": nb(365), "alStat": nb(365), "alPat": nb(365), "alVid": nb(100000), "waClients": choix("", "oui"), "waAdmin": txt(40), "indicatif": choix("", *INDICATIFS)},
}
DEFAUT = {"payePar": "", "cur": "XOF", "autoNuit": "gps", "nuit": "", "decision": "", "autoRapport": "", "autoAudit": "", "autoRelance": "oui", "autoGarage": "oui", "auto": "", "demo": "", "simple": "", "mailClients": "", "waClients": "", "indicatif": "", "wa": "", "days": 30, "gpsDe": "07:00", "gpsA": "20:00", "gpsWe": ""}
STAFF_LIT = {"amendes", "pieces", "mouvements", "campagnes", "scans", "zones"}
STAFF_ECRIT = STAFF_LIT | {"clients", "equipements", "papiers", "affectations", "sejours", "lieux"}
IMMUABLE = {"remises", "mouvements"}
LIEES = {"amendes", "entries", "bookings", "issues", "equipements", "papiers", "affectations", "sejours", "remises", "scans"}


def nettoyer(schema, d):
    if not isinstance(d, dict):
        raise Invalide("données invalides")
    out = {}
    for k, f in schema.items():
        try:
            out[k] = f(d.get(k, DEFAUT.get(k)))
        except Invalide as e:
            raise Invalide(f"{k} : {e}")
    return out
