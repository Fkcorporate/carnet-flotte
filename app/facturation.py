"""Devis, factures et avoirs de l'éditeur. Tout est éteint tant que le propriétaire n'a pas appuyé sur le bouton."""
import csv
import hashlib
import hmac
import io
import logging
import os
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from flask import abort, g, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from . import abonnement, courriels, monnaie, push, site
from .models import Compteur, Contrat, Coordonnees, Demande, Facture, Formule, Media, Offre, Org, Paiement, Reglement, Site, Super, User, maintenant
from .monnaie import argent

log = logging.getLogger(__name__)
fr = lambda d: d.strftime("%d/%m/%Y") if d else ""
PAYS = {"CI": ("Côte d'Ivoire", 18), "FR": ("France", 20), "AU": ("Autre pays", None)}
AUTO = {"": "Non, je les crée moi-même", "brouillon": "Oui, en brouillon à vérifier", "envoi": "Oui, émises et envoyées seules"}
REGLAGES = {"on": "", "pays": "CI", "tva": None, "mention": "", "ttc": "oui", "delai": 15, "payer": "", "pied": "", "auto": "", "relance": "oui", "client": "oui"}
NOMS = {"devis": "Devis", "facture": "Facture", "avoir": "Avoir"}
VUES = {"": "Tout", "impayees": "À encaisser", "retard": "En retard", "payees": "Payées", "devis": "Devis", "brouillons": "Brouillons"}
MODELE_PIED = {"FR": "En cas de retard de paiement, pénalités au taux de [taux] et indemnité forfaitaire de 40 € pour frais de recouvrement. Pas d'escompte pour paiement anticipé.",
               "CI": "Tout retard de paiement peut entraîner la suspension de l'accès au service."}


def reglages(s):
    x = s.get(Site, "facturation")
    return REGLAGES | (x.data if x else {})


def arrondi(x, devise):
    return Decimal(str(x)).quantize(Decimal(1).scaleb(-monnaie.decimales(devise)), ROUND_HALF_UP)


def totaux(f):
    """Montants de la pièce, arrondis comme la monnaie le permet."""
    L = [(x, arrondi(Decimal(str(x["qte"])) * Decimal(str(x["pu"])), f.devise)) for x in f.lignes]
    t, taux = sum((m for _, m in L), Decimal(0)), Decimal(str(f.tva or 0)) / 100
    ht = arrondi(t / (1 + taux), f.devise) if f.ttc else t
    ttc = t if f.ttc else ht + arrondi(ht * taux, f.devise)
    return {"lignes": [x | {"total": float(m)} for x, m in L], "ht": float(ht), "tva": float(ttc - ht), "ttc": float(ttc)}


def payes(s, ids):
    """Somme encaissée par facture, sans les paiements annulés."""
    d = defaultdict(float)
    if ids:
        for i, m in s.execute(select(Reglement.facture_id, Paiement.montant).join(Paiement, Paiement.id == Reglement.paiement_id).where(Reglement.facture_id.in_(ids), Paiement.annule.is_(False))):
            d[i] += m
    return d


def suivi(f, paye, auj):
    """(libellé, couleur, reste à payer)"""
    if f.statut == "brouillon":
        return "Brouillon", "", 0
    if f.genre == "avoir":
        return "Émis", "", 0
    if f.genre == "devis":
        return {"accepte": ("Accepté", "dispo", 0), "refuse": ("Refusé", "late", 0), "annule": ("Facturé", "dispo", 0)}.get(f.statut) or (("Expiré", "late", 0) if f.echeance and f.echeance < auj else ("En attente", "soon", 0))
    if f.statut == "annule":
        return "Annulée", "", 0
    reste = float(arrondi(max(0, totaux(f)["ttc"] - paye), f.devise))
    if reste <= 0:
        return "Payée", "dispo", 0
    if f.echeance and f.echeance < auj:
        return "En retard", "late", reste
    return ("Payée en partie" if paye else "À payer"), "soon", reste


def en_lettres(n):
    """Nombre entier en toutes lettres."""
    U = "zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize dix-sept dix-huit dix-neuf".split()
    D = ["", "", "vingt", "trente", "quarante", "cinquante", "soixante", "soixante", "quatre-vingt", "quatre-vingt"]

    def cent(n, fin):
        c, r = divmod(n, 100)
        t = [] if not c else ["cent"] if c == 1 else [U[c], "cents" if not r and fin else "cent"]
        if r and r < 20:
            t.append(U[r])
        elif r:
            d, u = divmod(r, 10)
            u += 10 if d in (7, 9) else 0
            t.append(D[d] + ("s" if d == 8 and not u and fin else "") if not u else D[d] + (" et " if u in (1, 11) and d < 8 else "-") + U[u])
        return " ".join(t)
    if not n:
        return U[0]
    out = []
    for p, nom in ((10 ** 9, "milliard"), (10 ** 6, "million"), (1000, "mille"), (1, "")):
        q, n = divmod(n, p)
        if q >= 1000:
            return ""
        if q:
            out.append("mille" if nom == "mille" and q == 1 else (cent(q, nom != "mille") + (f" {nom}" + ("s" if q > 1 and nom != "mille" else "") if nom else "")))
    return " ".join(out)


