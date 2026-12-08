#!/usr/bin/env python3
"""relock.py -- recalcule requirements.txt pour une roue de Radicale.

    relock.py <radicale-X.whl> <version de python>

Les epingles encore acceptables ne bougent pas (uv les prefere), les autres
montent, un paquet devenu inutile sort. Imprime une ligne par changement, puis
`auto=true|false` :

  true   chaque epingle changee est une montee d'un paquet deja connu, publiee
         depuis AGE_MIN : la veille peut committer ;
  false  paquet nouveau, retrogradation ou version trop fraiche : c'est un
         nouveau code dans l'image, donc une relecture humaine.

Une montee ne retient que la roue `none-any`, donc un seul sha256. Les paquets de
GARDES ne sont pas exiges par Radicale et gardent leur epingle telle quelle.
Il faut `uv` dans le PATH.
"""
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

LOCK = Path("requirements.txt")
GARDES = ("bcrypt",)
AGE_MIN = timedelta(days=14)
PIN_RE = re.compile(r"^([A-Za-z0-9][\w.-]*)==([^\s;\\]+)", re.M)
BLOC_RE = re.compile(r"^([A-Za-z0-9][\w.-]*)==(\S+)((?: \\\n    --hash=sha256:[0-9a-f]{64})+)$", re.M)


def norm(nom):
    return re.sub(r"[-_.]+", "-", nom).lower()


def lire(texte):
    """{paquet: (version, sha256s)} ; refuse une epingle qu'il ne comprend pas."""
    pins = {norm(n): (v, tuple(re.findall(r"[0-9a-f]{64}", h))) for n, v, h in BLOC_RE.findall(texte)}
    if len(pins) != len(PIN_RE.findall(texte)) or not pins:
        raise ValueError("requirements.txt : une epingle n'a pas la forme nom==version + sha256")
    return pins


def rendre(texte, pins):
    """Le lockfile, commentaires de tete conserves."""
    tete = texte[:PIN_RE.search(texte).start()]
    return tete + "".join(
        f"{n}=={v}" + "".join(f" \\\n    --hash=sha256:{h}" for h in hs) + "\n" for n, (v, hs) in sorted(pins.items()))


def numeros(version):
    return tuple(map(int, version.split("."))) if re.fullmatch(r"\d+(\.\d+)*", version) else None


def juger(avant, apres, dates, maintenant):
    """(changements, auto). dates : {paquet change: publication de sa version}."""
    changements, auto = [], True
    for n in sorted(avant.keys() | apres.keys()):
        a, b = avant.get(n, (None,))[0], apres.get(n, (None,))[0]
        if a == b:
            continue
        if b is None:
            changements.append(f"{n} {a} retire")
        elif a is None:
            changements.append(f"{n} {b} ajoute, paquet nouveau")
            auto = False
        else:
            x, y, reserve = numeros(a), numeros(b), ""
            if x is None or y is None or y <= x:
                reserve = ", pas une montee"
            elif maintenant - dates[n] < AGE_MIN:
                # Une date, pas un age : l'issue n'est recommentee que si ce texte change.
                reserve = f", publie le {dates[n]:%Y-%m-%d}"
            changements.append(f"{n} {a} -> {b}{reserve}")
            auto = auto and not reserve
    return changements, auto


def roue(meta):
    """(sha256, date) de l'unique roue none-any d'une version PyPI."""
    r = [u for u in meta["urls"] if u["filename"].endswith("-none-any.whl") and not u["yanked"]]
    if len(r) != 1:
        raise ValueError(f"{meta['info']['name']} {meta['info']['version']} : {len(r)} roue(s) none-any, une attendue")
    return r[0]["digests"]["sha256"], datetime.fromisoformat(r[0]["upload_time_iso_8601"].replace("Z", "+00:00"))


def resoudre(wheel, python, pins):
    """{paquet: version} exige par la roue, epingles actuelles preferees."""
    with tempfile.TemporaryDirectory() as d:
        entree, sortie = Path(d, "in.txt"), Path(d, "out.txt")
        entree.write_text(f"radicale @ {Path(wheel).resolve().as_uri()}\n")
        sortie.write_text("".join(f"{n}=={v}\n" for n, (v, _) in pins.items()))
        subprocess.run(["uv", "pip", "compile", "--quiet", "--no-header", "--no-annotate", "--no-config",
                        "--python-version", python, "--only-binary", ":all:", "--no-emit-package", "radicale",
                        str(entree), "-o", str(sortie)], check=True)
        return {norm(n): v for n, v in PIN_RE.findall(sortie.read_text())}


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    texte = LOCK.read_text()
    avant = lire(texte)
    apres, dates = {n: avant[n] for n in GARDES if n in avant}, {}
    for n, v in resoudre(*argv, avant).items():
        if n in GARDES and n in avant and v != avant[n][0]:
            raise ValueError(f"{n} {v} exige, {avant[n][0]} epingle : montee manuelle")
        if n in avant and avant[n][0] == v:
            apres[n] = avant[n]
            continue
        with urllib.request.urlopen(f"https://pypi.org/pypi/{n}/{v}/json", timeout=60) as r:
            sha, publie = roue(json.load(r))
        apres[n], dates[n] = (v, (sha,)), publie
    changements, auto = juger(avant, apres, dates, datetime.now(timezone.utc))
    LOCK.write_text(rendre(texte, apres))
    print("\n".join(f"- {c}" for c in changements))
    print(f"auto={'true' if auto else 'false'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        print(f"relock: {e}", file=sys.stderr)
        sys.exit(1)
