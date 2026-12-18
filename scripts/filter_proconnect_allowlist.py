#!/usr/bin/env python3
"""
Retire des categories entieres d'une liste d'autorisation api-partenaires.

Sert a ramener une grosse PR a ce qu'un relecteur acceptera sans discuter ::

    python validate_proconnect_allowlist.py --base b.yaml --head h.yaml --csv c.csv
    python filter_proconnect_allowlist.py --head h.yaml --categories c.csv \\
        --drop not_allowed,to_be_validated --hacked hacked.tsv --out submit.yaml

Ce script ne decide rien. Tout ce qu'il sait vient du CSV produit par
validate_proconnect_allowlist.py: la categorie de chaque domaine, et s'il est
deja deploye. Il ne relit ni l'annuaire DILA, ni le COG, ni le fichier de base,
et ne refait aucun classement. C'est voulu: le fichier a auditer est le
validateur, celui-ci ne fait que decouper.

La grammaire du fichier YAML n'est pas non plus reecrite ici: ``scan_allowlist``
est importe du validateur, pour qu'il n'existe qu'une seule definition de ce a
quoi ressemble une liste.

Trois choses que le filtrage ne fera pas:

- il ne supprime jamais un fournisseur, meme s'il perd tous ses domaines. L'uid
  est la poignee d'api-partenaires sur un fournisseur, et le supprimer est un
  changement different de le vider; un tel fournisseur recoit un ``[]`` explicite,
  car une cle nue se relit comme null et leur schema attend un tableau;
- il ne supprime jamais un domaine deja deploye (colonne ``deployed`` du CSV),
  quelle que soit sa categorie. Sur la PR pour laquelle ceci a ete ecrit, 117 des
  159 domaines en production sont classes ``reconstructible``: un filtre naif
  aurait donc coupe du courrier qui fonctionne aujourd'hui;
- il ne supprime jamais une entree ``source: live`` ou ``source: manual`` de
  ``--head``, quelle que soit sa categorie, sauf ``not_allowed`` quand ``--drop``
  le retire (la CI d'api-partenaires le refuse quelle que soit la source). Un
  humain s'en porte garant. ``live``: le domaine est deja rattache au fournisseur
  chez nous, et api-partenaires refuse de rattacher un domaine absent de la liste
  deployee (``attached_email_domain_not_allowed``): le retirer le rendrait
  impossible a rattacher de nouveau apres un detachement. (L'ancien PATCH, lui,
  verifiait TOUS les domaines de la liste: un seul domaine rattache absent
  bloquait tout le fournisseur.) ``manual``: un superutilisateur l'a ajoute a la
  main, souvent a la demande d'un operateur; c'est la seule entree possible pour
  une organisation ``type=other``, qui n'a pas de fiche et n'est jamais dans la
  DILA.
  La regle vaut par couple (fournisseur, domaine): un domaine live chez l'un ne
  sauve pas la meme ligne chez un autre.

Les deux deviennent ``routed`` dans la PR (proconnect_allowlist_pr.sh), le seul
libelle d'api-partenaires sans fiche ni controle DILA. Une liste generee avant
cette distinction ecrit ``routed`` pour ``live``: elle est lue comme telle.

Deux exceptions, qui jouent dans l'autre sens. La premiere: une entree non live
d'un domaine que plusieurs collectivites declarent a la DILA (colonne ``shared`` du
CSV, quelle que soit sa categorie) est retiree quand ce domaine est deja live chez
un autre fournisseur, meme s'il est deploye. Une entree ``manual`` ailleurs ne
compte pas: elle ne dit pas que l'autre fournisseur s'en sert. La seconde: les
domaines du TSV ``--hacked`` (sites detectes comme pirates, une ligne
``<site><TAB><raison>``; un "www." devant le site est ignore) sont retires quelle
que soit leur categorie, et meme s'ils sont deja deployes, live ou manual.
proconnect_allowlist_pr.sh le construit depuis l'export des sites compromis de
Suite territoriale. Chaque retrait est journalise (avec son etat deploye/live,
pour qu'on puisse aussi les detacher chez nous). ``--hacked`` est obligatoire,
sauf avec ``--no-hacked``.

Toute ligne conservee est recopiee octet pour octet: le diff ne contient que des
suppressions, jamais une reecriture.
"""

import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

from validate_proconnect_allowlist import CATEGORY_ORDER, scan_allowlist

_HOST_RE = re.compile(
    r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+"
)


def mail_domain(host):
    """Le domaine de messagerie d'un site: le meme, sans "www." devant."""
    return host[4:] if host.startswith("www.") else host


