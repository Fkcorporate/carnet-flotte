"""Papiers des véhicules : aperçus, pages à l'écran et dossier PDF complet."""
import io
import logging
import os
import re
import threading
from datetime import date
from flask import Response, abort, g, jsonify
from PIL import Image, ImageOps
from sqlalchemy import select
from .models import Doc, Fichier, Org

log = logging.getLogger(__name__)
VERROU = threading.Lock()  # le lecteur de PDF ne supporte pas deux fils à la fois
MAX_PAGES = 40
# un seul document en cours par type : le plus récent remplace les autres
UNIQUES = ("Carte grise", "Assurance", "Visite technique", "Patente", "Carte de stationnement", "Vignette", "Carte de transport", "Dédouanement", "Garantie")
SUIVIS = ("Vignette", "Carte de transport", "Garantie", "Contrat", "Autre")  # les autres échéances ont déjà leur rappel
# argent et contrats : pas pour les conducteurs
RESERVES = ("Facture", "Contrat", "Bon de commande")
fr = lambda s: f"{s[8:]}/{s[5:7]}/{s[:4]}" if s else ""


def en_cours(L):
    """Documents valables aujourd'hui : le dernier de chaque type, et tous ceux qui n'ont pas de successeur."""
    der = {}
    for x in L:
        if x["cat"] in UNIQUES:
            k = (x["v"], x["cat"])
            if k not in der or cle(x) >= cle(der[k]):
                der[k] = x
    return [x for x in L if x["cat"] not in UNIQUES or der[(x["v"], x["cat"])] is x]


cle = lambda x: (x.get("expire") or "", x.get("date") or "")


def nb_pages(f):
    if f.mime != "application/pdf":
        return 1
    import pypdfium2 as pdfium
    with VERROU:
        d = pdfium.PdfDocument(f.donnees)
        try:
            return min(len(d), MAX_PAGES)
        finally:
            d.close()


def page(f, n, cote):
    """Page n en JPEG, au plus `cote` pixels de côté."""
    if f.mime == "application/pdf":
        import pypdfium2 as pdfium
        with VERROU:
            d = pdfium.PdfDocument(f.donnees)
            try:
                p = d[n]
                i = p.render(scale=min(cote / max(p.get_size()), 4)).to_pil().convert("RGB")
            finally:
                d.close()
    else:
        i = Image.open(io.BytesIO(f.donnees))
        if i.width * i.height > 40_000_000:
            raise ValueError("image trop grande")
        i.draft("RGB", (cote, cote))
        i = ImageOps.exif_transpose(i).convert("RGB")
        i.thumbnail((cote, cote))
    s = io.BytesIO()
    i.save(s, "JPEG", quality=84)
    return s.getvalue()


def couverture(org, v, L):
    from fpdf import FPDF
    P = os.path.join(os.path.dirname(__file__), "static", "fonts")
    x = lambda s: str(s or "").replace("\u202f", "\u00a0")
    d = FPDF(format="A4")
    for n, fic in (("T", "texte"), ("G", "gras"), ("H", "titre")):
        d.add_font(n, fname=f"{P}/{fic}.ttf")
    d.set_margins(18, 18)
    d.add_page()
    d.set_fill_color(12, 59, 70)
    d.rect(0, 0, 210, 62, "F")
    d.set_text_color(255, 255, 255)
    d.set_xy(18, 18)
    d.set_font("T", size=11)
    d.multi_cell(174, 6, x(org), align="L", new_x="LMARGIN", new_y="NEXT")
    d.set_font("H", size=26)
    d.multi_cell(174, 12, x(v.get("name")), align="L", new_x="LMARGIN", new_y="NEXT")
    d.set_font("T", size=12)
    d.multi_cell(174, 7, x("  ".join(z for z in (v.get("plate"), v.get("marque"), v.get("model")) if z)), align="L")
    d.set_text_color(16, 23, 25)
    d.set_xy(18, 74)
    d.set_font("G", size=13)
    d.cell(0, 8, f"Documents au {date.today():%d/%m/%Y}", new_x="LMARGIN", new_y="NEXT")
    auj = date.today().isoformat()
    for q in L:
        d.set_draw_color(213, 220, 222)
        d.line(18, d.get_y() + 1, 192, d.get_y() + 1)
        d.ln(3)
        d.set_font("G", size=11)
        d.multi_cell(174, 6, x(q["cat"] if q["name"] == q["cat"] else f"{q['cat']} : {q['name']}"), align="L", new_x="LMARGIN", new_y="NEXT")
        d.set_font("T", size=10)
        e = q.get("expire")
        d.multi_cell(174, 6, x(", ".join(z for z in (q.get("numero") and "N° " + q["numero"], e and ("expiré depuis le " if e < auj else "valable jusqu'au ") + fr(e)) if z) or "Sans date de fin"), align="L", new_x="LMARGIN", new_y="NEXT")
    return bytes(d.output())


