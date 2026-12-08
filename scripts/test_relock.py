#!/usr/bin/env python3
"""Tests de relock.py : python3 scripts/test_relock.py"""
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import relock as r

H, VIEUX, FRAIS = "a" * 64, timedelta(days=30), timedelta(days=3)
T = datetime(2026, 12, 6, tzinfo=timezone.utc)
REEL = (Path(__file__).resolve().parent.parent / "requirements.txt").read_text()


def pins(**kw):
    return {n: (v, (H,)) for n, v in kw.items()}


class Jugement(unittest.TestCase):
    def auto(self, avant, apres, age=VIEUX):
        return r.juger(avant, apres, {n: T - age for n in apres}, T)

    def test_montee_connue(self):
        self.assertEqual(self.auto(pins(six="1.9"), pins(six="1.10")), (["six 1.9 -> 1.10"], True))

    def test_paquet_retire(self):
        self.assertTrue(self.auto(pins(six="1", a="1"), pins(a="1"))[1])

    def test_paquet_nouveau(self):
        self.assertFalse(self.auto(pins(libpass="1"), pins(passlib="1"))[1])

    def test_version_trop_fraiche(self):
        self.assertFalse(self.auto(pins(six="1.9"), pins(six="1.10"), FRAIS)[1])

    def test_retrogradation(self):
        self.assertFalse(self.auto(pins(six="1.10"), pins(six="1.9"))[1])

    def test_version_illisible(self):
        self.assertFalse(self.auto(pins(six="1.9"), pins(six="2.0rc1"))[1])

    def test_une_reserve_suffit(self):
        self.assertFalse(self.auto(pins(a="2", b="1"), pins(a="1", b="2"))[1])


class Lockfile(unittest.TestCase):
    def test_aller_retour_sur_le_vrai(self):
        self.assertEqual(r.rendre(REEL, r.lire(REEL)), REEL)

    def test_plusieurs_hashes(self):
        # Dependabot ecrit la roue ET l'archive source.
        t = REEL + f"zz==1.0 \\\n    --hash=sha256:{H} \\\n    --hash=sha256:{'b' * 64}\n"
        self.assertEqual(r.rendre(t, r.lire(t)), t)

    def test_hash_tronque(self):
        with self.assertRaises(ValueError):
            r.lire(REEL + f"zz==1.0 \\\n    --hash=sha256:{H} \\\n    --hash=sha256:abc\n")

    def test_epingle_sans_hash(self):
        with self.assertRaises(ValueError):
            r.lire(REEL + "intrus==1.0\n")


class Roue(unittest.TestCase):
    def meta(self, *noms, yanked=False):
        return {"info": {"name": "x", "version": "1"}, "urls": [
            {"filename": n, "yanked": yanked, "digests": {"sha256": H}, "upload_time_iso_8601": "2026-01-01T00:00:00Z"} for n in noms]}

    def test_choix(self):
        self.assertEqual(r.roue(self.meta("x-1.tar.gz", "x-1-py3-none-any.whl"))[0], H)

    def test_refus(self):
        for m in (self.meta("x-1-cp315-musllinux_x86_64.whl"), self.meta("x-1-py3-none-any.whl", yanked=True)):
            with self.assertRaises(ValueError):
                r.roue(m)


if __name__ == "__main__":
    unittest.main()
