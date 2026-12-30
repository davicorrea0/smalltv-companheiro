"""Testes unitarios e de integracao local para o SmallTV Companheiro."""
import http.server
import io
import json
import os
import re
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

import bandeja
import config_comp
import credenciais
import leitores
import motor
import sistema

CHAVE_FALSA = "0123456789abcdef0123456789ABCDEF"
CHAVE_FALSA_LOWER = CHAVE_FALSA.lower()
SEGREDO_RUIDO = "segredo-nunca-pode-vazar-12345678"


def _png_minimo():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (30, 180, 90)).save(buf, format="PNG")
    return buf.getvalue()


class _LeitorFalso:
    def __init__(self, app="", ign="", thumb=b""):
        self.filtro_app = app
        self.ignorar_app = ign
        self.thumb = thumb
        self.fechado = False
        self.chamadas_capa = 0

    def ler(self, com_capa=False):
        if com_capa:
            self.chamadas_capa += 1
        return {
            "app": "Spotify.exe",
            "estado": "PLAY",
            "titulo": "Tempo Perdido",
            "artista": "Legiao Urbana",
            "pos": 42,
            "dur": 210,
            "thumb_bytes": self.thumb if com_capa else None,
        }

    def ler_rapido(self, faixa_sincronizada=""):
        chave_atual = "spotify.exe|Tempo Perdido|Legiao Urbana"
        veio_capa = (faixa_sincronizada != chave_atual) and bool(self.thumb)
        if veio_capa:
            self.chamadas_capa += 1
        d = self.ler(com_capa=False)
        d["thumb_bytes"] = self.thumb if veio_capa else None
        return d

    def close(self):
        self.fechado = True


