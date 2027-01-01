"""Remplit une entreprise neuve de données fictives, pour montrer l'outil et un audit."""
import random
import secrets
from datetime import date, datetime, timedelta, timezone
from .models import Doc, EtatGps, Fichier
from .schemas import SCHEMAS, nettoyer

PARC = [("Hilux 01", "Toyota", "Hilux", "Utilitaire", "Diesel", 80, 14500000), ("Hilux 02", "Toyota", "Hilux", "Utilitaire", "Diesel", 80, 13800000), ("Corolla 01", "Toyota", "Corolla", "Voiture", "Essence", 50, 9200000),
        ("Duster 01", "Dacia", "Duster", "Voiture", "Diesel", 50, 8700000), ("Duster 02", "Dacia", "Duster", "Voiture", "Diesel", 50, 8100000), ("L200 01", "Mitsubishi", "L200", "Utilitaire", "Diesel", 75, 12500000),
        ("Hiace 01", "Toyota", "Hiace", "Utilitaire", "Diesel", 70, 15200000), ("Accent 01", "Hyundai", "Accent", "Voiture", "Essence", 45, 5600000), ("Camion 01", "Isuzu", "NPR", "Camion", "Diesel", 100, 24000000), ("Moto 01", "Yamaha", "Crux", "Moto", "Essence", 11, 750000)]
QUI = ["Awa K.", "Moussa T.", "Yao B.", "Mariam S.", "Serge D."]


