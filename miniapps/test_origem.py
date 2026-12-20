"""A cópia de tokensmall e musica é igual à do commit anotado em ORIGEM.txt (nada editado à mão). Sem rede.

Rodar da raiz do repositório:  python -I miniapps/test_origem.py
"""
import hashlib
import os
import re
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)


def ler_origem():
    with open(os.path.join(AQUI, "ORIGEM.txt"), encoding="utf-8") as f:
        linhas = [l.rstrip("\n") for l in f if l.strip() and not l.startswith("#")]
    campos = dict(l.split(": ", 1) for l in linhas if ": " in l and not re.match(r"[0-9a-f]{64}  ", l))
    hashes = [l.split("  ", 1) for l in linhas if re.match(r"[0-9a-f]{64}  ", l)]
    return campos, hashes


class Origem(unittest.TestCase):
    def test_commit_fixo(self):
        campos, _ = ler_origem()
        self.assertEqual(campos.get("repositorio"), "davicorrea0/smalltv-pomodoro")
        self.assertRegex(campos.get("commit", ""), r"^[0-9a-f]{40}$")

    def test_copia_sem_edicao(self):
        _, hashes = ler_origem()
        self.assertGreaterEqual(len(hashes), 6)
        for esperado, arq in hashes:
            with open(os.path.join(RAIZ, *arq.split("/")), "rb") as f:
                atual = hashlib.sha256(f.read()).hexdigest()
            self.assertEqual(atual, esperado, arq + " difere da cópia do oficial: corrija lá e rode sincronizar.py")


if __name__ == "__main__":
    unittest.main()