def load_hacked(path):
    """Le TSV des sites pirates -> ``{domaine: [raisons]}``."""
    hacked = defaultdict(list)
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            line = line.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            host, tab, reason = line.partition("\t")
            host, reason = host.strip().lower(), reason.strip()
            if not tab or not reason or not _HOST_RE.fullmatch(host):
                raise SystemExit(
                    f"{path}:{number}: attendu '<site><TAB><raison>', recu {line!r}"
                )
            reasons = hacked[mail_domain(host)]
            if reason not in reasons:
                reasons.append(reason)
    return dict(hacked)


def load_categories(path):
    """Le CSV du validateur -> ``(categorie par domaine, deployes, partages)``."""
    categories, deployed, shared = {}, set(), set()
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = {"domain", "category", "deployed", "shared"} - set(
            reader.fieldnames or ()
        )
        if missing:
            raise SystemExit(
                f"{path}: colonnes manquantes {sorted(missing)}. "
                "Produire le fichier avec validate_proconnect_allowlist.py --csv."
            )
        for row in reader:
            categories[row["domain"]] = row["category"]
            if row["deployed"] == "yes":
                deployed.add(row["domain"])
            if row["shared"] == "yes":
                shared.add(row["domain"])
    if not categories:
        raise SystemExit(f"{path}: aucun domaine.")
    return categories, deployed, shared


# ``routed``: ce qu'une liste generee avant la distinction live/manual ecrit pour live.
LIVE_SOURCES = ("live", "routed")
VOUCHED_SOURCES = (*LIVE_SOURCES, "manual")


def entries_with_source(text, sources):
    """Les couples ``(fournisseur, domaine)`` dont la ``source`` est dans ``sources``."""
    return {
        (row.uid, row.domain)
        for row in scan_allowlist(text)
        if row.kind == "field"
        and row.uid is not None
        and row.match.group(1) == "source"
        and row.match.group(2) in sources
    }


def taken_elsewhere(text, shared):
    """Les couples ``(fournisseur, domaine)`` non live d'un domaine ``shared``
    que l'on route deja chez un autre fournisseur.

    Un domaine partage est declare a la DILA par plusieurs collectivites, quelle que
    soit sa categorie (deploye, reconstructible...). Chez le fournisseur qui le
    route, il reste. Ailleurs il n'a pas sa place: api-partenaires le refuse
    ("shared"), et le garder parce qu'il est deploye chez l'autre ne regle rien.
    Seul ``live`` compte: un ``manual`` chez l'autre ne dit pas qu'il le route.
    """
    live = entries_with_source(text, LIVE_SOURCES)
    live_uids = defaultdict(set)
    for uid, domain in live:
        live_uids[domain].add(uid)
    return {
        (row.uid, row.domain)
        for row in scan_allowlist(text)
        if row.kind == "domain"
        and row.uid is not None
        and row.domain in shared
        and (row.uid, row.domain) not in live
        and live_uids.get(row.domain, set()) - {row.uid}
    }


def filter_allowlist(
    text, keep, hacked=frozenset(), shared=frozenset(), denied=frozenset()
):
    """Reecrit une liste en ne gardant que les domaines de ``keep``.

    Les entrees ``live`` et ``manual`` sont gardees quoi qu'il arrive, sauf celles
    des domaines de ``hacked``, qui partent toujours (avec ou sans "www."), et
    celles des domaines de ``denied`` (``not_allowed`` retire par ``--drop``): la
    CI d'api-partenaires refuse un domaine de sa liste de refus quelle que soit sa
    source, et une seule ligne refusee bloque toute la PR. Les entrees non live
    d'un domaine de ``shared`` live chez un autre fournisseur partent aussi, meme
    deployees (voir :func:`taken_elsewhere`).
    """
    vouched = entries_with_source(text, VOUCHED_SOURCES)
    elsewhere = taken_elsewhere(text, shared)

    def kept(row):
        if mail_domain(row.domain) in hacked or (row.uid, row.domain) in elsewhere:
            return False
        if row.domain in keep:
            return True
        return (row.uid, row.domain) in vouched and row.domain not in denied

    # Premiere passe: quels fournisseurs ne gardent rien, et ont donc besoin de la
    # liste vide explicite sur leur ligne de cle. La seconde ecrit le fichier.
    survivors = defaultdict(int)
    for row in scan_allowlist(text):
        if row.kind == "uid":
            survivors.setdefault(row.uid, 0)
        elif row.kind == "domain" and row.uid is not None and kept(row):
            survivors[row.uid] += 1

    out = []
    for row in scan_allowlist(text):
        # Une entree s'etend sur plusieurs lignes (le domaine, puis ses champs):
        # elles partent toutes ensemble.
        if row.kind in ("domain", "field") and row.uid is not None:
            if not kept(row):
                continue
        if row.kind == "key" and row.uid is not None and not survivors[row.uid]:
            out.append(row.text.rstrip("\r\n").rstrip() + " []\n")
            continue
        out.append(row.text)
    return "".join(out)