def specimen(titre, lignes, teinte, verso=False):
    """Image de démonstration, sans imiter un document officiel."""
    import io
    import os
    from PIL import Image, ImageDraw, ImageFont
    P = os.path.join(os.path.dirname(__file__), "static", "fonts")
    f = lambda n, t: ImageFont.truetype(f"{P}/{n}.ttf", t)
    i = Image.new("RGB", (900, 1200), "#fffdf8")
    d = ImageDraw.Draw(i)
    d.rectangle((0, 0, 900, 150), fill=teinte)
    d.text((50, 34), titre, font=f("titre", 50), fill="white")
    d.text((50, 98), "Exemple fictif, sans valeur" + (", verso" if verso else ""), font=f("texte", 28), fill="white")
    for k, (a, b) in enumerate(lignes):
        y = 210 + k * 112
        d.text((50, y), a, font=f("texte", 26), fill="#5a666a")
        d.text((50, y + 32), str(b), font=f("gras", 40), fill="#101719")
        d.line((50, y + 92, 850, y + 92), fill="#d5dcde", width=2)
    m = Image.new("L", (1000, 170), 0)
    ImageDraw.Draw(m).text((500, 85), "EXEMPLE", font=f("titre", 150), fill=40, anchor="mm")
    m = m.rotate(35, expand=True)
    i.paste(Image.new("RGB", m.size, teinte), ((900 - m.width) // 2, 640 - m.height // 2 + 150), m)
    s = io.BytesIO()
    i.save(s, "JPEG", quality=80)
    return s.getvalue()


def technique(k, ty, auj, km):
    """Fiche technique fictive, avec un pneu usé et un pneu ancien pour montrer les alertes."""
    dim = {"Camion": "7.50 R16", "Moto": "2.75-17", "Voiture": "205/65 R16"}.get(ty, "265/65 R17")
    roues = ["Avant", "Arrière"] if ty == "Moto" else ["Avant gauche", "Avant droit", *(["Arrière gauche extérieur", "Arrière gauche intérieur", "Arrière droit intérieur", "Arrière droit extérieur"] if ty == "Camion" else ["Arrière gauche", "Arrière droit"]), "Roue de secours"]
    P = [{"id": f"p{i}", "pos": pos, "type": "Renforcé, charge lourde (C)" if ty == "Camion" else "Tout-terrain (AT)" if ty == "Utilitaire" else "Route", "marque": ["Michelin", "Bridgestone", "Continental"][k % 3], "dim": dim, "numero": f"FICTIF-{k + 1:02d}{i + 1}",
          "dot": f"{8 + i:02d}{(auj.year - (8 if (k, i) == (0, 4) else 2)) % 100:02d}", "pose": (auj - timedelta(days=150)).isoformat(), "kmPose": max(0, km - 11000), "prof": 1.4 if (k, i) == (0, 1) else 6} for i, pos in enumerate(roues)]
    return {"pneus": P, "pneuAv": dim, "pneuAr": dim, "pneuType": P[0]["type"], "pressAv": 2.3, "pressAr": 2.6, "moteur": f"FICTIF-M{k:04d}", "boite": "Manuelle", "cv": 9 + k % 4, "places": 2 if ty == "Moto" else 5, "assureur": "Assurance Exemple", "police": f"FICTIF-{k:04d}", "cles": 2, "huile": "15W40" if ty == "Camion" else "5W30"}


def remplir(s, org_id, par, cur="XOF"):
    r, auj, n = random.Random(7), date.today(), [0]
    J = lambda k: (auj - timedelta(days=k)).isoformat()
    prix = {"XOF": 1, "XAF": 1, "EUR": 1 / 655.957, "USD": 1 / 600, "GNF": 14.5, "CDF": 4.3, "MAD": 1 / 61, "TND": 1 / 195, "DZD": 1 / 4.5}[cur]  # ordres de grandeur, pour des données fictives
    F = lambda x: round(x * prix, 2 if prix < .1 else None)

    def add(coll, d, plus=None):
        n[0] += 1
        i = f"demo{n[0]}"
        s.add(Doc(org_id=org_id, coll=coll, id=i, data=nettoyer(SCHEMAS[coll], d) | (plus or {}), version=1, par=par))
        return i
    ids, releves = [], []
    for k, (nom, ma, mo, ty, en, res, val) in enumerate(PARC):
        km0, pas = r.randrange(20000, 90000), {7: 90, 9: 330}.get(k) or r.randrange(500, 620)
        km, plein = km0, []
        for sem in range(24):
            km += pas + r.randrange(-20, 20) if k != 7 else pas
            plein.append((168 - sem * 7, km))
        T = [{"id": "as", "kind": "doc", "name": "Assurance", "due": J(23) if k == 3 else J(-40 - 11 * k), "months": 12}, {"id": "vt", "kind": "doc", "name": "Visite technique", "due": J(9) if k in (1, 8) else J(-60 - 7 * k), "months": 12},
             {"id": "vi", "kind": "rev", "name": "Vidange et filtre à huile", "km": 5000, "months": 12, "lastKm": km - (6900 if k in (0, 5) else 1500 + 200 * k), "lastDate": J(70)}]
        v = add("vehicles", {"name": nom, "marque": ma, "model": mo, "type": ty, "fuel": en, "tank": res, "value": F(val), "plate": f"{1200 + k * 37} XX 01", "vin": f"FICTIF{k:011d}", "parking": ["Parking du siège", "Parking annexe"][k % 2], "color": ["#f2f4f4", "#c3cbce", "#20262a", "#b3262e"][k % 4], "km": km, "kmDate": J(7),
                             "tasks": T, "patente": f"P-{k:03d}", "patenteAn": auj.year, "driver": QUI[k % 5], **technique(k, ty, auj, km)})
        ids.append((v, km))
        releve = lambda jj, plein=plein: next(x for j, x in reversed(plein) if j >= jj)
        releves.append(releve)
        for q, (j, x) in enumerate(plein):
            conso = {"Camion": 15, "Moto": 2.6, "Utilitaire": 7.8}.get(ty, 7.2)
            l = round((pas * conso / 100) * r.uniform(.95, 1.05), 1)
            if (k, q) in ((0, 15), (5, 18), (6, 20)):
                l = round(l * 1.32, 1)
            if (k, q) in ((2, 17), (4, 21)):
                l = res + 14
            add("entries", {"v": v, "date": J(j), "cat": "Carburant", "label": "Plein", "qty": l, "km": x, "cost": F(l * (875 if en == "Essence" else 715)), "garage": "" if (k + q) % 9 == 0 else "Station du Plateau"})
        for h in range(3 if k == 5 else 1):
            add("entries", {"v": v, "date": J(30 + 40 * h), "cat": "Réparation", "label": ["Alternateur", "Pompe à eau", "Embrayage"][h], "cost": F(145000 + 60000 * h), "garage": "" if k == 5 and h else "Garage Central", "pieces": ["Alternateur", "Pompe à eau", "Kit embrayage"][h]})
        if k == 6:
            for _ in range(2):
                add("entries", {"v": v, "date": J(44), "cat": "Pneus", "label": "Remplacement de pneus", "rp": "Pneu", "rpos": "Arrière gauche, arrière droit", "rnb": 2, "rref": "195/75 R16", "km": releve(44), "cost": F(118000), "garage": "Pneus Express"})
        prec = km - 1400
        for h in range(3):
            d = {"v": v, "who": QUI[(k + h) % 5], "energie": 75, "sign": "demo", "equip": [{"name": "Extincteur", "etat": "Manquant" if k == 2 and h == 2 else "Présent"}, {"name": "Triangle", "etat": "Présent"}]}
            dep = prec + (260 if (k, h) in ((0, 2), (4, 1)) else 3)
            for sens, x, jj, hh in (("depart", dep, 60 - 18 * h, 8), ("retour", dep + 380, 58 - 18 * h, 18)):
                add("remises", d | {"sens": sens, "km": x}, {"quand": datetime.combine(auj - timedelta(days=jj), datetime.min.time().replace(hour=hh)).isoformat(), "agent": "Démonstration", "depart": "", "reserve": "", "sign": ""})
            prec = dep + 380
        add("affectations", {"v": v, "lieu": ["Siège", "Direction régionale Nord", "Direction régionale Ouest"][k % 3], "who": QUI[k % 5], "date": J(200)})
        add("equipements", {"v": v, "name": "Extincteur", "qty": 1, "expire": J(35) if k == 8 else J(-200)})
    for k, (jj, p) in {1: (150, "Avant gauche, avant droit"), 0: (160, "Arrière gauche, arrière droit")}.items():
        v, km = ids[k]
        for h in (0, 1):
            add("entries", {"v": v, "date": J(jj - 140 * h), "cat": "Pneus", "label": "Remplacement de pneus", "rp": "Pneu", "rpos": p, "rnb": 2, "rref": "265/65 R17", "km": releves[k](jj - 140 * h), "cost": F(190000), "garage": "Pneus Express"})
    add("sejours", {"v": ids[5][0], "garage": "Garage Central", "motif": "Voyant moteur, diagnostic", "debut": J(2), "prevu": J(-2)})
    add("sejours", {"v": ids[0][0], "garage": "Garage Central", "motif": "Alternateur", "debut": J(33), "fin": J(30)})
    v, km = ids[3]
    add("remises", {"v": v, "sens": "depart", "who": QUI[3], "km": km, "energie": 100, "mission": "Mission à Bouaké", "prevu": J(-1), "sign": "demo", "equip": []}, {"quand": datetime.combine(auj - timedelta(days=1), datetime.min.time().replace(hour=7)).isoformat(), "agent": "Démonstration", "depart": "", "reserve": "", "sign": ""})
    c = add("campagnes", {"name": "Inventaire annuel", "done": J(12)}, {"attendus": [i for i, _ in ids], "debut": J(14) + "T08:00"})
    for k, (v, _) in enumerate(ids):
        if k not in (7, 9):
            add("scans", {"c": c, "v": v, "etat": "ok", "lieu": "Siège"}, {"quand": J(13) + "T09:00", "agent": "Démonstration"})
    add("issues", {"v": ids[5][0], "what": "Voyant moteur allumé", "sev": "À réparer vite", "date": J(3), "who": QUI[0]})
    # amendes : une en retard, une à payer, une contestée, une payée puis remboursée
    for k, jj, hh, motif, lieu, mt, x in ((0, 23, "14:20", "Excès de vitesse", "Autoroute du Nord", 100000, {"recue": J(12), "limite": J(4)}), (1, 41, "09:05", "Feu rouge non respecté", "Carrefour de la Vie", 50000, {"recue": J(3), "limite": J(-5)}),
                                           (2, 23, "11:40", "Excès de vitesse", "Boulevard de Marseille", 100000, {"recue": J(6), "statut": "Contestée", "note": "La photo ne montre pas notre plaque."}),
                                           (0, 59, "17:10", "Ceinture non attachée", "Plateau", 20000, {"recue": J(50), "limite": J(42), "statut": "Payée", "payeLe": J(45), "payePar": "Entreprise", "rembourse": F(20000)})):
        add("amendes", {"v": ids[k][0], "jour": J(jj), "heure": hh, "motif": motif, "lieu": lieu, "montant": F(mt), "numero": f"FICTIF-{k}{jj}", "who": QUI[(k + {23: 2, 41: 1, 59: 0}[jj]) % 5], "charge": "Conducteur", "statut": "À payer", **x})
    # quelques documents rangés, dont un expiré et un bientôt à renouveler
    def ranger(v, cat, b, d, verso=None):
        fic = []
        for c in (b, verso):
            if c:
                fic.append(secrets.token_hex(16))
                s.add(Fichier(id=fic[-1], org_id=org_id, v=v, nom="exemple.jpg", mime="image/jpeg", taille=len(c), par=par, donnees=c))
        add("papiers", {"v": v, "name": cat, "cat": cat, "file": fic[0], "file2": fic[1] if verso else "", **d})
    for k in range(4):
        v, (nom, ma, mo, *_) = ids[k][0], PARC[k]
        no, fin, vis = f"FICTIF-{k + 1:04d}", J([-210, -12, 9, -95][k]), J([-300, -150, -80, -22][k])
        jj = lambda x: f"{x[8:]}/{x[5:7]}/{x[:4]}"
        ranger(v, "Carte grise", specimen("Carte grise", [("Véhicule", f"{ma} {mo}"), ("Numéro", no), ("Titulaire", "Société Exemple"), ("Usage", "Service")], "#46545c"), {"numero": no, "date": J(700)},
               specimen("Carte grise", [("Observations", "Aucune"), ("Places assises", "5")], "#46545c", True))
        ranger(v, "Assurance", specimen("Assurance", [("Véhicule", nom), ("Compagnie", "Assurance Exemple"), ("Police", no), ("Valable jusqu'au", jj(fin))], "#0b5566"), {"numero": no, "expire": fin, "date": J(150)})
        if k != 3:
            ranger(v, "Visite technique", specimen("Visite technique", [("Véhicule", nom), ("Résultat", "Favorable"), ("Valable jusqu'au", jj(vis))], "#1f6148"), {"numero": no, "expire": vis, "date": J(100)})
    # pour la vue du patron : deux véhicules oubliés, un autre garé la nuit hors des parkings
    for nom, ma, mo, val, achat, usage, lieu in (("Fortuner 01", "Toyota", "Fortuner", 27500000, 118, None, "Parking annexe"), ("Prado 01", "Toyota", "Prado", 34000000, 400, 63, "Parking du siège")):
        v = add("vehicles", {"name": nom, "marque": ma, "model": mo, "type": "Voiture", "fuel": "Diesel", "tank": 87, "value": F(val), "plate": f"{1700 + achat} XX 01", "parking": lieu, "color": "#20262a" if usage else "#f2f4f4", "km": 18400 if usage else 35, "kmDate": J(usage or achat), "buyDate": J(achat), "buyPrice": F(val),
                             "tasks": [{"id": "as", "kind": "doc", "name": "Assurance", "due": J(-120), "months": 12}]})
        for sens, jj, x in (("depart", usage + 2, 18100), ("retour", usage, 18400)) if usage else ():
            add("remises", {"v": v, "sens": sens, "who": QUI[1], "km": x, "energie": 50, "sign": "demo", "equip": []}, {"quand": J(jj) + "T09:00:00", "agent": "Démonstration", "depart": "", "reserve": "", "sign": ""})
    add("lieux", {"name": "Parking du siège", "genre": "Parking", "lat": 5.3237, "lon": -4.0166, "rayon": 150})
    add("lieux", {"name": "Parking annexe", "genre": "Parking", "lat": 5.2997, "lon": -3.9850, "rayon": 150})
    hier = datetime.combine(auj - timedelta(days=1), datetime.min.time().replace(hour=19, minute=12)).astimezone(timezone.utc).replace(tzinfo=None)
    s.add(EtatGps(org_id=org_id, v=ids[4][0], marche=False, contact=False, depuis=hier, bouge=hier, lat=5.3599, lon=-3.9861, lieu="", genre=""))
