import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path
from types import SimpleNamespace
from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash
from . import abonnement, amendes, audit, courriels, documents, facturation, fiche, gps, ia, importer, monnaie, offre, parc, patron, push, rappels, rapport, securite, site, superadmin, whatsapp
from .journal import NOMS, ecarts, noter, titre
from .models import Abonnement, Agent, Base, Boitier, Code, Doc, EtatGps, Evenement, Essai, Formule, Lien, Org, Position, Super, User, Vu, maintenant, moteur
from .schemas import ID, IMMUABLE, LIEES, SCHEMAS, STAFF_ECRIT, STAFF_LIT, Invalide, nettoyer

ROLES = ("admin", "equipe", "client", "conducteur")
FAUX = generate_password_hash("leurre-pour-temps-constant")
EMAIL = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")


class Refus(Exception):
    def __init__(self, message, code=400):
        self.message, self.code = message, code


def empreinte(j):
    return hashlib.sha256(j.encode()).hexdigest()


def url_base():
    return (os.getenv("BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or request.url_root).rstrip("/")


def creer_lien(s, user, jours):
    s.execute(delete(Lien).where(Lien.user_id == user.id))
    j = secrets.token_urlsafe(32)
    s.add(Lien(empreinte=empreinte(j), user_id=user.id, expire=maintenant() + timedelta(days=jours)))
    return j


def create_app(url=None, rappels_auto=None):
    app = Flask(__name__)
    prod = os.getenv("PRODUCTION") == "1"
    cle = os.getenv("SECRET_KEY")
    if prod and not cle:
        raise RuntimeError("SECRET_KEY manquante")
    app.config.update(SECRET_KEY=cle or secrets.token_hex(32), MAX_CONTENT_LENGTH=6 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=prod, PERMANENT_SESSION_LIFETIME=timedelta(days=30))
    if prod:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    db = app.moteur = moteur(url or os.getenv("DATABASE_URL", "sqlite:///flotte.db"))
    Base.metadata.create_all(db)
    push.preparer(app.config["SECRET_KEY"])
    with Session(db) as s:  # l'inscription mettait l'euro d'office : on passe au franc CFA là où personne n'a jamais enregistré les réglages
        for d in s.scalars(select(Doc).where(Doc.coll == "settings", Doc.id == "main", Doc.version == 1)):
            if d.data.get("cur") == "EUR" and "demo" not in d.data:
                d.data = {**d.data, "cur": "XOF", "demo": ""}
        s.commit()
    with Session(db) as s:  # le premier administrateur créé est celui qui exploite la plateforme
        if not s.scalar(select(Super.user_id).limit(1)):
            if premier := s.scalar(select(User.id).where(User.role == "admin", User.actif).order_by(User.id).limit(1)):
                s.add(Super(user_id=premier))
                s.commit()
    if prod if rappels_auto is None else rappels_auto:
        rappels.demarrer(db, app.config["SECRET_KEY"])

    # ---------- session et sécurité
    @app.before_request
    def ouvrir():
        if request.endpoint in ("static", "sante", "lien_android", "gps_recevoir", "whatsapp_recevoir", "whatsapp_verifier"):
            return
        g.s = Session(db, expire_on_commit=False)
        g.u, g.sup, g.offre = None, False, None
        if session.get("u"):
            u = g.s.get(User, session["u"])
            if u and u.actif and u.session_v == session.get("v"):
                g.sup, g.offre = bool(g.s.get(Super, u.id)), offre.lire(g.s, u.org_id)
                if g.sup or offre.ouverte(g.offre) or g.s.get(Agent, u.id):
                    g.u = u
                else:
                    session.clear()
            else:
                session.clear()
        if request.method not in ("GET", "HEAD"):
            jeton = request.headers.get("X-CSRF") or request.form.get("csrf") or ""
            if not session.get("csrf") or not hmac.compare_digest(jeton, session["csrf"]):
                raise Refus("Votre session a expiré. Rechargez la page.", 403)

    @app.teardown_request
    def fermer(_):
        if s := g.pop("s", None):
            s.close()

    @app.after_request
    def entetes(r):
        r.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://tile.openstreetmap.org; "
                                                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["X-Frame-Options"] = "DENY"
        r.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        r.headers["Permissions-Policy"] = "camera=(self), geolocation=(self), microphone=(), payment=(), usb=()"
        r.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if prod:
            r.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.endpoint == "icone_servie" and r.status_code == 200:
            r.headers["Cache-Control"] = "public, max-age=2592000"
        elif request.endpoint in ("fichier_lire", "fichier_page") and r.status_code == 200 and r.mimetype.startswith("image/"):
            r.headers["Cache-Control"] = "private, max-age=604800"  # effacé à la déconnexion
        elif request.endpoint != "static":
            r.headers["Cache-Control"] = "no-store"
        elif request.args.get("v") == version and r.status_code == 200:
            r.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return r

    def csrf():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(24)
        return session["csrf"]
    app.jinja_env.globals["csrf"] = csrf
    app.jinja_env.globals["DEVISES"] = monnaie.DEVISES
    app.jinja_env.globals["inscriptible"] = lambda: not prod or os.getenv("INSCRIPTION") == "ouverte" or bool(os.getenv("CODE_INSCRIPTION")) or bool(o.essai_libre())
    app.jinja_env.globals["sur_code"] = lambda: bool(os.getenv("CODE_INSCRIPTION")) and os.getenv("INSCRIPTION") != "ouverte" and not o.essai_libre()

    @app.errorhandler(Refus)
    def refus(e):
        if request.path.startswith("/api/"):
            return jsonify(erreur=e.message), e.code
        return render_template("page.html", titre="Action impossible", message=e.message), e.code

    @app.errorhandler(HTTPException)
    def http(e):
        m = {404: "Cette page n'existe pas.", 413: "Fichier trop lourd (6 Mo au maximum)."}.get(e.code, "La demande n'a pas pu aboutir.")
        if request.path.startswith("/api/"):
            return jsonify(erreur=m), e.code
        return render_template("page.html", titre="Oups", message=m), e.code

    @app.errorhandler(Exception)
    def panne(e):
        app.logger.exception("Erreur interne")
        if request.path.startswith("/api/"):
            return jsonify(erreur="Une erreur est survenue. Réessayez."), 500
        return render_template("page.html", titre="Une erreur est survenue", message="Réessayez dans un instant."), 500

    def acces(*roles):
        def deco(f):
            @wraps(f)
            def w(*a, **k):
                if not g.u:
                    raise Refus("Connectez-vous.", 401)
                if g.u.role == "console" and request.path != "/api/push":  # l'équipe de la console n'a aucun dossier
                    raise Refus("Votre accès ne permet pas cette action.", 403)
                if roles and g.u.role not in roles:
                    raise Refus("Votre accès ne permet pas cette action.", 403)
                return f(*a, **k)
            return w
        return deco

    def freiner(cle, maxi, minutes=15):
        """Limite le nombre d'essais par clé."""
        t0 = maintenant() - timedelta(minutes=minutes)
        g.s.execute(delete(Essai).where(Essai.quand < maintenant() - timedelta(days=1)))
        n = g.s.scalar(select(func.count()).select_from(Essai).where(Essai.cle == cle[:260], Essai.quand > t0))
        if n >= maxi:
            raise Refus("Trop d'essais. Patientez un quart d'heure.", 429)
        g.s.add(Essai(cle=cle[:260]))
        g.s.commit()

    def connecter(u):
        """Mot de passe accepté : entrée directe, ou code du téléphone d'abord."""
        if securite.actif(g.s, u):
            suite = session.get("suite")
            session.clear()
            session["attente"] = [u.id, u.session_v, int(time.time())]
            if suite:
                session["suite"] = suite
            csrf()
            return redirect(url_for("verification"))
        return entrer(u)

    def entrer(u, double=False):
        suite = session.get("suite")
        session.clear()
        session.permanent = True
        session.update(u=u.id, v=u.session_v)
        if double:
            session["double"] = int(time.time())
        csrf()
        return redirect(suite or url_for("accueil"))

    def mdp_ok(m, *perso):
        if e := securite.solide(m, *perso):
            raise Refus(e)
        return generate_password_hash(m)

    def email_ok(e):
        e = (e or "").strip().lower()
        if len(e) > 200 or not EMAIL.match(e):
            raise Refus("Adresse e-mail invalide.")
        return e

    # ---------- pages
    @app.get("/sante")
    def sante():
        with db.connect() as c:
            c.execute(text("select 1"))
        return "ok"

    @app.get("/")
    def accueil():
        if g.u and g.u.role == "console":
            return redirect("/super")
        if g.u:
            r = app.make_response(render_template("app.html", u=g.u, sup=g.sup))
            r.headers["X-Application"] = "1"  # seule page que le téléphone garde pour s'ouvrir sans réseau
            return r
        return app.view_functions["page_publique"]()

    @app.route("/connexion", methods=["GET", "POST"])
    def connexion():
        err = None
        if request.method == "POST":
            e, m = request.form.get("email", "").strip().lower()[:200], request.form.get("mdp", "")[:200]
            freiner(f"ip:{request.remote_addr}", 60)
            freiner(f"cx:{request.remote_addr}:{e}", 8)
            u = g.s.scalar(select(User).where(User.email == e))
            if check_password_hash(u.mdp if u and u.mdp else FAUX, m) and u and u.mdp and u.actif:
                if not offre.ouverte(offre.lire(g.s, u.org_id)) and not g.s.get(Super, u.id):
                    raise Refus("L'espace de votre entreprise est suspendu. Contactez votre fournisseur.", 403)
                g.s.execute(delete(Essai).where(Essai.cle == f"cx:{request.remote_addr}:{e}"[:260]))
                g.s.commit()
                return connecter(u)
            err = "E-mail ou mot de passe incorrect."
        return render_template("page.html", vue="connexion", titre="Connexion", erreur=err), 401 if err else 200

    @app.post("/deconnexion")
    def deconnexion():
        session.clear()
        r = redirect(url_for("connexion"))
        r.headers["Clear-Site-Data"] = '"cache"'
        return r

    @app.route("/inscription", methods=["GET", "POST"])
    def inscription():
        ouverte, code, err = os.getenv("INSCRIPTION") == "ouverte" or bool(o.essai_libre()), os.getenv("CODE_INSCRIPTION", ""), None
        if not ouverte and not code and prod:
            raise Refus("Les inscriptions sont fermées.", 403)
        if request.method == "POST":
            f = request.form
            if f.get("site"):  # champ invisible, rempli seulement par les robots
                return redirect(url_for("connexion"))
            freiner(f"insc:{request.remote_addr}", 10)
            if o.essai_libre():
                freiner("insc", 60, 60)
            try:
                if code and not ouverte and not hmac.compare_digest(f.get("code", "").strip().encode(), code.encode()):
                    raise Refus("Code d'inscription incorrect.")
                soc, nom, e = f.get("societe", "").strip()[:120], f.get("nom", "").strip()[:120], email_ok(f.get("email"))
                if not soc or not nom:
                    raise Refus("Indiquez votre entreprise et votre nom.")
                org = Org(nom=soc)
                u = User(org=org, email=e, nom=nom, role="admin", mdp=mdp_ok(f.get("mdp", ""), soc, nom, e.split("@")[0]))
                g.s.add_all([org, u])
                g.s.flush()
                g.s.add(Doc(org_id=org.id, coll="settings", id="main", data={"brand": soc, "cur": o.site()["devise"], "days": 30, "mailClients": "", "demo": ""}))
                premier = not g.s.scalar(select(Super.user_id).limit(1))
                if premier:
                    g.s.add(Super(user_id=u.id))
                elif (i := o.site()["essai_formule"]) and (f := g.s.get(Formule, i)):
                    abonnement.appliquer(g.s, org.id, f, "essai", essai=o.site()["essai"])
                g.s.commit()
                if not premier:
                    o.alerter_console("clients", f"Nouveau client : {soc}", f"{nom}\n{e}\n\nSon espace vient d'être créé.", f"/super/entreprises/{org.id}")
                return connecter(u)
            except IntegrityError:
                g.s.rollback()
                err = "Cette adresse a déjà un compte."
            except Refus as x:
                g.s.rollback()
                err = x.message
        return render_template("page.html", vue="inscription", titre="Créer votre espace", erreur=err, code=bool(code) and not ouverte), 400 if err else 200

    @app.route("/oublie", methods=["GET", "POST"])
    def oublie():
        if request.method == "POST":
            e = request.form.get("email", "").strip().lower()[:200]
            freiner(f"oubli:{request.remote_addr}", 5)
            freiner(f"oubli:{e}", 3, 60)
            u = g.s.scalar(select(User).where(User.email == e, User.actif))
            if u:
                j = creer_lien(g.s, u, 1)
                g.s.commit()
                threading.Thread(target=courriels.envoyer, args=(u.email, "Votre mot de passe", f"Bonjour {u.nom},\n\nChoisissez un nouveau mot de passe avec ce lien, valable 24 heures :\n{url_base()}/acces/{j}\n\nSi vous n'avez rien demandé, ignorez ce message.")).start()
            return render_template("page.html", titre="Vérifiez vos e-mails", message="Si un compte existe à cette adresse, un lien vient de partir. Sinon, demandez un nouveau lien à votre responsable.")
        return render_template("page.html", vue="oublie", titre="Mot de passe oublié")

    @app.route("/acces/<jeton>", methods=["GET", "POST"])
    def acces_lien(jeton):
        l = g.s.get(Lien, empreinte(jeton))
        u = g.s.get(User, l.user_id) if l and l.expire > maintenant() else None
        if not u or not u.actif:
            raise Refus("Ce lien n'est plus valable. Demandez-en un nouveau à votre responsable.", 410)
        err = None
        if request.method == "POST":
            try:
                u.mdp = mdp_ok(request.form.get("mdp", ""), u.nom, u.email.split("@")[0])
                u.session_v += 1
                g.s.delete(l)
                g.s.commit()
                return connecter(u)
            except Refus as x:
                g.s.rollback()
                err = x.message
        return render_template("page.html", vue="acces", titre=f"Bienvenue {u.nom}", erreur=err, email=u.email)

    version = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(Path(app.static_folder).rglob("*")) if p.is_file())).hexdigest()[:12]

    @app.url_defaults
    def versionner(point, valeurs):
        if point == "static":
            valeurs.setdefault("v", version)

    @app.get("/sw.js")
    def travailleur():
        """Garde l'habillage de l'application sur le téléphone, jamais les données."""
        r = app.response_class(render_template("sw.js", version=version), mimetype="text/javascript")
        return r

    @app.get("/hors-ligne")
    def hors_ligne():
        return render_template("page.html", titre="Pas de connexion", message="L'outil a besoin d'internet pour lire et enregistrer vos données. Vérifiez le réseau, puis réessayez.", retour="Réessayer")

    @app.get("/.well-known/assetlinks.json")
    def lien_android():
        """Prouve que l'application Android du Play Store et ce site ont le même propriétaire."""
        p, e = os.getenv("ANDROID_PAQUET"), os.getenv("ANDROID_EMPREINTE")
        return jsonify([{"relation": ["delegate_permission/common.handle_all_urls"], "target": {"namespace": "android_app", "package_name": p, "sha256_cert_fingerprints": [x.strip() for x in e.split(",")]}}] if p and e else [])

    @app.get("/manifest.webmanifest")
    def manifeste():
        r = jsonify(name=o.site()["marque"], short_name=o.site()["marque"][:12].strip() if o.site()["marque"] != site.DEFAUT["marque"] else "Flotte", id="/", scope="/", start_url="/", display="standalone", orientation="portrait", categories=["business", "productivity"], description="Révisions, papiers, départs et coûts de vos véhicules.",
                    shortcuts=[{"name": n, "url": u, "icons": [{"src": o.icone(), "sizes": "192x192"}]} for n, u in (("Scanner un véhicule", "/#scanner"), ("Voir les véhicules", "/#vehicules"), ("À faire", "/#planning"))], background_color="#0a2f38", theme_color="#0a2f38", lang="fr",
                    icons=[{"src": o.icone(n), "sizes": f"{n}x{n}", "type": "image/png", "purpose": "any maskable"} for n in (192, 512)])
        r.mimetype = "application/manifest+json"
        return r

    # ---------- données
    def docs(coll):
        return g.s.scalars(select(Doc).where(Doc.org_id == g.u.org_id, Doc.coll == coll)).all()

    def lire(coll, id, verrou=False):
        return g.s.get(Doc, (g.u.org_id, coll, id), with_for_update=verrou or None)

    def a_moi(v):
        """Un client ou un conducteur ne touche que les véhicules de son client."""
        if not v or g.u.staff:
            return bool(v)
        if not g.u.client_id:  # conducteur de l'entreprise : ses propres véhicules, pas ceux des clients
            return g.u.role == "conducteur" and not v.data.get("client")
        return v.data.get("client") == g.u.client_id

    def vue(d):
        x = dict(d.data)
        if not g.u.staff:
            if d.coll == "clients":
                x.pop("note", None)
            if d.coll == "settings":
                for k in ("mailClients", "waClients", "waAdmin"):
                    x.pop(k, None)
        if g.u.role == "conducteur":
            if d.coll == "vehicles":
                for k in ("value", "buyPrice", *fiche.RESERVES):
                    x.pop(k, None)
                x["tasks"] = [{k: w for k, w in t.items() if k != "price"} for t in x.get("tasks") or []]
            if d.coll == "entries" and d.par != g.u.id:
                x.pop("cost", None)
            if d.coll == "clients":
                x = {"name": x.get("name")}
        return x | {"id": d.id, "_v": d.version, "_moi": d.par == g.u.id}

    @app.get("/api/etat")
    @acces()
    def etat():
        out = {}
        vs = {d.id for d in docs("vehicles") if a_moi(d)}
        for c in SCHEMAS:
            l = docs(c)
            if c == "remises":
                l = sorted(l, key=lambda d: d.data["quand"])[-500:]
            if not g.u.staff:
                if c in STAFF_LIT:
                    l = []
                elif c == "vehicles":
                    l = [d for d in l if d.id in vs]
                elif c == "clients":
                    l = [d for d in l if d.id == g.u.client_id]
                elif c != "settings":
                    l = [d for d in l if d.data.get("v") in vs]
            if c == "papiers" and g.u.role == "conducteur":
                l = [d for d in l if d.data["cat"] not in documents.RESERVES]
            out[c] = [vue(d) for d in l]
        moi = {"id": g.u.id, "sup": g.sup, "nom": g.u.nom, "role": g.u.role, "vus": list(g.s.scalars(select(Vu.cle).where(Vu.user_id == g.u.id)))}
        if g.u.role == "admin":
            moi["comptes"] = len(g.s.scalars(select(User.id).where(User.org_id == g.u.org_id, User.role != "console")).all())
            moi["abo"] = None if g.sup else abonnement.pour_client(g.s, g.u.org_id)
            if moi["abo"]:
                moi["abo"]["factures"] = facturation.pour_client(g.s, g.u.org_id)
        moi["console"] = bool(superadmin.droits(g.s, g.u))
        codes = {c.code: c.v for c in g.s.scalars(select(Code).where(Code.org_id == g.u.org_id, Code.genre == "acces")) if c.v in vs}
        return jsonify(moi=moi, fiche=fiche.publique, pneus=fiche.PNEUS, devises=monnaie.DEVISES, push=push.publique(), codes=codes, ia=ia.actif() and a_module("ia"), mail=courriels.actif(), wa=whatsapp.actif() and a_module("whatsapp"), modules=[m for m in offre.MODULES if a_module(m)], docs=out,
                       gps=gps.publics(g.s, g.u.org_id, vs) if g.u.role != "conducteur" and a_module("gps") else {})

    @app.post("/api/vu")
    @acces()
    def vu():
        k = (request.get_json(silent=True) or {}).get("cle")
        if k not in ("guide", "pas", "appli", "notif"):
            raise Refus("Demande invalide.")
        if not g.s.get(Vu, (g.u.id, k)):
            g.s.add(Vu(org_id=g.u.org_id, user_id=g.u.id, cle=k))
            try:
                g.s.commit()
            except IntegrityError:
                g.s.rollback()
        return jsonify(ok=True)

    def saisi_hors_reseau(ms):
        """Heure de saisie d'un envoi différé : 7 jours au plus, jamais dans le futur."""
        if not isinstance(ms, (int, float)) or isinstance(ms, bool) or not time.time() - 7 * 86400 < ms / 1000 < time.time() - 5:
            return None
        return datetime.fromtimestamp(ms / 1000)

    @app.post("/api/push")
    @acces()
    def push_abonner():
        c = request.get_json(silent=True) or {}
        sub = c.get("sub")
        if not push.valide(sub):
            raise Refus("Cet appareil ne permet pas les notifications.")
        i = empreinte(sub["endpoint"])
        neuf = not g.s.get(Abonnement, i)
        g.s.merge(Abonnement(id=i, org_id=g.u.org_id, user_id=g.u.id, sub={"endpoint": sub["endpoint"], "keys": {k: sub["keys"][k] for k in ("p256dh", "auth")}}))
        for a in g.s.scalars(select(Abonnement).where(Abonnement.user_id == g.u.id).order_by(Abonnement.cree.desc()).offset(10)).all():
            g.s.delete(a)
        g.s.commit()
        if neuf or c.get("essai"):
            freiner(f"push:{g.u.id}", 10)
            push.envoyer(g.s, [g.s.get(Abonnement, i)], "Notifications activées", "Vous serez prévenu ici des échéances et des alertes.", "/", "essai")
        return jsonify(ok=True)

    @app.delete("/api/push")
    @acces()
    def push_retirer():
        a = g.s.get(Abonnement, empreinte(str((request.get_json(silent=True) or {}).get("endpoint"))))
        if a and a.user_id == g.u.id:
            g.s.delete(a)
            g.s.commit()
        return jsonify(ok=True)

    def a_module(m):
        return m not in (g.offre.sans or [])

    def exiger(m):
        if not a_module(m):
            raise Refus(f"Le module « {offre.MODULES[m]} » n'est pas inclus dans votre offre.", 403)

    def place(n=1):
        mx = g.offre.max_vehicules
        if mx is not None and len(docs("vehicles")) + n > mx:
            raise Refus(f"Votre offre est limitée à {mx} véhicules. Contactez votre fournisseur pour l'augmenter.", 403)

    def verifier_ecriture(coll, id):
        if coll in ("campagnes", "scans", "pieces", "mouvements"):
            exiger("inventaire")
        if coll not in SCHEMAS or not ID.match(id):
            abort(404)
        if coll == "settings" and (g.u.role != "admin" or id != "main") or coll in STAFF_ECRIT and not g.u.staff:
            raise Refus("Votre accès ne permet pas cette action.", 403)

    @app.put("/api/<coll>/<id>")
    @acces()
    def ecrire(coll, id):
        verifier_ecriture(coll, id)
        corps = request.get_json(silent=True) or {}
        ancien, u = lire(coll, id, True), g.u
        try:
            data = nettoyer(SCHEMAS[coll], corps.get("data"))
        except Invalide as e:
            raise Refus(f"Donnée refusée. {e}.")
        if ancien and coll in IMMUABLE:
            raise Refus("Cet enregistrement est définitif.", 403)
        vehicule = None
        if coll in LIEES:
            v = vehicule = lire("vehicles", data["v"], coll in ("bookings", "remises"))
            if not a_moi(v):
                raise Refus("Véhicule introuvable.", 404)
            if not u.staff:
                if ancien and (ancien.par != u.id or not a_moi(lire("vehicles", ancien.data["v"]))):
                    raise Refus("Vous ne pouvez modifier que vos propres saisies.", 403)
                if coll == "issues":
                    data["done"] = ancien.data.get("done", "") if ancien else ""
                    data["pieces"] = ancien.data.get("pieces", "") if ancien else ""
        if coll == "bookings":
            if data["to"] < data["from"]:
                raise Refus("La fin précède le début.")
            for b in docs("bookings"):
                if b.id != id and b.data["v"] == data["v"] and b.data["from"] <= data["to"] and b.data["to"] >= data["from"]:
                    raise Refus(f"Ce véhicule vient d'être réservé par {b.data['who']} sur ces dates.", 409)
        if coll == "vehicles":
            if data["client"] and not lire("clients", data["client"]):
                data["client"] = ""
            if not u.staff:  # seul le relevé de compteur est accepté
                if not a_moi(ancien):
                    raise Refus("Véhicule introuvable.", 404)
                a = ancien.data
                if data["km"] is None or not data["kmDate"] or data["kmDate"] > (date.today() + timedelta(days=1)).isoformat() or data["kmDate"] < (a.get("kmDate") or "") or data["km"] < (a.get("km") or 0):
                    raise Refus("Relevé refusé : il est inférieur ou antérieur au dernier.")
                data = {**a, "km": data["km"], "kmDate": data["kmDate"]}
        if coll == "vehicles" and not ancien:
            place()
        g.saisi = saisi_hors_reseau(corps.get("saisi"))
        parc.regles(o, coll, id, data, ancien, vehicule)
        if ancien and corps.get("version") != ancien.version and (u.staff or coll != "vehicles"):
            raise Refus("Quelqu'un vient de modifier cette fiche. Elle a été rechargée, refaites votre changement.", 412)
        avant = ancien.data if ancien else {}
        if ancien:
            ancien.data, ancien.version = data, ancien.version + 1
            d = ancien
        else:
            d = Doc(org_id=u.org_id, coll=coll, id=id, data=data, version=1, par=u.id)
            g.s.add(d)
        try:
            tracer("Modification" if ancien else "Création", coll, id, data, ecarts(avant, data) if ancien else {})
            g.s.commit()
        except IntegrityError:
            g.s.rollback()
            raise Refus("Déjà enregistré. Rechargez la page.", 409)
        if coll == "issues" and not ancien and not u.staff:
            prevenir(data, lire("vehicles", data["v"]))
        return jsonify(vue(d))

    def prevenir(i, v):
        org_id, qui = g.u.org_id, g.u.nom
        dest = [x.email for x in g.s.scalars(select(User).where(User.org_id == g.u.org_id, User.role == "admin", User.actif))]
        t = f"{g.u.nom} a envoyé un signalement.\n\n{v.data['name']} {v.data.get('plate', '')}\n{i['what']}\nGravité : {i['sev']}\n{i['note']}\n\n{url_base()}/#pannes"
        threading.Thread(target=lambda: [courriels.envoyer(e, f"Signalement : {i['what']}", t) for e in dest] + [whatsapp.alerter(db, org_id, f"{v.data['name']} {v.data.get('plate', '')}, {i['what']}, signalé par {qui}")]).start()
        equipe = select(User.id).where(User.org_id == org_id, User.role.in_(("admin", "equipe")), User.id != g.u.id)
        push.pousser(db, equipe, f"Panne : {v.data['name']}", f"{i['what']} ({i['sev'].lower()}), signalé par {qui}", "/#pannes")

    @app.delete("/api/<coll>/<id>")
    @acces()
    def supprimer(coll, id):
        verifier_ecriture(coll, id)
        d = lire(coll, id, True)
        if coll in IMMUABLE:
            raise Refus("Cet enregistrement est définitif.", 403)
        if not d:
            return jsonify(ok=True)
        if coll in ("vehicles", "clients", "settings"):
            if g.u.role != "admin" or coll == "settings":
                raise Refus("Seul un administrateur peut supprimer cette fiche.", 403)
        elif not g.u.staff and (d.par != g.u.id or not a_moi(lire("vehicles", d.data["v"]))):
            raise Refus("Vous ne pouvez supprimer que vos propres saisies.", 403)
        if coll == "clients" and g.s.scalar(select(User.id).where(User.org_id == g.u.org_id, User.client_id == id, User.actif)):
            raise Refus("Ce client a encore des accès actifs. Désactivez-les d'abord dans l'onglet Accès.", 409)
        if coll == "vehicles":
            for t in (Code, Boitier, Position, EtatGps, Evenement):
                g.s.execute(delete(t).where(t.org_id == g.u.org_id, t.v == id))
        if coll == "pieces" and any(m.data["p"] == id for m in docs("mouvements")):
            raise Refus("Cette pièce a des mouvements de stock : elle reste au registre.", 409)
        g.s.delete(d)
        tracer("Suppression", coll, id, d.data, ecarts(d.data, {}))
        g.s.commit()
        return jsonify(ok=True)

    def tracer(action, coll, id, data, champs=None):
        v = id if coll == "vehicles" else data.get("v", "")
        noter(g.s, g.u.org_id, g.u.nom, action, coll, id, v, titre(coll, data), champs)

    def inviter_lien(x, marque):
        """Crée le lien d'accès et tente l'e-mail. Renvoie (lien, envoyé)."""
        j = creer_lien(g.s, x, 7)
        g.s.commit()
        l = f"{url_base()}/acces/{j}"
        return l, courriels.envoyer(x.email, f"Votre accès {marque}", f"Bonjour {x.nom},\n\n{marque} vous ouvre un accès au suivi de vos véhicules. Choisissez votre mot de passe avec ce lien, valable 7 jours :\n{l}", marque)

    o = SimpleNamespace(prod=prod, entrer=entrer, exiger=exiger, place=place, inviter_lien=inviter_lien, email_ok=email_ok, freiner=freiner, app=app, db=db, Refus=Refus, acces=acces, docs=docs, lire=lire, a_moi=a_moi, tracer=tracer, url_base=url_base, empreinte=empreinte, quota_ia=lambda: quota_ia())
    parc.brancher(o)
    patron.brancher(o)
    documents.brancher(o)
    amendes.brancher(o)
    securite.brancher(o)
    importer.brancher(o)
    whatsapp.brancher(o)
    site.brancher(o)
    superadmin.brancher(o)
    facturation.brancher(o)
    audit.brancher(o)
    rapport.brancher(o)

    @app.get("/api/export")
    @acces("admin")
    def exporter():
        r = jsonify(entreprise=g.u.org.nom, date=date.today().isoformat(), donnees={c: [d.data | {"id": d.id} for d in docs(c)] for c in [*SCHEMAS, "audits"]})
        r.headers["Content-Disposition"] = "attachment; filename=carnet-flotte.json"
        return r

    # ---------- accès
    def fiche_acces(x):
        return {"id": x.id, "nom": x.nom, "email": x.email, "role": x.role, "client": x.client_id or "", "actif": x.actif, "attente": not x.mdp, "double": bool(securite.actif(g.s, x)), "moi": x.id == g.u.id}

    def role_ok(c):
        r, cl = c.get("role"), c.get("client") or None
        if r not in ROLES:
            raise Refus("Rôle invalide.")
        if r in ("admin", "equipe"):
            return r, None
        if r == "conducteur" and not cl:
            return r, None
        if not isinstance(cl, str) or not ID.match(cl) or not lire("clients", cl):
            raise Refus("Choisissez le client auquel rattacher cet accès.")
        return r, cl

    def inviter(x):
        if (g.s.get(Super, x.id) or g.s.get(Agent, x.id)) and not g.sup:
            raise Refus("Ce compte est géré par le super admin.", 403)
        m = lire("settings", "main")
        l, ok = inviter_lien(x, (m.data.get("brand") if m else "") or g.u.org.nom)
        return jsonify(lien=l, envoye=ok)

    @app.get("/api/acces")
    @acces("admin")
    def acces_liste():
        return jsonify([fiche_acces(x) for x in g.s.scalars(select(User).where(User.org_id == g.u.org_id, User.role != "console").order_by(User.nom))])

    @app.post("/api/acces")
    @acces("admin")
    def acces_creer():
        freiner(f"inv:{g.u.org_id}", 60, 60)
        c = request.get_json(silent=True) or {}
        nom, (r, cl) = str(c.get("nom") or "").strip()[:120], role_ok(c)
        if not nom:
            raise Refus("Indiquez un nom.")
        x = User(org_id=g.u.org_id, email=email_ok(str(c.get("email") or "")), nom=nom, role=r, client_id=cl)
        g.s.add(x)
        try:
            g.s.flush()
        except IntegrityError:
            g.s.rollback()
            raise Refus("Cette adresse est déjà utilisée.", 409)
        tracer("Création", "acces", x.id, {"name": f"{x.nom} ({x.role})"})
        return inviter(x)

    def membre(id):
        x = g.s.get(User, id)
        if not x or x.org_id != g.u.org_id or x.role == "console":
            abort(404)
        return x

    @app.post("/api/acces/<int:id>/lien")
    @acces("admin")
    def acces_relancer(id):
        x = membre(id)
        if not x.actif:
            raise Refus("Réactivez d'abord cet accès.")
        return inviter(x)

    @app.put("/api/acces/<int:id>")
    @acces("admin")
    def acces_modifier(id):
        x, c = membre(id), request.get_json(silent=True) or {}
        if x.id == g.u.id:
            raise Refus("Vous ne pouvez pas modifier votre propre accès.")
        if (g.s.get(Super, x.id) or g.s.get(Agent, x.id)) and not g.sup:
            raise Refus("Ce compte est géré par le super admin.", 403)
        a = fiche_acces(x)
        x.role, x.client_id = role_ok(c)
        x.nom, x.actif = str(c.get("nom") or x.nom).strip()[:120] or x.nom, bool(c.get("actif"))
        if not x.actif:
            x.session_v += 1
            g.s.execute(delete(Lien).where(Lien.user_id == x.id))
        tracer("Modification", "acces", x.id, {"name": x.nom}, ecarts(a, fiche_acces(x)))
        g.s.commit()
        return jsonify(fiche_acces(x))

    # ---------- IA
    def quota_ia():
        exiger("ia")
        mois, quota = date.today().isoformat()[:7], int(os.getenv("IA_QUOTA_MENSUEL", "200"))
        g.s.execute(update(Org).where(Org.id == g.u.org_id, Org.ia_mois != mois).values(ia_mois=mois, ia_nb=0))
        n = g.s.execute(update(Org).where(Org.id == g.u.org_id, Org.ia_nb < quota).values(ia_nb=Org.ia_nb + 1)).rowcount
        g.s.commit()
        if not n:
            raise Refus("Le quota mensuel de l'expert IA est atteint.", 429)

    @app.post("/api/ia")
    @acces()
    def expert():
        if not ia.actif():
            raise Refus("L'expert IA n'est pas activé.", 503)
        if request.form.get("genre") == "question":  # seule la question part, jamais les données du parc
            q = request.form.get("texte", "").strip()[:300]
            if g.u.role != "admin" or not q:
                raise Refus("Votre accès ne permet pas cette action." if q else "Demande incomplète.", 403 if q else 400)
            quota_ia()
            try:
                return jsonify(resultat=ia.demander("question", q))
            except ia.ErreurIA as e:
                raise Refus(str(e), 502)
        genre, texte = request.form.get("genre"), request.form.get("texte", "").strip()[:3000]
        photos, lecture = [(n, request.files[k].read()) for k, n in (("image", "Photo"), ("image2", "Compteur")) if request.files.get(k)], genre in ("scan", "plein", "papier", "amende")
        if genre not in ("diag", "avis", "scan", "plein", "papier", "amende") or lecture and not photos or not lecture and not texte:
            raise Refus("Demande incomplète.")
        if not lecture:
            v = lire("vehicles", request.form.get("v", "")[:40])
            if not a_moi(v):
                raise Refus("Véhicule introuvable.", 404)
            de = lambda c: [d.data for d in docs(c) if d.data["v"] == v.id]
            texte = f"Véhicule : {ia.contexte(v.data, de('entries'), de('issues'))}\n\n{'Symptômes' if genre == 'diag' else 'Question'} : {texte}"
        quota_ia()
        try:
            return jsonify(resultat=ia.demander(genre, texte, photos))
        except ia.ErreurIA as e:
            raise Refus(str(e), 502)

    return app