class _ServidorWatchMock:
    def __init__(self, chave_esperada=CHAVE_FALSA_LOWER, status_state=200):
        self.chave_esperada = chave_esperada
        self.status_state = status_state
        self.requisicoes = []
        outer = self

        class _TCP(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        class _H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_GET(self):
                outer.requisicoes.append(("GET", self.path, dict(self.headers), b""))
                if outer.status_state == 302:
                    self.send_response(302)
                    self.send_header("Location", "http://evil.invalid/")
                    self.end_headers()
                    return
                self.send_response(outer.status_state)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                if outer.status_state == 200:
                    # como no firmware: "ver" e o ultimo campo, depois de mais de 2 KB
                    self.wfile.write(b'{"on":1,"enchimento":"' + b"x" * 3000 + b'","ver":"1.26.5"}')

            def do_POST(self):
                tam = int(self.headers.get("Content-Length") or "0")
                corpo = self.rfile.read(tam) if tam > 0 else b""
                outer.requisicoes.append(("POST", self.path, dict(self.headers), corpo))
                auth = self.headers.get("Authorization", "")
                if auth != "Bearer " + outer.chave_esperada:
                    self.send_response(401)
                    self.end_headers()
                    self.wfile.write(b"chave invalida")
                    return
                if self.path == "/api/apps/data":
                    try:
                        j = json.loads(corpo.decode("utf-8"))
                    except Exception:
                        j = {}
                    if not isinstance(j, dict) or "values" not in j:
                        self.send_response(400)
                        self.end_headers()
                        self.wfile.write(b"sem values")
                        return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')

        self._srv = _TCP(("127.0.0.1", 0), _H)
        self.host = f"127.0.0.1:{self._srv.server_address[1]}"
        self._th = threading.Thread(target=self._srv.serve_forever, daemon=True)

    def __enter__(self):
        self._th.start()
        return self

    def __exit__(self, *args):
        self._srv.shutdown()
        self._srv.server_close()


class TestConfigECredenciais(unittest.TestCase):
    def test_destino_seguro(self):
        for valido in ("192.168.1.50", "127.0.0.1:8080", "smalltv.local", "smalltv-desk.local:80"):
            self.assertEqual(config_comp.destino_seguro(valido), valido)
        for colado, certo in (("http://smalltv.local/", "smalltv.local"), (" HTTP://192.168.1.50 ", "192.168.1.50")):
            self.assertEqual(config_comp.destino_seguro(colado), certo)
        for invalido in ("", "8.8.8.8", "example.com", "http://", "http://example.com/", "https://192.168.1.1",
                         "192.168.1.1/api", "smalltv.local:99999"):
            with self.assertRaises(ValueError):
                config_comp.destino_seguro(invalido)

    def test_dica_de_relogio_sem_resposta(self):
        self.assertIn("smalltv.local", config_comp.dica_sem_resposta("192.168.1.50"))
        self.assertIn("IP dele", config_comp.dica_sem_resposta("smalltv.local"))

    def test_config_roundtrip_e_whitelist_sem_segredo(self):
        with tempfile.TemporaryDirectory() as td:
            salvo = config_comp.salvar_config({
                "relogio": "192.168.1.99",
                "musica_pacote": "musica-mini",
                "musica_estilo": "limpo",
                "musica_app": "spotify",
                "SMALLTV_CHAVE": CHAVE_FALSA_LOWER,
                "chave": CHAVE_FALSA_LOWER,
                "senha": SEGREDO_RUIDO,
            }, pasta=td)
            self.assertEqual(salvo["relogio"], "192.168.1.99")
            self.assertEqual(salvo["musica_pacote"], "musica-mini")
            with open(os.path.join(td, "config.json"), encoding="utf-8") as f:
                bruto = f.read()
            self.assertNotIn(CHAVE_FALSA_LOWER, bruto)
            self.assertNotIn(SEGREDO_RUIDO, bruto)
            lido = config_comp.carregar_config(pasta=td)
            self.assertEqual(lido["musica_app"], "spotify")

    def test_normalizar_chave_nao_repete_segredo_no_erro(self):
        self.assertEqual(credenciais.normalizar_chave("  " + CHAVE_FALSA + " "), CHAVE_FALSA_LOWER)
        invalido = "segredo-errado-12345"
        with self.assertRaises(ValueError) as ctx:
            credenciais.normalizar_chave(invalido)
        self.assertNotIn(invalido, str(ctx.exception))

    @unittest.skipUnless(os.name == "nt", "pythonw e atalho da Store só existem no Windows")
    def test_resolver_pythonw_rejeita_windowsapps(self):
        escolhido = credenciais.resolver_pythonw([
            r"C:\Users\alguem\AppData\Local\Microsoft\WindowsApps\pythonw.exe",
            r"C:\Python312\pythonw.exe",
        ])
        self.assertEqual(escolhido, r"C:\Python312\pythonw.exe")

    @unittest.skipUnless(os.name == "nt", "Windows Credential Manager disponivel apenas no Windows")
    def test_credencial_windows_ida_e_volta_em_alvo_temporario(self):
        alvo_tmp = f"SmallTV-Pomodoro/teste-{os.getpid()}"
        try:
            credenciais.guardar_chave(CHAVE_FALSA, alvo=alvo_tmp)
            val, origem = credenciais.ler_chave(alvo=alvo_tmp, aceitar_env=False, incluir_legado=False)
            self.assertEqual(val, CHAVE_FALSA_LOWER)
            self.assertEqual(origem, "windows")
            self.assertTrue(credenciais.apagar_chave(alvo=alvo_tmp))
            self.assertFalse(credenciais.apagar_chave(alvo=alvo_tmp))
            val2, origem2 = credenciais.ler_chave(alvo=alvo_tmp, aceitar_env=False, incluir_legado=False)
            self.assertIsNone(val2)
            self.assertEqual(origem2, "ausente")
        finally:
            try:
                credenciais.apagar_chave(alvo=alvo_tmp)
            except Exception:
                pass


class TestMotorEIntegracao(unittest.TestCase):
    def test_configurar_hooks_ia_preserva_json_e_cria_backup(self):
        with tempfile.TemporaryDirectory() as td:
            claude_p = os.path.join(td, ".claude", "settings.json")
            agy_p = os.path.join(td, ".gemini", "antigravity-cli", "settings.json")
            os.makedirs(os.path.dirname(claude_p), exist_ok=True)
            os.makedirs(os.path.dirname(agy_p), exist_ok=True)
            with open(claude_p, "w", encoding="utf-8") as f:
                json.dump({"hooks": {"Stop": [{"hooks": []}]}, "outro": 1}, f)
            with open(agy_p, "w", encoding="utf-8") as f:
                json.dump({"theme": "dark"}, f)

            res = motor.configurar_hooks_ia(
                claude_settings=claude_p,
                agy_settings=agy_p,
                comando_statusline="C:/Python312/python.exe C:/app/tokensmall.py statusline --silencioso",
            )
            self.assertIn("statusline --silencioso", res["comando"])
            self.assertTrue(os.path.isfile(claude_p + ".bak-tokensmall"))
            self.assertTrue(os.path.isfile(agy_p + ".bak-tokensmall"))

            with open(claude_p, encoding="utf-8") as f:
                c_dados = json.load(f)
            with open(agy_p, encoding="utf-8") as f:
                a_dados = json.load(f)
            self.assertEqual(c_dados["outro"], 1)
            self.assertEqual(c_dados["statusLine"]["command"], res["comando"])
            self.assertEqual(a_dados["theme"], "dark")
            self.assertTrue(a_dados["statusLine"]["stack_with_default"])

    def test_hooks_recusa_statusline_alheio_e_restaura(self):
        with tempfile.TemporaryDirectory() as td:
            claude_p = os.path.join(td, ".claude", "settings.json")
            agy_p = os.path.join(td, ".gemini", "antigravity-cli", "settings.json")
            os.makedirs(os.path.dirname(claude_p), exist_ok=True)
            original = {"statusLine": {"type": "command", "command": "meu-script.sh"}, "outro": 2}
            with open(claude_p, "w", encoding="utf-8") as f:
                json.dump(original, f)
            cmd = "C:/Python312/python.exe C:/app/tokensmall.py statusline --silencioso"

            est = motor.estado_hooks_ia(claude_settings=claude_p, agy_settings=agy_p)
            self.assertTrue(est["claude"]["alheio"])
            self.assertEqual(est["antigravity"]["atual"], "")
            # sem confirmacao, o statusLine de outra pessoa nao e trocado
            with self.assertRaises(ValueError):
                motor.configurar_hooks_ia(claude_settings=claude_p, agy_settings=agy_p, comando_statusline=cmd)
            with open(claude_p, encoding="utf-8") as f:
                self.assertEqual(json.load(f), original)
            # com confirmacao troca, guarda o original e o Restaurar volta
            motor.configurar_hooks_ia(claude_settings=claude_p, agy_settings=agy_p, comando_statusline=cmd, substituir_alheio=True)
            motor.configurar_hooks_ia(claude_settings=claude_p, agy_settings=agy_p, comando_statusline=cmd)  # de novo: o backup continua o original
            self.assertTrue(motor.estado_hooks_ia(claude_settings=claude_p, agy_settings=agy_p)["claude"]["nosso"])
            feitos = motor.restaurar_hooks_ia(claude_settings=claude_p, agy_settings=agy_p)
            self.assertEqual(len(feitos), 2)
            with open(claude_p, encoding="utf-8") as f:
                self.assertEqual(json.load(f), original)
            with open(agy_p, encoding="utf-8") as f:
                self.assertNotIn("statusLine", json.load(f))
            self.assertFalse(os.path.exists(claude_p + motor.SUFIXO_BACKUP))

    def test_testar_conexao_valida_e_rejeita_401_e_302(self):
        with _ServidorWatchMock(CHAVE_FALSA_LOWER, status_state=200) as srv:
            ok = motor.testar_conexao(srv.host, CHAVE_FALSA)
            self.assertTrue(ok["ok"])
            self.assertTrue(ok["chave_ok"])
            self.assertEqual(ok["versao"], "1.26.5")
            self.assertEqual(srv.requisicoes[0][1], "/api/state?cfg=0")

            ruim = motor.testar_conexao(srv.host, "f" * 32)
            self.assertTrue(ruim["ok"])
            self.assertFalse(ruim["chave_ok"])
            self.assertNotIn("f" * 32, ruim["mensagem"])

        with _ServidorWatchMock(CHAVE_FALSA_LOWER, status_state=302) as srv302:
            redir = motor.testar_conexao(srv302.host, CHAVE_FALSA)
            self.assertFalse(redir["ok"])
            self.assertIsNone(redir["chave_ok"])

    def test_motor_sincroniza_musica_troca_estilo_e_ia(self):
        thumb = _png_minimo()
        leitor = _LeitorFalso(thumb=thumb)
        agora = [1_796_000_000]
        with tempfile.TemporaryDirectory() as td, _ServidorWatchMock(CHAVE_FALSA_LOWER) as srv:
            cfg = dict(config_comp.CONFIG_PADRAO, relogio=srv.host, musica_pacote="musica-vidro", musica_estilo="vidro")
            eng = motor.MotorCompanheiro(
                cfg=cfg,
                leitor_factory=lambda app, ign: leitor,
                chave_fn=lambda: (CHAVE_FALSA_LOWER, "windows"),
                agora=lambda: agora[0],
            )
            with mock.patch.dict(os.environ, {"SMALLTV_COMPANHEIRO_DIR": td}), \
                 mock.patch.object(eng._tokensmall_mod, "coletar", return_value={
                     "claude": {"5": (25.0, agora[0] + 3600), "7": (50.0, agora[0] + 86400)},
                     "codex": {"5": (10.0, agora[0] + 7200), "7": (30.0, agora[0] + 172800)},
                     "antigravity": {"5": (40.0, agora[0] + 5400)},
                 }):
                lref = [None]
                est_m = {"faixa": None, "tem_capa": False, "capa_hash": None, "ultimo": None, "mostrou": False, "proxima_tentativa": 0}
                est_i = {"ultimo": None, "ultimo_envio": 0, "proxima_tentativa": 0, "enviou_antigravity": False}

                eng.executar_passo_musica(lref, est_m)
                eng.executar_passo_ia(est_i)

                snap = eng.estado_snapshot()
                self.assertEqual(snap["musica"]["estado"], "PLAY")
                self.assertEqual(snap["musica"]["titulo"], "Tempo Perdido")
                self.assertEqual(snap["musica"]["capa"], _png_minimo())
                self.assertEqual(snap["ia"]["janelas"]["claude"]["5"][0], 25)
                self.assertEqual(snap["ia"]["janelas"]["claude"]["7"][0], 50)
                self.assertIn("25%", snap["ia"]["claude"])
                self.assertIn("10%", snap["ia"]["codex"])
                self.assertIn("40%", snap["ia"]["antigravity"])
                self.assertEqual(snap["icone_estado"], "OK_MUSICA")

                # Trocar para musica-mini deve limpar hash e reenviar capa limpa
                capa_antes = leitor.chamadas_capa
                nova = dict(cfg, musica_pacote="musica-mini", musica_estilo="limpo")
                eng.atualizar_config(nova)
                agora[0] += 2
                eng.executar_passo_musica(lref, est_m)
                self.assertGreater(leitor.chamadas_capa, capa_antes)

                # Pausar musica fecha o leitor e muda icone para OK_IA
                eng.atualizar_config(dict(nova, musica_ativa=False))
                eng.executar_passo_musica(lref, est_m)
                self.assertTrue(leitor.fechado)
                self.assertIsNone(lref[0])
                self.assertEqual(eng.estado_snapshot()["icone_estado"], "OK_IA")

            caminhos = [r[1] for r in srv.requisicoes]
            self.assertIn("/api/apps/image", caminhos)
            self.assertIn("/api/apps/data", caminhos)
            self.assertIn("/api/apps/show", caminhos)


class _Erro(str):
    def __new__(cls, texto, definitiva=False, codigo=0, capa=False):
        obj = super().__new__(cls, texto)
        obj.definitiva, obj.codigo, obj.status, obj.capa = definitiva, codigo, codigo, capa
        return obj


class _LeitorParado:
    filtro_app = ""
    ignorar_app = ""

    def ler(self, com_capa=False):
        return {"estado": "", "thumb_bytes": None}

    def ler_rapido(self, faixa_sincronizada=""):
        return self.ler()

    def close(self):
        pass


class TestCorrecoesDaRevisao(unittest.TestCase):
    CMD = "C:/app/tokensmall.py statusline --silencioso"

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.td = td.name
        env = mock.patch.dict(os.environ, {"SMALLTV_COMPANHEIRO_DIR": self.td})
        env.start()
        self.addCleanup(env.stop)
        self.claude = os.path.join(self.td, "claude.json")
        self.agy = os.path.join(self.td, "agy.json")
        self.agora = [1_796_000_000]

    def _gravar(self, dados):
        with open(self.claude, "w", encoding="utf-8") as f:
            json.dump(dados, f)

    def _ler(self):
        with open(self.claude, encoding="utf-8") as f:
            return json.load(f)

    def _configurar(self):
        motor.configurar_hooks_ia(self.claude, self.agy, comando_statusline=self.CMD, substituir_alheio=True)

    def _motor(self, **cfg):
        return motor.MotorCompanheiro(
            cfg=dict(config_comp.CONFIG_PADRAO, relogio="192.168.0.10", **cfg),
            leitor_factory=lambda app, ign: _LeitorParado(),
            chave_fn=lambda: (CHAVE_FALSA_LOWER, "windows"),
            agora=lambda: self.agora[0],
        )

    @staticmethod
    def _estado_musica(**extra):
        return dict({"faixa": None, "tem_capa": False, "capa_hash": None, "ultimo": None, "mostrou": False,
                     "proxima_tentativa": 0}, **extra)

    def test_item1_restaurar_so_mexe_no_statusline(self):
        self._gravar({"statusLine": {"command": "meu.sh"}})
        self._configurar()
        dados = self._ler()
        dados["permissions"] = {"deny": ["Read(x)"]}
        self._gravar(dados)
        motor.restaurar_hooks_ia(self.claude, self.agy)
        self.assertEqual(self._ler(), {"statusLine": {"command": "meu.sh"}, "permissions": {"deny": ["Read(x)"]}})
        self._configurar()
        with open(self.claude, "w", encoding="utf-8") as f:
            f.write("{quebrado")
        with self.assertRaises(ValueError):
            motor.restaurar_hooks_ia(self.claude, self.agy)
        with open(self.claude, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{quebrado")
        self.assertTrue(os.path.isfile(self.claude + motor.SUFIXO_BACKUP))

    def test_item2_erro_continua_na_tela_durante_a_espera(self):
        eng = self._motor()
        for capa, chave_espera in ((False, "proxima_tentativa"), (True, "capa_proxima")):
            estado = self._estado_musica()
            respostas = [_Erro("chave recusada (401)", True, 401, capa)]

            def passo(leitor, host, chave, est, agora, **kw):
                if not respostas:
                    return None, False
                est[chave_espera] = agora + 600
                return respostas.pop(), False

            with mock.patch.object(eng._musica_mod, "sincronizar_passo", passo):
                lref = [None]
                eng.executar_passo_musica(lref, estado)
                self.agora[0] += 1
                eng.executar_passo_musica(lref, estado)
                self.assertEqual(eng.estado_snapshot()["musica"]["erro"], "chave recusada (401)")
                self.agora[0] += 600
                eng.executar_passo_musica(lref, estado)
                self.assertEqual(eng.estado_snapshot()["musica"]["erro"], "")

    def test_item3_relogio_de_18_campos_recebe_os_basicos(self):
        eng = self._motor()
        ts = eng._tokensmall_mod
        enviados = []

        def enviar(host, corpo, chave, timeout=5):
            campos = json.loads(corpo)["values"]
            enviados.append(len(campos))
            return _Erro("recusado (400): cheio", False, 400) if len(campos) > 6 else None

        fim = self.agora[0] + 3600
        lido = {"claude": {"5": (25.0, fim)}, "codex": {}, "antigravity": {"5": (40.0, fim)}}
        estado = {"ultimo": None, "ultimo_envio": 0, "proxima_tentativa": 0, "enviou_antigravity": False}
        with mock.patch.object(ts, "coletar", return_value=lido), mock.patch.object(ts, "enviar", enviar):
            eng.executar_passo_ia(estado)
            self.assertEqual(enviados, [10, 6])
            self.assertEqual(eng.estado_snapshot()["ia"]["erro"], "")
            self.agora[0] += 400
            eng.executar_passo_ia(estado)
        self.assertEqual(enviados, [10, 6, 6])

    def test_item5_statusline_alheio_novo_renova_o_backup(self):
        self._gravar({"statusLine": {"command": "antigo.sh"}})
        self._configurar()
        self._gravar({"statusLine": {"command": "novo.sh"}})
        self._configurar()
        motor.restaurar_hooks_ia(self.claude, self.agy)
        self.assertEqual(self._ler()["statusLine"]["command"], "novo.sh")

    def test_item6_sem_nada_tocando_limpa_capa_e_titulo(self):
        for gatilho in ("atualizar", "filtro"):
            eng = self._motor()
            m = eng._musica_mod
            limpou, dados = [], []
            ultimo = {"mu_st": "PLAY", "mu_tit": "A", "mu_art": "", "mu_pos": 1, "mu_dur": 100, "t": self.agora[0]}
            estado = self._estado_musica()
            lref = [None]
            with mock.patch.object(m, "limpar_capa", lambda *a, **k: limpou.append(1)), \
                 mock.patch.object(m, "enviar_dados", lambda h, corpo, c, **k: dados.append(json.loads(corpo))), \
                 mock.patch.object(m, "ler_tempo_ligado", lambda *a, **k: None, create=True):
                eng.executar_passo_musica(lref, estado)
                estado.update(faixa="spotify.exe|A|", tem_capa=True, capa_hash="h", ultimo=ultimo)
                limpou.clear()
                dados.clear()
                if gatilho == "atualizar":
                    eng.forcar_atualizacao()
                else:
                    eng.atualizar_config(dict(eng._cfg, musica_app="vlc"))
                eng.executar_passo_musica(lref, estado)
            self.assertEqual(len(limpou), 1, gatilho)
            self.assertEqual([d["values"]["mu_st"] for d in dados], [""], gatilho)

    def test_item7_atualizar_e_trocar_ip_zeram_a_espera_da_capa(self):
        eng = self._motor()
        estado = self._estado_musica()
        lref = [None]
        with mock.patch.object(eng._musica_mod, "sincronizar_passo", return_value=(None, False)):
            eng.executar_passo_musica(lref, estado)
            velho = dict(tem_capa=True, capa_proxima=self.agora[0] + 600, capa_falhas=3, boot=1, boot_checado=2,
                         boot_legivel=True)
            estado.update(velho)
            eng.forcar_atualizacao()
            eng.executar_passo_musica(lref, estado)
            self.assertEqual((estado["capa_proxima"], estado["capa_falhas"], estado["tem_capa"]), (0, 0, True))
            estado.update(velho)
            eng.atualizar_config(dict(eng._cfg, relogio="192.168.0.11"))
            eng.executar_passo_musica(lref, estado)
        self.assertEqual(
            [estado[k] for k in ("tem_capa", "capa_proxima", "capa_falhas", "boot", "boot_checado", "boot_legivel")],
            [False, 0, 0, None, None, None],
        )

    @unittest.skipUnless(os.name == "nt", "aviso só no Windows")
    def test_item8_segunda_instancia_avisa(self):
        import companheiro
        with mock.patch.object(companheiro, "_adquirir_mutex", return_value=False), \
             mock.patch.object(companheiro.ctypes, "WinDLL") as dll:
            self.assertEqual(companheiro._executar_app(minimizado=True), 0)
            dll.return_value.MessageBoxW.assert_not_called()
            self.assertEqual(companheiro._executar_app(), 0)
            dll.return_value.MessageBoxW.assert_called_once()

    def test_item9_espera_do_leitor_nao_esconde_a_causa(self):
        eng = self._motor()

        class _EmEspera(RuntimeError):
            pass

        erros = [RuntimeError("GSMTC negou o acesso"), _EmEspera("em espera")]
        eng.executar_passo_musica = mock.Mock(side_effect=erros)
        eng._acordar_musica = mock.Mock()
        eng._acordar_musica.wait.side_effect = (
            lambda timeout: eng._parar.set() if eng.executar_passo_musica.call_count == 2 else None)

        with mock.patch.object(eng._musica_mod, "LeitorEmEspera", _EmEspera, create=True):
            eng._loop_musica()
        self.assertIn("GSMTC negou o acesso", eng.estado_snapshot()["musica"]["erro"])


def _todos(w):
    yield w
    for filho in w.winfo_children():
        yield from _todos(filho)


class _CofreFalso:
    """No lugar do security (Mac) e do secret-tool (Linux): guarda o que recebeu e com que argumentos."""

    def __init__(self, mac, falha=None):
        self.mac, self.falha, self.valor, self.args, self.leituras = mac, falha, None, [], 0

    def __call__(self, args, input=None, **kw):
        self.args.append(list(args))
        if self.falha:
            raise self.falha
        r = lambda rc, out="", err="": subprocess.CompletedProcess(args, rc, out, err)  # noqa: E731
        if args[1] in ("lookup", "find-generic-password"):
            self.leituras += 1
            return r(0, self.valor + "\n") if self.valor else r(44 if self.mac else 1)
        if args[1] == "store":
            self.valor = input
        elif args[1] == "-i":
            self.valor = re.search(r"-w (\w+)\n$", input).group(1)
        else:
            self.valor = None
        return r(0)


class TestMacELinux(unittest.TestCase):
    """O cofre é simulado, então estes rodam em qualquer sistema."""

    def setUp(self):
        credenciais.esquecer_cache()
        self.addCleanup(credenciais.esquecer_cache)

    def _cofre(self, mac, **kw):
        falso = _CofreFalso(mac, **kw)
        for alvo, attr, valor in ((credenciais.sistema, "MAC", mac), (credenciais.subprocess, "run", falso)):
            p = mock.patch.object(alvo, attr, valor)
            p.start()
            self.addCleanup(p.stop)
        return falso

    def test_chave_vai_e_volta_sem_aparecer_nos_argumentos(self):
        for mac in (True, False):
            with self.subTest(mac=mac):
                falso = self._cofre(mac)
                credenciais._gravar_cofre("alvo", CHAVE_FALSA_LOWER)
                self.assertEqual(credenciais._ler_cofre("alvo"), CHAVE_FALSA_LOWER)
                self.assertNotIn(CHAVE_FALSA_LOWER, repr(falso.args), "argumento aparece na lista de processos")
                self.assertTrue(credenciais._apagar_cofre("alvo"))
                self.assertFalse(credenciais._apagar_cofre("alvo"))

    def test_gravacao_que_nao_ficou_e_erro(self):
        falso = self._cofre(True)
        with mock.patch.object(falso, "valor", None), mock.patch.object(credenciais, "_ler_cofre", return_value=None):
            with self.assertRaises(RuntimeError) as ctx:
                credenciais._gravar_cofre("alvo", CHAVE_FALSA_LOWER)
        self.assertNotIn(CHAVE_FALSA_LOWER, str(ctx.exception))

    def test_cofre_lido_uma_vez_e_erro_nao_derruba(self):
        falso = self._cofre(False)
        falso.valor = CHAVE_FALSA_LOWER
        for _ in range(50):
            self.assertEqual(credenciais._ler_cofre_com_cache("alvo"), (CHAVE_FALSA_LOWER, "cofre"))
        self.assertEqual(falso.leituras, 1)
        credenciais.esquecer_cache()
        falso.valor = None
        self.assertEqual(credenciais._ler_cofre_com_cache("alvo"), (None, "ausente"))
        credenciais.esquecer_cache()
        falso.falha = subprocess.TimeoutExpired("x", 1)
        self.assertEqual(credenciais._ler_cofre_com_cache("alvo"), (None, "erro"))
        credenciais.esquecer_cache()
        falso.falha = FileNotFoundError()
        with self.assertRaisesRegex(RuntimeError, "libsecret-tools"):
            credenciais._gravar_cofre("alvo", CHAVE_FALSA_LOWER)

    def test_chave_achada_fica_e_ausencia_vence(self):
        falso = self._cofre(False)
        with mock.patch.object(credenciais.time, "monotonic") as agora:
            agora.return_value = 100.0
            self.assertEqual(credenciais._ler_cofre_com_cache("alvo"), (None, "ausente"))
            falso.valor = CHAVE_FALSA_LOWER  # criada por fora
            agora.return_value = 110.0
            self.assertEqual(credenciais._ler_cofre_com_cache("alvo"), (None, "ausente"))
            agora.return_value = 131.0
            self.assertEqual(credenciais._ler_cofre_com_cache("alvo"), (CHAVE_FALSA_LOWER, "cofre"))
            agora.return_value = 9999.0
            self.assertEqual(credenciais._ler_cofre_com_cache("alvo"), (CHAVE_FALSA_LOWER, "cofre"))
        self.assertEqual(falso.leituras, 2)

    def test_cofre_preso_nao_segura_a_janela_nem_devolve_chave_velha(self):
        """Atualizar agora, na thread da janela, com o motor esperando o cofre ser desbloqueado."""
        lendo, soltar = threading.Event(), threading.Event()

        def preso(_alvo):
            lendo.set()
            soltar.wait(10)
            return CHAVE_FALSA_LOWER

        with mock.patch.object(credenciais, "_ler_cofre", preso):
            t = threading.Thread(target=credenciais._ler_cofre_com_cache, args=("alvo",))
            t.start()
            try:
                self.assertTrue(lendo.wait(5))
                inicio = time.monotonic()
                credenciais.esquecer_cache()
                demora = time.monotonic() - inicio
            finally:
                soltar.set()
                t.join()
        self.assertLess(demora, 1)
        with mock.patch.object(credenciais, "_ler_cofre", return_value=None):
            self.assertEqual(credenciais._ler_cofre_com_cache("alvo"), (None, "ausente"))

    def test_janela_nao_le_o_cofre(self):
        """Fora do Windows, só as threads do motor leem a chave: um cofre bloqueado não pode travar a janela."""
        with mock.patch.object(motor.sistema, "WINDOWS", False), \
                mock.patch.object(credenciais, "ler_chave", side_effect=AssertionError("leu na thread da janela")):
            eng = motor.MotorCompanheiro(cfg=dict(config_comp.CONFIG_PADRAO))
            eng.atualizar_config(dict(config_comp.CONFIG_PADRAO))
            eng.forcar_atualizacao()

    def test_statusline_protege_o_caminho_do_shell(self):
        import shlex
        with mock.patch.object(motor.sistema, "WINDOWS", False):
            for cam in ("/usr/bin/python3", "/Users/a b/$(x)/`y`/\"z\".py"):
                self.assertEqual(shlex.split(motor._caminho_cmd(cam)), [cam])

    @unittest.skipIf(os.name == "nt", "no Windows a trava é um mutex")
    def test_segunda_instancia_e_recusada(self):
        with tempfile.TemporaryDirectory() as td:
            um = sistema.travar_instancia(td)
            self.assertTrue(um)
            self.assertIs(sistema.travar_instancia(td), False)
            um.close()
            dois = sistema.travar_instancia(td)
            self.assertTrue(dois)
            dois.close()

    @unittest.skipUnless(os.environ.get("COFRE_REAL") and os.name != "nt", "só com COFRE_REAL=1 (CI)")
    def test_cofre_real_ida_e_volta(self):
        alvo = "SmallTV-Pomodoro/teste-%d" % os.getpid()
        try:
            self.assertIsNone(credenciais._ler_cofre(alvo))
            credenciais.guardar_chave(CHAVE_FALSA, alvo)
            self.assertEqual(credenciais.ler_chave(alvo, aceitar_env=False), (CHAVE_FALSA_LOWER, "cofre"))
            outra = CHAVE_FALSA_LOWER[::-1]
            credenciais.guardar_chave(outra, alvo)
            self.assertEqual(credenciais.ler_chave(alvo, aceitar_env=False)[0], outra)
        finally:
            credenciais._apagar_cofre(alvo)
        credenciais.esquecer_cache()
        self.assertEqual(credenciais.ler_chave(alvo, aceitar_env=False), (None, "ausente"))


# Player de mentira num D-Bus de verdade: python3 -c PLAYER nome titulo estado capa
_PLAYER = """
import sys
from gi.repository import Gio, GLib
nome, titulo, estado, capa = sys.argv[1:]
xml = "<node><interface name='org.mpris.MediaPlayer2.Player'>" + "".join(
    "<property name='%s' type='%s' access='read'/>" % p
    for p in (("PlaybackStatus", "s"), ("Metadata", "a{sv}"), ("Position", "x"))) + "</interface></node>"
V = GLib.Variant
props = {"PlaybackStatus": V("s", estado), "Position": V("x", 42500000), "Metadata": V("a{sv}", {
    "xesam:title": V("s", titulo), "xesam:artist": V("as", ["Legião Urbana", "Outra"]),
    "mpris:length": V("x", 210000000), "mpris:artUrl": V("s", capa)})}
def pronto(con, n):
    print("pronto", flush=True)
def bus(con, n):
    con.register_object("/org/mpris/MediaPlayer2", Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0],
                        None, lambda c, s, o, i, p: props[p], None)
Gio.bus_own_name(Gio.BusType.SESSION, "org.mpris.MediaPlayer2." + nome, 0, bus, pronto, lambda c, n: sys.exit(3))
GLib.MainLoop().run()
"""


class TestLeitores(unittest.TestCase):
    def _mac(self, respostas, abertos=("Spotify", "Music")):
        """respostas: app -> (codigo, stdout, stderr) do osascript, ou uma excecao."""
        self.chamadas = []

        def rodar(args, prazo):
            self.chamadas.append(args)
            if args[0].endswith("pgrep"):
                return subprocess.CompletedProcess(args, 0 if args[-1] in abertos else 1, b"", b"")
            roteiro = args[-1]
            app = "capa" if "raw data" in roteiro else "Spotify" if '"Spotify"' in roteiro else "Music"
            r = respostas[app]
            if isinstance(r, Exception):
                raise r
            return subprocess.CompletedProcess(args, r[0], r[1].encode(), r[2].encode())

        p = mock.patch.object(leitores, "_rodar", rodar)
        p.start()
        self.addCleanup(p.stop)
        return leitores.LeitorMac()

    def test_mac_le_quem_esta_tocando(self):
        spo = "paused\x1fPausada\x1fA\x1f200000\x1f10\n"
        mus = "playing\x1fTempo, Perdido\x1fLegião Urbana\x1f210\x1f42\n"
        leitor = self._mac({"Spotify": (0, spo, ""), "Music": (0, mus, ""), "capa": (0, "«data tdta%s»\n" % _png_minimo().hex().upper(), "")})
        d = leitor.ler(com_capa=True)
        self.assertEqual((d["app"], d["estado"], d["titulo"], d["artista"], d["pos"], d["dur"], d["thumb_bytes"]),
                         ("Music", "PLAY", "Tempo, Perdido", "Legião Urbana", 42, 210, _png_minimo()))
        leitor.filtro_app = "spotify"
        d = leitor.ler(com_capa=True)
        self.assertEqual((d["app"], d["estado"], d["dur"], d["pos"], d["thumb_bytes"]), ("Spotify", "PAUSE", 200, 10, None))

    def test_capa_ruim_nao_segura_o_titulo(self):
        """SVG ou arquivo cortado: o título chega ao relógio, sem capa."""
        for ruim in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", _png_minimo()[:40]):
            with self.subTest(ruim=ruim[:5]), _ServidorWatchMock() as srv:
                capa = (0, "«data tdta%s»\n" % ruim.hex(), "")
                leitor = self._mac({"Music": (0, "playing\x1fT\x1fA\x1f9\x1f1\n", ""), "capa": capa}, abertos=("Music",))
                eng = motor.MotorCompanheiro(cfg=dict(config_comp.CONFIG_PADRAO, relogio=srv.host),
                                             leitor_factory=lambda app, ign: leitor, chave_fn=lambda: (CHAVE_FALSA_LOWER, "teste"))
                est = {"faixa": None, "tem_capa": False, "ultimo": None, "mostrou": False, "proxima_tentativa": 0}
                eng.executar_passo_musica([None], est)
                envios = [(p, c) for m, p, _, c in srv.requisicoes if m == "POST"]
                self.assertFalse([p for p, _ in envios if "image" in p])
                self.assertEqual([json.loads(c)["values"]["mu_tit"] for p, c in envios if p == "/api/apps/data"], ["T"])

    def test_mac_nao_abre_player_fechado(self):
        leitor = self._mac({}, abertos=())
        self.assertEqual(leitor.ler()["estado"], "")
        self.assertFalse([c for c in self.chamadas if "osascript" in c[0]])

    def test_mac_sem_permissao_explica_o_que_fazer(self):
        neg = (1, "", "execution error: Not authorized to send Apple events to Spotify. (-1743)")
        with self.assertRaisesRegex(leitores.FalhaLeitura, "Automação"):
            self._mac({"Spotify": neg}, abertos=("Spotify",)).ler()
        with self.assertRaisesRegex(leitores.FalhaLeitura, "permissão"):
            self._mac({"Spotify": subprocess.TimeoutExpired("x", 1)}, abertos=("Spotify",)).ler()
        # um player que falha não esconde o outro
        d = self._mac({"Spotify": neg, "Music": (0, "playing\x1fT\x1fA\x1f9\x1f1\n", "")}).ler()
        self.assertEqual(d["titulo"], "T")

    def test_mac_consulta_pouco_e_a_posicao_anda(self):
        leitor = self._mac({"Spotify": (0, "playing\x1fT\x1fA\x1f200000\x1f10\n", "")}, abertos=("Spotify",))
        with mock.patch.object(leitores.time, "monotonic", side_effect=[100.0, 100.0, 101.5, 103.0, 103.0]):
            self.assertEqual([leitor.ler()["pos"] for _ in range(3)], [10, 11, 10])
        self.assertEqual(sum("osascript" in c[0] for c in self.chamadas), 2)

    @unittest.skipUnless(sys.platform == "darwin", "AppleScript só existe no Mac")
    def test_mac_roteiros_compilam_e_player_fechado_nao_abre(self):
        with tempfile.TemporaryDirectory() as td:
            for i, roteiro in enumerate((leitores._ROTEIRO % {"app": "Music"}, leitores._ROTEIRO_CAPA)):
                r = subprocess.run(["/usr/bin/osacompile", "-o", f"{td}/{i}.scpt", "-e", roteiro], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(leitores.LeitorMac()._osascript("Music", leitores._ROTEIRO % {"app": "Music"}), "")
        self.assertEqual(leitores.LeitorMac().ler(com_capa=True)["estado"], "")
        self.assertNotEqual(subprocess.run(["/usr/bin/pgrep", "-x", "Music"], capture_output=True).returncode, 0)

    def test_capa_local_so_de_arquivo_comum(self):
        import pathlib
        with tempfile.TemporaryDirectory() as td:
            arq = pathlib.Path(td, "capa à.png")
            arq.write_bytes(b"imagem")
            if os.name != "nt":
                self.assertEqual(leitores._arquivo_da_capa(arq.as_uri()), b"imagem")
                self.assertIsNone(leitores._arquivo_da_capa("file://outra-maquina" + str(arq)))
                os.mkfifo(td + "/fifo")
                inicio = time.monotonic()
                self.assertIsNone(leitores._arquivo_da_capa(f"file://{td}/fifo"))
                self.assertLess(time.monotonic() - inicio, 1, "a leitura ficou presa no FIFO")
                with mock.patch.object(leitores, "MAX_CAPA", 3):
                    self.assertIsNone(leitores._arquivo_da_capa(arq.as_uri()))
            for url in ("https://i.scdn.co/image/x", "", "file:///nao/existe", "data:,x"):
                self.assertIsNone(leitores._arquivo_da_capa(url))

    @unittest.skipUnless(sys.platform == "linux", "MPRIS só no Linux")
    def test_linux_player_real_no_dbus_ate_o_relogio(self):
        py = "/usr/bin/python3"  # o gi vem do sistema, não do Python do CI
        if not os.environ.get("DBUS_SESSION_BUS_ADDRESS") or subprocess.run([py, "-c", "import gi"], capture_output=True).returncode:
            if os.environ.get("CI"):
                self.fail("o CI precisa de dbus-run-session e python3-gi")
            self.skipTest("sem D-Bus de sessão ou python3-gi")
        procs = []
        self.addCleanup(lambda: [(p.kill(), p.wait(), p.stdout.close()) for p in procs])

        def player(*args):
            p = subprocess.Popen([py, "-c", _PLAYER, *args], stdout=subprocess.PIPE, text=True)
            procs.append(p)
            self.assertEqual(p.stdout.readline().strip(), "pronto")
            return p

        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {"SMALLTV_COMPANHEIRO_DIR": td}):
            with open(td + "/capa.png", "wb") as f:
                f.write(_png_minimo())
            self.assertEqual(leitores.LeitorLinux().ler()["estado"], "")
            player("spotify", "Pausada", "Paused", "https://i.scdn.co/image/x")
            toca = player("firefox.instance_1_23", "Tempo Perdido", "Playing", f"file://{td}/capa.png")
            leitor = leitores.LeitorLinux()
            d = leitor.ler(com_capa=True)
            self.assertEqual((d["app"], d["estado"], d["titulo"], d["artista"], d["pos"], d["dur"]),
                             ("firefox", "PLAY", "Tempo Perdido", "Legião Urbana, Outra", 42, 210))
            self.assertEqual(d["thumb_bytes"], _png_minimo())
            leitor.filtro_app = "spotify"
            self.assertEqual((leitor.ler()["titulo"], leitor.ler()["estado"]), ("Pausada", "PAUSE"))
            with _ServidorWatchMock() as srv:
                eng = motor.MotorCompanheiro(cfg=dict(config_comp.CONFIG_PADRAO, relogio=srv.host),
                                             chave_fn=lambda: (CHAVE_FALSA_LOWER, "teste"))
                self.assertTrue(eng.tem_musica)
                ref, est = [None], {"faixa": None, "tem_capa": False, "ultimo": None, "mostrou": False, "proxima_tentativa": 0}
                eng.executar_passo_musica(ref, est)
                self.assertIsInstance(ref[0], leitores.LeitorLinux)
                envios = [(p, c) for m, p, _, c in srv.requisicoes if m == "POST"]
                self.assertTrue(any("image" in p for p, _ in envios), "a capa local não foi enviada")
                valores = [json.loads(c)["values"] for p, c in envios if p == "/api/apps/data"]
                self.assertEqual((valores[0]["mu_st"], valores[0]["mu_tit"]), ("PLAY", "Tempo Perdido"))
            toca.kill()
            toca.wait()
            self.assertEqual(leitores.LeitorLinux().ler()["titulo"], "Pausada")


class TestBandejaUIEPrivacidade(unittest.TestCase):
    def test_icone_dib_ico_e_hicon(self):
        dib = bandeja.montar_dib_icone("OK_MUSICA")
        self.assertEqual(len(dib), 40 + 16 * 16 * 4 + 16 * 4)
        with tempfile.TemporaryDirectory() as td:
            ico = bandeja.salvar_ico(os.path.join(td, "app.ico"), "OK_IA")
            with open(ico, "rb") as f:
                raw = f.read()
            self.assertEqual(raw[:6], struct.pack("<HHH", 0, 1, 1))
        if os.name == "nt":
            h = bandeja.criar_hicon("ERRO")
            self.assertTrue(h)
            bandeja.destruir_hicon(h)

    def _confere_que_cabe(self, app):
        for _ in range(3):  # a quebra de linha muda a altura depois do primeiro desenho
            app.root.update()
            app._ajustar_tamanho()
        app.root.update()
        self.assertGreaterEqual(app.root.winfo_height(), min(app.root.winfo_reqheight(), app.root.winfo_screenheight() - 80))
        baixa = app.root.winfo_reqheight() > app.root.winfo_height()  # tela menor que o conteúdo: só o rodapé é garantido
        for w in _todos(app.root):
            if w.winfo_class() in ("TLabel", "TButton", "TCheckbutton", "TRadiobutton") and w.winfo_viewable():
                self.assertGreaterEqual(w.winfo_width(), w.winfo_reqwidth(), f"texto cortado: {w.cget('text')}")
                self.assertLessEqual(w.winfo_rootx() + w.winfo_width(), app.root.winfo_rootx() + app.root.winfo_width())
                if not baixa or w.cget("text") == "Sair":
                    self.assertGreaterEqual(w.winfo_height(), w.winfo_reqheight(), f"texto cortado: {w.cget('text')}")
                    self.assertLessEqual(w.winfo_rooty() + w.winfo_height(), app.root.winfo_rooty() + app.root.winfo_height(),
                                         f"abaixo da janela: {w.cget('text')}")
        self.assertTrue([w for w in _todos(app.root) if w.winfo_class() == "TButton" and w.cget("text") == "Sair"
                         and w.winfo_viewable()], "o botão Sair não aparece")

    def test_janela_tk_smoke(self):
        import tkinter as tk
        import janela
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {"SMALLTV_COMPANHEIRO_DIR": td}):
            eng = motor.MotorCompanheiro(
                cfg=dict(config_comp.CONFIG_PADRAO),
                chave_fn=lambda: (None, "ausente"),
            )
            try:
                app = janela.JanelaCompanheiro(eng, pasta=td, minimizado=True)
            except tk.TclError as err:
                if os.environ.get("CI"):
                    raise  # no CI a tela tem de abrir: pular aqui esconderia a janela quebrada
                self.skipTest(f"Tk indisponivel sem display: {err}")
            app.atualizar_status()
            app.root.update()
            # sem bandeja, a janela não pode sumir: minimizada ela volta pelo Dock ou pela barra de tarefas
            self.assertEqual(app.root.state() == "withdrawn", sistema.WINDOWS)
            app.mostrar()
            self._confere_que_cabe(app)
            # mensagem de várias linhas e a linha de "Personalizado" aumentam o conteúdo com a janela já aberta
            app.var_teste.set("falta o programa secret-tool para guardar a chave " * 6)
            app.var_preset.set(janela.PRESET_CUSTOM)
            app._on_preset_mudou()
            self._confere_que_cabe(app)
            app.sincronizar_da_config(dict(config_comp.CONFIG_PADRAO, musica_ativa=False))
            app.root.update()
            self.assertFalse(app.var_musica_ativa.get())
            app.sair()

    def test_janela_mostra_capa_tempo_e_uso(self):
        import tkinter as tk
        import janela
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {"SMALLTV_COMPANHEIRO_DIR": td}):
            eng = motor.MotorCompanheiro(cfg=dict(config_comp.CONFIG_PADRAO), leitor_factory=lambda a, i: None,
                                         chave_fn=lambda: (CHAVE_FALSA_LOWER, "teste"))
            try:
                app = janela.JanelaCompanheiro(eng, pasta=td)
            except tk.TclError as err:
                if os.environ.get("CI"):
                    raise
                self.skipTest(f"Tk indisponivel sem display: {err}")
            self.assertFalse(app.area_relogio.winfo_manager(), "com chave, a área de configuração começa fechada")
            sem_capa = str(app.lbl_capa.cget("image"))
            eng._snap["musica"].update(estado="PLAY", titulo="Tempo Perdido " * 9, artista="Legião Urbana", dur=100, pos=10,
                                       lido_em=time.time() - 5, capa=_png_minimo())
            eng._snap["ia"]["janelas"] = {"claude": {"5": (42, "2h13"), "7": (71, "3d")}, "codex": None, "antigravity": {"5": (18, "")}}
            app.atualizar_status()
            self._confere_que_cabe(app)
            self.assertIn(app.lbl_tempo.cget("text"), ("0:15 / 1:40", "0:16 / 1:40"))
            self.assertTrue(app.lbl_faixa.cget("text").endswith("…"))
            self.assertNotEqual(str(app.lbl_capa.cget("image")), sem_capa)
            textos = {n: [(p.cget("text"), v.cget("text")) for _, p, v in partes] for n, (_, partes) in app.linhas_ia.items()}
            self.assertEqual(textos, {"claude": [("42%", "volta em 2h13"), ("71%", "volta em 3d")],
                                      "codex": [("", "sem dados"), ("", "")], "antigravity": [("18%", ""), ("", "")]})
            eng._snap["musica"]["capa"] = b"isto nao e uma imagem"  # volta ao tomate em vez de parar a janela
            app.atualizar_status()
            self.assertEqual(str(app.lbl_capa.cget("image")), sem_capa)
            # a chave some do cofre: a área abre sozinha
            eng._snap["chave_ok"] = False
            app.atualizar_status()
            self.assertTrue(app.area_relogio.winfo_manager())
            app.sair()

    def test_endereco_testado_e_salvo_e_sem_resposta_explica(self):
        import tkinter as tk
        import janela
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {"SMALLTV_COMPANHEIRO_DIR": td}):
            eng = motor.MotorCompanheiro(cfg=dict(config_comp.CONFIG_PADRAO, relogio="192.168.1.50"),
                                         chave_fn=lambda: (CHAVE_FALSA_LOWER, "teste"))
            config_comp.salvar_config(dict(config_comp.CONFIG_PADRAO, relogio="192.168.1.50"), td)
            try:
                app = janela.JanelaCompanheiro(eng, pasta=td)
            except tk.TclError as err:
                if os.environ.get("CI"):
                    raise
                self.skipTest(f"Tk indisponivel sem display: {err}")
            eng._snap["ia"]["erro"] = "sem resposta do relógio (timed out)"
            app.atualizar_status()
            self.assertIn("192.168.1.50", app.lbl_sem_resposta.cget("text"))
            self.assertTrue(app.lbl_sem_resposta.winfo_manager())
            self._confere_que_cabe(app)
            app._guardar_testado("smalltv.local")
            self.assertEqual(config_comp.carregar_config(td)["relogio"], "smalltv.local")
            app.atualizar_status()
            self.assertFalse(app.lbl_sem_resposta.winfo_manager(), "endereço trocado: o aviso some até o próximo envio")
            app.sair()

    def test_estimativa_do_claude_so_quando_ligada(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {"SMALLTV_COMPANHEIRO_DIR": td}):
            os.environ.pop("TOKENSMALL_ESTIMAR", None)
            eng = motor.MotorCompanheiro(cfg=dict(config_comp.CONFIG_PADRAO), chave_fn=lambda: (None, "ausente"))
            ts, vistos = eng._tokensmall_mod, []
            with mock.patch.object(ts, "coletar", side_effect=lambda *a: vistos.append(ts.ESTIMAR_CLAUDE) or {}), \
                    mock.patch.object(ts, "valores", return_value={}), mock.patch.object(ts, "completar", return_value={}), \
                    mock.patch.object(ts, "ESTIMAR_CLAUDE", False):
                estado = {"ultimo": None, "ultimo_envio": 0, "proxima_tentativa": 0}
                eng.executar_passo_ia(estado)
                eng.atualizar_config(dict(config_comp.CONFIG_PADRAO, ia_estimar_claude=True))
                eng.executar_passo_ia(estado)
            self.assertEqual(vistos, [False, True])
            self.assertTrue(config_comp.salvar_config(dict(ia_estimar_claude=True), td)["ia_estimar_claude"])
            self.assertFalse(config_comp.CONFIG_PADRAO["ia_estimar_claude"])

    def test_capa_so_aparece_com_a_propria_faixa(self):
        """O envio falha logo depois de a capa nova ser lida: ela não pode ficar sob o título antigo, nem se perder."""
        outra = _png_minimo() + b"outra"

        class Leitor:
            filtro_app = ignorar_app = ""
            faixa = ("A", _png_minimo())

            def ler(self, com_capa=False):
                return {"app": "x", "estado": "PLAY", "titulo": self.faixa[0], "artista": "Z", "pos": 1, "dur": 9,
                        "thumb_bytes": self.faixa[1] if com_capa else None}

        with _ServidorWatchMock() as srv:
            leitor = Leitor()
            eng = motor.MotorCompanheiro(cfg=dict(config_comp.CONFIG_PADRAO, relogio=srv.host),
                                         leitor_factory=lambda a, i: leitor, chave_fn=lambda: (CHAVE_FALSA_LOWER, "teste"))
            est = {"faixa": None, "tem_capa": False, "ultimo": None, "mostrou": False, "proxima_tentativa": 0}
            visto = []

            def passo():
                eng.executar_passo_musica([None], est)
                m = eng.estado_snapshot()["musica"]
                visto.append((m["titulo"], m["capa"]))

            passo()
            leitor.faixa = ("B", outra)
            with mock.patch.object(eng._musica_mod, "enviar_dados", return_value=RuntimeError("sem resposta")), \
                    mock.patch.object(eng._musica_mod, "enviar_capa", return_value=None), \
                    mock.patch.object(eng._musica_mod, "preparar_capa", return_value=b"jpg"):
                passo()
            passo()
            leitor.faixa = ("C", None)
            passo()
        self.assertEqual(visto, [("A", _png_minimo()), ("A", None), ("B", outra), ("C", None)])

    def test_tela_baixa_rola_ate_o_ultimo_botao(self):
        import tkinter as tk
        import janela
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {"SMALLTV_COMPANHEIRO_DIR": td}), \
                mock.patch.object(tk.Misc, "winfo_screenheight", lambda _s: 560):
            eng = motor.MotorCompanheiro(cfg=dict(config_comp.CONFIG_PADRAO), chave_fn=lambda: (None, "ausente"))
            try:
                app = janela.JanelaCompanheiro(eng, pasta=td)
            except tk.TclError as err:
                if os.environ.get("CI"):
                    raise
                self.skipTest(f"Tk indisponivel sem display: {err}")
            app.root.update()
            botao = {w.cget("text"): w for w in _todos(app.root) if w.winfo_class() == "TButton"}
            fim = lambda w: w.winfo_rooty() + w.winfo_height()  # noqa: E731
            self.assertLessEqual(app.root.winfo_height(), 480)
            self.assertLessEqual(fim(botao["Sair"]), fim(app.root))
            self.assertGreater(fim(botao["Atualizar agora"]), fim(app.tela))
            self.assertTrue(app.rolagem.winfo_manager())
            app._mostrar_foco(mock.Mock(widget=botao["Atualizar agora"]))
            app.root.update()
            self.assertLessEqual(fim(botao["Atualizar agora"]), fim(app.tela))
            # a tecla Tab passa pelos cartões antes do rodapé
            ordem, w = [], app.root
            for _ in range(30):
                w = w.tk_focusNext()
                if w.winfo_class() == "TButton":
                    ordem.append(w.cget("text"))
            self.assertLess(ordem.index("Atualizar agora"), ordem.index("Minimizar"))
            self.assertLess(ordem.index("Minimizar"), ordem.index("Sair"))
            app.sair()

    def test_janela_abre_inteira_com_app_personalizado_salvo(self):
        import tkinter as tk
        import janela
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {"SMALLTV_COMPANHEIRO_DIR": td}):
            cfg = config_comp.salvar_config(dict(config_comp.CONFIG_PADRAO, musica_app="vlc"), td)  # a janela lê do arquivo
            eng = motor.MotorCompanheiro(cfg=cfg, chave_fn=lambda: (None, "ausente"))
            try:
                app = janela.JanelaCompanheiro(eng, pasta=td)
            except tk.TclError as err:
                if os.environ.get("CI"):
                    raise
                self.skipTest(f"Tk indisponivel sem display: {err}")
            app.root.update()
            self.assertEqual(app.var_preset.get(), janela.PRESET_CUSTOM)
            alt, precisa = app.root.winfo_height(), app.root.winfo_reqheight()
            limite = app.root.winfo_screenheight() - 80
            app.sair()
        self.assertGreaterEqual(alt, min(precisa, limite))

    def test_statusline_grava_sem_carregar_janela_nem_pillow(self):
        entrada = json.dumps({"rate_limits": {"five_hour": {"used_percentage": 42, "resets_at": int(time.time()) + 7200}}})
        codigo = (
            "import runpy, sys\n"
            "sys.argv = ['companheiro.py', 'statusline', '--silencioso']\n"
            "try:\n    runpy.run_path(%r, run_name='__main__')\n"
            "except SystemExit as e:\n    assert not e.code, e.code\n"
            "assert not {'PIL', 'tkinter', 'motor', 'bandeja'} & set(sys.modules)\n"
        ) % os.path.join(AQUI, "companheiro.py")
        with tempfile.TemporaryDirectory() as td:
            r = subprocess.run([sys.executable, "-c", codigo], input=entrada, capture_output=True, text=True,
                               env=dict(os.environ, TOKENSMALL_DIR=td), timeout=30)
            self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
            with open(os.path.join(td, "claude.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["limites"]["5"]["pct"], 42.0)

    def test_regra1_sem_credenciais_ia_ou_chaves_em_disco(self):
        proibidos = (".credentials.json", "auth.json", "api.anthropic.com", "chatgpt.com", "Cookies", CHAVE_FALSA_LOWER)
        for nome in sorted(os.listdir(AQUI)):
            if nome == "test_companheiro.py" or not nome.endswith((".py", ".ps1", ".vbs", ".bat", ".sh", ".command")):
                continue
            with open(os.path.join(AQUI, nome), encoding="utf-8") as f:
                txt = f.read()
            for termo in proibidos:
                self.assertNotIn(termo, txt, f"{nome} contem termo proibido: {termo}")
            self.assertFalse(re.search(r"[0-9a-fA-F]{32}", txt), f"{nome} contem 32-hex embutido")


if __name__ == "__main__":
    unittest.main(verbosity=2)
