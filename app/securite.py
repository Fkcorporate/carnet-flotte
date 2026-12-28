"""Mot de passe, sessions et double vérification (codes à 6 chiffres, RFC 6238)."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote
import segno
from flask import g, redirect, render_template, request, session, url_for
from markupsafe import Markup
from sqlalchemy import update
from sqlalchemy.orm.attributes import flag_modified
from werkzeug.security import check_password_hash, generate_password_hash
from .journal import noter
from .models import Agent, Double, Reglage, Super, User

FACILES = ("motdepasse", "password", "azertyuiop", "qwertyuiop", "1234567890", "0123456789", "carnetflotte", "carnet-flotte")


def solide(m, *perso):
    """Message d'erreur, ou None si le mot de passe convient."""
    if len(m) < 10 or len(m) > 200:
        return "Choisissez un mot de passe d'au moins 10 caractères."
    b = m.lower()
    reste = b
    for x in (*FACILES, *(p.lower() for p in perso if p and len(p) >= 4)):
        reste = reste.replace(x, "")
    if len(set(b)) < 5 or len(reste) < 4:
        return "Ce mot de passe est trop facile à deviner. Essayez trois mots sans rapport."
    return None


def code(secret, pas):
    h = hmac.new(secret, struct.pack(">Q", pas), hashlib.sha1).digest()
    d = h[-1] & 15
    return f"{(struct.unpack('>I', h[d:d + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


def secret(app, d):
    """La base ne garde qu'un numéro : sans SECRET_KEY, il ne permet pas de fabriquer un code."""
    return hmac.new(app.config["SECRET_KEY"].encode(), f"double:{d.user_id}:{d.sel}".encode(), hashlib.sha256).digest()[:20]


def ouverte(s):
    """La double vérification est coupée au départ : le super admin l'active dans sa console."""
    r = s.get(Reglage, "double")
    return bool(r and r.valeur == "oui")


def actif(s, u):
    d = s.get(Double, u.id)
    return d if d and d.actif and ouverte(s) else None


