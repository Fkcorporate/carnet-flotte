"""Ce que le propriétaire veut savoir : quels véhicules dorment, lesquels passent la nuit ailleurs, qui a les autres.

Un véhicule « dort » quand rien ne montre qu'il a roulé : ni remise, ni plein, ni compteur en hausse, ni déplacement vu par GPS.
"""
from collections import defaultdict
from datetime import date, timezone
from flask import g, jsonify
from sqlalchemy import func, select
from . import documents, offre
from .models import Doc, EtatGps, Journal
from .regles import jour

COLLS = ("vehicles", "remises", "sejours", "entries", "campagnes", "scans", "lieux", "settings", "papiers", "amendes")
CHEZ_NOUS = ("Parking", "Garage", "Site")
fr = lambda d: d.strftime("%d/%m/%Y")
local = lambda q: q.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
seuil = lambda conf: 30 if conf.get("dortJ") is None else conf["dortJ"]


def contexte(s, org_id):
    """Dossiers, états GPS et date d'arrivée de chaque véhicule dans l'outil."""
    d = defaultdict(list)
    for x in s.scalars(select(Doc).where(Doc.org_id == org_id, Doc.coll.in_(COLLS))):
        d[x.coll].append(x.data | {"id": x.id})
    gps = {e.v: {"marche": e.marche, "depuis": local(e.depuis), "lieu": e.lieu, "genre": e.genre}
           for e in s.scalars(select(EtatGps).where(EtatGps.org_id == org_id)) if e.marche is not None and e.depuis} if offre.a(s, org_id, "gps") else {}
    crees = {v: local(q).date() for v, q in s.execute(select(Journal.v, func.min(Journal.quand)).where(Journal.org_id == org_id, Journal.coll == "vehicles", Journal.action == "Création").group_by(Journal.v))}
    return d, gps, crees


def situations(d, gps, crees, auj):
    """Une ligne par véhicule présent dans le parc."""
    rem, ent, garage, parkings = defaultdict(list), defaultdict(list), {x["v"] for x in d["sejours"] if not x["fin"]}, any(x["genre"] == "Parking" for x in d["lieux"])
    for r in sorted(d["remises"], key=lambda r: r["quand"]):
        rem[r["v"]].append(r)
    for e in sorted(d["entries"], key=lambda e: (e["date"], e.get("km") or 0)):
        ent[e["v"]].append(e)
    out = []
    for v in d["vehicles"]:
        i, e = v["id"], gps.get(v["id"])
        if v.get("sellDate") and v["sellDate"] <= auj.isoformat():
            continue
        signes, k = [jour(r["quand"][:10]) for r in rem[i][-1:]], None
        for x in ent[i]:
            if x["cat"] in ("Carburant", "Recharge") or x.get("km") and k is not None and x["km"] > k + 2:
                signes.append(jour(x["date"]))
            if x.get("km"):
                k = max(k or 0, x["km"])
        if e:
            signes.append(auj if e["marche"] else e["depuis"].date())
        signes = [min(x, auj) for x in signes if x]
        arrivee = [x for x in (crees.get(i), jour(v.get("buyDate"))) if x]
        depuis = max(signes) if signes else max(arrivee) if arrivee else None
        dep = rem[i][-1] if rem[i] and rem[i][-1]["sens"] == "depart" else None
        prevu = jour(dep.get("prevu")) if dep else None
        x = {"v": i, "depuis": depuis, "jours": (auj - depuis).days if depuis else None, "jamais": not signes, "garage": i in garage, "valeur": v.get("value") or v.get("buyPrice"),
             "lieu": (e["lieu"] or "hors des lieux connus") if e and e["marche"] is False else v.get("parking") or "", "dehors": None, "nuit": None, "gps": bool(e)}
        if dep:
            j = jour(dep["quand"][:10])
            x["dehors"] = {"qui": dep["who"], "depuis": dep["quand"], "jours": (auj - j).days, "prevu": prevu, "retard": bool(prevu and prevu < auj), "mission": dep.get("mission") or ""}
        # une mission annoncée peut dormir ailleurs ; sans parking enregistré, tout serait « ailleurs »
        if e and parkings and e["marche"] is False and e["genre"] not in CHEZ_NOUS and e["depuis"].date() < auj and v.get("nuit") != "oui" and i not in garage and not (prevu and prevu >= auj):
            x["nuit"] = {"depuis": e["depuis"], "nuits": (auj - e["depuis"].date()).days, "qui": dep["who"] if dep else ""}
        out.append(x)
    return out


