#!/usr/bin/env bash
# Regenerate the ProConnect allowlist and open a PR on proconnect-gouv/api-partenaires.
#
#   EO_ALLOWLIST_TOKEN=... ./scripts/proconnect_allowlist_pr.sh [--dry-run] [--list-dropped]
#
# 1. downloads the allowlist from Deploy Center (curl, bearer token), and the
#    defaced sites (compromission=defiguration) from the Suite territoriale export
# 2. clones the fork and cuts a new dated branch from upstream's main
# 3. validates the download against the upstream production file
# 4. drops the not_allowed and to_be_validated categories, and the defaced sites
#    (logged, deployed or not), then renames our "live" and "manual" sources to
#    api-partenaires' "routed"
# 5. commits the result to that branch, pushes it to the fork and opens the PR
#    upstream
#
# The fork's main is never touched: the branch starts from upstream/main itself.
#
# --dry-run stops before step 5's commit, push and PR: the filtered file is left
# in the clone (printed at the end), with the PR body next to it.
#
# --list-dropped prints every domain of the dropped categories, with how many of
# its rows the filter kept (deployed, live and manual rows are kept) and their
# sources in our file, then stops before step 5
# like --dry-run.
#
# Environment:
#   EO_ALLOWLIST_TOKEN  bearer token for the Deploy Center allowlist (required)
#   PROCONNECT_FORK     fork to push the branch to (default sylvinus/api-partenaires)
#   WORK_DIR            working directory (default: a new temporary directory)
#
# Needs: curl, git, python3, gh (logged in, able to push to the fork).

set -euo pipefail

DRY_RUN=0
LIST_DROPPED=0
for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        --list-dropped) LIST_DROPPED=1 ;;
        *) echo "Usage: $0 [--dry-run] [--list-dropped]" >&2; exit 2 ;;
    esac
done

: "${EO_ALLOWLIST_TOKEN:?EO_ALLOWLIST_TOKEN is not set}"

URL="https://operateurs.suite.anct.gouv.fr/api/v1.0/proconnect/oidc_providers.yaml"
HACKED_URL="https://suiteterritoriale.anct.gouv.fr/api/rcpnt/actions-export?action=site-compromis&scope=all"
UPSTREAM="proconnect-gouv/api-partenaires"
FORK="${PROCONNECT_FORK:-sylvinus/api-partenaires}"
TARGET="config/anct/oidc_providers.production.yaml"
DROP="not_allowed,to_be_validated"

SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="${WORK_DIR:-$(mktemp -d)}"
BRANCH="anct/allowlist-$(date +%Y-%m-%d-%H%M)"

mkdir -p "$WORK"
# Absolute: the script changes directory into the clone below.
WORK="$(cd "$WORK" && pwd)"
echo "Working in $WORK"

# 1. Download. The token goes through a curl config on stdin, not the arguments,
# so it does not show up in `ps`.
echo "Downloading the allowlist..."
if ! curl --fail-with-body --silent --show-error --location --compressed \
    --retry 3 --retry-delay 15 --max-time 600 \
    --write-out 'HTTP %{http_code}, %{size_download} bytes, %{time_total}s\n' \
    --config - --output "$WORK/response.yaml" "$URL" <<EOF
header = "Authorization: Bearer ${EO_ALLOWLIST_TOKEN}"
EOF
then
    echo "Download failed, start of the response body:" >&2
    head -c 1000 "$WORK/response.yaml" >&2 || true
    exit 1
fi
if [ "$(head -n 1 "$WORK/response.yaml")" != "oidc_providers:" ]; then
    echo "Unexpected response, not an oidc_providers file:" >&2
    head -c 500 "$WORK/response.yaml" >&2
    exit 1
fi
echo "Downloaded $(grep -c '^      - domain:' "$WORK/response.yaml") rows."