def somme(m, devise):
    e, c = int(m), round((m - int(m)) * 10 ** monnaie.decimales(devise))
    t = en_lettres(e)
    nom = {"XOF": "francs CFA", "XAF": "francs CFA", "EUR": "euros", "USD": "dollars américains", "GNF": "francs guinéens", "CDF": "francs congolais", "MAD": "dirhams marocains", "TND": "dinars tunisiens", "DZD": "dinars algériens"}[devise]
    de = "d'" if nom[0] == "e" else "de "
    return (t + (f" {de}" if e and e % 10 ** 6 == 0 else " ") + nom + (f" et {en_lettres(c)} {'millimes' if devise == 'TND' else 'centimes'}" if c else "")) if t else ""


def emetteur(s):
    si = site.lire(s)
    return {k: si[k] for k in ("marque", "raison", "adresse", "immat", "email", "tel")}


def emettre(s, f, auj=None):
    """Donne le numéro et fige la pièce. À appeler dans la transaction qui enregistre."""
    auj, r, e = auj or date.today(), reglages(s), emetteur(s)
    manque = [n for k, n in (("raison", "le nom de votre entreprise"), ("adresse", "son adresse"), ("immat", "son immatriculation")) if not e[k]]
    if manque:
        raise ValueError("Il manque " + ", ".join(manque) + ". Remplissez-les dans Page publique, Vente et reçus.")
    if not f.client.get("nom") or not f.client.get("adresse"):
        raise ValueError("Il manque le nom ou l'adresse du client.")
    if totaux(f)["ttc"] <= 0:
        raise ValueError("Le total doit être supérieur à zéro.")
    cle = f"{f.genre}-{auj.year}"
    c = s.get(Compteur, cle, with_for_update=True, populate_existing=True)
    if not c:
        c = Compteur(cle=cle, n=0)
        s.add(c)
        s.flush()
    c.n += 1
    f.numero, f.statut, f.jour, f.echeance = f"{f.genre[0].upper()}-{auj.year}-{c.n:04d}", "emis", auj, auj + timedelta(days=f.delai) if f.genre != "avoir" else None
    f.emetteur = e
    if f.genre != "avoir":
        f.payer, f.pied = r["payer"] if f.genre == "facture" else "", r["pied"]
        if not f.lie:  # une facture issue d'un devis garde les conditions acceptées
            f.tva, f.ttc, f.mention = r["tva"], r["ttc"] == "oui" if r["tva"] else True, "" if r["tva"] else r["mention"]


signe = lambda cle, i: hmac.new(cle.encode() if isinstance(cle, str) else cle, f"piece:{i}".encode(), hashlib.sha256).hexdigest()[:32]


