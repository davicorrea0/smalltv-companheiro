#!/usr/bin/env python3
"""Roda o .exe gerado como o Claude Code o chama e confere o resultado (usado no CI depois do empacotar.ps1).

O PyInstaller termina com sucesso mesmo quando falta um modulo; no modo janela o .exe entao para num aviso e nunca volta.
Uso: python conferir_exe.py build/SmallTV-Companheiro/SmallTV-Companheiro.exe
"""
import json
import os
import subprocess
import sys
import tempfile
import time

LIMITE_S = 2.0  # mais que isso atrasa a linha de status do Claude Code


def main(exe):
    exe = os.path.abspath(exe)
    agora = int(time.time())
    entrada = json.dumps({"rate_limits": {"five_hour": {"used_percentage": 42, "resets_at": agora + 7200}}}).encode()
    with tempfile.TemporaryDirectory() as td:
        env = dict(os.environ, TOKENSMALL_DIR=td, SMALLTV_COMPANHEIRO_DIR=td)
        tempos = []
        for _ in range(5):
            t0 = time.perf_counter()
            r = subprocess.run([exe, "statusline", "--silencioso"], input=entrada, capture_output=True, env=env, timeout=30)
            tempos.append(time.perf_counter() - t0)
            if r.returncode or r.stdout:
                raise SystemExit("statusline: codigo %d, saida %r" % (r.returncode, r.stdout[:200]))
        with open(os.path.join(td, "claude.json"), encoding="utf-8") as f:
            if json.load(f)["limites"]["5"]["pct"] != 42.0:
                raise SystemExit("statusline: leitura gravada errada")
        r = subprocess.run([exe, "ver"], capture_output=True, env=env, timeout=60)
        if r.returncode or "claude" not in json.loads(r.stdout.decode("utf-8", "replace"))["ia_lida"]:
            raise SystemExit("ver: codigo %d, saida %r" % (r.returncode, r.stdout[:300]))
    mediana = sorted(tempos)[len(tempos) // 2]
    print("exe ok: hook em %.2f s (mediana de %d)" % (mediana, len(tempos)))
    if mediana > LIMITE_S:
        raise SystemExit("hook lento: %.2f s, limite %.1f s" % (mediana, LIMITE_S))


if __name__ == "__main__":
    main(sys.argv[1])