# Defaced sites, as the <site><TAB><reason> TSV filter_proconnect_allowlist.py
# reads. Only "defiguration": the other values (injection, injection_probable)
# leave the site in place, so the domain still belongs to the collectivite.
echo "Downloading the compromised sites..."
curl --fail --silent --show-error --location --retry 3 --max-time 120 \
    --output "$WORK/compromised_sites.csv" "$HACKED_URL"
python3 - "$WORK/compromised_sites.csv" >"$WORK/hacked_sites.tsv" <<'PY'
import csv
import sys
from urllib.parse import urlsplit

with open(sys.argv[1], encoding="utf-8-sig", newline="") as handle:
    reader = csv.DictReader(handle, delimiter=";")
    missing = {"compromission", "site_internet", "libelle"} - set(reader.fieldnames or ())
    if missing:
        sys.exit(f"Compromised sites export: missing columns {sorted(missing)}")
    for row in reader:
        if row["compromission"] != "defiguration":
            continue
        site = row["site_internet"].strip()
        host = urlsplit(site if "://" in site else f"https://{site}").hostname
        if not host:
            print(f"Defaced site without a usable URL, skipped: {row}", file=sys.stderr)
            continue
        print(f"{host}\tdefiguration ({' '.join(row['libelle'].split())})")
PY
echo "$(wc -l <"$WORK/hacked_sites.tsv" | tr -d ' ') defaced sites."

# 2. Clone of the fork, new branch cut from upstream's main. The fork's own main is
# never read, moved or pushed to.
echo "Cloning $FORK and branching from $UPSTREAM main..."
gh repo clone "$FORK" "$WORK/api-partenaires" -- --quiet
cd "$WORK/api-partenaires"
# gh already adds this remote when it clones a fork.
git remote get-url upstream >/dev/null 2>&1 ||
    git remote add upstream "https://github.com/$UPSTREAM.git"
git fetch --quiet upstream main
git checkout --quiet -b "$BRANCH" upstream/main

# 3. Validate against what upstream serves today. The report exits 1 when a
# domain is not_allowed, which the filter removes next, and 2 when it could not
# parse a line (the categories would not cover the whole file): that stops here.
echo "Validating..."
cp "$TARGET" "$WORK/base.yaml"
# A crash also exits 1: without this, a reused WORK_DIR would feed the filter the
# previous run's categories.
rm -f "$WORK/categories.csv"
set +e
python3 "$SCRIPTS/validate_proconnect_allowlist.py" \
    --base "$WORK/base.yaml" --head "$WORK/response.yaml" \
    --csv "$WORK/categories.csv" >"$WORK/report.txt"
status=$?
set -e
if [ "$status" -gt 1 ]; then
    cat "$WORK/report.txt" >&2
    echo "The validator failed (exit $status)." >&2
    exit 1
fi
sed -n '1,/^-\{20,\}/p' "$WORK/report.txt" | sed '$d'

# 4. Filter.
echo "Filtering (dropping $DROP)..."
python3 "$SCRIPTS/filter_proconnect_allowlist.py" \
    --head "$WORK/response.yaml" --categories "$WORK/categories.csv" \
    --drop "$DROP" --hacked "$WORK/hacked_sites.tsv" --out "$TARGET" 2>&1 |
    tee "$WORK/filter.txt"

# Our route writes "live" (an active subscription sends it) and "manual" (added
# by a superuser). api-partenaires knows neither: their "routed" is the
# human-vouched exception (no fiche, no DILA check), so both become "routed" in
# the PR. Only the source lines change; every other byte is kept.
python3 - "$TARGET" <<'PY'
import sys

path = sys.argv[1]
with open(path, encoding="utf-8") as handle:
    lines = handle.readlines()
renamed = {
    "        source: live\n": "        source: routed\n",
    "        source: manual\n": "        source: routed\n",
}
with open(path, "w", encoding="utf-8") as handle:
    handle.writelines(renamed.get(line, line) for line in lines)
PY

# Filtering report: what each category lost, then what changes against upstream.
# Also writes the domains of the dropped categories to dropped_domains.txt.
python3 - "$WORK/response.yaml" "$TARGET" "$WORK/base.yaml" "$WORK/categories.csv" \
    "$DROP" "$WORK/dropped_domains.txt" >"$WORK/filtering_report.txt" <<'PY'