def pdf(f, t, st, paye, logo=None):
    from fpdf import FPDF
    P, ar = os.path.join(os.path.dirname(__file__), "static", "fonts"), argent(f.devise)
    x = lambda s: str(s or "").replace("\u202f", "\u00a0").replace("\t", " ")
    encre, gris, bleu, trait = (16, 23, 25), (79, 93, 97), (12, 59, 70), (213, 220, 222)

    class Doc(FPDF):
        def footer(self):
            self.set_y(-14)
            self.set_font("T", size=8)
            self.set_text_color(*gris)
            e = f.emetteur or {}
            self.cell(150, 5, x(", ".join(z for z in (e.get("raison"), e.get("immat")) if z))[:110])
            self.cell(0, 5, f"{x(f.numero or 'Brouillon')}, page {self.page_no()} sur {{nb}}", align="R")
    d = Doc(format="A4")
    for n, fic in (("T", "texte"), ("G", "gras"), ("H", "titre")):
        d.add_font(n, fname=f"{P}/{fic}.ttf")
    d.set_auto_page_break(True, 20)
    d.set_margins(18, 16)
    d.set_title(f"{NOMS[f.genre]} {f.numero or ''}")
    d.add_page()

    def ecrit(s, police="T", taille=10, couleur=encre, w=0, h=5, **k):
        d.set_font(police, size=taille)
        d.set_text_color(*couleur)
        d.multi_cell(w, h, x(s), new_x="LMARGIN", new_y="NEXT", align=k.pop("align", "L"), **k)
    e, c = f.emetteur or {}, f.client
    d.set_fill_color(*bleu)
    d.rect(0, 0, 210, 5, "F")
    if not logo:
        with open(os.path.join(os.path.dirname(P), "icone-192.png"), "rb") as i:
            logo = i.read()
    if logo:
        d.image(io.BytesIO(logo), 18, 14, 17)
    d.set_xy(18, 14)
    d.set_left_margin(39 if logo else 18)
    d.set_x(39 if logo else 18)
    ecrit(e.get("raison") or e.get("marque") or "", "G", 12, w=75)
    for z in (e.get("adresse"), e.get("immat"), e.get("email"), e.get("tel")):
        z and ecrit(z, taille=9, couleur=gris, w=75, h=4.4)
    bas = d.get_y()
    d.set_left_margin(18)
    d.set_xy(118, 13)
    ecrit(NOMS[f.genre] if f.numero else NOMS[f.genre] + " (brouillon)", "H", 24, bleu, w=74, h=10, align="R")
    for a, b in (("N°", f.numero), ("Date", fr(f.jour)), ("Valable jusqu'au" if f.genre == "devis" else "À payer avant le", fr(f.echeance)), ("N° de facture normalisée", f.externe)):
        if b:
            d.set_x(118)
            ecrit(f"{a} {b}", "G" if a == "N°" else "T", 10, w=74, align="R")
    y = max(bas, d.get_y()) + 9
    d.set_fill_color(233, 238, 239)
    d.set_xy(118, y)
    d.set_left_margin(118)
    d.set_x(118)
    ecrit("Client", taille=9, couleur=gris, w=74)
    d.set_x(118)
    ecrit(c.get("nom"), "G", 11, w=74)
    for z in (c.get("adresse"), c.get("ident"), c.get("email")):
        if z:
            d.set_x(118)
            ecrit(z, taille=9.5, w=74, h=4.7)
    d.set_left_margin(18)
    d.set_y(d.get_y() + 8)
    W = (92, 18, 32, 32)

    def ligne(v, police="T", couleur=encre):
        d.set_font(police, size=10)
        n = d.multi_cell(W[0] - 2, 5, x(v[0]), align="L", dry_run=True, output="LINES")
        h = len(n) * 5 + 5
        if d.get_y() + h > 272:
            d.add_page()
        y0 = d.get_y()
        d.set_text_color(*couleur)
        d.set_xy(18, y0 + 2.5)
        d.multi_cell(W[0] - 2, 5, x(v[0]), align="L")
        a = 18 + W[0]
        for k, z in enumerate(v[1:], 1):
            d.set_xy(a, y0 + 2.5)
            d.cell(W[k], 5, x(z), align="R")
            a += W[k]
        d.set_draw_color(*trait)
        d.line(18, y0 + h, 192, y0 + h)
        d.set_xy(18, y0 + h)
    mode = "" if not f.tva else " TTC" if f.ttc else " HT"
    ligne(("Désignation", "Qté", "Prix" + mode, "Total" + mode), couleur=gris)
    for l in t["lignes"]:
        ligne((l["objet"], f"{l['qte']:g}".replace(".", ","), ar(l["pu"]), ar(l["total"])))
    d.ln(4)
    if d.get_y() > 225:
        d.add_page()

    def total(a, b, fort=False):
        d.set_x(112)
        d.set_font("H" if fort else "T", size=13 if fort else 10)
        d.set_text_color(*(bleu if fort else encre))
        d.cell(40, 8 if fort else 6, x(a))
        d.cell(40, 8 if fort else 6, x(b), align="R", new_x="LMARGIN", new_y="NEXT")
    if f.tva:
        total("Total HT", ar(t["ht"]))
        total(f"TVA {f.tva:g} %".replace(".", ","), ar(t["tva"]))
    total("Total TTC" if f.tva else "Total", ar(t["ttc"]), True)
    if f.genre == "facture" and paye and f.statut == "emis":
        total("Déjà payé", ar(paye))
        total("Reste à payer", ar(st[2]), True)
    d.ln(5)
    if f.mention and not f.tva:
        ecrit(f.mention, taille=9.5, couleur=gris)
    lettres = somme(t["ttc"], f.devise)
    if lettres:
        ecrit({"devis": "Montant du devis : ", "facture": "Arrêtée la présente facture à la somme de ", "avoir": "Arrêté le présent avoir à la somme de "}[f.genre] + lettres + ".", taille=9.5)
    for titre, z in (("", f.note), ("Pour payer", f.payer if st[0] != "Payée" else "")):
        if z:
            d.ln(3)
            titre and ecrit(titre, "G", 10.5)
            ecrit(z, taille=10)
    if st[0] in ("Payée", "Annulée", "Accepté"):
        d.ln(4)
        ecrit(st[0] + (f" par {f.accepte_par}" if f.accepte_par else ""), "H", 15, bleu)
    if f.pied:
        d.ln(4)
        ecrit(f.pied, taille=8.5, couleur=gris, h=4)
    return bytes(d.output())


def envoyer_piece(s, f, base, cle, relance=False):
    """Envoie la pièce en PDF avec son lien."""
    a = f.client.get("email")
    if not a or not courriels.actif():
        return False
    p = payes(s, [f.id])[f.id]
    t, st, m, e = totaux(f), suivi(f, p, date.today()), s.get(Media, "icone-192"), f.emetteur
    qui, ar = e.get("raison") or e.get("marque"), argent(f.devise)
    quoi = {"devis": f"Voici notre devis de {ar(t['ttc'])}, valable jusqu'au {fr(f.echeance)}. Vous pouvez l'accepter avec le lien ci-dessous.",
            "facture": f"Voici votre facture de {ar(t['ttc'])}, à régler avant le {fr(f.echeance)}.", "avoir": f"Voici un avoir de {ar(t['ttc'])}."}[f.genre]
    if relance:
        quoi = f"Sauf erreur de notre part, il reste {ar(st[2])} à régler sur la facture {f.numero}, attendue le {fr(f.echeance)}. Si le paiement est déjà parti, ne tenez pas compte de ce message."
    corps = f"Bonjour{' ' + f.client['contact'] if f.client.get('contact') else ''},\n\n{quoi}" + (f"\n\nPour payer :\n{f.payer}" if f.payer and st[2] else "") + f"\n\nVoir et télécharger : {base}/d/{f.id}-{signe(cle, f.id)}\n\nCordialement,\n{qui}"
    return courriels.envoyer(a, ("Rappel : facture " if relance else NOMS[f.genre] + " ") + f.numero, corps, qui, [(f"{f.numero}.pdf", pdf(f, t, st, p, m.donnees if m else None))])