def hacked_log(text, hacked, deployed):
    """Les lignes de journal des retraits "sites pirates", une par domaine."""
    live = entries_with_source(text, LIVE_SOURCES)
    entries = defaultdict(set)
    for row in scan_allowlist(text):
        if row.kind == "domain" and row.uid is not None:
            entries[mail_domain(row.domain)].add((row.uid, row.domain))
    lines = []
    for domain in sorted(hacked):
        reasons = ", ".join(hacked[domain])
        found = entries.get(domain)
        if not found:
            lines.append(f"  {domain}: absent de la liste ({reasons})")
            continue
        state = [
            "deploye" if any(d in deployed for _, d in found) else "non deploye",
            "live" if found & live else "non live",
        ]
        lines.append(
            f"  {domain}: {len(found)} entree(s) retiree(s), {', '.join(state)} "
            f"({reasons})"
        )
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--head", required=True, help="La liste a filtrer.")
    parser.add_argument(
        "--categories", required=True, help="Le CSV produit par le validateur."
    )
    parser.add_argument(
        "--drop",
        required=True,
        help="Categories a retirer, separees par des virgules, par exemple "
        "'not_allowed,to_be_validated'.",
    )
    parser.add_argument("--out", required=True, help="Ou ecrire le resultat.")
    hacked_group = parser.add_mutually_exclusive_group(required=True)
    hacked_group.add_argument(
        "--hacked", help="Le TSV des sites pirates a retirer (<site><TAB><raison>)."
    )
    hacked_group.add_argument(
        "--no-hacked",
        action="store_true",
        help="Ne pas retirer les sites pirates.",
    )
    args = parser.parse_args(argv)

    categories, deployed, shared = load_categories(args.categories)
    drop = {part.strip() for part in args.drop.split(",") if part.strip()}
    # Une categorie connue mais vide (aucun not_allowed, par exemple) ne retire
    # simplement rien.
    unknown = drop - set(CATEGORY_ORDER)
    if unknown:
        raise SystemExit(
            f"categorie inconnue: {sorted(unknown)}; "
            f"le validateur connait {sorted(CATEGORY_ORDER)}"
        )

    text = Path(args.head).read_text(encoding="utf-8")
    seen = {row.domain for row in scan_allowlist(text) if row.kind == "domain"}
    unclassified = seen - set(categories)
    if unclassified:
        raise SystemExit(
            f"{len(unclassified)} domaines de --head absents du CSV, "
            f"par exemple {sorted(unclassified)[:3]}. Le CSV ne vient pas de ce "
            "fichier: relancer le validateur dessus."
        )

    hacked = {} if args.no_hacked else load_hacked(args.hacked)
    keep = {d for d, c in categories.items() if c not in drop} | deployed
    elsewhere = taken_elsewhere(text, shared)
    denied = (
        {d for d, c in categories.items() if c == "not_allowed"}
        if "not_allowed" in drop
        else set()
    )
    result = filter_allowlist(text, keep, frozenset(hacked), shared, frozenset(denied))
    Path(args.out).write_text(result, encoding="utf-8")

    kept = len({row.domain for row in scan_allowlist(result) if row.kind == "domain"})
    # Hors sites pirates, qui partent meme deployes, live ou manual.
    spared = {mail_domain(d) for d in seen} - set(hacked)
    vouched = len(
        {
            d
            for _, d in entries_with_source(text, VOUCHED_SOURCES)
            if mail_domain(d) not in hacked
        }
        - keep
        - denied
    )
    sys.stderr.write(
        f"{args.out}: {kept} domaines conserves, {len(seen) - kept} retires "
        f"({len({d for d in deployed & seen if mail_domain(d) in spared})} deployes "
        f"conserves quoi qu'il arrive, {vouched} live ou manual conserves en plus)\n"
    )
    sys.stderr.write(
        f"Domaines deja live chez un autre fournisseur, retires ici: "
        f"{len(elsewhere)} entree(s)\n"
    )
    for uid, domain in sorted(elsewhere, key=lambda pair: (pair[1], pair[0])):
        sys.stderr.write(f"  {domain} ({uid})\n")
    if args.no_hacked:
        sys.stderr.write("Sites pirates: filtre desactive (--no-hacked).\n")
    else:
        sys.stderr.write(
            f"Sites pirates retires ({len(hacked)} dans {args.hacked}):\n"
        )
        sys.stderr.write("\n".join(hacked_log(text, hacked, deployed)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
