"""Amendes : retrouver qui avait le véhicule au moment de l'infraction."""
import re
from flask import g, jsonify, request


def qui(remises, v, jour, heure=""):
    """Personnes qui avaient le véhicule à cet instant, ou ce jour-là si l'heure manque. Dates en heure du serveur, comme les remises."""
    L, prises, cours = sorted((r for r in remises if r["v"] == v["id"]), key=lambda r: r["quand"]), [], None
    for r in L:
        if r["sens"] == "depart":
            cours = {"who": r["who"], "de": r["quand"], "a": ""}
            prises.append(cours)
        elif cours:
            cours["a"], cours = r["quand"], None
    debut, fin = (f"{jour}T{heure}", f"{jour}T{heure}:59") if heure else (f"{jour}T00:00", f"{jour}T23:59:59")
    T = [p for p in prises if p["de"] <= fin and (not p["a"] or p["a"] >= debut)]
    if T:
        noms = list(dict.fromkeys(p["who"] for p in T))
        return {"source": "remise" if len(noms) == 1 else "plusieurs", "noms": noms, "prises": T}
    if prises and prises[0]["de"] <= fin:  # l'historique couvre ce moment : le véhicule était rendu
        return {"source": "parc", "noms": [], "prises": []}
    return {"source": "habituel" if v.get("driver") else "", "noms": [v["driver"]] if v.get("driver") else [], "prises": []}


def brancher(o):
    @o.app.get("/api/amendes/qui")
    @o.acces("admin", "equipe")
    def amende_qui():
        j, h = request.args.get("jour", ""), request.args.get("heure", "")
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", j) or h and not re.fullmatch(r"\d\d:\d\d", h):
            raise o.Refus("Indiquez la date de l'infraction.")
        v = o.vehicule(request.args.get("v", ""))
        return jsonify(qui([d.data for d in o.docs("remises")], v.data | {"id": v.id}, j, h))
