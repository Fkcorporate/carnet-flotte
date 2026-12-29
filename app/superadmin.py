"""Console : clients, formules, paiements, demandes, équipe et page publique. Jamais le contenu des dossiers clients."""
import csv
import io
import os
import re
import threading
import time
from datetime import date, timedelta
from functools import wraps
from types import SimpleNamespace
from flask import abort, g, redirect, render_template, request, session, url_for
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from . import abonnement, courriels, demo, monnaie, offre, push, securite, site
from .journal import noter
from .models import (Abonnement, ActionConsole, Agent, Boitier, Code, Contrat, Coordonnees, Demande, Doc, Double, Envoi, EtatGps, Evenement, Facture, Fichier, Formule, Journal, Lien, Media, Offre, Org,
                     Paiement, Position, Rappel, Reglage, Site, Super, User, Vu, maintenant)
from .rapport import argent

QUI = "Super admin"
# chaque profil n'ouvre que ce qui est écrit ici ; le propriétaire a tout
PROFILS = {
    "gerant": ("Gérant", "Tout, sauf l'équipe, la sécurité et les suppressions", {"clients", "creer", "offre", "lien", "demandes", "paiements", "formules", "site", "journal"}),
    "commercial": ("Commercial", "Demandes, création de clients et choix de la formule", {"clients", "creer", "offre", "demandes"}),
    "comptable": ("Comptable", "Paiements et reçus, clients en lecture", {"clients", "paiements"}),
    "support": ("Support", "Clients en lecture, envoi d'un nouveau lien d'accès", {"clients", "lien"}),
    "editeur": ("Éditeur du site", "Textes, contacts et icône de la page publique", {"site"}),
}
TOUT = set().union(*(p[2] for p in PROFILS.values())) | {"equipe"}
ONGLETS = (("", "Vue d'ensemble", None), ("clients", "Clients", "clients"), ("demandes", "Demandes", "demandes"), ("factures", "Facturation", "paiements"), ("paiements", "Paiements", "paiements"), ("formules", "Formules", "formules"),
           ("site", "Page publique", "site"), ("equipe", "Équipe", "equipe"), ("journal", "Journal", "journal"))
STATUTS = {"nouvelle": "Nouvelle", "contactee": "Contactée", "essai": "En essai", "gagnee": "Gagnée", "perdue": "Perdue"}
MOYENS = ("Mobile Money", "Virement", "Espèces", "Carte", "Chèque", "Autre")
fr = lambda d: d.strftime("%d/%m/%Y") if d else ""


def droits(s, u):
    if s.get(Super, u.id):
        return TOUT
    a = s.get(Agent, u.id)
    return PROFILS[a.profil][2] if a and a.profil in PROFILS else set()