def dossier(org, v, L, lire):
    """Un seul PDF : une couverture, puis chaque document."""
    import pypdfium2 as pdfium
    with VERROU:
        out = pdfium.PdfDocument.new()
        gardes = []

        def ajouter(b):
            s = pdfium.PdfDocument(b)
            gardes.append(s)
            out.import_pages(s, list(range(min(len(s), MAX_PAGES))))
        try:
            ajouter(couverture(org, v, L))
            for q in L:
                for i in (q["file"], q.get("file2")):
                    f = lire(i) if i else None
                    if not f:
                        continue
                    try:
                        if f.mime == "application/pdf":
                            ajouter(f.donnees)
                        else:
                            s, im = io.BytesIO(), ImageOps.exif_transpose(Image.open(io.BytesIO(f.donnees))).convert("RGB")
                            im.thumbnail((1700, 1700))
                            im.save(s, "PDF", resolution=max(im.size) / 11.0)
                            ajouter(s.getvalue())
                    except Exception as e:  # un fichier abîmé ou protégé ne bloque pas les autres
                        log.warning("Document %s laissé hors du dossier : %s", i, e)
            b = io.BytesIO()
            out.save(b)
            return b.getvalue()
        finally:
            for s in gardes:
                s.close()
            out.close()


def brancher(o):
    app, acces, Refus = o.app, o.acces, o.Refus

    def fichier(id):
        f = g.s.get(Fichier, id)
        if not f or f.org_id != g.u.org_id:
            abort(404)
        o.vehicule(f.v)
        return f

    @app.get("/api/fichiers/<id>/infos")
    @acces()
    def fichier_infos(id):
        f = fichier(id)
        try:
            n = nb_pages(f)
        except Exception:
            n = 0  # PDF protégé ou abîmé : l'écran propose de le télécharger
        return jsonify(n=n, mime=f.mime, taille=f.taille)

    @app.get("/api/fichiers/<id>/page/<int:n>")
    @acces()
    def fichier_page(id, n):
        f = fichier(id)
        if n >= MAX_PAGES:
            abort(404)
        try:
            return Response(page(f, n, 1700), mimetype="image/jpeg")
        except Exception:
            abort(404)

    @app.get("/api/dossier-documents/<v>")
    @acces()
    def dossier_documents(v):
        x = o.vehicule(v)
        L = [d.data | {"id": d.id} for d in g.s.scalars(select(Doc).where(Doc.org_id == g.u.org_id, Doc.coll == "papiers")) if d.data["v"] == v]
        L = [q for q in en_cours(L) if g.u.role != "conducteur" or q["cat"] not in RESERVES]
        if not L:
            raise Refus("Aucun document à réunir pour ce véhicule.", 404)
        L.sort(key=lambda q: (UNIQUES.index(q["cat"]) if q["cat"] in UNIQUES else 99, q["name"]))
        try:
            b = dossier(g.s.get(Org, g.u.org_id).nom, x.data, L[:40], lambda i: g.s.get(Fichier, i))
        except ImportError:
            raise Refus("Le dossier PDF demande un module en plus : envoyez aussi requirements.txt, puis redéployez.", 503)
        nom = re.sub(r"[^A-Za-z0-9]+", "-", x.data.get("plate") or x.data["name"]).strip("-") or "vehicule"
        return Response(b, mimetype="application/pdf", headers={"Content-Disposition": f"attachment; filename=documents-{nom}.pdf"})