import csv
import re
import sys
from collections import Counter

response, filtered, base, categories, drop, dropped_out = sys.argv[1:7]


def read_rows(path):
    rows, uid, domain = {}, None, None
    for line in open(path, encoding="utf-8"):
        if line.startswith("  - uid:"):
            uid, domain = line.split(":", 1)[1].strip().strip('"'), None
        elif m := re.match(r"      - domain: (\S+)", line):
            domain = m.group(1)
            rows[(uid, domain)] = {}
        elif domain and (m := re.match(r"        (\w+): (.*)", line)):
            rows[(uid, domain)][m.group(1)] = m.group(2).strip()
    return rows


by_domain = {r["domain"]: r for r in csv.DictReader(open(categories, encoding="utf-8"))}
category = {d: r["category"] for d, r in by_domain.items()}
head, new, old = read_rows(response), read_rows(filtered), read_rows(base)

kept = Counter(category[d] for _, d in new)
dropped = Counter(category[k[1]] for k in head if k not in new)
print("Rows by category (kept / dropped by the filter):")
for name in sorted(set(kept) | set(dropped)):
    print(f"  {name:<26} {kept[name]:>9,} {dropped[name]:>9,}")
print(f"  {'total':<26} {len(new):>9,} {sum(dropped.values()):>9,}")
# What the "routed" rows of the PR were in our file.
vouched = Counter(head[k].get("source") for k in new if new[k].get("source") == "routed")
print(
    "  routed rows in the PR, by source in our file: "
    + (", ".join(f"{n:,} {s}" for s, n in sorted(vouched.items())) or "none")
)

added = set(new) - set(old)
removed = set(old) - set(new)
changed = {k for k in set(new) & set(old) if new[k] != old[k]}
source_changes = Counter(
    (old[k].get("source"), new[k].get("source"))
    for k in changed
    if old[k].get("source") != new[k].get("source")
)
fiche_changes = sum(
    1 for k in changed if any(old[k].get(f) != new[k].get(f) for f in ("fiche", "siret"))
)
print()
print(f"Against upstream main: {len(old):,} rows -> {len(new):,}")
print(f"  added   {len(added):>7,}  by source {dict(Counter(new[k].get('source') for k in added))}")
print(f"  removed {len(removed):>7,}  by source {dict(Counter(old[k].get('source') for k in removed))}")
print(f"  changed {len(changed):>7,}  source changes {dict(source_changes)}")
print(f"                   fiche or siret changes {fiche_changes:,}")
if removed:
    print()
    domains = sorted({domain for _, domain in removed})
    print(f"Removed rows leave the allowlist: {len(removed)} rows, {len(domains)} domains, first 15:")
    for domain in domains[:15]:
        print(f"  {domain}")

# Domains of the dropped categories, in the validator's order (category, name).
drop_set = set(drop.split(","))
head_rows = Counter(d for _, d in head)
new_rows = Counter(d for _, d in new)
sources = {}
for (_, d), fields in head.items():
    sources.setdefault(d, set()).add(fields.get("source", "?"))
listed = [r for r in by_domain.values() if r["category"] in drop_set]
width = max((len(r["domain"]) for r in listed), default=0)
with open(dropped_out, "w", encoding="utf-8") as out:
    out.write(f"Domains in {', '.join(sorted(drop_set))}: {len(listed):,}\n")
    out.write(
        f"  {'category':<16} {'domain':<{width}} {'kept':^9} deployed  "
        f"{'sources':<16} reason\n"
    )
    for r in listed:
        d = r["domain"]
        detail = f" ({r['detail']})" if r["detail"] else ""
        out.write(
            f"  {r['category']:<16} {d:<{width}} {new_rows[d]:>4}/{head_rows[d]:<4} "
            f"{r['deployed']:<9} {'+'.join(sorted(sources.get(d, ()))):<16} "
            f"{r['reason']}{detail}\n"
        )
