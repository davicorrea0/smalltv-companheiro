#!/usr/bin/env python3
"""Copia tokensmall e musica do repositório oficial (davicorrea0/smalltv-pomodoro) para miniapps/, num commit fixo.

Lê de um clone local do oficial com `git show <commit>:<arquivo>`: não acessa a rede. Grava miniapps/ORIGEM.txt com o
repositório, o commit, a data e o SHA-256 de cada arquivo copiado. O teste miniapps/test_origem.py recusa cópia editada
à mão: correção em tokensmall ou musica vai primeiro ao oficial e depois volta para cá por este script, num PR.

Uso:
  python sincronizar.py --oficial C:/caminho/smalltv-pomodoro --commit <sha de 40 caracteres>
"""
import argparse
import datetime
import hashlib
import os
import re
import subprocess
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
REPOSITORIO = "davicorrea0/smalltv-pomodoro"
ARQUIVOS = (
    "miniapps/tokensmall/tokensmall.py",
    "miniapps/tokensmall/test_tokensmall.py",
    "miniapps/tokensmall/README.md",
    "miniapps/musica/musica.py",
    "miniapps/musica/test_musica.py",
    "miniapps/musica/README.md",
    "miniapps/musica/iniciar.ps1",
)
ORIGEM = os.path.join(AQUI, "miniapps", "ORIGEM.txt")


def _git(oficial, *args):
    return subprocess.run(["git", "-C", oficial, *args], check=True, capture_output=True).stdout


def sincronizar(oficial, commit):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("use o SHA completo do commit (40 caracteres), não tag nem branch")
    _git(oficial, "cat-file", "-e", commit + "^{commit}")
    data = _git(oficial, "show", "-s", "--format=%cI", commit).decode().strip()
    linhas = [
        "# Cópia de arquivos do repositório oficial, gerada por sincronizar.py. Não edite os arquivos listados aqui:",
        "# corrija no oficial e sincronize de novo.",
        "repositorio: " + REPOSITORIO,
        "commit: " + commit,
        "data: " + data,
        "",
    ]
    for arq in ARQUIVOS:
        conteudo = _git(oficial, "show", commit + ":" + arq)
        destino = os.path.join(AQUI, *arq.split("/"))
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        with open(destino, "wb") as f:
            f.write(conteudo)
        linhas.append("%s  %s" % (hashlib.sha256(conteudo).hexdigest(), arq))
    with open(ORIGEM, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(linhas) + "\n")
    return len(ARQUIVOS)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--oficial", required=True, help="pasta de um clone local do repositório oficial")
    p.add_argument("--commit", required=True, help="SHA completo do commit de origem")
    a = p.parse_args(argv)
    try:
        n = sincronizar(a.oficial, a.commit)
    except (ValueError, subprocess.CalledProcessError) as err:
        print("erro:", err, file=sys.stderr)
        return 2
    print("%d arquivos copiados de %s@%s (%s)" % (n, REPOSITORIO, a.commit[:12], datetime.date.today().isoformat()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
