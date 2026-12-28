#!/usr/bin/env python3
"""Roda o .exe gerado como o Claude Code o chama e confere o resultado (usado no CI depois do empacotar.ps1).

O PyInstaller termina com sucesso mesmo quando falta um modulo; no modo janela o .exe entao para num aviso e nunca volta.
Uso: python conferir_exe.py build/SmallTV-Companheiro/SmallTV-Companheiro.exe
"""
import ctypes
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

LIMITE_S = 2.0  # mais que isso atrasa a linha de status do Claude Code


def _titulos(pid):
    """Títulos das janelas visíveis do processo."""
    u, achados = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def ver(h, _):
        dono, texto = ctypes.c_ulong(), ctypes.create_unicode_buffer(200)
        u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(dono))
        if dono.value == pid and u.IsWindowVisible(ctypes.c_void_p(h)):
            u.GetWindowTextW(ctypes.c_void_p(h), texto, 200)
            achados.append(texto.value)
        return True

    u.EnumWindows(ver, None)
    return achados


def conferir_janela(exe, td, env):
    """Abre o programa de verdade, com um relógio de mentira neste PC: a janela aparece e o uso de IA chega."""
    chave, recebidos = "f" * 32, []

    class Relogio(http.server.BaseHTTPRequestHandler):
        def _responder(self):
            corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            recebidos.append((self.path, self.headers.get("Authorization") or "", corpo))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        do_GET = do_POST = _responder

        def log_message(self, *_):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Relogio)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with open(os.path.join(td, "config.json"), "w", encoding="utf-8") as f:
        json.dump({"relogio": "127.0.0.1:%d" % srv.server_port, "musica_ativa": False}, f)
    p = subprocess.Popen([exe], env=dict(env, SMALLTV_CHAVE=chave))
    titulos, uso = [], None
    try:
        fim = time.monotonic() + 40
        while time.monotonic() < fim and p.poll() is None and not (uso and titulos):
            time.sleep(0.5)
            titulos = [t for t in _titulos(p.pid) if t.startswith("SmallTV Companheiro ")]
            uso = next((r for r in list(recebidos) if r[0] == "/api/apps/data" and chave in r[1]), None)
        codigo = p.poll()
    finally:
        p.kill()
        p.wait()
        srv.shutdown()
    if codigo is not None or not titulos or not uso:
        raise SystemExit("janela: codigo %r, titulos %r, pedidos %r" % (codigo, titulos, [r[0] for r in recebidos]))
    if json.loads(uso[2])["values"].get("tk_c5") != "42":
        raise SystemExit("janela: uso de IA errado: %r" % uso[2][:200])
    print("janela ok: %s, uso de IA entregue" % titulos[0])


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
        conferir_janela(exe, td, env)
    mediana = sorted(tempos)[len(tempos) // 2]
    print("exe ok: hook em %.2f s (mediana de %d)" % (mediana, len(tempos)))
    if mediana > LIMITE_S:
        raise SystemExit("hook lento: %.2f s, limite %.1f s" % (mediana, LIMITE_S))


if __name__ == "__main__":
    main(sys.argv[1])