def brancher(o):
    app, Refus = o.app, o.Refus
    hache = lambda c: hashlib.sha256(f"secours:{c}".encode()).hexdigest()

    def accepte(d, saisi):
        """Vérifie un code et le consomme : un même code ne sert qu'une fois."""
        c = "".join(x for x in saisi.lower() if x.isalnum())[:20]
        if len(c) == 6 and c.isascii() and c.isdigit():
            t = int(time.time()) // 30
            for p in (t, t - 1, t + 1):
                if hmac.compare_digest(code(secret(app, d), p), c):
                    # la condition est dans la requête : deux envois simultanés ne passent pas tous les deux
                    return g.s.execute(update(Double).where(Double.user_id == d.user_id, Double.pas < p).values(pas=p)).rowcount == 1
            return False
        g.s.refresh(d, with_for_update=True)
        if d.actif and hache(c) in (d.secours or []):
            d.secours = [x for x in d.secours if x != hache(c)]
            flag_modified(d, "secours")
            return True
        return False

    def page(**k):
        d = g.s.get(Double, g.u.id)
        qr = cle = None
        if d and not d.actif:
            cle = base64.b32encode(secret(app, d)).decode()
            nom = o.site()["marque"]
            qr = Markup(segno.make(f"otpauth://totp/{quote(nom)}:{quote(g.u.email)}?secret={cle}&issuer={quote(nom)}", error="m").svg_inline(scale=5, border=3, dark="#101719", light="#fff"))
            cle = " ".join(cle[i:i + 4] for i in range(0, len(cle), 4))
        return render_template("securite.html", d=d, qr=qr, cle=cle, ouverte=ouverte(g.s), sup=g.sup, admin=g.u.role == "admin", **k)

    def moi():
        if not g.u:
            raise Refus("Connectez-vous.", 401)

    def confirmer():
        moi()
        o.freiner(f"mdp:{g.u.id}", 8)
        if not check_password_hash(g.u.mdp, request.form.get("actuel", "")[:200]):
            raise Refus("Mot de passe actuel incorrect.", 403)

    def trace(texte, u=None):
        u = u or g.u
        noter(g.s, u.org_id, g.u.nom, "Modification", "acces", u.id, resume=texte)

    @app.get("/securite")
    def securite():
        if not g.u:
            return redirect(url_for("connexion"))
        return page(exige="console" in request.args)

    @app.post("/securite/mdp")
    def securite_mdp():
        confirmer()
        m = request.form.get("mdp", "")
        if e := solide(m, g.u.nom, g.u.email.split("@")[0]):
            return page(erreur=e), 400
        g.u.mdp = generate_password_hash(m)
        g.u.session_v += 1
        trace(f"{g.u.nom} a changé son mot de passe")
        g.s.commit()
        session["v"] = g.u.session_v
        return page(message="Mot de passe changé. Vos autres appareils sont déconnectés.")

    @app.post("/securite/sessions")
    def securite_sessions():
        moi()
        g.u.session_v += 1
        g.s.commit()
        session["v"] = g.u.session_v
        return page(message="Vos autres appareils sont déconnectés.")

    @app.post("/securite/double/preparer")
    def double_preparer():
        confirmer()
        if not ouverte(g.s):
            raise Refus("La double vérification n'est pas proposée pour le moment.", 403)
        if actif(g.s, g.u):
            raise Refus("La double vérification est déjà active.", 409)
        d = g.s.get(Double, g.u.id)
        if not d:
            d = Double(user_id=g.u.id, org_id=g.u.org_id)
            g.s.add(d)
        d.sel, d.actif, d.pas, d.secours = secrets.token_hex(16), False, 0, []
        g.s.commit()
        return redirect(url_for("securite") + "#double")

    @app.post("/securite/double/activer")
    def double_activer():
        moi()
        o.freiner(f"2fa:{g.u.id}", 8)
        d = g.s.get(Double, g.u.id)
        if not d or d.actif or not ouverte(g.s):
            raise Refus("Recommencez depuis la page Sécurité.", 409)
        saisi = request.form.get("code", "")
        if not saisi.replace(" ", "").isdigit() or not accepte(d, saisi):
            g.s.rollback()
            return page(erreur="Code incorrect. Vérifiez que l'heure du téléphone est réglée automatiquement."), 400
        brut = [secrets.token_hex(5) for _ in range(8)]
        g.s.refresh(d)
        d.actif, d.secours = True, [hache(c) for c in brut]
        g.u.session_v += 1  # les autres appareils devront passer par le code
        trace(f"{g.u.nom} a activé la double vérification")
        g.s.commit()
        session["v"], session["double"] = g.u.session_v, int(time.time())
        return page(secours=[f"{c[:5]}-{c[5:]}" for c in brut])

    @app.post("/securite/double/retirer")
    def double_retirer():
        confirmer()
        d = actif(g.s, g.u)
        if not d or not accepte(d, request.form.get("code", "")):
            g.s.rollback()
            raise Refus("Code incorrect.", 403)
        g.s.delete(d)
        trace(f"{g.u.nom} a retiré sa double vérification")
        g.s.commit()
        session.pop("double", None)
        return page(message="Double vérification retirée.")

    @app.route("/verification", methods=["GET", "POST"])
    def verification():
        a = session.get("attente") or [0, 0, 0]
        u = g.s.get(User, a[0]) if a[2] > time.time() - 600 else None
        d = actif(g.s, u) if u and u.actif and u.session_v == a[1] else None
        if not d:
            session.pop("attente", None)
            return redirect(url_for("connexion"))
        err = None
        if request.method == "POST":
            o.freiner(f"2fa:{u.id}", 8)
            if accepte(d, request.form.get("code", "")):
                g.s.commit()
                return o.entrer(u, True)
            g.s.rollback()
            err = "Code incorrect ou déjà utilisé. Attendez le suivant."
        return render_template("page.html", vue="verification", titre="Vérification", erreur=err), 401 if err else 200

    @app.post("/api/acces/<int:id>/sansdouble")
    @o.acces("admin")
    def acces_sans_double(id):
        """Téléphone perdu : un autre administrateur retire la double vérification."""
        x = g.s.get(User, id)
        if not x or x.org_id != g.u.org_id or x.id == g.u.id:
            raise Refus("Accès introuvable.", 404)
        if g.s.get(Super, x.id) or g.s.get(Agent, x.id) and not g.sup:
            raise Refus("Ce compte est géré par le super admin.", 403)
        if d := g.s.get(Double, x.id):
            g.s.delete(d)
            x.session_v += 1
            trace(f"Double vérification de {x.nom} retirée", x)
            g.s.commit()
        return {"ok": True}