PY
echo
cat "$WORK/filtering_report.txt"
echo
if [ "$LIST_DROPPED" -eq 1 ]; then
    cat "$WORK/dropped_domains.txt"
    echo
    echo "Listing only: nothing committed, pushed or opened. Files are in $WORK"
    exit 0
fi

# Upstream's schema (src/allowlist/index.ts in api-partenaires) rejects the whole
# file for a single bad row: only dila, candidate and routed, and a fiche on dila
# and candidate rows. Category filtering does not check this (a commune without a
# valid fiche URL yields a candidate row without one), so check before proposing.
python3 - "$TARGET" <<'PY'
import re
import sys

bad, domain, fields = [], None, {}


def check():
    if domain is None:
        return
    source = fields.get("source")
    if source not in ("dila", "candidate", "routed"):
        bad.append(f"{domain}: source {source!r}")
    elif source != "routed" and "fiche" not in fields:
        bad.append(f"{domain}: {source} row without a fiche")


for line in open(sys.argv[1], encoding="utf-8"):
    if m := re.match(r"      - domain: (\S+)", line):
        check()
        domain, fields = m.group(1), {}
    elif domain and (m := re.match(r"        (\w+): (.*)", line)):
        fields[m.group(1)] = m.group(2).strip()
    elif not line.startswith("        "):
        check()
        domain = None
check()
if bad:
    print(f"{len(bad)} row(s) api-partenaires' schema would reject:", file=sys.stderr)
    for problem in bad[:50]:
        print(f"  {problem}", file=sys.stderr)
    sys.exit(1)
PY

# 5. Commit and PR.
if git diff --quiet -- "$TARGET"; then
    echo "No change against upstream main, nothing to propose."
    exit 0
fi
git diff --stat -- "$TARGET"

TITLE="🔧(anct) regenerate the proconnect allowlist"
{
    echo "Regenerated from Deploy Center on $(date +%Y-%m-%d)."
    echo
    echo "Categories dropped: ${DROP//,/, }. Deployed rows and \`routed\` rows"
    echo "(live, or added by an ANCT admin) are kept, except the sites detected"
    echo "as defaced (listed below). Defaced sites come from the Suite territoriale"
    echo "export, compromission \`defiguration\`:"
    echo "$HACKED_URL"
    echo
    echo '```'
    # The report's RESULT lines say the deny list must be removed; it has been.
    sed -n '1,/RESULT/p' "$WORK/report.txt" | sed '$d'
    cat "$WORK/filter.txt"
    echo
    cat "$WORK/filtering_report.txt"
    echo '```'
} >"$WORK/pr_body.md"

if [ "$DRY_RUN" -eq 1 ]; then
    echo
    echo "Dry run: nothing committed, pushed or opened."
    echo "  filtered file  $WORK/api-partenaires/$TARGET"
    echo "  PR body        $WORK/pr_body.md"
    echo "  full report    $WORK/report.txt"
    echo "  categories     $WORK/categories.csv"
    echo
    echo "To open the PR from this clone:"
    echo
    printf '  cd %q\n' "$WORK/api-partenaires"
    printf '  git add -- %q\n' "$TARGET"
    printf '  git commit -m %q\n' "$TITLE"
    printf '  git push origin %q\n' "$BRANCH"
    printf '  gh pr create --repo %q --base main --head %q --title %q --body-file %q\n' \
        "$UPSTREAM" "${FORK%%/*}:$BRANCH" "$TITLE" "$WORK/pr_body.md"
    echo
    echo "Or run the script again without --dry-run (it downloads again)."
    exit 0
fi

git add -- "$TARGET"
git commit --quiet -m "$TITLE"
git push --quiet origin "$BRANCH"

gh pr create --repo "$UPSTREAM" --base main --head "${FORK%%/*}:$BRANCH" \
    --title "$TITLE" --body-file "$WORK/pr_body.md"

echo "Done. Files are in $WORK"