def preparer(s, x, c, of, r):
    """Brouillon de la prochaine période d'abonnement."""
    mois = 12 if c.periode == "an" else 1
    debut, fin = abonnement.periode_payee(of, mois)
    fo = s.get(Formule, c.formule_id) if c.formule_id else None
    return Facture(genre="facture", org_id=x.id, client=identite(s, x), lignes=[{"objet": f"Abonnement{' ' + fo.nom if fo else ''}, du {fr(debut)} au {fr(fin)}", "qte": 1, "pu": c.prix}],
                   devise=site.lire(s)["devise"], ttc=r["ttc"] == "oui" if r["tva"] else True, tva=r["tva"], mention=r["mention"], delai=r["delai"], mois=mois, par="Automatique")


def identite(s, x):
    """Coordonnées de facturation enregistrées, complétées par le compte de l'administrateur."""
    k = s.get(Coordonnees, x.id)
    a = s.scalar(select(User).where(User.org_id == x.id, User.role == "admin", User.actif).order_by(User.id).limit(1))
    return {"nom": x.nom, "adresse": "", "ident": "", "email": a.email if a else "", "contact": a.nom if a else ""} | (k.data if k else {})


def quotidien(moteur, cle, auj=None):
    """Factures d'abonnement et relances, seulement si la facturation est activée."""
    auj, n = auj or date.today(), 0
    base = (os.getenv("BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/")
    with Session(moteur, expire_on_commit=False) as s:
        r = reglages(s)
        if r["on"] != "oui":
            return 0
        sup = s.scalars(select(User).join(Super, Super.user_id == User.id).where(User.actif)).all()
        if r["auto"]:
            for of, c, x in s.execute(select(Offre, Contrat, Org).join(Contrat, Contrat.org_id == Offre.org_id).join(Org, Org.id == Offre.org_id)
                                      .where(Offre.actif, Offre.jusqua.isnot(None), Offre.jusqua >= auj, Offre.jusqua <= auj + timedelta(days=15), Contrat.periode.in_(("mois", "an")), Contrat.prix > 0)).all():
                k = f"abo|{x.id}|{of.jusqua}"
                if x.id in {u.org_id for u in sup} or s.scalar(select(Facture.id).where(Facture.auto == k)):
                    continue
                L = s.scalars(select(Facture).where(Facture.org_id == x.id, Facture.genre == "facture", Facture.mois > 0, Facture.statut.in_(("brouillon", "emis")))).all()
                p = payes(s, [f.id for f in L])
                if any(f.statut == "brouillon" or suivi(f, p[f.id], auj)[2] > 0 for f in L):
                    continue  # une facture d'abonnement attend déjà
                f = preparer(s, x, c, of, r)
                f.auto = k
                s.add(f)
                try:
                    s.commit()
                except IntegrityError:
                    s.rollback()
                    continue
                n += 1
                etat = "à vérifier dans Facturation"
                if r["auto"] == "envoi" and r["pays"] != "CI":
                    try:
                        emettre(s, f, auj)
                        s.commit()
                        if envoyer_piece(s, f, base, cle):
                            f.envoye = maintenant()
                            s.commit()
                            etat = "envoyée au client"
                        else:
                            etat = "émise, mais pas partie par e-mail"
                    except ValueError as e:
                        s.rollback()
                        etat = f"restée en brouillon. {e}"
                push.envoyer(s, push.abonnes(s, [u.id for u in sup]), f"Facture de {x.nom}", etat.capitalize(), f"/super/factures/{f.id}")
                for u in sup:
                    courriels.envoyer(u.email, f"Facture de {x.nom}", f"La facture d'abonnement de {x.nom} est {etat}.\n\n{base}/super/factures/{f.id}", site.lire(s)["marque"])
        if r["relance"] == "oui" and courriels.actif():
            L = s.scalars(select(Facture).where(Facture.genre == "facture", Facture.statut == "emis", Facture.echeance < auj, Facture.relance < 15, Facture.envoye.isnot(None))).all()
            p = payes(s, [f.id for f in L])
            for f in L:
                j, avant = (auj - f.echeance).days, f.relance
                etape = 15 if j >= 15 else 7 if j >= 7 else 1
                if etape <= avant or j > 60 or suivi(f, p[f.id], auj)[2] <= 0:
                    continue
                f.relance = etape  # noté avant l'envoi : deux passages simultanés n'écrivent pas deux fois
                s.commit()
                if envoyer_piece(s, f, base, cle, True):
                    n += 1
                else:
                    f.relance = avant
                    s.commit()
    return n


def pour_client(s, org_id):
    """Nombre de factures visibles et à payer, pour l'application du client."""
    r = reglages(s)
    if r["on"] != "oui" or r["client"] != "oui":
        return None
    L = s.scalars(select(Facture).where(Facture.org_id == org_id, Facture.statut != "brouillon")).all()
    p = payes(s, [f.id for f in L])
    return {"nb": len(L), "du": sum(suivi(f, p[f.id], date.today())[2] > 0 for f in L)}


def brancher(o):
    app, Refus, C = o.app, o.Refus, o.console
    cle = app.config["SECRET_KEY"]
    lien = lambda f: f"{o.url_base()}/d/{f.id}-{signe(cle, f.id)}"

    def ouverte():
        g.fact = reglages(g.s)
        if g.fact["on"] != "oui":
            abort(404)

    def voir(f):
        p = payes(g.s, [f.id])[f.id]
        return {"f": f, "t": totaux(f), "paye": p, "st": suivi(f, p, date.today()), "ar": argent(f.devise), "nom": NOMS[f.genre], "lettres": somme(totaux(f)["ttc"], f.devise)}

    def en_pdf(f):
        v, m = voir(f), g.s.get(Media, "icone-192")
        try:
            b = pdf(f, v["t"], v["st"], v["paye"], m.donnees if m else None)
        except ImportError:
            raise Refus("Le PDF demande le module fpdf2 : envoyez aussi requirements.txt, puis redéployez.", 503)
        return app.response_class(b, mimetype="application/pdf", headers={"Content-Disposition": f"inline; filename={f.numero or 'brouillon'}.pdf"})

    def une(id, verrou=False):
        return g.s.get(Facture, id, with_for_update=verrou or None) or abort(404)

    # ---------- console
    @app.get("/super/factures")
    @C.reserve("paiements")
    def super_factures():
        r = reglages(g.s)
        if r["on"] != "oui":
            if not g.sup:
                abort(404)
            return C.page("factures", "factures", "Facturation", r=r, on=False)
        vue, auj = request.args.get("vue", ""), date.today()
        a = request.args.get("annee", "")
        a = int(a) if re.fullmatch(r"20\d\d", a) else auj.year
        tout = g.s.scalars(select(Facture).order_by(Facture.id.desc())).all()
        p = payes(g.s, [f.id for f in tout])
        L = [(f, totaux(f), suivi(f, p[f.id], auj)) for f in tout]
        dev = o.site()["devise"]
        ici = [x for x in L if (x[0].jour or x[0].cree.date()).year == a]
        chiffres = {"facture": sum(t["ttc"] for f, t, st in ici if f.genre == "facture" and f.statut == "emis" and f.devise == dev), "du": sum(st[2] for f, _, st in L if f.devise == dev), "retard": sum(st[2] for f, _, st in L if st[0] == "En retard" and f.devise == dev)}
        ok = {"impayees": lambda f, st: st[2] > 0, "retard": lambda f, st: st[0] == "En retard", "payees": lambda f, st: st[0] == "Payée", "devis": lambda f, st: f.genre == "devis", "brouillons": lambda f, st: f.statut == "brouillon"}.get(vue)
        nb = {"impayees": sum(st[2] > 0 for _, _, st in L), "retard": sum(st[0] == "En retard" for _, _, st in L), "brouillons": sum(f.statut == "brouillon" for f, _, _ in L)}
        if "csv" in request.args:
            b, sur = io.StringIO(), lambda x: "'" + x if x[:1] in "=+-@\t\r" else x
            w, n = csv.writer(b, delimiter=";"), lambda x: f"{x:g}" if x == int(x) and x < 1e6 else f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",")
            w.writerow(["Type", "Numéro", "Date", "Échéance", "Client", "Identifiant client", "Total HT", "TVA", "Total TTC", "Payé", "Reste", "Monnaie", "État", "N° de facture normalisée", "Pièce liée"])
            nums = {f.id: f.numero or "" for f in tout}
            for f, t, st in sorted((x for x in ici if x[0].numero), key=lambda x: (x[0].genre, x[0].numero)):
                z = -1 if f.genre == "avoir" else 1
                w.writerow([NOMS[f.genre], f.numero, f.jour, f.echeance or "", sur(f.client["nom"]), sur(f.client.get("ident") or ""), n(z * t["ht"]), n(z * t["tva"]), n(z * t["ttc"]), n(p[f.id]), n(st[2]), f.devise, st[0], sur(f.externe), nums.get(f.lie, "")])
            return app.response_class("\ufeff" + b.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=factures-{a}.csv"})
        return C.page("factures", "factures", "Facturation", r=r, on=True, L=[x for x in (L if vue in ("impayees", "retard", "brouillons") else ici) if not ok or ok(x[0], x[2])], vue=vue, vues=VUES, nb=nb, annee=a, chiffres=chiffres, noms=NOMS, pays=PAYS, autos=AUTO, mail=courriels.actif(),
                      complet=all(emetteur(g.s)[k] for k in ("raison", "adresse", "immat")), modeles=MODELE_PIED, monn=argent)

    @app.post("/super/factures/bouton")
    @C.reserve()
    def super_fact_bouton():
        d = reglages(g.s)
        d["on"] = "" if d["on"] == "oui" else "oui"
        g.s.merge(Site(cle="facturation", data=d))
        C.tracer("Facturation " + ("activée" if d["on"] else "désactivée"))
        g.s.commit()
        return C.retour("/super/factures" + ("#reglages" if d["on"] else ""), "La facturation est activée. Vérifiez les réglages avant la première facture." if d["on"] else "La facturation est désactivée. Vos pièces sont conservées et reviendront si vous la réactivez.")

    @app.post("/super/factures/reglages")
    @C.reserve()
    def super_fact_regler():
        ouverte()
        d, q = dict(g.fact), request.form
        pays = q.get("pays") if q.get("pays") in PAYS else "AU"
        tva = C.nombre("tva", maxi=100) if q.get("assujetti") == "1" else None
        if q.get("assujetti") == "1" and not tva:
            tva = PAYS[pays][1]
            if not tva:
                raise Refus("Indiquez le taux de TVA.")
        auto = q.get("auto") if q.get("auto") in AUTO else ""
        if auto == "envoi" and pays == "CI":
            raise Refus("En Côte d'Ivoire, une facture se certifie d'abord sur la plateforme FNE. Choisissez « en brouillon à vérifier » : vous ajoutez le numéro FNE, puis vous envoyez.")
        pied = q.get("pied", "").replace("\r\n", "\n").strip()[:2000]
        if m := re.search(r"\[[^\]]{1,60}\]", pied):
            raise Refus(f"Il reste un passage à compléter dans les mentions : « {m[0]} ».")
        delai = C.nombre("delai", True, 365)
        d.update(pays=pays, tva=tva, mention=C.texte("mention", 200), ttc="oui" if q.get("ttc") != "" else "", delai=15 if delai is None else delai, payer=q.get("payer", "").replace("\r\n", "\n").strip()[:600], pied=pied, auto=auto,
                 relance="oui" if q.get("relance") == "1" else "", client="oui" if q.get("client") == "1" else "")
        g.s.merge(Site(cle="facturation", data=d))
        C.tracer("Réglages de facturation modifiés")
        g.s.commit()
        return C.retour("/super/factures", "Réglages enregistrés. Ils valent pour les prochaines pièces, pas pour celles déjà émises.")

    @app.get("/super/factures/nouveau")
    @C.reserve("paiements")
    def super_fact_neuf():
        ouverte()
        genre, f, cl = "devis" if request.args.get("genre") == "devis" else "facture", None, {}
        entier = lambda k: int(request.args[k]) if request.args.get(k, "").isdigit() and len(request.args[k]) < 9 else None
        if i := entier("id"):
            f = une(i)
            if f.statut != "brouillon" or f.genre == "avoir":
                raise Refus("Cette pièce est émise : elle ne se modifie plus. Faites un avoir pour la corriger.")
            genre, cl = f.genre, f.client
        elif (i := entier("client")) and (x := g.s.get(Org, i)):
            c, of = g.s.get(Contrat, i), g.s.get(Offre, i)
            f = preparer(g.s, x, c, of or Offre(org_id=i), g.fact) if c and c.prix and c.periode != "essai" else None
            if f:
                f.genre = genre
            cl = identite(g.s, x)
        elif (i := entier("demande")) and (d := g.s.get(Demande, i)):
            cl = {"nom": d.societe, "contact": d.nom, "email": d.email, "adresse": "", "ident": ""}
        orgs = [(x.id, x.nom, identite(g.s, x)) for x in g.s.scalars(select(Org).order_by(Org.nom)) if x.id not in set(g.s.scalars(select(User.org_id).join(Super, Super.user_id == User.id)))]
        return C.page("facture_edit", "factures", ("Modifier" if f and f.id else "Nouveau" if genre == "devis" else "Nouvelle") + " " + genre, f=f, genre=genre, cl=cl, orgs=orgs, choisi=(f.org_id if f else None) or entier("client"), r=g.fact, sym=monnaie.symbole((f.devise if f and f.id else None) or o.site()["devise"]),
                      formules=g.s.scalars(select(Formule).where(Formule.archivee.is_(False)).order_by(Formule.ordre, Formule.id)).all())

    @app.post("/super/factures")
    @C.reserve("paiements")
    def super_fact_garder():
        ouverte()
        q, i = request.form, C.nombre("id", True)
        f = une(i, True) if i else Facture(genre="devis" if q.get("genre") == "devis" else "facture", devise=o.site()["devise"], par=g.u.nom)
        if f.statut not in (None, "brouillon") or f.genre == "avoir":
            raise Refus("Cette pièce est émise : elle ne se modifie plus.", 409)
        x = C.nombre("client", True)
        x = g.s.get(Org, x) or abort(404) if x else None
        cl = {k: C.texte(k, n) for k, n in (("nom", 120), ("adresse", 240), ("ident", 120), ("contact", 120))}
        cl["email"] = o.email_ok(q.get("email")) if q.get("email", "").strip() else ""
        if not cl["nom"]:
            raise Refus("Indiquez le client.")
        L = []

        def nb(t):
            try:
                n = float(re.sub(r"[\s\u202f\u00a0]", "", t).replace(",", "."))
            except ValueError:
                raise Refus("Vérifiez les quantités et les prix.")
            if not 0 <= n <= 1e10:
                raise Refus("Vérifiez les quantités et les prix.")
            return n
        for a, b, c in list(zip(q.getlist("objet"), q.getlist("qte"), q.getlist("pu")))[:60]:
            if a.strip():
                L.append({"objet": " ".join(a.split())[:300], "qte": nb(b or "1"), "pu": nb(c or "0")})
        if not L:
            raise Refus("Ajoutez au moins une ligne.")
        mois, delai = C.nombre("mois", True, 60) or 0, C.nombre("delai", True, 365)
        f.org_id, f.client, f.lignes, f.mois, f.delai, f.note = x.id if x else None, cl, L, mois if x else 0, 15 if delai is None else delai, q.get("note", "").strip()[:1000]
        r, f.statut = g.fact, "brouillon"
        if not f.lie:
            f.tva, f.ttc, f.mention = r["tva"], r["ttc"] == "oui" if r["tva"] else True, r["mention"]
        if x:
            g.s.merge(Coordonnees(org_id=x.id, data=cl))
        g.s.add(f)
        g.s.flush()
        m = "Brouillon enregistré."
        if q.get("acte") == "emettre":
            m = sortir(f)
        g.s.commit()
        return C.retour(f"/super/factures/{f.id}", m)

    def sortir(f):
        try:
            emettre(g.s, f)
        except ValueError as e:
            raise Refus(str(e))
        C.tracer(f"{NOMS[f.genre]} {f.numero} pour {f.client['nom']}, {argent(f.devise)(totaux(f)['ttc'])}")
        return f"{NOMS[f.genre]} {f.numero} {'émise' if f.genre == 'facture' else 'émis'}. " + ("Ajoutez maintenant son numéro FNE, puis envoyez." if f.genre == "facture" and g.fact["pays"] == "CI" else "Vous pouvez l'envoyer au client.")

    @app.get("/super/factures/<int:id>")
    @C.reserve("paiements")
    def super_facture(id):
        ouverte()
        f = une(id)
        L = g.s.scalars(select(Paiement).join(Reglement, Reglement.paiement_id == Paiement.id).where(Reglement.facture_id == id).order_by(Paiement.id)).all()
        return C.page("facture", "factures", f"{NOMS[f.genre]} {f.numero or ''}", **voir(f), reglements=L, lie=g.s.get(Facture, f.lie) if f.lie else None, issues=g.s.scalars(select(Facture).where(Facture.lie == id)).all(), url=lien(f) if f.numero else "", r=g.fact, mail=courriels.actif())

    @app.get("/super/factures/<int:id>.pdf")
    @C.reserve("paiements")
    def super_facture_pdf(id):
        ouverte()
        return en_pdf(une(id))

    @app.post("/super/factures/<int:id>/<acte>")
    @C.reserve("paiements")
    def super_fact_acte(id, acte):
        ouverte()
        f, ici = une(id, True), f"/super/factures/{id}"
        v = voir(f)
        if acte == "emettre" and f.statut == "brouillon":
            m = sortir(f)
        elif acte == "supprimer" and f.statut == "brouillon":
            g.s.delete(f)  # sans numéro : la suite des numéros reste sans trou
            m, ici = "Brouillon supprimé.", "/super/factures"
        elif acte in ("envoyer", "relancer") and f.numero and f.statut != "annule":
            if not f.client.get("email"):
                raise Refus("Ce client n'a pas d'e-mail. Copiez le lien et envoyez-le par WhatsApp.")
            if acte == "relancer" and v["st"][2] <= 0:
                raise Refus("Il n'y a rien à relancer sur cette pièce.")
            if not envoyer_piece(g.s, f, o.url_base(), cle, acte == "relancer"):
                raise Refus("L'e-mail n'est pas parti. Vérifiez l'envoi d'e-mails, ou copiez le lien.", 502)
            f.envoye = maintenant()
            C.tracer(f"{f.numero} {'relancée' if acte == 'relancer' else 'envoyé par e-mail'} : {f.client['email']}")
            m = f"Envoyé à {f.client['email']}."
        elif acte == "externe" and f.numero and f.genre != "devis":
            f.externe = C.texte("externe", 120)
            C.tracer(f"{f.numero} : numéro de facture normalisée « {f.externe} »")
            m = "Numéro enregistré."
        elif acte in ("accepter", "refuser") and f.genre == "devis" and f.statut == "emis":
            f.statut = "accepte" if acte == "accepter" else "refuse"
            C.tracer(f"{f.numero} {'accepté' if acte == 'accepter' else 'refusé'}, noté à la main")
            m = "Devis accepté. Vous pouvez en faire une facture." if acte == "accepter" else "Devis refusé."
        elif acte == "facturer" and f.genre == "devis" and f.statut in ("emis", "accepte"):
            n = Facture(genre="facture", org_id=f.org_id, client=f.client, lignes=f.lignes, devise=f.devise, ttc=f.ttc, tva=f.tva, mention=f.mention, note=f.note, delai=g.fact["delai"], mois=f.mois, lie=f.id, statut="brouillon", par=g.u.nom)
            f.statut = "annule"  # affiché « Facturé »
            g.s.add(n)
            g.s.flush()
            m, ici = f"Facture préparée à partir du devis {f.numero}. Vérifiez-la, puis émettez-la.", f"/super/factures/{n.id}"
        elif acte == "avoir" and f.genre == "facture" and f.statut == "emis":
            if v["paye"]:
                raise Refus("Cette facture a reçu un paiement. Si vous le remboursez, annulez d'abord ce paiement, puis faites l'avoir.")
            n = Facture(genre="avoir", org_id=f.org_id, client=f.client, lignes=f.lignes, devise=f.devise, ttc=f.ttc, tva=f.tva, mention=f.mention, note=f"Annule la facture {f.numero} du {fr(f.jour)}.", delai=0, lie=f.id, statut="brouillon", par=g.u.nom)
            g.s.add(n)
            g.s.flush()
            m = sortir(n).split(". ")[0] + f". La facture {f.numero} est annulée."
            f.statut, ici = "annule", f"/super/factures/{n.id}"
        elif acte == "payer" and f.genre == "facture" and f.statut == "emis":
            m = encaisser(f, v)
        else:
            raise Refus("Cette action n'est pas possible sur cette pièce.", 409)
        g.s.commit()
        return C.retour(ici, m)

    def encaisser(f, v):
        mt, quand, moyen = C.nombre("montant"), C.jour("jour") or date.today(), request.form.get("moyen")
        if not mt or mt > v["st"][2] + 10 ** -monnaie.decimales(f.devise) / 2:
            raise Refus(f"Le montant doit être compris entre 0 et {v['ar'](v['st'][2])}, le reste à payer.")
        if quand > date.today() + timedelta(days=1) or moyen not in C.moyens:
            raise Refus("Vérifiez la date et le moyen de paiement.")
        x = g.s.get(Org, f.org_id) if f.org_id else None
        p = Paiement(org_id=f.org_id, client=f.client["nom"], montant=mt, devise=f.devise, jour=quand, moyen=moyen, reference=C.texte("reference", 80), par=g.u.nom, objet=f"Facture {f.numero}")
        solde, m = v["st"][2] - mt < 10 ** -monnaie.decimales(f.devise) / 2, "Paiement enregistré."
        deja = g.s.scalar(select(Paiement.id).join(Reglement, Reglement.paiement_id == Paiement.id).where(Reglement.facture_id == f.id, Paiement.annule.is_(False), Paiement.fin.isnot(None)))
        if solde and x and f.mois and not deja:
            of, c = abonnement.ligne_offre(g.s, x.id), g.s.get(Contrat, x.id)
            p.avant = of.jusqua
            p.debut, p.fin = abonnement.periode_payee(of, f.mois)
            of.jusqua, of.actif = p.fin, True
            if c and c.periode == "essai":
                c.periode, c.prix = "an" if f.mois >= 12 else "mois", round(v["t"]["ttc"] / f.mois * (12 if f.mois >= 12 else 1), 2)
            C.noter(x.id, f"Abonnement payé jusqu'au {fr(p.fin)}")
            m += f" Accès ouvert jusqu'au {fr(p.fin)}."
        g.s.add(p)
        g.s.flush()
        g.s.add(Reglement(paiement_id=p.id, facture_id=f.id))
        C.tracer(f"{f.client['nom']} : paiement n° {p.id} de {mt:g} {f.devise} sur {f.numero}")
        return m + (" La facture est soldée." if solde else f" Il reste {v['ar'](v['st'][2] - mt)}.")

    # ---------- lien envoyé au client
    def par_lien(jeton):
        m = re.fullmatch(r"(\d{1,9})-([0-9a-f]{32})", jeton)
        if not m or reglages(g.s)["on"] != "oui" or not hmac.compare_digest(m[2], signe(cle, int(m[1]))):
            abort(404)
        f = une(int(m[1]))
        return f if f.numero else abort(404)

    @app.get("/d/<jeton>")
    def piece(jeton):
        f = par_lien(jeton)
        return render_template("piece.html", **voir(f), fr=fr, pdf=f"/d/{jeton}/pdf", accepter=f"/d/{jeton}/accepter", retour="/factures" if g.u and g.u.org_id == f.org_id and g.u.role == "admin" else "")

    @app.get("/d/<jeton>/pdf")
    def piece_pdf(jeton):
        return en_pdf(par_lien(jeton))

    @app.post("/d/<jeton>/accepter")
    def piece_accepter(jeton):
        o.freiner(f"devis:{request.remote_addr}", 10, 60)
        f = par_lien(jeton)
        f = une(f.id, True)
        nom = " ".join(request.form.get("nom", "").split())[:120]
        if f.genre != "devis" or f.statut != "emis" or f.echeance < date.today():
            raise Refus("Ce devis ne peut plus être accepté. Demandez-en un nouveau.", 409)
        if not nom:
            raise Refus("Écrivez votre nom pour accepter le devis.")
        f.statut, f.accepte_par = "accepte", f"{nom}, le {fr(date.today())}"
        g.s.commit()
        o.alerter_console("paiements", f"Devis {f.numero} accepté", f"{f.client['nom']} : {nom} a accepté le devis de {argent(f.devise)(totaux(f)['ttc'])}.", f"/super/factures/{f.id}")
        return redirect(f"/d/{jeton}")

    # ---------- espace du client
    @app.get("/factures")
    def mes_factures():
        if not g.u:
            return redirect(url_for("connexion"))
        r = reglages(g.s)
        if g.u.role != "admin" or r["on"] != "oui" or r["client"] != "oui":
            abort(404)
        L = g.s.scalars(select(Facture).where(Facture.org_id == g.u.org_id, Facture.statut != "brouillon").order_by(Facture.id.desc())).all()
        p = payes(g.s, [f.id for f in L])
        return render_template("factures.html", L=[(f, totaux(f), suivi(f, p[f.id], date.today()), f"/d/{f.id}-{signe(cle, f.id)}") for f in L], noms=NOMS, fr=fr, argent=argent)
