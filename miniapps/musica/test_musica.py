"""Testes do companheiro de musica (nenhuma sessao real nem rede externa).

Rodar da raiz do repositorio:  python -I miniapps/musica/test_musica.py
"""
import http.server
import importlib.util
import io
import json
import os
import re
import threading
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("musica", os.path.join(AQUI, "musica.py"))
mu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mu)

CHAVE = "0123456789abcdef0123456789abcdef"


class ContratoEPayload(unittest.TestCase):
    def test_limpar_texto_utf8_e_limites(self):
        self.assertEqual(mu.limpar_texto("  Time\n (Remaster)\x00 \U0001F3B5 ", 18), "Time (Remaster)")
        grande = "Bohemian Rhapsody - Queen"
        r = mu.limpar_texto(grande, 18)
        self.assertLessEqual(len(r), 18)
        self.assertLessEqual(len(r.encode("utf-8")), 24)
        self.assertTrue(r.endswith("..."))
        # multi-byte UTF-8: nunca corta no meio nem passa de 24 bytes
        acentos = "Ação Coração Épica Música!!!"
        r2 = mu.limpar_texto(acentos, 24, 24)
        self.assertLessEqual(len(r2.encode("utf-8")), 24)

    def test_montar_payload_play_pause_idle(self):
        c_play, v_play, st = mu.montar_payload(
            {"estado": "PLAY", "titulo": "Money", "artista": "Pink Floyd", "pos": 85, "dur": 382}, ttl=180
        )
        self.assertEqual(st, "PLAY")
        d = json.loads(c_play)
        self.assertEqual(d["ttl"], 180)
        self.assertEqual(d["values"]["mu_st"], "PLAY")
        self.assertEqual(d["live"], {"mu_pos": [1, 0, 382]})
        self.assertLessEqual(len(c_play.encode("utf-8")), mu.MAX_CORPO)
        for k, val in d["values"].items():
            self.assertRegex(k, r"^[a-z0-9_]{1,8}$")
            if isinstance(val, str):
                self.assertLessEqual(len(val.encode("utf-8")), mu.MAX_VALOR)

        # Pause nao leva "live" (contador para no valor enviado)
        c_pause, _, st_p = mu.montar_payload(
            {"estado": "PAUSE", "titulo": "Money", "artista": "Pink Floyd", "pos": 999, "dur": 382}
        )
        self.assertEqual(st_p, "PAUSE")
        dp = json.loads(c_pause)
        self.assertNotIn("live", dp)
        self.assertEqual(dp["values"]["mu_pos"], 382)  # clamp em dur

        # Parado zera mu_st
        c_idle, _, st_i = mu.montar_payload({"estado": ""})
        self.assertEqual(st_i, "")
        self.assertEqual(json.loads(c_idle)["values"]["mu_st"], "")

    def test_precisa_enviar(self):
        ant = {"mu_st": "PLAY", "mu_tit": "Time", "mu_art": "Pink Floyd", "mu_pos": 100, "mu_dur": 400, "t": 1000}
        mesmo = {"mu_st": "PLAY", "mu_tit": "Time", "mu_art": "Pink Floyd", "mu_pos": 104, "mu_dur": 400}
        self.assertFalse(mu.precisa_enviar(ant, 1004, mesmo, ttl=180))  # tick normal: relogio ja contou para 104
        self.assertTrue(mu.precisa_enviar(ant, 1004, {**mesmo, "mu_pos": 120}, ttl=180))  # seek >= 3 s
        self.assertTrue(mu.precisa_enviar(ant, 1090, {**mesmo, "mu_pos": 190}, ttl=180))  # renovacao >= ttl/2
        self.assertTrue(mu.precisa_enviar(ant, 1005, {**mesmo, "mu_st": "PAUSE"}, ttl=180))

    def test_app_aceito_filtros(self):
        self.assertTrue(mu.app_aceito("Spotify.exe"))
        self.assertFalse(mu.app_aceito("", "spotify"))
        self.assertTrue(mu.app_aceito("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "spotify"))
        self.assertFalse(mu.app_aceito("chrome.exe", "spotify"))
        self.assertTrue(mu.app_aceito("msedge.exe_youtubemusic", "spotify, youtube"))
        self.assertFalse(mu.app_aceito("chrome.exe", "", "chrome,vlc"))
        self.assertFalse(mu.app_aceito("SpotifyMusic_chrome", "spotify", "chrome"))
        self.assertTrue(mu.app_aceito("Spotify.exe", "spotify", "chrome,edge"))


class CapaImagem(unittest.TestCase):
    def test_preparar_capa_240_e_teto(self):
        from PIL import Image
        # Imagem retangular larga + textura ruidosa
        im = Image.new("RGB", (640, 400))
        px = im.load()
        for y in range(400):
            for x in range(640):
                px[x, y] = ((x * 37 + y * 13) & 255, (x * 19 ^ y * 29) & 255, (x * 7 + y * 53) & 255)
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        for estilo in ("vidro", "limpo"):
            jpg = mu.preparar_capa(buf.getvalue(), estilo=estilo)
            self.assertIsNotNone(jpg)
            self.assertLessEqual(len(jpg), mu.MAX_CAPA_BYTES)
            with Image.open(io.BytesIO(jpg)) as out:
                self.assertEqual(out.size, (240, 240))
                self.assertEqual(out.format, "JPEG")

        # No estilo vidro, o desfoque escurece gradualmente de baixo para cima (sem caixas) e suaviza o topo
        branco = io.BytesIO()
        Image.new("RGB", (240, 240), (240, 240, 240)).save(branco, format="PNG")
        with Image.open(io.BytesIO(mu.preparar_capa(branco.getvalue(), estilo="vidro"))) as v_im, \
             Image.open(io.BytesIO(mu.preparar_capa(branco.getvalue(), estilo="limpo"))) as l_im:
            self.assertLess(sum(v_im.getpixel((120, 225))), sum(v_im.getpixel((120, 190))))
            self.assertLess(sum(v_im.getpixel((120, 190))), sum(v_im.getpixel((120, 100))))
            self.assertGreater(sum(l_im.getpixel((120, 215))), sum(v_im.getpixel((120, 215))) + 250)
            self.assertGreater(sum(l_im.getpixel((199, 10))), sum(v_im.getpixel((199, 10))) + 80)
            # Centro da capa continua claro no estilo vidro
            self.assertGreater(sum(v_im.getpixel((120, 100))), 650)

        with self.assertRaises(ValueError):
            mu.preparar_capa(branco.getvalue(), estilo="desconhecido")


class FakeLeitorRapido:
    def __init__(self, seq):
        self.seq = list(seq)
        self.i = -1
        self.chaves_recebidas = []

    def ler_rapido(self, faixa_sincronizada=""):
        self.chaves_recebidas.append(faixa_sincronizada)
        self.i = min(self.i + 1, len(self.seq) - 1)
        item = dict(self.seq[self.i])
        faixa = mu.chave_faixa(item)
        if not (faixa and faixa != faixa_sincronizada):
            item["thumb_bytes"] = None
        return item


class FakeLeitor:
    def __init__(self, seq):
        self.seq = list(seq)
        self.i = -1
        self.thumb_calls = 0

    def ler(self, com_capa=False):
        if not com_capa:
            self.i = min(self.i + 1, len(self.seq) - 1)
            item = dict(self.seq[self.i])
            item["thumb_bytes"] = None
            return item
        self.thumb_calls += 1
        return dict(self.seq[self.i])


class RedeESeguranca(unittest.TestCase):
    def setUp(self):
        self.pedidos = []
        pedidos = self.pedidos

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or "0")
                corpo = self.rfile.read(n)
                pedidos.append({
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": corpo,
                })
                if self.path == "/api/apps/redir":
                    self.send_response(302)
                    self.send_header("Location", "http://127.0.0.1:%d/roubo" % srv.server_port)
                    self.end_headers()
                    return
                if self.headers.get("Authorization") == "Bearer err500":
                    self.send_response(500)
                    self.end_headers()
                    self.wfile.write(b"erro com err500 no meio")
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"ok":true}')

            def log_message(self, *args):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.srv = srv
        self.t = threading.Thread(target=srv.serve_forever, daemon=True)
        self.t.start()
        self.host = "127.0.0.1:%d" % srv.server_port

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_mostrar_estilo_usa_o_que_estiver_instalado(self):
        chamados = []
        original = mu.mostrar_agora

        def falso(host, chave, pkg="", secs=60, timeout=5):
            chamados.append(pkg)
            return None if pkg == "musica-player" else mu.Recusa("rota ausente (404)", True)

        mu.mostrar_agora = falso
        try:
            self.assertIsNone(mu.mostrar_estilo("h", "c", pkg="musica-vidro"))
            self.assertEqual(chamados, ["musica-vidro", "musica-player"])
            del chamados[:]
            self.assertIsNotNone(mu.mostrar_estilo("h", "c", pkg="casa-luzes"))
            self.assertEqual(chamados, ["casa-luzes"])  # pacote que nao e de musica nao troca
        finally:
            mu.mostrar_agora = original

    def test_destino_seguro_e_chave(self):
        for entrada, esperado in (
            ("192.168.1.50", "192.168.1.50"),
            ("10.0.0.9", "10.0.0.9"),
            ("127.0.0.1:8080", "127.0.0.1:8080"),
            ("smalltv.local", "smalltv.local"),
            ("http://192.168.1.5", "192.168.1.5"),
            ("HTTP://smalltv.local/", "smalltv.local"),
            ("https://192.168.1.50:8080/", "192.168.1.50:8080"),
        ):
            self.assertEqual(mu.destino_seguro(entrada), esperado)
        for ruim in ("8.8.8.8", "example.com", "https://8.8.8.8", "http://192.168.1.5/x", "http://u@192.168.1.5", "192.168.1.5/x", "192.168.1.5:99999"):
            with self.assertRaises(ValueError, msg=ruim):
                mu.destino_seguro(ruim)

        ant = os.environ.get("SMALLTV_CHAVE")
        try:
            os.environ["SMALLTV_CHAVE"] = "curta"
            with self.assertRaises(ValueError):
                mu.chave_do_ambiente()
            os.environ["SMALLTV_CHAVE"] = CHAVE
            self.assertEqual(mu.chave_do_ambiente(), CHAVE)
        finally:
            if ant is None:
                os.environ.pop("SMALLTV_CHAVE", None)
            else:
                os.environ["SMALLTV_CHAVE"] = ant

    def test_nao_segue_redirecionamento_nem_vaza_chave_nem_usa_proxy(self):
        ant = os.environ.get("HTTP_PROXY")
        os.environ["HTTP_PROXY"] = "http://127.0.0.1:1"  # proxy quebrado: opener tem de ignorar
        try:
            r_redir = mu._post(self.host, "/api/apps/redir", b"{}", "application/json", CHAVE)
            self.assertIsNotNone(r_redir)
            self.assertTrue(r_redir.definitiva)
            self.assertEqual(len(self.pedidos), 1)  # nunca seguiu para /roubo

            err = mu.enviar_dados(self.host, "{}", "err500")
            self.assertIsNotNone(err)
            self.assertNotIn("err500", str(err))
            self.assertIn("[oculto]", str(err))
        finally:
            if ant is None:
                os.environ.pop("HTTP_PROXY", None)
            else:
                os.environ["HTTP_PROXY"] = ant

    def test_fluxo_completo_player(self):
        from PIL import Image
        buf1 = io.BytesIO()
        Image.new("RGB", (100, 100), (20, 180, 90)).save(buf1, format="PNG")
        buf2 = io.BytesIO()
        Image.new("RGB", (100, 100), (200, 50, 50)).save(buf2, format="PNG")

        leitor = FakeLeitor([
            {"app": "Spotify.exe", "estado": "PLAY", "titulo": "Time", "artista": "Pink Floyd", "pos": 10, "dur": 200, "thumb_bytes": buf1.getvalue()},
            {"app": "Spotify.exe", "estado": "PLAY", "titulo": "Time", "artista": "Pink Floyd", "pos": 12, "dur": 200, "thumb_bytes": buf1.getvalue()},
            {"app": "Spotify.exe", "estado": "PLAY", "titulo": "Time", "artista": "Pink Floyd", "pos": 60, "dur": 200, "thumb_bytes": buf1.getvalue()},  # seek
            {"app": "Spotify.exe", "estado": "PAUSE", "titulo": "Money", "artista": "Pink Floyd", "pos": 30, "dur": 300, "thumb_bytes": buf2.getvalue()},
            {"estado": ""},  # parado
        ])
        sync = {"faixa": object(), "tem_capa": False, "ultimo": None, "proxima_tentativa": 0, "mostrou": False}

        # 1. Primeira faixa: envia capa + dados
        _, env = mu.sincronizar_passo(leitor, self.host, CHAVE, sync, 1000)
        self.assertTrue(env)
        self.assertEqual([p["path"] for p in self.pedidos], ["/api/apps/image", "/api/apps/data"])
        self.assertEqual(self.pedidos[0]["headers"]["x-smalltv"], "1")
        self.assertEqual(self.pedidos[0]["headers"]["authorization"], "Bearer " + CHAVE)
        self.assertIn(b"filename=\"cover.jpg\"", self.pedidos[0]["body"])

        # 2. Tick normal (+2s): nao reenvia nada
        n_antes = len(self.pedidos)
        _, env = mu.sincronizar_passo(leitor, self.host, CHAVE, sync, 1002)
        self.assertFalse(env)
        self.assertEqual(len(self.pedidos), n_antes)

        # 3. Seek (+46s): reenvia so /api/apps/data (nao refaz capa)
        _, env = mu.sincronizar_passo(leitor, self.host, CHAVE, sync, 1004)
        self.assertTrue(env)
        self.assertEqual(self.pedidos[-1]["path"], "/api/apps/data")
        self.assertEqual(leitor.thumb_calls, 1)

        # 4. Troca de faixa + pausa: nova capa + novos dados sem "live"
        _, env = mu.sincronizar_passo(leitor, self.host, CHAVE, sync, 1006)
        self.assertTrue(env)
        self.assertEqual([p["path"] for p in self.pedidos[-2:]], ["/api/apps/image", "/api/apps/data"])
        self.assertNotIn("live", json.loads(self.pedidos[-1]["body"].decode("utf-8")))

        # 5. Parou tudo: limpa imagem (?clear=1) e zera mu_st
        _, env = mu.sincronizar_passo(leitor, self.host, CHAVE, sync, 1008)
        self.assertTrue(env)
        self.assertEqual([p["path"] for p in self.pedidos[-2:]], ["/api/apps/image?clear=1", "/api/apps/data"])
        self.assertEqual(json.loads(self.pedidos[-1]["body"].decode("utf-8"))["values"]["mu_st"], "")

    def test_consulta_unica_dedup_hash_e_intervalo_float(self):
        from PIL import Image
        capa_album = io.BytesIO()
        Image.new("RGB", (120, 120), (30, 120, 210)).save(capa_album, format="PNG")
        bytes_capa = capa_album.getvalue()

        leitor = FakeLeitorRapido([
            {"app": "Spotify.exe", "estado": "PLAY", "titulo": "Breathe", "artista": "Pink Floyd", "pos": 5, "dur": 160, "thumb_bytes": bytes_capa},
            {"app": "Spotify.exe", "estado": "PLAY", "titulo": "On the Run", "artista": "Pink Floyd", "pos": 1, "dur": 210, "thumb_bytes": bytes_capa},
        ])
        sync = {"faixa": object(), "tem_capa": False, "capa_hash": None, "ultimo": None, "proxima_tentativa": 0, "mostrou": False}

        # Faixa 1 envia imagem + dados em consulta unica
        _, env1 = mu.sincronizar_passo(leitor, self.host, CHAVE, sync, 2000)
        self.assertTrue(env1)
        self.assertEqual([p["path"] for p in self.pedidos], ["/api/apps/image", "/api/apps/data"])
        self.assertEqual(leitor.chaves_recebidas[0], "")

        # Faixa 2 do mesmo album (mesmo SHA-256 da arte): nao reenvia imagem, so os novos metadados
        _, env2 = mu.sincronizar_passo(leitor, self.host, CHAVE, sync, 2002)
        self.assertTrue(env2)
        self.assertEqual(leitor.chaves_recebidas[1], "spotify.exe|Breathe|Pink Floyd")
        self.assertEqual([p["path"] for p in self.pedidos[2:]], ["/api/apps/data"])

        # CLI aceita --intervalo 0.5 e recusa abaixo de 0.5
        with self.assertRaises(SystemExit) as cm:
            mu.principal(["enviar", "--relogio", "192.168.1.50", "--intervalo", "0.4"])
        self.assertNotEqual(cm.exception.code, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
