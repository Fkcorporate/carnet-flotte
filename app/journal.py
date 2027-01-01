import hashlib
import json
from sqlalchemy import select
from .models import Journal, Org, maintenant

NOMS = {"vehicles": "Véhicule", "clients": "Client", "entries": "Carnet", "bookings": "Réservation", "issues": "Panne", "amendes": "Amende", "settings": "Réglages",
        "remises": "Remise", "equipements": "Équipement", "papiers": "Document", "affectations": "Affectation", "sejours": "Garage", "lieux": "Lieu", "pieces": "Pièce", "mouvements": "Stock",
        "campagnes": "Inventaire", "scans": "Contrôle", "zones": "Zone", "acces": "Accès", "gps": "GPS", "whatsapp": "WhatsApp", "offre": "Offre", "audits": "Audit", "passeport": "Passeport"}


def _hash(prec, j):
    c = json.dumps([prec, j.org_id, j.quand.isoformat(), j.nom, j.action, j.coll, j.doc, j.v, j.resume, j.champs], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(c.encode()).hexdigest()


def noter(s, org_id, nom, action, coll, doc="", v="", resume="", champs=None):
    """À appeler dans la même transaction que le changement : l'un ne va pas sans l'autre."""
    s.flush()
    s.get(Org, org_id, with_for_update=True, populate_existing=True)  # une écriture à la fois par entreprise
    prec = s.scalar(select(Journal.empreinte).where(Journal.org_id == org_id).order_by(Journal.id.desc()).limit(1)) or ""
    j = Journal(org_id=org_id, quand=maintenant(), nom=nom[:160], action=action, coll=coll, doc=str(doc), v=v or "", resume=resume[:300], champs=champs or {})
    j.empreinte = _hash(prec, j)
    s.add(j)
    s.flush()


def verifier(s, org_id):
    """Renvoie (nombre de lignes, identifiant de la première ligne altérée ou None)."""
    prec, n = "", 0
    for j in s.scalars(select(Journal).where(Journal.org_id == org_id).order_by(Journal.id).execution_options(yield_per=500)):
        n += 1
        if _hash(prec, j) != j.empreinte:
            return n, j.id
        prec = j.empreinte
    return n, None


def ecarts(avant, apres):
    """Champs changés, sous la forme {champ: [avant, après]}. Les échéances sont comparées par nom."""
    out = {}
    for k in sorted(set(avant) | set(apres)):
        a, b = avant.get(k), apres.get(k)
        if (a or None) == (b or None):
            continue
        if k == "tasks":
            x, y = {t["id"]: t for t in a or []}, {t["id"]: t for t in b or []}
            for i in list(x) + [i for i in y if i not in x]:
                if x.get(i) != y.get(i):
                    t, w = x.get(i) or {}, y.get(i) or {}
                    ch = [c for c in {**t, **w} if (t.get(c) or None) != (w.get(c) or None)]
                    if ch:
                        out["Échéance " + (w or t)["name"]] = [_court({c: t.get(c) for c in ch}) if t else None, _court({c: w.get(c) for c in ch}) if w else None]
        elif k in ("pneus", "infos"):
            # une ligne par pneu ou information : on lit d'un coup d'oeil quel numéro a changé de place
            c, n = ("pos", "Pneu ") if k == "pneus" else ("nom", "")
            x, y = {t[c]: t for t in a or []}, {t[c]: t for t in b or []}
            dit = (lambda t: t and (" ".join(z for z in (t.get("marque"), t.get("dim"), t.get("numero") and "n° " + t["numero"]) if z) or "sans numéro")) if k == "pneus" else (lambda t: t and t["valeur"])
            for i in list(x) + [i for i in y if i not in x]:
                if {**(x.get(i) or {}), "id": 0} != {**(y.get(i) or {}), "id": 0}:
                    p, q = dit(x.get(i)), dit(y.get(i))
                    out[(n + i.lower() if n else i)[:90]] = [_court(p), _court(q)] if p != q else [_court(p), "détails modifiés"]
        else:
            out[k] = [_court(a), _court(b)]
    return out


def _court(x):
    if isinstance(x, (dict, list)):
        x = json.dumps(x, ensure_ascii=False)
    return x[:200] if isinstance(x, str) else x


def titre(coll, d):
    return f"{NOMS.get(coll, coll)} {d.get('name') or d.get('what') or d.get('label') or d.get('who') or d.get('cat') or d.get('lieu') or d.get('garage') or d.get('why') or ''}".strip()