def brancher(o):
    app, Refus = o.app, o.Refus

    def reserve(*besoin):
        """Sans précision, le propriétaire seul. Les autres ne savent même pas que la page existe."""
        def deco(f):
            @wraps(f)
            def w(*a, **k):
                if not g.u:
                    session["suite"] = "/super"
                    return redirect(url_for("connexion"))
                g.droits = droits(g.s, g.u)
                if not g.droits or not (g.sup or besoin and (besoin[0] == "*" or g.droits & set(besoin))):
                    abort(404)
                if o.prod and securite.ouverte(g.s) and session.get("double", 0) < time.time() - 12 * 3600:
                    if not securite.actif(g.s, g.u):
                        return redirect(url_for("securite", console=1))
                    session.clear()  # code du téléphone redemandé après 12 heures
                    session["suite"] = "/super"
                    return redirect(url_for("connexion"))
                return f(*a, **k)
            return w
        return deco

    def factures_on():
        x = g.s.get(Site, "facturation")
        return bool(x and x.data.get("on") == "oui")

    def page(modele, onglet, titre, **k):
        nouv = g.s.scalar(select(func.count()).select_from(Demande).where(Demande.statut == "nouvelle")) if "demandes" in g.droits else 0
        return render_template(f"console/{modele}.html", onglet=onglet, titre=titre, nouv=nouv, onglets=[x for x in ONGLETS if (x[2] is None or x[2] in g.droits) and (x[0] != "factures" or g.sup or factures_on())], fact=factures_on(), peut=lambda d: d in g.droits, fr=fr, modules=offre.MODULES,
                               argent=argent(o.site()["devise"]), statuts=STATUTS, moyens=MOYENS, auj=date.today(), message=session.pop("message", None), lien=session.pop("lien", None), **k)

    def retour(ou, message=None, lien=None):
        session.update({k: x for k, x in (("message", message), ("lien", lien)) if x})
        return redirect(ou)

    def tracer(quoi):
        g.s.add(ActionConsole(qui=g.u.nom, quoi=quoi[:400]))

    def alerter_console(droit, titre, texte, url):
        """Prévient le propriétaire et les membres de l'équipe concernés, sans faire attendre le visiteur."""
        si, base = o.site(), o.url_base()

        def envoi():
            with Session(o.db) as s:
                profils = [p for p, x in PROFILS.items() if droit in x[2]]
                l = s.scalars(select(User).where(User.actif, or_(User.id.in_(select(Super.user_id)), User.id.in_(select(Agent.user_id).where(Agent.profil.in_(profils)))))).all()
                for u in l:
                    courriels.envoyer(u.email, titre, f"{texte}\n\n{base}{url}", si["marque"])
                push.envoyer(s, push.abonnes(s, [u.id for u in l]), titre, " ".join(texte.split())[:200], url)
        threading.Thread(target=envoi, daemon=True).start()
    o.alerter_console = alerter_console

    def org_ou_404(id):
        return g.s.get(Org, id) or abort(404)

    def pas_la_mienne(id):
        if id == g.u.org_id and not g.sup:
            raise Refus("L'espace du propriétaire ne se modifie pas ici.", 403)

    def nombre(k, ent=False, maxi=1e10):
        t = re.sub(r"[\s\u202f\u00a0]", "", request.form.get(k, "")).replace(",", ".")
        if not t:
            return None
        try:
            n = int(t) if ent else float(t)
        except ValueError:
            raise Refus("Nombre invalide.")
        if not 0 <= n <= maxi:
            raise Refus("Nombre invalide.")
        return n

    def jour(k):
        try:
            return date.fromisoformat(request.form[k]) if request.form.get(k) else None
        except ValueError:
            raise Refus("Date invalide.")

    texte = lambda k, n=120: " ".join(request.form.get(k, "").split())[:n]
    o.console = SimpleNamespace(reserve=reserve, page=page, retour=retour, tracer=tracer, nombre=nombre, jour=jour, texte=texte, moyens=MOYENS, noter=lambda org_id, r: noter(g.s, org_id, QUI, "Modification", "offre", resume=r))

    def fiches(ids=None):
        cond = lambda t: (t.org_id.in_(ids),) if ids else ()
        compte = lambda t, *c: dict(g.s.execute(select(t.org_id, func.count()).where(*c, *cond(t)).group_by(t.org_id)).all())
        mois = maintenant().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        v, u, w = compte(Doc, Doc.coll == "vehicles"), compte(User, User.actif, User.role != "console"), compte(Envoi, Envoi.quand >= mois)
        f = dict(g.s.execute(select(Fichier.org_id, func.sum(Fichier.taille)).where(*cond(Fichier)).group_by(Fichier.org_id)).all())
        d = dict(g.s.execute(select(Journal.org_id, func.max(Journal.quand)).where(*cond(Journal)).group_by(Journal.org_id)).all())
        ct, fo = {c.org_id: c for c in g.s.scalars(select(Contrat))}, {x.id: x for x in g.s.scalars(select(Formule))}
        miens = set(g.s.scalars(select(User.org_id).join(Super, Super.user_id == User.id)))
        out = []
        for x in g.s.scalars(select(Org).where(*([Org.id.in_(ids)] if ids else [])).order_by(func.lower(Org.nom))):
            of, c = offre.lire(g.s, x.id), ct.get(x.id)
            n = (of.jusqua - date.today()).days if of.jusqua else None
            etat = "Suspendu" if not of.actif else "Expiré" if n is not None and n < 0 else "Essai" if c and c.periode == "essai" else "Actif"
            out.append({"id": x.id, "nom": x.nom, "cree": x.cree, "offre": of, "ouverte": offre.ouverte(of), "moi": x.id in miens, "etat": etat, "reste": n, "contrat": c, "formule": fo.get(c.formule_id) if c else None,
                        "mensuel": (c.prix or 0) / (12 if c.periode == "an" else 1) if c and c.periode != "essai" else 0, "vehicules": v.get(x.id, 0), "comptes": u.get(x.id, 0),
                        "wa": w.get(x.id, 0), "ia": x.ia_nb if x.ia_mois == date.today().isoformat()[:7] else 0, "mo": round((f.get(x.id) or 0) / 1048576), "vu": d.get(x.id)})
        return out

    toutes_formules = lambda: g.s.scalars(select(Formule).where(Formule.archivee.is_(False)).order_by(Formule.ordre, Formule.id)).all()

    # ---------- vue d'ensemble
    @app.get("/super")
    @reserve("*")
    def super_accueil():
        l = [x for x in fiches() if not x["moi"]] if "clients" in g.droits else []
        debut = date.today().replace(day=1)
        recu = g.s.scalar(select(func.coalesce(func.sum(Paiement.montant), 0)).where(Paiement.annule.is_(False), Paiement.jour >= debut, Paiement.devise == o.site()["devise"])) if "paiements" in g.droits else None
        si, base = o.site(), bool(os.getenv("DATABASE_URL", "").startswith("postgres"))
        pret = [("Base de données permanente", base, "Ajoutez DATABASE_URL sur Render, sinon les données disparaissent."), ("E-mails configurés", courriels.actif(), "Ajoutez EMAIL_FROM et BREVO_API_KEY sur Render."),
                ("Nom et contact de l'outil", si["marque"] != site.DEFAUT["marque"] and bool(si["email"]), "/super/site"), ("Une formule publiée", bool(o.formules_publiques()), "/super/formules"),
                ("Icône à votre image", bool(g.s.get(Media, "icone-192")), "/super/site#icone"), ("Pages légales remplies", all(si[k] for k in ("mentions", "confidentialite", "cgv")), "/super/site#legal")] if g.sup else []
        return page("accueil", "", "Vue d'ensemble", l=l, recu=recu, actifs=sum(x["etat"] == "Actif" for x in l), essais=sum(x["etat"] == "Essai" for x in l), revenu=sum(x["mensuel"] for x in l if x["ouverte"]),
                    suivre=sorted((x for x in l if x["reste"] is not None and -30 <= x["reste"] <= 15 and x["offre"].actif), key=lambda x: x["reste"]), pret=pret, double=securite.ouverte(g.s),
                    demandes=g.s.scalars(select(Demande).where(Demande.statut == "nouvelle").order_by(Demande.id.desc()).limit(5)).all() if "demandes" in g.droits else [])

    @app.post("/super/double")
    @reserve()
    def super_double():
        oui = request.form.get("etat") == "oui"
        g.s.merge(Reglage(cle="double", valeur="oui" if oui else ""))
        tracer("Double vérification " + ("activée" if oui else "désactivée"))
        noter(g.s, g.u.org_id, QUI, "Modification", "acces", resume="Double vérification " + ("activée" if oui else "désactivée") + " pour toute la plateforme")
        g.s.commit()
        return retour("/super", "Double vérification activée. Chacun peut la mettre en place dans Aide > Sécurité, et elle est exigée pour ouvrir cette console." if oui else "Double vérification désactivée. Le mot de passe suffit pour entrer.")

    # ---------- clients
    @app.get("/super/clients")
    @reserve("clients")
    def super_clients():
        q, e, l = request.args.get("q", "").strip().lower()[:80], request.args.get("etat", ""), fiches()
        n = {k: sum(x["etat"] == k for x in l) for k in ("Actif", "Essai", "Expiré", "Suspendu")}
        return page("clients", "clients", "Clients", l=[x for x in l if q in x["nom"].lower() and (not e or x["etat"] == e)], q=q, e=e, n=n, total=len(l))

    @app.get("/super/clients/nouveau")
    @reserve("creer")
    def super_nouveau():
        i = request.args.get("demande", "")
        return page("nouveau", "clients", "Nouveau client", d=g.s.get(Demande, int(i)) if i.isdigit() and len(i) < 9 else None, formules=toutes_formules(), code=os.getenv("CODE_INSCRIPTION", "") if g.sup else "")

    @app.get("/super/clients/<int:id>")
    @reserve("clients")
    def super_client(id):
        org_ou_404(id)
        admins = g.s.scalars(select(User).where(User.org_id == id, User.role == "admin", User.actif).order_by(User.id)).all()
        return page("client", "clients", "Client", x=fiches([id])[0], admins=admins, formules=toutes_formules(), sans_mail=not courriels.actif(),
                    paiements=g.s.scalars(select(Paiement).where(Paiement.org_id == id).order_by(Paiement.jour.desc(), Paiement.id.desc())).all() if "paiements" in g.droits else [])

    @app.post("/super/entreprises")
    @reserve("creer")
    def super_creer():
        nom, chef = texte("societe"), texte("nom")
        email = o.email_ok(request.form.get("email"))
        if not nom or not chef:
            raise Refus("Indiquez l'entreprise et le nom de son administrateur.")
        x = Org(nom=nom)
        u = User(org=x, email=email, nom=chef, role="admin")
        g.s.add_all([x, u])
        try:
            g.s.flush()
        except IntegrityError:
            g.s.rollback()
            raise Refus("Cette adresse e-mail a déjà un compte.", 409)
        cur = monnaie.valide(request.form.get("cur"))
        g.s.add(Doc(org_id=x.id, coll="settings", id="main", data={"brand": nom, "cur": cur, "days": 30, "mailClients": "", "demo": "oui" if request.form.get("demo") else "", "simple": "oui" if request.form.get("simple") else ""}))
        if request.form.get("demo"):
            demo.remplir(g.s, x.id, u.id, cur)
        i = request.form.get("formule", "")
        if i.isdigit() and (f := g.s.get(Formule, int(i))):
            abonnement.appliquer(g.s, x.id, f, request.form.get("periode") if request.form.get("periode") in ("essai", "mois", "an") else "essai", essai=o.site()["essai"])
        i = request.form.get("demande", "")
        if i.isdigit() and "demandes" in g.droits and (d := g.s.get(Demande, int(i))):
            d.org_id, d.statut = x.id, "essai" if request.form.get("periode", "essai") == "essai" else "gagnee"
        noter(g.s, x.id, QUI, "Création", "offre", resume=f"Espace créé pour {nom}")
        tracer(f"Client créé : {nom}")
        l, envoye = o.inviter_lien(u, nom)
        return retour(f"/super/clients/{x.id}" if "clients" in g.droits else "/super", f"{nom} est créée. " + ("L'invitation est partie par e-mail." if envoye else f"Transmettez ce lien à {chef}, il est valable 7 jours."), l)

    @app.post("/super/entreprises/<int:id>")
    @reserve("offre")
    def super_modifier(id):
        x, f = org_ou_404(id), request.form
        pas_la_mienne(id)
        of, mx, jq, actif = abonnement.ligne_offre(g.s, id), nombre("max", True, 1_000_000), jour("jusqua"), f.get("actif") == "1"
        if id == g.u.org_id and (not actif or jq and jq < date.today()):
            raise Refus("Vous ne pouvez pas suspendre votre propre entreprise.")
        of.actif, of.max_vehicules, of.jusqua, of.note = actif, mx, jq, f.get("note", "").strip()[:300]
        of.sans = [m for m in offre.MODULES if m not in f.getlist("modules")]
        r = ("active" if actif else "suspendue") + (f", jusqu'au {fr(jq)}" if jq else "") + (f", {mx} véhicules" if mx is not None else "") + (", sans " + ", ".join(offre.MODULES[m] for m in of.sans) if of.sans else "")
        noter(g.s, id, QUI, "Modification", "offre", resume="Offre : " + r)
        tracer(f"{x.nom} : offre {r}")
        g.s.commit()
        return retour(f"/super/clients/{id}", f"Offre de {x.nom} enregistrée.")

    @app.post("/super/entreprises/<int:id>/formule")
    @reserve("offre")
    def super_formule(id):
        x, f, p = org_ou_404(id), g.s.get(Formule, nombre("formule", True) or 0), request.form.get("periode")
        pas_la_mienne(id)
        if not f or p not in ("essai", "mois", "an"):
            raise Refus("Choisissez une formule et une période.")
        if p == "essai" and id == g.u.org_id:
            raise Refus("Votre propre entreprise n'a pas besoin d'essai.")
        abonnement.appliquer(g.s, id, f, p, nombre("prix"), o.site()["essai"])
        r = f"formule {f.nom}, " + {"essai": "essai", "mois": "au mois", "an": "à l'année"}[p]
        noter(g.s, id, QUI, "Modification", "offre", resume=r.capitalize())
        tracer(f"{x.nom} : {r}")
        g.s.commit()
        return retour(f"/super/clients/{id}", f"{x.nom} est en {r}." + ("" if p == "essai" else " Enregistrez son paiement pour fixer la date de fin."))

    @app.post("/super/entreprises/<int:id>/lien")
    @reserve("lien")
    def super_lien(id):
        x = org_ou_404(id)
        pas_la_mienne(id)
        u = g.s.scalar(select(User).where(User.org_id == id, User.role == "admin", User.actif).order_by(User.id).limit(1))
        if not u:
            raise Refus("Cette entreprise n'a pas d'administrateur actif.")
        if not g.sup and not courriels.actif():  # ce lien ouvre le dossier du client : l'équipe ne le voit jamais
            raise Refus("Les e-mails ne sont pas configurés. Seul le propriétaire peut transmettre ce lien.", 403)
        noter(g.s, id, QUI, "Création", "acces", u.id, resume=f"Nouveau lien d'accès pour {u.nom}")
        tracer(f"{x.nom} : nouveau lien d'accès pour {u.nom}")
        l, envoye = o.inviter_lien(u, x.nom)
        if (d := g.s.get(Double, u.id)) and request.form.get("sansdouble") == "1" and u.id != g.u.id and g.sup:
            g.s.delete(d)
            u.session_v += 1
            noter(g.s, id, QUI, "Modification", "acces", u.id, resume=f"Double vérification de {u.nom} retirée")
            g.s.commit()
        if not g.sup:
            return retour(f"/super/clients/{id}", f"Lien envoyé par e-mail à {u.nom}." if envoye else "L'e-mail n'est pas parti. Réessayez dans un instant.")
        return retour(f"/super/clients/{id}", f"Nouveau lien pour {u.nom} ({u.email})." + (" Il est aussi parti par e-mail." if envoye else ""), l)

    @app.post("/super/entreprises/<int:id>/supprimer")
    @reserve()
    def super_supprimer(id):
        x = org_ou_404(id)
        if id == g.u.org_id or offre.ouverte(offre.lire(g.s, id)):
            raise Refus("Suspendez d'abord cette entreprise.")
        if request.form.get("confirme", "").strip() != x.nom:
            raise Refus("Le nom recopié ne correspond pas. Rien n'a été supprimé.")
        nom, membres = x.nom, select(User.id).where(User.org_id == id)
        g.s.execute(delete(Lien).where(Lien.user_id.in_(membres)))
        g.s.execute(delete(Super).where(Super.user_id.in_(membres)))
        for t in (Vu, Abonnement, Double, Agent, Contrat, Position, EtatGps, Evenement, Boitier, Code, Fichier, Rappel, Envoi, Journal, Doc, Offre, User):
            g.s.execute(delete(t).where(t.org_id == id))
        g.s.execute(delete(Coordonnees).where(Coordonnees.org_id == id))
        for t in (Paiement, Demande, Facture):
            for p in g.s.scalars(select(t).where(t.org_id == id)):
                p.org_id = None
        g.s.flush()
        g.s.execute(delete(Org).where(Org.id == id))
        tracer(f"Client supprimé : {nom}")
        g.s.commit()
        return retour("/super/clients", f"{nom} et toutes ses données ont été supprimées.")

    # ---------- formules
    @app.get("/super/formules")
    @reserve("formules")
    def super_formules():
        n = dict(g.s.execute(select(Contrat.formule_id, func.count()).group_by(Contrat.formule_id)).all())
        i = request.args.get("id", "")
        return page("formules", "formules", "Formules", l=toutes_formules(), n=n, f=g.s.get(Formule, int(i)) if i.isdigit() and len(i) < 9 else None, neuf="neuf" in request.args)

    @app.post("/super/formules")
    @reserve("formules")
    def super_formule_garder():
        i, nom = nombre("id", True), texte("nom", 60)
        f = g.s.get(Formule, i) if i else Formule()
        if not f or not nom:
            raise Refus("Donnez un nom à la formule.")
        f.nom, f.detail, f.mensuel, f.annuel, f.max_vehicules, f.ordre = nom, request.form.get("detail", "").strip()[:600], nombre("mensuel"), nombre("annuel"), nombre("max", True, 1_000_000), nombre("ordre", True, 999) or 0
        f.modules, f.publique, f.vedette, f.archivee = [m for m in offre.MODULES if m in request.form.getlist("modules")], request.form.get("publique") == "1", request.form.get("vedette") == "1", False
        g.s.add(f)
        g.s.flush()
        k = 0
        if i and request.form.get("propager") == "1":
            for c in g.s.scalars(select(Contrat).where(Contrat.formule_id == f.id)):
                of = abonnement.ligne_offre(g.s, c.org_id)
                of.max_vehicules, of.sans, k = f.max_vehicules, [m for m in offre.MODULES if m not in f.modules], k + 1
        tracer(f"Formule {nom} " + ("modifiée" if i else "créée") + (f", appliquée à {k} client(s)" if k else ""))
        g.s.commit()
        return retour("/super/formules", f"Formule {nom} enregistrée." + (f" {k} client{'s' if k > 1 else ''} mis à jour." if k else ""))

    @app.post("/super/formules/<int:id>/archiver")
    @reserve("formules")
    def super_formule_archiver(id):
        f = g.s.get(Formule, id) or abort(404)
        f.archivee = True
        tracer(f"Formule {f.nom} retirée")
        g.s.commit()
        return retour("/super/formules", f"{f.nom} n'est plus proposée. Les clients qui l'ont la gardent.")

    # ---------- paiements
    @app.get("/super/paiements")
    @reserve("paiements")
    def super_paiements():
        a = request.args.get("annee", "")
        a = int(a) if re.fullmatch(r"20\d\d", a) else date.today().year
        l = g.s.scalars(select(Paiement).where(Paiement.jour >= date(a, 1, 1), Paiement.jour <= date(a, 12, 31)).order_by(Paiement.jour.desc(), Paiement.id.desc())).all()
        if "csv" in request.args:
            t = io.StringIO()
            w = csv.writer(t, delimiter=";")
            w.writerow(["Reçu", "Date", "Client", "Objet", "Montant", "Monnaie", "Moyen", "Référence", "Du", "Au", "État"])
            sur = lambda x: "'" + x if x[:1] in "=+-@\t\r" else x  # un tableur ne doit rien exécuter
            for p in l:
                w.writerow([p.id, p.jour, sur(p.client), sur(p.objet), f"{p.montant:g}".replace(".", ","), p.devise, p.moyen, sur(p.reference), p.debut or "", p.fin or "", "Annulé" if p.annule else "Valide"])
            return app.response_class("\ufeff" + t.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=paiements-{a}.csv"})
        c = request.args.get("client", "")
        return page("paiements", "paiements", "Paiements", l=l, annee=a, clients=[x for x in fiches() if not x["moi"]], choisi=int(c) if c.isdigit() and len(c) < 9 else None,
                    total=sum(p.montant for p in l if not p.annule and p.devise == o.site()["devise"]))

    @app.post("/super/paiements")
    @reserve("paiements")
    def super_encaisser():
        x = org_ou_404(nombre("client", True) or 0)
        if x.id in set(g.s.scalars(select(User.org_id).join(Super, Super.user_id == User.id))):
            raise Refus("Votre propre entreprise ne paie pas d'abonnement.")
        m, quand, mois, moyen = nombre("montant"), jour("jour") or date.today(), nombre("mois", True, 60) or 0, request.form.get("moyen")
        if not m or quand > date.today() + timedelta(days=1) or moyen not in MOYENS:
            raise Refus("Vérifiez le montant, la date et le moyen de paiement.")
        c = g.s.get(Contrat, x.id)
        f = g.s.get(Formule, c.formule_id) if c and c.formule_id else None
        p = Paiement(org_id=x.id, client=x.nom, montant=m, devise=o.site()["devise"], jour=quand, moyen=moyen, reference=texte("reference", 80), par=g.u.nom, objet=texte("objet", 160))
        if mois:
            of = abonnement.ligne_offre(g.s, x.id)
            p.avant = of.jusqua
            p.debut, p.fin = abonnement.periode_payee(of, mois)
            of.jusqua, of.actif = p.fin, True
            if c and c.periode == "essai":
                c.periode = "an" if mois >= 12 else "mois"
                c.prix = round(m / mois * (12 if mois >= 12 else 1), 2)
            p.objet = p.objet or f"Abonnement{' ' + f.nom if f else ''}, {mois} mois"
            noter(g.s, x.id, QUI, "Modification", "offre", resume=f"Abonnement payé jusqu'au {fr(p.fin)}")
        p.objet = p.objet or "Prestation"
        for d in g.s.scalars(select(Demande).where(Demande.org_id == x.id, Demande.statut == "essai")):
            d.statut = "gagnee"
        g.s.add(p)
        g.s.flush()
        tracer(f"{x.nom} : paiement n° {p.id} de {m:g} {p.devise}")
        g.s.commit()
        envoye = False
        if request.form.get("mail") == "1" and courriels.actif():
            si = o.site()
            t = f"Bonjour,\n\nNous avons bien reçu votre paiement de {argent(p.devise)(m)} le {fr(p.jour)} ({p.moyen}).\n{p.objet}" + (f"\nVotre accès est ouvert jusqu'au {fr(p.fin)}." if p.fin else "") + f"\nReçu n° {p.id}\n\nMerci,\n{si['raison'] or si['marque']}"
            envoye = any([courriels.envoyer(u, f"Reçu de paiement n° {p.id}", t, si["marque"]) for u in g.s.scalars(select(User.email).where(User.org_id == x.id, User.role == "admin", User.actif))])
        return retour(f"/super/clients/{x.id}", "Paiement enregistré." + (f" Accès ouvert jusqu'au {fr(p.fin)}." if p.fin else "") + (" Le client a reçu un e-mail." if envoye else ""))

    @app.post("/super/paiements/<int:id>/annuler")
    @reserve("paiements")
    def super_annuler(id):
        p = g.s.get(Paiement, id) or abort(404)
        if p.annule:
            raise Refus("Ce paiement est déjà annulé.", 409)
        p.annule, t = True, ""
        of = g.s.get(Offre, p.org_id) if p.org_id else None
        if p.fin and of:
            if of.jusqua == p.fin:
                of.jusqua, t = p.avant, f" L'accès revient au {fr(p.avant)}." if p.avant else " La date de fin est retirée."
            else:
                t = " La date de fin a changé depuis : vérifiez-la sur la fiche du client."
        tracer(f"Paiement n° {p.id} de {p.client} annulé")
        g.s.commit()
        return retour(f"/super/clients/{p.org_id}" if p.org_id else "/super/paiements", f"Paiement n° {id} annulé.{t}")

    @app.get("/super/paiements/<int:id>/recu")
    @reserve("paiements")
    def super_recu(id):
        p = g.s.get(Paiement, id) or abort(404)
        return render_template("console/recu.html", p=p, si=o.site(), argent=argent(p.devise), fr=fr)

    # ---------- demandes
    @app.get("/super/demandes")
    @reserve("demandes")
    def super_demandes():
        st = request.args.get("statut", "")
        n = dict(g.s.execute(select(Demande.statut, func.count()).group_by(Demande.statut)).all())
        return page("demandes", "demandes", "Demandes", l=g.s.scalars(select(Demande).where(*([Demande.statut == st] if st in STATUTS else [])).order_by(Demande.id.desc()).limit(200)).all(), st=st, n=n)

    @app.post("/super/demandes/<int:id>")
    @reserve("demandes")
    def super_demande(id):
        d = g.s.get(Demande, id) or abort(404)
        if request.form.get("effacer") == "1":
            tracer(f"Demande de {d.societe} effacée")
            g.s.delete(d)
            g.s.commit()
            return retour("/super/demandes", "Demande effacée.")
        if request.form.get("statut") not in STATUTS:
            raise Refus("Statut invalide.")
        d.statut, d.suivi = request.form["statut"], request.form.get("suivi", "").strip()[:1500]
        g.s.commit()
        return retour("/super/demandes", f"Demande de {d.societe} mise à jour.")

    # ---------- équipe
    @app.get("/super/equipe")
    @reserve()
    def super_equipe():
        l = g.s.execute(select(User, Agent).join(Agent, Agent.user_id == User.id).order_by(User.nom)).all()
        return page("equipe", "equipe", "Équipe", l=l, profils=PROFILS, sup=g.s.scalars(select(User).join(Super, Super.user_id == User.id)).all(),
                    internes=[u for u in g.s.scalars(select(User).where(User.org_id == g.u.org_id, User.actif, User.role.in_(("admin", "equipe"))).order_by(User.nom)) if not g.s.get(Super, u.id) and not g.s.get(Agent, u.id)])

    @app.post("/super/equipe")
    @reserve()
    def super_equipe_ajouter():
        p, i, l, envoye = request.form.get("profil"), nombre("interne", True), None, False
        if p not in PROFILS:
            raise Refus("Choisissez un profil.")
        if i:
            u = g.s.get(User, i)
            if not u or u.org_id != g.u.org_id or not u.actif or u.role not in ("admin", "equipe") or g.s.get(Super, i):
                raise Refus("Personne introuvable.", 404)
        else:
            nom = texte("nom")
            if not nom:
                raise Refus("Indiquez un nom.")
            u = User(org_id=g.u.org_id, email=o.email_ok(request.form.get("email")), nom=nom, role="console")
            g.s.add(u)
            try:
                g.s.flush()
            except IntegrityError:
                g.s.rollback()
                raise Refus("Cette adresse a déjà un compte. Si la personne est dans votre entreprise, choisissez-la dans la liste.", 409)
        g.s.merge(Agent(user_id=u.id, org_id=g.u.org_id, profil=p))
        tracer(f"Équipe : {u.nom} est {PROFILS[p][0].lower()}")
        g.s.commit()
        if not i:
            l, envoye = o.inviter_lien(u, o.site()["marque"])
        return retour("/super/equipe", f"{u.nom} a le profil {PROFILS[p][0]}." + ("" if i else " L'invitation est partie par e-mail." if envoye else " Transmettez-lui ce lien, valable 7 jours."), l)

    @app.post("/super/equipe/<int:id>")
    @reserve()
    def super_equipe_modifier(id):
        a, u = g.s.get(Agent, id), g.s.get(User, id)
        if not a or not u:
            abort(404)
        acte, l = request.form.get("acte"), None
        if acte == "retirer":
            g.s.delete(a)
            if u.role == "console":  # compte créé pour la console seule : il ne peut plus entrer
                u.actif = False
                g.s.execute(delete(Lien).where(Lien.user_id == id))
                u.email = f"retire-{u.id}-{u.email}"[:200]
            u.session_v += 1
            m = f"{u.nom} n'a plus accès à la console."
        elif acte == "lien":
            l, envoye = o.inviter_lien(u, o.site()["marque"])
            m = f"Nouveau lien pour {u.nom}." + (" Il est aussi parti par e-mail." if envoye else "")
        elif request.form.get("profil") in PROFILS:
            a.profil = request.form["profil"]
            m = f"{u.nom} a maintenant le profil {PROFILS[a.profil][0]}."
        else:
            raise Refus("Choisissez un profil.")
        tracer("Équipe : " + m)
        g.s.commit()
        return retour("/super/equipe", m, l)

    # ---------- page publique
    @app.get("/super/site")
    @reserve("site")
    def super_site():
        return page("site", "site", "Page publique", s=o.site(), formules=toutes_formules(), modeles=site.MODELES, perso=bool(g.s.get(Media, "icone-192")), pages=site.PAGES)

    @app.post("/super/site")
    @reserve("site")
    def super_site_garder():
        d, f, partie = dict(o.site()), request.form, request.form.get("partie")
        if partie == "textes":
            d.update({k: texte(k, n) for k, n in (("marque", 40), ("titre", 120), ("accroche", 260), ("tel", 40), ("whatsapp", 40))})
            d["marque"], d["titre"] = d["marque"] or site.DEFAUT["marque"], d["titre"] or site.DEFAUT["titre"]
            d["email"] = o.email_ok(f.get("email")) if f.get("email", "").strip() else ""
            if d["whatsapp"] and not re.fullmatch(r"\+?[\d\s().-]{8,30}", d["whatsapp"]):
                raise Refus("Numéro WhatsApp invalide. Écrivez-le avec l'indicatif, par exemple +225 07 00 00 00 00.")
            d["prix"], d["formulaire"] = ("oui" if f.get(k) == "1" else "" for k in ("prix", "formulaire"))
        elif partie == "vente":
            i, libre = nombre("essai_formule", True), f.get("libre") == "1"
            if libre and not (i and (x := g.s.get(Formule, i)) and not x.archivee):
                raise Refus("Choisissez d'abord la formule donnée pendant l'essai. Sans elle, chaque inscrit aurait tout, sans limite de durée.")
            d["libre"] = "oui" if libre else ""
            d.update(devise=monnaie.valide(f.get("devise")), essai=nombre("essai", True, 365) or 15, essai_formule=i if i and g.s.get(Formule, i) else None, raison=texte("raison"), adresse=texte("adresse", 240), immat=texte("immat"))
        elif partie == "legal":
            for k, titre in site.PAGES.values():
                t = f.get(k, "").replace("\r\n", "\n").strip()[:20000]
                if m := re.search(r"\[[^\]]{1,120}\]", t):
                    raise Refus(f"{titre} : il reste un passage à compléter, « {m[0]} ». Rien n'a été publié.")
                d[k] = t
        elif partie == "icone":
            b = request.files["icone"].read() if request.files.get("icone") else b""
            try:
                for k, v in (site.carre(b) if b else {}).items():
                    g.s.merge(Media(cle=k, donnees=v))
            except Exception:
                g.s.rollback()
                raise Refus("Image illisible. Envoyez un PNG ou un JPEG, carré si possible.")
            if not b:
                g.s.execute(delete(Media).where(Media.cle.like("icone-%")))
        else:
            raise Refus("Demande invalide.")
        g.s.merge(Site(cle="site", data=d))
        tracer("Page publique : " + {"textes": "textes et contacts", "vente": "vente et identité", "legal": "pages légales", "icone": "icône"}[partie])
        g.s.commit()
        return retour("/super/site", "C'est en ligne." + (" Sur un téléphone où l'application est déjà installée, l'icône peut mettre du temps à changer." if partie == "icone" else ""))

    @app.get("/super/journal")
    @reserve("journal")
    def super_journal():
        return page("journal", "journal", "Journal", l=g.s.scalars(select(ActionConsole).order_by(ActionConsole.id.desc()).limit(300)).all())