def dort(x, conf):
    n = seuil(conf)
    return bool(n and x["jours"] is not None and x["jours"] >= n and not x["garage"] and not (x["dehors"] and not x["gps"]))


def absents(d):
    """Véhicules que le dernier inventaire clos n'a pas vus, et qui n'ont pas été pris ou rendus depuis."""
    clos = sorted((c for c in d["campagnes"] if c.get("done")), key=lambda c: c["done"])
    if not clos:
        return None, []
    c = clos[-1]
    vus = {s["v"] for s in d["scans"] if s["c"] == c["id"]} | {r["v"] for r in d["remises"] if r["quand"][:10] > c["done"]}
    return c, [i for i in c["attendus"] if i not in vus]


def alertes(d, gps, crees, conf, auj, deja=()):
    """Liste (véhicule, clé, phrase). Un rappel par mois pour un véhicule qui dort, par semaine pour une nuit ailleurs."""
    V, out = {v["id"]: v for v in d["vehicles"]}, []
    for x in situations(d, gps, crees, auj):
        v, n, mode = V[x["v"]], x["nuit"], conf.get("autoNuit") or "gps"
        if n and mode != "non" and x["v"] not in deja:
            out.append((v, f"nuit|{n['depuis']:%Y%m%d%H%M}|{n['nuits'] // 7}", f"garé hors de vos parkings depuis le {fr(n['depuis'])} à {n['depuis']:%H:%M}, " + (f"avec {n['qui']}, sans date de retour en cours" if n["qui"] else "sans prise enregistrée")))
        elif mode == "tous" and x["dehors"] and not x["gps"] and not x["dehors"]["prevu"] and 1 <= x["dehors"]["jours"] <= 7 and v.get("nuit") != "oui":
            out.append((v, f"soir|{x['dehors']['depuis'][:16]}", f"pris par {x['dehors']['qui']} le {fr(jour(x['dehors']['depuis'][:10]))}, pas rendu le soir"))
        rappel = jour(v.get("rappelLe"))
        if dort(x, conf) and not (rappel and rappel > auj):
            out.append((v, f"dort|{x['depuis'].isoformat()}|{x['jours'] // 30}", (f"jamais utilisé, depuis {x['jours']} jours" if x["jamais"] else f"pas utilisé depuis {x['jours']} jours") + (f", {x['lieu']}" if x["lieu"] else "")))
    for q in documents.en_cours(d["papiers"]):
        e = jour(q.get("expire"))
        if q["cat"] in documents.SUIVIS and e and q["v"] in V and not (V[q["v"]].get("sellDate") or "9") <= auj.isoformat() and (e - auj).days <= 15:
            out.append((V[q["v"]], f"doc|{q['id']}|{e.isoformat()}", f"document « {q['name']} » {'expiré depuis le' if e < auj else 'valable jusqu’au'} {fr(e)}"))
    for q in d["amendes"]:
        e = jour(q.get("limite"))
        if q["statut"] == "À payer" and e and q["v"] in V and (e - auj).days <= 3:
            r = e < auj
            out.append((V[q["v"]], f"amende|{q['id']}|{e.isoformat()}|{'r' if r else 'p'}", f"amende « {q['motif']} » {'à payer depuis le' if r else 'à payer avant le'} {fr(e)}" + (f", conducteur : {q['who']}" if q.get("who") else "")))
    return out


def brancher(o):
    @o.app.get("/api/patron")
    @o.acces("admin")
    def patron():
        d, gps, crees = contexte(g.s, g.u.org_id)
        conf = next((x for x in d["settings"] if x["id"] == "main"), {})
        L, (c, abs_) = situations(d, gps, crees, date.today()), absents(d)
        la = {x["v"] for x in L}
        iso = lambda q: q.isoformat(timespec="minutes") if hasattr(q, "hour") else q.isoformat() if q else ""
        return jsonify(seuil=seuil(conf), gps=len(gps), parkings=any(x["genre"] == "Parking" for x in d["lieux"]), inventaire=c["done"] if c else "", absents=[i for i in abs_ if i in la] if offre.a(g.s, g.u.org_id, "inventaire") else [],
                       L=[x | {"depuis": iso(x["depuis"]), "dort": dort(x, conf), "dehors": x["dehors"] and x["dehors"] | {"prevu": iso(x["dehors"]["prevu"])}, "nuit": x["nuit"] and x["nuit"] | {"depuis": iso(x["nuit"]["depuis"])}} for x in L])
