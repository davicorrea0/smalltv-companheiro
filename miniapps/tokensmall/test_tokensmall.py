"""Testes do tokensmall (só biblioteca padrão; nenhum dado real, nenhum login).

Rodar da raiz do repositório:  python -I miniapps/tokensmall/test_tokensmall.py
"""
import ast
import builtins
import http.server
import importlib.util
import json
import os
import tempfile
import threading
import types
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("tokensmall", os.path.join(AQUI, "tokensmall.py"))
ts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ts)

# texto que NUNCA pode aparecer no que vai para o disco de estado nem para o relógio
SEGREDO = "SEGREDO-FALSO-DE-TESTE-123"
CHAVE = "0123456789abcdef0123456789abcdef"  # chave de escrita falsa, só para os testes
AGORA = 1_794_700_000


def statusline_json(**extra):
    base = {"session_id": SEGREDO, "transcript_path": "C:/clientes/" + SEGREDO + "/t.jsonl",
            "cwd": "C:/clientes/" + SEGREDO, "model": {"display_name": "X"}, "cost": {"total_cost_usd": 1.5},
            "rate_limits": {"five_hour": {"used_percentage": 23.5, "resets_at": AGORA + 7380},
                            "seven_day": {"used_percentage": 41.2, "resets_at": AGORA + 3 * 86400 + 3600}}}
    base.update(extra)
    return json.dumps(base)


def linha_codex(primary, secondary):
    return json.dumps({"timestamp": "2026-11-16T10:00:00Z", "type": "event_msg",
                       "payload": {"type": "token_count", "info": {"texto": SEGREDO},
                                   "rate_limits": {"primary": primary, "secondary": secondary}}})


class Formato(unittest.TestCase):
    def test_resto(self):
        casos = {0: "0m", 1: "1m", 59 * 60: "59m", 60 * 60: "1h00", 2 * 3600 + 13 * 60: "2h13", 5 * 3600 + 59 * 60: "5h59",
                 6 * 3600: "6h", 23 * 3600 + 59 * 60: "23h", 47 * 3600 + 59 * 60: "47h", 48 * 3600: "2d",
                 3 * 86400 + 4 * 3600: "3d", 7 * 86400: "7d"}
        for seg, esperado in casos.items():
            self.assertEqual(ts.resto(seg), esperado, seg)

    def test_cabe_no_cartao_em_qualquer_caso(self):
        """Todo percentual e todo tempo possível (até 7 dias): tk_?5 até 3 caracteres, tk_?5r até 5, o 7D até 9."""
        for pct in (0, 1, 9.5, 10, 99.4, 100, 250):
            for seg in range(0, 7 * 86400 + 1, 59):
                v = ts.valores({"claude": {"5": (pct, AGORA + max(seg, 1)), "7": (pct, AGORA + max(seg, 1))}}, AGORA)
                self.assertLessEqual(len(v["tk_c5"]), 3, v)
                self.assertLessEqual(len(v["tk_c5r"]), 5, v)
                self.assertLessEqual(len(v["tk_c7"]), 9, v)

    def test_valores_cabem_no_relogio(self):
        v = ts.valores({"claude": {"5": (42.4, AGORA + 8000), "7": (100.0, AGORA + 6 * 86400 + 23 * 3600)},
                        "codex": {"5": (0.0, AGORA + 59), "7": (999.0, AGORA + 86400)}}, AGORA)
        self.assertEqual(v["tk_c5"], "42")
        self.assertEqual(v["tk_c5r"], "2h14")
        self.assertEqual(v["tk_c7"], "100% 6d")
        self.assertEqual(v["tk_x5"], "0")
        self.assertEqual(v["tk_x5r"], "1m")
        self.assertEqual(v["tk_x7"], "100% 24h")  # nunca passa de 100
        self.assertLessEqual(len(v), 8)
        for k, x in v.items():
            self.assertRegex(k, r"^[a-z0-9_]{1,8}$")
            self.assertLessEqual(len(x.encode()), 15)

    def test_todos_os_campos_em_cada_envio(self):
        v = ts.completar({"tk_c5": "42", "tk_c5r": "2h13"})
        self.assertEqual(v, {"tk_c5": "42", "tk_c5r": "2h13", "tk_c7": "--", "tk_c7p": "",
                             "tk_x5": "", "tk_x5r": "", "tk_x7": "--", "tk_x7p": ""})
        self.assertEqual(ts.completar({}), {})  # nada lido: nada enviado
        self.assertLessEqual(len(ts.montar(v)), 512)

    NOMES = ["tk_c5", "tk_c5r", "tk_c7", "tk_c7p", "tk_x5", "tk_x5r", "tk_x7", "tk_x7p"]

    def test_os_oito_nomes_de_campo(self):
        v = ts.completar(ts.valores({"claude": {"5": (42.0, AGORA + 8000)}, "codex": {}}, AGORA))
        self.assertEqual(sorted(v), sorted(self.NOMES))
        self.assertEqual(ts.MAX_CAMPOS, 8)
        for nome in v:
            self.assertRegex(nome, r"^[a-z0-9_]{1,8}$")

    def test_uma_leitura_so_devolve_os_oito_campos(self):
        v = ts.completar(ts.valores({"codex": {"7": (71.0, AGORA + 3 * 86400)}, "claude": {}}, AGORA))
        self.assertEqual(sorted(v), sorted(self.NOMES))
        self.assertEqual(v["tk_x7"], "71% 3d")
        self.assertEqual((v["tk_c5"], v["tk_c5r"], v["tk_x5"], v["tk_x5r"]), ("", "", "", ""))
        self.assertEqual(v["tk_c7"], "--")
        self.assertEqual((v["tk_c7p"], v["tk_x7p"]), ("", "57"))  # 3 dias de 7 faltando: 4/7 da janela já passou
        v = ts.completar(ts.valores({"claude": {"5": (93.0, AGORA + 38 * 60)}, "codex": {}}, AGORA))
        self.assertEqual(sorted(v), sorted(self.NOMES))
        self.assertEqual((v["tk_c5"], v["tk_c5r"]), ("93", "38m"))

    def test_5h_sem_leitura_vira_vazio_nos_dois_campos(self):
        """Sem dado, velha demais ou reinício que já passou: tk_?5 e tk_?5r vão como "" (a tela mostra SEM DADOS)."""
        leituras = {"claude": {"5": (80.0, AGORA - 1), "7": (50.0, AGORA + 86400)},
                    "codex": {"5": (None, AGORA + 100), "7": (10.0, AGORA + 2 * 86400)}}
        v = ts.completar(ts.valores(leituras, AGORA))
        for nome in ("tk_c5", "tk_c5r", "tk_x5", "tk_x5r"):
            self.assertEqual(v[nome], "", nome)
        self.assertEqual(v["tk_c7"], "50% 24h")
        self.assertEqual(v["tk_x7"], "10% 2d")

    def test_7d_sem_leitura_vira_traco(self):
        leituras = {"claude": {"5": (42.0, AGORA + 8000), "7": (None, AGORA + 100)},
                    "codex": {"5": (9.0, AGORA + 600), "7": (50.0, AGORA - 5)}}
        v = ts.completar(ts.valores(leituras, AGORA))
        self.assertEqual(v["tk_c7"], "--")
        self.assertEqual(v["tk_x7"], "--")
        self.assertEqual((v["tk_c5"], v["tk_c5r"]), ("42", "2h14"))
        self.assertEqual((v["tk_x5"], v["tk_x5r"]), ("9", "10m"))

    def test_todos_os_valores_cabem_em_15_bytes(self):
        for pct in (0, 9.5, 100, 999):
            for seg in (1, 59, 3600, 5 * 3600 + 59 * 60, 86400, 7 * 86400):
                leituras = {p: {"5": (pct, AGORA + seg), "7": (pct, AGORA + seg)} for p in ("claude", "codex")}
                for nome, x in ts.completar(ts.valores(leituras, AGORA)).items():
                    self.assertLessEqual(len(x.encode()), 15, (nome, x))
        for nome, x in ts.completar({"tk_c5": "1"}).items():  # "" e "--" também
            self.assertLessEqual(len(x.encode()), 15, nome)

    def test_janela_que_vence_entre_dois_envios_vira_traco(self):
        """Envio parcial renova o ttl no relógio: o campo que perdeu a leitura tem de ir como "--", não sumir."""
        leituras = {"claude": {"5": (42.0, AGORA + 100), "7": (71.0, AGORA + 5 * 86400)}, "codex": {"5": (9.0, AGORA + 900)}}
        antes = ts.completar(ts.valores(leituras, AGORA))
        depois = ts.completar(ts.valores(leituras, AGORA + 101))  # a janela de 5 h do Claude venceu
        self.assertEqual((antes["tk_c5"], antes["tk_c5r"]), ("42", "2m"))
        self.assertEqual((depois["tk_c5"], depois["tk_c5r"]), ("", ""))
        self.assertEqual(depois["tk_c7"], "71% 4d")
        self.assertEqual(sorted(antes), sorted(depois))  # mesmos 8 campos nos dois envios

    def test_sem_dado_nao_vira_zero(self):
        v = ts.valores({"claude": {"5": (None, AGORA + 100), "7": (50.0, None)}, "codex": {}}, AGORA)
        self.assertEqual(v, {})

    def test_janela_vencida_fica_de_fora(self):
        v = ts.valores({"claude": {"5": (80.0, AGORA - 1), "7": (50.0, AGORA)}, "codex": {"5": (10.0, AGORA + 60)}}, AGORA)
        self.assertEqual(list(v), ["tk_x5", "tk_x5r"])

    def test_ritmo_e_quanto_da_semana_ja_passou(self):
        """tk_?7p: onde a barra da semana "deveria estar", de 1 a 100 (nunca 0: o relógio trata "0" como ausente)."""
        sem = 7 * 86400
        casos = [(sem, 1), (sem - 1, 1), (3 * 86400 + 12 * 3600, 50), (3 * 86400, 57), (86400, 86), (3600, 99), (1, 100),
                 (sem * 2, 1)]  # reinício além da janela (relógio do PC adiantado): fica em 1
        for falta, esperado in casos:
            self.assertEqual(ts.ritmo(falta), esperado, falta)
        v = ts.valores({"claude": {"5": (42.0, AGORA + 9000), "7": (10.0, AGORA + 86400)}, "codex": {}}, AGORA)
        self.assertEqual(v["tk_c7p"], "86")
        self.assertNotIn("tk_x7p", v)       # sem leitura, sem ritmo (completar() manda "")
        self.assertNotIn("tk_c5p", v)       # a janela de 5 h não tem ritmo
        self.assertLessEqual(len(v["tk_c7p"]), ts.MAX_RITMO)
        self.assertEqual({k: x for k, x in v.items() if not k.endswith("p")}, {"tk_c5": "42", "tk_c5r": "2h30", "tk_c7": "10% 24h"})

    def test_corpo_valido_para_o_motor(self):
        corpo = ts.montar({"tk_c5": "42", "tk_c5r": "2h13", "tk_c7": "71% 3d"}, 900)
        d = json.loads(corpo)
        self.assertEqual(sorted(d), ["ttl", "values"])
        self.assertLessEqual(len(corpo), 512)


class Claude(unittest.TestCase):
    def test_comando_statusline_ponta_a_ponta(self):
        """O comando lê o JSON da entrada, grava só os limites e imprime a linha de status; nunca falha."""
        import io
        import contextlib
        with tempfile.TemporaryDirectory() as d:
            anterior = os.environ.get("TOKENSMALL_DIR")
            os.environ["TOKENSMALL_DIR"] = d
            entrada, saida = io.StringIO(statusline_json()), io.StringIO()
            original = ts.sys.stdin
            ts.sys.stdin = entrada
            try:
                with contextlib.redirect_stdout(saida):
                    self.assertEqual(ts.principal(["statusline"]), 0)
                self.assertEqual(saida.getvalue().strip(), "5h 24% · 7d 41%")
                self.assertIn("5", ts.ler_claude(d))
                ts.sys.stdin = io.StringIO("lixo")  # entrada estragada: sem erro, sem saída
                with contextlib.redirect_stdout(io.StringIO()) as vazio:
                    self.assertEqual(ts.principal(["statusline"]), 0)
                self.assertEqual(vazio.getvalue(), "")
            finally:
                ts.sys.stdin = original
                if anterior is None:
                    os.environ.pop("TOKENSMALL_DIR", None)
                else:
                    os.environ["TOKENSMALL_DIR"] = anterior

    def test_so_os_limites_chegam_ao_disco(self):
        limites = ts.limites_do_statusline(statusline_json())
        self.assertEqual(limites["5"], {"pct": 23.5, "reset": AGORA + 7380})
        with tempfile.TemporaryDirectory() as d:
            ts.gravar_claude(limites, AGORA, d)
            with open(os.path.join(d, "claude.json"), encoding="utf-8") as f:
                texto = f.read()
            self.assertNotIn(SEGREDO, texto)
            self.assertNotIn("clientes", texto)
            self.assertEqual(ts.ler_claude(d)["7"], (41.2, AGORA + 3 * 86400 + 3600))
            self.assertEqual(os.listdir(d), ["claude.json"])  # sem sobra de arquivo temporário

    def test_json_sem_rate_limits_ou_estragado(self):
        self.assertEqual(ts.limites_do_statusline(json.dumps({"model": {}})), {})
        self.assertEqual(ts.limites_do_statusline(json.dumps({"rate_limits": {"five_hour": {"used_percentage": "x"}}})), {})
        self.assertEqual(ts.limites_do_statusline(json.dumps({"rate_limits": {"five_hour": {"used_percentage": True, "resets_at": AGORA}}})), {})
        self.assertEqual(ts.limites_do_statusline(json.dumps({"rate_limits": {"five_hour": {"used_percentage": -1, "resets_at": AGORA}}})), {})
        with self.assertRaises(ValueError):
            ts.limites_do_statusline("{")

    def test_estado_ausente_ou_estragado(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ts.ler_claude(d), {})
            with open(os.path.join(d, "claude.json"), "w") as f:
                f.write("lixo")
            self.assertEqual(ts.ler_claude(d), {})

    def test_idade_maxima_por_janela(self):
        limites = ts.limites_do_statusline(statusline_json())
        with tempfile.TemporaryDirectory() as d:
            ts.gravar_claude(limites, AGORA - 59 * 60, d)
            self.assertEqual(sorted(ts.ler_claude(d, AGORA)), ["5", "7"])
            ts.gravar_claude(limites, AGORA - 61 * 60, d)
            self.assertEqual(sorted(ts.ler_claude(d, AGORA)), ["7"])
            ts.gravar_claude(limites, AGORA - 11 * 3600, d)
            self.assertEqual(sorted(ts.ler_claude(d, AGORA)), ["7"])
            ts.gravar_claude(limites, AGORA - 13 * 3600, d)
            self.assertEqual(ts.ler_claude(d, AGORA), {})

    def test_instante_ausente_invalido_ou_muito_no_futuro_some(self):
        limites = ts.limites_do_statusline(statusline_json())
        with tempfile.TemporaryDirectory() as d:
            caminho = os.path.join(d, "claude.json")
            for momento in (None, "agora", AGORA + 1000):
                with open(caminho, "w", encoding="utf-8") as f:
                    json.dump({"limites": limites, "t": momento}, f)
                self.assertEqual(ts.ler_claude(d, AGORA), {})
                self.assertTrue(ts.ler_claude(d))  # sem agora, preserva o comportamento antigo

    def test_ver_omite_leitura_velha(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as home:
            limites = ts.limites_do_statusline(statusline_json())
            ts.gravar_claude(limites, AGORA - 13 * 3600, d)
            antigos = {k: os.environ.get(k) for k in ("TOKENSMALL_DIR", "CODEX_HOME")}
            original = ts.time.time
            os.environ["TOKENSMALL_DIR"], os.environ["CODEX_HOME"] = d, home
            ts.time.time = lambda: AGORA
            try:
                saida = io.StringIO()
                with contextlib.redirect_stdout(saida):
                    self.assertEqual(ts.principal(["ver"]), 0)
                self.assertIn("sem leitura", saida.getvalue())
                self.assertNotIn("tk_c", saida.getvalue())
            finally:
                ts.time.time = original
                for nome, valor in antigos.items():
                    if valor is None:
                        os.environ.pop(nome, None)
                    else:
                        os.environ[nome] = valor

    def test_claude_desktop_plan_usage_history(self):
        with tempfile.TemporaryDirectory() as desk_dir:
            sub = os.path.join(desk_dir, "org1")
            os.makedirs(sub)
            with open(os.path.join(sub, "plan-usage-history.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "version": 2,
                    "samples": [
                        {"t": (AGORA - 3600) * 1000, "org": SEGREDO, "u": {"fh": 10, "sd": 20}},
                        {"t": (AGORA - 600) * 1000, "org": SEGREDO, "u": {"fh": 14, "sd": 58}},
                    ],
                }, f)
            lido = ts.ler_claude_desktop(desk_dir, AGORA)
            self.assertEqual(lido, {"5": (14.0, ts.SEM_RESET), "7": (58.0, ts.SEM_RESET)})
            vals = ts.valores({"claude": lido, "codex": {}}, AGORA)
            self.assertEqual(vals, {"tk_c5": "14", "tk_c5r": "--", "tk_c7": "58%"})

            # Com mais de 1 h a janela de 5 h do Desktop caduca (sem reinicio conhecido), enquanto a de 7 d continua ate 12 h
            lido_tarde = ts.ler_claude_desktop(desk_dir, AGORA + 2 * 3600)
            self.assertEqual(lido_tarde, {"7": (58.0, ts.SEM_RESET)})

            # Em ler_claude(): com TOKENSMALL_DIR definido nao usa Desktop; sem ele usa Desktop e prioriza claude.json
            orig_dir = os.environ.get("TOKENSMALL_DIR")
            orig_desk = ts.ler_claude_desktop
            orig_pasta = ts.pasta_estado
            try:
                with tempfile.TemporaryDirectory() as st_dir:
                    os.environ["TOKENSMALL_DIR"] = st_dir
                    chamadas = [0]

                    def fake_desk(base=None, agora=None):
                        chamadas[0] += 1
                        return {"5": (14.0, ts.SEM_RESET), "7": (58.0, ts.SEM_RESET)}

                    ts.ler_claude_desktop = fake_desk
                    ts.pasta_estado = lambda: st_dir
                    self.assertEqual(ts.ler_claude(None, AGORA), {})
                    self.assertEqual(chamadas[0], 0)

                    os.environ.pop("TOKENSMALL_DIR", None)
                    self.assertEqual(ts.ler_claude(None, AGORA)["5"], (14.0, ts.SEM_RESET))
                    self.assertEqual(chamadas[0], 1)

                    # claude.json do statusLine prevalece sobre Desktop na janela presente
                    ts.gravar_claude({"5": {"pct": 33.0, "reset": AGORA + 7200}}, AGORA, st_dir)
                    combinado = ts.ler_claude(None, AGORA)
                    self.assertEqual(combinado["5"], (33.0, AGORA + 7200))
                    self.assertEqual(combinado["7"], (58.0, ts.SEM_RESET))
            finally:
                ts.ler_claude_desktop = orig_desk
                ts.pasta_estado = orig_pasta
                if orig_dir is None:
                    os.environ.pop("TOKENSMALL_DIR", None)
                else:
                    os.environ["TOKENSMALL_DIR"] = orig_dir


class Antigravity(unittest.TestCase):
    def test_limites_do_agy_usage(self):
        # AGORA = 1_794_700_000 -> +13800 s = +3h50
        import datetime
        alvo_iso = datetime.datetime.fromtimestamp(AGORA + 13800, tz=datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        semanal_iso = datetime.datetime.fromtimestamp(AGORA + 300000, tz=datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        saida = "\n".join([
            "Gemini Models\tWeekly Limit Remaining\t15%\t" + semanal_iso,
            "Gemini Models\tFive Hour Limit Remaining\t53%\t" + alvo_iso,
            "Claude and GPT models\tWeekly Limit Remaining\t50%\t" + semanal_iso,
            "Claude and GPT models\tFive Hour Limit Remaining\t100%\t1970-01-01T00:00:00Z",
        ])
        lido = ts._limites_do_agy_usage(saida)
        self.assertEqual(lido, {"5": (47.0, AGORA + 13800)})
        vals = ts.completar(ts.valores({"claude": {}, "codex": {}, "antigravity": lido}, AGORA))
        self.assertEqual(vals["tk_a5"], "47")
        self.assertEqual(vals["tk_a5r"], "3h50")

    def test_statusline_antigravity_grava_e_isola(self):
        import contextlib
        import io
        payload = json.dumps({
            "cwd": "C:/clientes/" + SEGREDO,
            "email": SEGREDO + "@example.com",
            "product": "antigravity",
            "quota": {
                "gemini-5h": {"remaining_fraction": 0.35, "reset_in_seconds": 3600},
                "gemini-weekly": {"remaining_fraction": 0.90, "reset_in_seconds": 500000},
            },
        })
        orig_dir = os.environ.get("TOKENSMALL_DIR")
        orig_stdin = ts.sys.stdin
        orig_time = ts.time.time
        try:
            with tempfile.TemporaryDirectory() as d:
                os.environ["TOKENSMALL_DIR"] = d
                ts.time.time = lambda: AGORA
                ts.sys.stdin = io.StringIO(payload)
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(ts.principal(["statusline"]), 0)
                self.assertEqual(buf.getvalue().strip(), "agy 65%")
                with open(os.path.join(d, "antigravity.json"), encoding="utf-8") as f:
                    raw = f.read()
                self.assertNotIn(SEGREDO, raw)
                self.assertEqual(ts.ler_antigravity(d, AGORA), {"5": (65.0, AGORA + 3600)})
        finally:
            ts.sys.stdin = orig_stdin
            ts.time.time = orig_time
            if orig_dir is None:
                os.environ.pop("TOKENSMALL_DIR", None)
            else:
                os.environ["TOKENSMALL_DIR"] = orig_dir

    def test_ler_antigravity_nao_chama_cli_em_isolamento(self):
        orig_cli = ts._ler_agy_usage
        orig_dir = os.environ.get("TOKENSMALL_DIR")
        orig_cache = dict(ts._AGY_USAGE_CACHE)
        try:
            chamadas = [0]

            def fake_cli():
                chamadas[0] += 1
                return {"5": (47.0, AGORA + 7200)}

            ts._ler_agy_usage = fake_cli
            ts._AGY_USAGE_CACHE.update({"t": -1, "dados": {}})
            with tempfile.TemporaryDirectory() as d:
                os.environ.pop("TOKENSMALL_DIR", None)
                self.assertEqual(ts.ler_antigravity(d, AGORA), {})
                self.assertEqual(chamadas[0], 0)
                os.environ["TOKENSMALL_DIR"] = d
                self.assertEqual(ts.ler_antigravity(None, AGORA), {})
                self.assertEqual(chamadas[0], 0)
                # sem isolamento: desligado por padrao nao roda o agy; ligado, roda uma vez a cada 5 min
                os.environ.pop("TOKENSMALL_DIR", None)
                orig_pasta = ts.pasta_estado
                ts.pasta_estado = lambda: d
                try:
                    self.assertEqual(ts.ler_antigravity(None, AGORA), {})
                    self.assertEqual(chamadas[0], 0)
                    ts.CONSULTAR_CLI = True
                    self.assertEqual(ts.ler_antigravity(None, AGORA), {"5": (47.0, AGORA + 7200)})
                    self.assertEqual(ts.ler_antigravity(None, AGORA + 299), {"5": (47.0, AGORA + 7200)})
                    self.assertEqual(chamadas[0], 1)
                finally:
                    ts.pasta_estado = orig_pasta
        finally:
            ts.CONSULTAR_CLI = False
            ts._ler_agy_usage = orig_cli
            ts._AGY_USAGE_CACHE.update(orig_cache)
            if orig_dir is None:
                os.environ.pop("TOKENSMALL_DIR", None)
            else:
                os.environ["TOKENSMALL_DIR"] = orig_dir


class Codex(unittest.TestCase):
    def montar(self, raiz, dia, nome, linhas):
        pasta = os.path.join(raiz, "sessions", "2026", "11", dia)
        os.makedirs(pasta, exist_ok=True)
        caminho = os.path.join(pasta, nome)
        with open(caminho, "w", encoding="utf-8") as f:
            f.write("\n".join(linhas) + "\n")
        return caminho

    def test_ultima_leitura_e_classificacao_pela_janela(self):
        with tempfile.TemporaryDirectory() as raiz:
            self.montar(raiz, "15", "rollout-2026-11-15T09-00-00-a.jsonl",
                        [linha_codex({"used_percent": 1.0, "window_minutes": 300, "resets_at": AGORA}, None)])
            self.montar(raiz, "16", "rollout-2026-11-16T08-00-00-b.jsonl",
                        [linha_codex({"used_percent": 4.0, "window_minutes": 300, "resets_at": AGORA + 600},
                                     {"used_percent": 19.0, "window_minutes": 10080, "resets_at": AGORA + 86400}),
                         "não é json",
                         json.dumps({"payload": {"type": "token_count", "rate_limits": None}}),
                         linha_codex({"used_percent": 6.0, "window_minutes": 300, "resets_at": AGORA + 600},
                                     {"used_percent": 20.0, "window_minutes": 10080, "resets_at": AGORA + 86400}),
                         json.dumps({"payload": {"type": "agent_message", "message": SEGREDO}})])
            lido = ts.ler_codex(raiz)
            self.assertEqual(lido["5"], (6.0, AGORA + 600))
            self.assertEqual(lido["7"], (20.0, AGORA + 86400))

    def test_so_semanal(self):
        with tempfile.TemporaryDirectory() as raiz:
            self.montar(raiz, "16", "rollout-x.jsonl",
                        [linha_codex({"used_percent": 30.0, "window_minutes": 10080, "resets_at": AGORA + 5000}, None)])
            self.assertEqual(ts.ler_codex(raiz), {"7": (30.0, AGORA + 5000)})

    def test_janela_desconhecida_e_sem_pasta(self):
        with tempfile.TemporaryDirectory() as raiz:
            self.montar(raiz, "16", "rollout-x.jsonl",
                        [linha_codex({"used_percent": 30.0, "window_minutes": 60, "resets_at": AGORA + 5000}, None)])
            self.assertEqual(ts.ler_codex(raiz), {})
            self.assertEqual(ts.ler_codex(os.path.join(raiz, "nao-existe")), {})

    def test_nunca_abre_arquivo_de_login(self):
        """Ao ler o Codex, só arquivos de sessions/ são abertos; auth.json, mesmo presente, fica intocado."""
        with tempfile.TemporaryDirectory() as raiz:
            with open(os.path.join(raiz, "auth.json"), "w") as f:
                f.write(SEGREDO)
            self.montar(raiz, "16", "rollout-x.jsonl",
                        [linha_codex({"used_percent": 30.0, "window_minutes": 300, "resets_at": AGORA + 5000}, None)])
            abertos = []
            original = builtins.open

            def espiao(arq, *a, **k):
                abertos.append(os.fspath(arq))
                return original(arq, *a, **k)
            builtins.open = espiao
            try:
                ts.ler_codex(raiz)
            finally:
                builtins.open = original
            self.assertTrue(abertos)
            for caminho in abertos:
                self.assertIn(os.sep + "sessions" + os.sep, caminho)

    def test_mtime_controla_idade_sem_procurar_sessao_anterior(self):
        with tempfile.TemporaryDirectory() as raiz:
            antigo = self.montar(raiz, "15", "rollout-a.jsonl",
                                  [linha_codex({"used_percent": 1.0, "window_minutes": 300,
                                                "resets_at": AGORA + 5000}, None)])
            novo = self.montar(raiz, "16", "rollout-b.jsonl",
                               [linha_codex({"used_percent": 2.0, "window_minutes": 300,
                                             "resets_at": AGORA + 5000}, None)])
            os.utime(antigo, (AGORA, AGORA))
            os.utime(novo, (AGORA - 61 * 60, AGORA - 61 * 60))
            self.assertEqual(ts.ler_codex(raiz, AGORA), {})
            os.utime(novo, (AGORA - 59 * 60, AGORA - 59 * 60))
            self.assertEqual(ts.ler_codex(raiz, AGORA)["5"], (2.0, AGORA + 5000))

    def test_pula_subagentes_com_rate_limits_nulo(self):
        with tempfile.TemporaryDirectory() as raiz:
            self.montar(raiz, "16", "rollout-2026-11-16T09-00-00-pai.jsonl",
                        [linha_codex({"used_percent": 15.0, "window_minutes": 300, "resets_at": AGORA + 5000},
                                     {"used_percent": 40.0, "window_minutes": 10080, "resets_at": AGORA + 90000})])
            for i in range(10):
                self.montar(raiz, "16", "rollout-2026-11-16T10-00-%02d-sub.jsonl" % i,
                            [json.dumps({"payload": {"type": "token_count", "rate_limits": None}})])
            lido = ts.ler_codex(raiz)
            self.assertEqual(lido["5"], (15.0, AGORA + 5000))
            self.assertEqual(lido["7"], (40.0, AGORA + 90000))

    def test_app_server_camelcase_e_fallback_sem_codex_home(self):
        rl = {
            "limitId": "codex",
            "primary": {"usedPercent": 12, "windowDurationMins": 300, "resetsAt": AGORA + 5000},
            "secondary": {"usedPercent": 53, "windowDurationMins": 10080, "resetsAt": AGORA + 90000},
            "credits": {"balance": SEGREDO},
        }
        parsed = ts._limites_de_objeto(rl)
        self.assertEqual(parsed, {"5": (12.0, AGORA + 5000), "7": (53.0, AGORA + 90000)})

        chamadas = [0]
        orig_app, orig_env, orig_cache = ts._ler_codex_app_server, os.environ.get("CODEX_HOME"), dict(ts._CODEX_APP_CACHE)
        orig_recentes = ts.sessoes_recentes
        try:
            def fake_app():
                chamadas[0] += 1
                return {"5": (0.0, AGORA + 4000), "7": (53.0, AGORA + 90000)}

            ts._ler_codex_app_server = fake_app
            with tempfile.TemporaryDirectory() as raiz:
                ts._CODEX_APP_CACHE.update({"t": -1, "dados": {}})
                # Com home explicito, nunca chama app-server
                os.environ.pop("CODEX_HOME", None)
                self.assertEqual(ts.ler_codex(raiz, AGORA), {})
                self.assertEqual(chamadas[0], 0)

                # Com CODEX_HOME definido, tambem nao chama app-server
                os.environ["CODEX_HOME"] = raiz
                self.assertEqual(ts.ler_codex(None, AGORA), {})
                self.assertEqual(chamadas[0], 0)

                # Sem home nem CODEX_HOME e sem sessao recente: so com CONSULTAR_CLI usa o app-server (e preserva o
                # rollout quando parcial); desligado por padrao, nao roda o CLI
                os.environ.pop("CODEX_HOME", None)
                sess = self.montar(raiz, "16", "rollout-parcial.jsonl",
                                   [linha_codex({"used_percent": 7.0, "window_minutes": 300, "resets_at": AGORA + 6000}, None)])
                os.utime(sess, (AGORA, AGORA))
                ts.sessoes_recentes = lambda *_: [sess]
                self.assertFalse(ts.CONSULTAR_CLI)
                self.assertEqual(ts.ler_codex(None, AGORA), {"5": (7.0, AGORA + 6000)})
                self.assertEqual(chamadas[0], 0)
                ts.CONSULTAR_CLI = True
                lido = ts.ler_codex(None, AGORA)
                self.assertEqual(chamadas[0], 1)
                self.assertEqual(lido["5"], (7.0, AGORA + 6000))
                self.assertEqual(lido["7"], (53.0, AGORA + 90000))
        finally:
            ts.CONSULTAR_CLI = False
            ts._ler_codex_app_server = orig_app
            ts.sessoes_recentes = orig_recentes
            ts._CODEX_APP_CACHE.update(orig_cache)
            if orig_env is None:
                os.environ.pop("CODEX_HOME", None)
            else:
                os.environ["CODEX_HOME"] = orig_env


class Destino(unittest.TestCase):
    def test_aceita_rede_local(self):
        for ok in ("192.168.1.50", "10.0.0.7", "127.0.0.1", "169.254.1.2", "172.16.5.5", "pomodoro.local"):
            self.assertEqual(ts.destino_seguro(ok), ok)

    def test_recusa_internet_e_nomes(self):
        for ruim in ("8.8.8.8", "example.com", "", None, "192.168.1.50/x", "192.168.1.50:80", "a b.local", "http://192.168.1.5",
                     "1.1.1.1", "300.1.1.1"):
            with self.assertRaises(ValueError, msg=str(ruim)):
                ts.destino_seguro(ruim)


class Envio(unittest.TestCase):
    """Relógio de mentira em 127.0.0.1: confere cabeçalhos e corpo, e que a chave só vai no Authorization."""

    def servidor(self, status=200, texto=b"{\"ok\":true}", location=None):
        visto = {"pedidos": 0}

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                visto["pedidos"] += 1
                visto["caminho"] = self.path
                visto["cab"] = {k.lower(): v for k, v in self.headers.items()}
                visto["corpo"] = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
                self.send_response(status)
                if location:
                    self.send_header("Location", location)
                self.send_header("Content-Length", str(len(texto)))
                self.end_headers()
                self.wfile.write(texto)

            def log_message(self, *a):
                pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)  # roda por último (as limpezas saem na ordem inversa)
        self.addCleanup(srv.shutdown)
        return srv, visto

    def test_envio_com_chave_bearer(self):
        srv, visto = self.servidor()
        corpo = ts.montar({"tk_c5": "42", "tk_c5r": "2h13"}, 900)
        self.assertIsNone(ts.enviar("127.0.0.1:%d" % srv.server_port, corpo, CHAVE))
        self.assertEqual(visto["caminho"], "/api/apps/data")
        self.assertEqual(visto["cab"]["x-smalltv"], "1")
        self.assertEqual(visto["cab"]["content-type"], "application/json")
        self.assertEqual(visto["cab"]["authorization"], "Bearer " + CHAVE)
        self.assertEqual(json.loads(visto["corpo"]), {"ttl": 900, "values": {"tk_c5": "42", "tk_c5r": "2h13"}})
        self.assertNotIn(CHAVE, visto["corpo"])  # a chave só vai no cabeçalho

    def test_erros_com_mensagem_curta_sem_a_chave(self):
        for status, trecho in ((401, "SMALLTV_CHAVE"), (403, "403"), (404, "rota"), (429, "espera"), (400, "JSON")):
            srv, _ = self.servidor(status, b"JSON invalido")
            erro = ts.enviar("127.0.0.1:%d" % srv.server_port, "{}", CHAVE)
            self.assertIn(trecho, erro)
            self.assertNotIn(CHAVE, erro)

    def test_chave_do_ambiente(self):
        antiga = os.environ.get("SMALLTV_CHAVE")
        try:
            os.environ["SMALLTV_CHAVE"] = CHAVE.upper()
            self.assertEqual(ts.chave_do_ambiente(), CHAVE.upper())
            for ruim in ("", "senha-do-painel", CHAVE[:-1], CHAVE + "0", "g" * 32, " " + CHAVE):
                os.environ["SMALLTV_CHAVE"] = ruim
                with self.assertRaises(ValueError, msg=ruim) as ctx:
                    ts.chave_do_ambiente()
                if ruim.strip():
                    self.assertNotIn(ruim, str(ctx.exception))  # não repete o valor
            os.environ.pop("SMALLTV_CHAVE")
            with self.assertRaises(ValueError):
                ts.chave_do_ambiente()
        finally:
            if antiga is None:
                os.environ.pop("SMALLTV_CHAVE", None)
            else:
                os.environ["SMALLTV_CHAVE"] = antiga

    def test_nao_usa_proxy(self):
        """Com proxy no ambiente, o envio ao relógio vai direto: o proxy (falso) não pode receber nada."""
        proxy, visto_proxy = self.servidor()
        srv, visto = self.servidor()
        antigos = {k: os.environ.get(k) for k in ("HTTP_PROXY", "http_proxy", "NO_PROXY", "no_proxy")}
        os.environ["HTTP_PROXY"] = os.environ["http_proxy"] = "http://127.0.0.1:%d" % proxy.server_port
        os.environ.pop("NO_PROXY", None)
        os.environ.pop("no_proxy", None)
        try:
            self.assertIsNone(ts.enviar("127.0.0.1:%d" % srv.server_port, ts.montar({"tk_c5": "1", "tk_c5r": "1m"}), CHAVE))
        finally:
            for k, v in antigos.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertEqual(visto["pedidos"], 1)
        self.assertEqual(visto_proxy["pedidos"], 0, "a chave de escrita foi para o proxy")

    def test_nao_segue_redirecionamento(self):
        """Um 302 para outro endereço não é seguido: o destino do redirecionamento não recebe nada (nem o Authorization)."""
        outro, visto_outro = self.servidor()
        srv, visto = self.servidor(302, b"", "http://127.0.0.1:%d/api/apps/data" % outro.server_port)
        erro = ts.enviar("127.0.0.1:%d" % srv.server_port, ts.montar({"tk_c5": "1", "tk_c5r": "1m"}), CHAVE)
        self.assertIn("redirecionamento", erro)
        self.assertNotIn(CHAVE, erro)
        self.assertEqual(visto["pedidos"], 1)
        self.assertEqual(visto_outro["pedidos"], 0, "o redirecionamento foi seguido")

    def test_sem_resposta(self):
        self.assertIn("sem resposta", ts.enviar("127.0.0.1:9", "{}", CHAVE, timeout=1))

    def test_ultimo_de_envio_bom_e_erro_nao_vaza_dados(self):
        """O laço (--uma-vez) grava ultimo.txt com horário e resultado; nunca a chave nem os valores."""
        import contextlib
        import io
        antigo, destino, coletar = os.environ.get("TOKENSMALL_DIR"), ts.destino_seguro, ts.coletar
        chave_antiga = os.environ.get("SMALLTV_CHAVE")
        try:
            with tempfile.TemporaryDirectory() as d:
                os.environ["TOKENSMALL_DIR"] = d
                os.environ["SMALLTV_CHAVE"] = CHAVE
                ts.destino_seguro = lambda texto: texto
                ts.coletar = lambda agora: {"claude": {"5": (42.0, agora + 8000)}, "codex": {}}
                for status, esperado in ((None, r"enviado tk_c5,tk_c5r,tk_c7,tk_c7p,tk_x5,tk_x5r,tk_x7,tk_x7p\n$"), (401, r"erro: chave recusada \(401\)")):
                    srv, _ = self.servidor(status) if status else self.servidor()
                    args = types.SimpleNamespace(relogio="127.0.0.1:%d" % srv.server_port, ttl=900, intervalo=60, uma_vez=True)
                    with contextlib.redirect_stdout(io.StringIO()):
                        ts.cmd_enviar(args)
                    with open(os.path.join(d, "ultimo.txt"), encoding="utf-8") as f:
                        texto = f.read()
                    self.assertRegex(texto, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d " + esperado)
                    self.assertNotIn(CHAVE, texto)
                    self.assertNotIn("42%", texto)
        finally:
            ts.destino_seguro, ts.coletar = destino, coletar
            for nome, valor in (("TOKENSMALL_DIR", antigo), ("SMALLTV_CHAVE", chave_antiga)):
                if valor is None:
                    os.environ.pop(nome, None)
                else:
                    os.environ[nome] = valor

    def test_falha_ao_gravar_ultimo_nao_levanta(self):
        antigo = os.environ.get("TOKENSMALL_DIR")
        try:
            with tempfile.TemporaryDirectory() as d:
                caminho = os.path.join(d, "nao-e-pasta")
                with open(caminho, "w") as f:
                    f.write("x")
                os.environ["TOKENSMALL_DIR"] = caminho
                srv, _ = self.servidor()
                self.assertIsNone(ts.enviar("127.0.0.1:%d" % srv.server_port, "{}", CHAVE))
        finally:
            if antigo is None:
                os.environ.pop("TOKENSMALL_DIR", None)
            else:
                os.environ["TOKENSMALL_DIR"] = antigo


class Laco(unittest.TestCase):
    class Parar(BaseException):
        pass

    def setUp(self):
        self.chave_antiga = os.environ.get("SMALLTV_CHAVE")
        os.environ["SMALLTV_CHAVE"] = CHAVE
        self.destino_original = ts.destino_seguro
        ts.destino_seguro = lambda texto: texto  # o relógio de mentira fica em 127.0.0.1:porta
        self.dir_antigo = os.environ.get("TOKENSMALL_DIR")
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["TOKENSMALL_DIR"] = self.tmp.name

    def tearDown(self):
        ts.destino_seguro = self.destino_original
        self.tmp.cleanup()
        if self.dir_antigo is None:
            os.environ.pop("TOKENSMALL_DIR", None)
        else:
            os.environ["TOKENSMALL_DIR"] = self.dir_antigo
        if self.chave_antiga is None:
            os.environ.pop("SMALLTV_CHAVE", None)
        else:
            os.environ["SMALLTV_CHAVE"] = self.chave_antiga

    def args(self, porta, intervalo=300, uma_vez=False):
        return types.SimpleNamespace(relogio="127.0.0.1:%d" % porta, ttl=900,
                                     intervalo=intervalo, uma_vez=uma_vez)

    def leitura(self, agora):
        return {"claude": {"5": (42.0, agora + 7200)}, "codex": {}}

    def test_recusas_esperam_dez_minutos(self):
        import contextlib
        import io
        original = ts.coletar
        try:
            for status in (401, 403, 404, 429, 302):
                with self.subTest(status=status):
                    srv, visto = Envio.servidor(self, status, b"", "/nao-seguir" if status == 302 else None)
                    relogio = [AGORA]
                    chamadas = [0]

                    def dormir(_):
                        chamadas[0] += 1
                        relogio[0] += 300
                        if chamadas[0] == 3:
                            raise self.Parar()

                    ts.coletar = lambda agora: self.leitura(agora)
                    with contextlib.redirect_stdout(io.StringIO()) as saida:
                        with self.assertRaises(self.Parar):
                            ts.cmd_enviar(self.args(srv.server_port), agora=lambda: relogio[0], dormir=dormir)
                    self.assertEqual(visto["pedidos"], 2)
                    self.assertIn("nova tentativa em 10 min", saida.getvalue())
        finally:
            ts.coletar = original

    def test_erro_de_rede_tenta_em_cada_volta(self):
        original_coletar, original_enviar = ts.coletar, ts.enviar
        tentativas, relogio = [0], [AGORA]

        def enviar(*_):
            tentativas[0] += 1
            return ts.Recusa("sem resposta do relógio (teste)")

        def dormir(_):
            relogio[0] += 60
            if tentativas[0] == 3:
                raise self.Parar()

        try:
            ts.coletar = lambda agora: self.leitura(agora)
            ts.enviar = enviar
            with self.assertRaises(self.Parar):
                ts.cmd_enviar(self.args(9, 60), agora=lambda: relogio[0], dormir=dormir)
            self.assertEqual(tentativas[0], 3)
        finally:
            ts.coletar, ts.enviar = original_coletar, original_enviar

    def test_relogio_de_18_campos_recebe_so_os_basicos(self):
        """Relógio na 1.26.x recusa (400) o envio com mais de 8 campos: o companheiro cai para os 6 básicos, sem Antigravity,
        ritmo nem alerta, mantém assim e volta a tentar o completo depois de REVER_COMPLETO."""
        import contextlib
        import io
        original_coletar, original_enviar = ts.coletar, ts.enviar
        corpos, relogio, voltas = [], [AGORA], [0]
        antigo = os.environ.get("TOKENSMALL_DIR")

        def leitura(agora):
            return {"claude": {"5": (42.0, agora + 7200), "7": (10.0, agora + 86400)},
                    "codex": {"5": (30.0, agora + 7200), "7": (20.0, agora + 86400)},
                    "antigravity": {"5": (91.0, agora + 4000)}}

        def enviar(host, corpo, chave, timeout=5):
            campos = json.loads(corpo)["values"]
            corpos.append(set(campos))
            if len(campos) > 6:
                return ts.Recusa("recusado (400): campos demais", False, 400)
            return None

        def dormir(_):
            voltas[0] += 1
            relogio[0] += 400
            if voltas[0] == 2:
                relogio[0] += ts.REVER_COMPLETO  # passou o prazo: o completo é tentado de novo
            if voltas[0] == 3:
                raise self.Parar()

        try:
            with tempfile.TemporaryDirectory() as d:
                os.environ["TOKENSMALL_DIR"] = d
                ts.coletar, ts.enviar = leitura, enviar
                with contextlib.redirect_stdout(io.StringIO()) as saida:
                    with self.assertRaises(self.Parar):
                        ts.cmd_enviar(self.args(9, 60), agora=lambda: relogio[0], dormir=dormir)
        finally:
            ts.coletar, ts.enviar = original_coletar, original_enviar
            if antigo is None:
                os.environ.pop("TOKENSMALL_DIR", None)
            else:
                os.environ["TOKENSMALL_DIR"] = antigo
        basicos = set(ts.BASICOS)
        self.assertEqual(len(basicos), 6)
        self.assertGreater(len(corpos[0]), 6)        # primeiro tenta o completo
        self.assertEqual(corpos[1], basicos)         # recusado por tamanho: os 6 básicos, na mesma volta
        self.assertEqual(corpos[2], basicos)         # e continua nos básicos
        self.assertGreater(len(corpos[3]), 6)        # depois do prazo, tenta o completo de novo
        self.assertEqual(corpos[4], basicos)         # recusado outra vez: volta aos básicos
        self.assertIn("6 campos básicos", saida.getvalue())

    def test_recusa_de_autenticacao_nao_reduz_campos(self):
        original_coletar, original_enviar = ts.coletar, ts.enviar
        corpos, relogio = [], [AGORA]

        def enviar(host, corpo, chave, timeout=5):
            corpos.append(len(json.loads(corpo)["values"]))
            return ts.Recusa("chave recusada (401)", True, 401)

        def dormir(_):
            raise self.Parar()

        try:
            ts.coletar = lambda agora: {"claude": {"5": (42.0, agora + 7200), "7": (10.0, agora + 86400)}, "codex": {}}
            ts.enviar = enviar
            with self.assertRaises(self.Parar):
                ts.cmd_enviar(self.args(9, 60), agora=lambda: relogio[0], dormir=dormir)
        finally:
            ts.coletar, ts.enviar = original_coletar, original_enviar
        self.assertEqual(len(corpos), 1)  # 401 não é tamanho: uma tentativa só, sem cair para os básicos

    def test_excecao_inesperada_nao_mata_o_laco(self):
        original_coletar, original_enviar = ts.coletar, ts.enviar
        chamadas, registrado = [0], []
        antigo = os.environ.get("TOKENSMALL_DIR")
        try:
            with tempfile.TemporaryDirectory() as d:
                os.environ["TOKENSMALL_DIR"] = d

                def coletar(agora):
                    chamadas[0] += 1
                    if chamadas[0] == 1:
                        raise OSError("nome-de-arquivo-que-nao-deve-sair")
                    return self.leitura(agora)

                def dormir(_):
                    if chamadas[0] == 1:
                        with open(os.path.join(d, "ultimo.txt"), encoding="utf-8") as f:
                            registrado.append(f.read())
                    else:
                        raise self.Parar()

                ts.coletar, ts.enviar = coletar, lambda *_: None
                with self.assertRaises(self.Parar):
                    ts.cmd_enviar(self.args(9, 60), agora=lambda: AGORA, dormir=dormir)
                self.assertEqual(chamadas[0], 2)
                self.assertIn("erro inesperado: OSError", registrado[0])
                self.assertNotIn("nome-de-arquivo", registrado[0])
        finally:
            ts.coletar, ts.enviar = original_coletar, original_enviar
            if antigo is None:
                os.environ.pop("TOKENSMALL_DIR", None)
            else:
                os.environ["TOKENSMALL_DIR"] = antigo

    def test_uma_vez_nao_dorme_e_propaga_excecao(self):
        original = ts.coletar
        try:
            ts.coletar = lambda agora: (_ for _ in ()).throw(OSError("teste"))
            with self.assertRaises(OSError):
                ts.cmd_enviar(self.args(9, uma_vez=True), agora=lambda: AGORA,
                               dormir=lambda _: self.fail("--uma-vez não pode dormir"))
        finally:
            ts.coletar = original


def lido(caminho, codificacao=None):
    """Conteúdo do arquivo (bytes, ou texto se vier a codificação), fechando o arquivo."""
    with open(caminho, "rb" if codificacao is None else "r", encoding=codificacao) as f:
        return f.read()


def servidor_lista(status=200):
    """Relógio de mentira em 127.0.0.1 que guarda todos os pedidos (caminho, cabeçalhos, corpo)."""
    visto = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            corpo = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
            visto.append({"caminho": self.path, "cab": {k.lower(): v for k, v in self.headers.items()}, "corpo": corpo})
            self.send_response(status)
            self.send_header("Content-Length", "11")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, visto


class Ambiente(unittest.TestCase):
    """Isola variáveis de ambiente e a pasta de estado: nenhum teste toca o ~/.claude nem o estado real do PC."""

    def setUp(self):
        self.salvo = {n: os.environ.get(n) for n in ("SMALLTV_CHAVE", "SMALLTV_IP", "TOKENSMALL_DIR")}
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["TOKENSMALL_DIR"] = self.tmp.name
        os.environ.pop("SMALLTV_CHAVE", None)   # o hook não lê a chave do ambiente
        os.environ.pop("SMALLTV_IP", None)
        self.criar_chave(CHAVE)
        self.destino = ts.destino_seguro
        ts.destino_seguro = lambda texto: texto   # o relógio de mentira fica em 127.0.0.1:porta
        self.addCleanup(self.restaurar)

    def criar_chave(self, texto):
        caminho = os.path.join(self.tmp.name, ts.ARQ_CHAVE)
        with open(caminho, "w", encoding="utf-8") as f:
            f.write(texto + "\n")
        os.chmod(caminho, 0o600)
        return caminho

    def restaurar(self):
        ts.destino_seguro = self.destino
        self.tmp.cleanup()
        for n, v in self.salvo.items():
            if v is None:
                os.environ.pop(n, None)
            else:
                os.environ[n] = v

    def servidor(self, status=200):
        srv, visto = servidor_lista(status)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        os.environ["SMALLTV_IP"] = "127.0.0.1:%d" % srv.server_port
        return visto


def evento(nome, **extra):
    d = {"session_id": SEGREDO, "transcript_path": "C:/clientes/" + SEGREDO + "/t.jsonl", "cwd": "C:/clientes/" + SEGREDO,
         "hook_event_name": nome, "message": "Claude precisa de " + SEGREDO}
    d.update(extra)
    return json.dumps(d)


class Hook(Ambiente):
    def rodar(self, entrada, agora=AGORA):
        import contextlib
        import io
        saida, erro = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
            codigo = ts.cmd_hook(entrada, agora, self.tmp.name)
        self.assertEqual(saida.getvalue(), "", "o hook não pode escrever no stdout")
        self.assertEqual(erro.getvalue(), "", "o hook não pode escrever no stderr")
        self.assertEqual(codigo, 0, "o hook sempre devolve 0")

    def test_estado_de_cada_evento(self):
        casos = [(evento("Notification", notification_type="permission_prompt"), "1"),
                 (evento("Notification", notification_type="idle_prompt"), "1"),
                 (evento("Notification", notification_type="elicitation_dialog"), "1"),
                 (evento("Notification", notification_type="auth_success"), None),
                 (evento("Notification", notification_type="plugin_notification"), None),
                 (evento("Notification", notification_type=["permission_prompt"]), None),
                 (evento("Notification"), None),
                 (evento("Stop"), "0"), (evento("UserPromptSubmit"), "0"),
                 (evento("PreToolUse"), None), ("[1,2]", None), ('"Stop"', None), ("{}", None)]
        for entrada, esperado in casos:
            self.assertEqual(ts.estado_do_evento(entrada), esperado, entrada[-70:])
        with self.assertRaises(ValueError):
            ts.estado_do_evento("isto não é json")

    def test_alerta_e_normal_vao_ao_relogio_so_com_o_estado(self):
        visto = self.servidor()
        self.rodar(evento("Notification", notification_type="permission_prompt", title=SEGREDO))
        self.rodar(evento("Stop", stop_hook_active=False, last_assistant_message=SEGREDO))
        self.assertEqual(len(visto), 2)
        for pedido in visto:
            self.assertEqual(pedido["caminho"], "/api/apps/data")
            self.assertEqual(pedido["cab"]["authorization"], "Bearer " + CHAVE)
            self.assertEqual(pedido["cab"]["x-smalltv"], "1")
            self.assertNotIn(SEGREDO, pedido["corpo"])
        self.assertEqual(json.loads(visto[0]["corpo"]), {"ttl": 3600, "values": {"tk_ale": "1"}})  # alerta fixo (1 h)
        self.assertEqual(json.loads(visto[1]["corpo"]), {"ttl": 300, "values": {"tk_ale": "0"}})
        with open(os.path.join(self.tmp.name, "hook.txt"), encoding="utf-8") as f:
            texto = f.read()
        self.assertRegex(texto, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d enviado tk_ale=0\n$")
        for proibido in (SEGREDO, CHAVE):
            self.assertNotIn(proibido, texto)

    def test_o_que_nao_interessa_ou_falta_configurar_nao_faz_nada(self):
        visto = self.servidor()
        alerta = evento("Notification", notification_type="idle_prompt")
        for entrada in (evento("Notification", notification_type="auth_success"), evento("PreToolUse"), "lixo", "", "[]"):
            self.rodar(entrada)
        self.criar_chave("senha-do-painel")                       # não tem o formato de chave de escrita
        self.rodar(alerta)
        os.unlink(os.path.join(self.tmp.name, ts.ARQ_CHAVE))      # sem chave.txt
        self.rodar(alerta)
        os.environ["SMALLTV_CHAVE"] = CHAVE                       # a chave no ambiente do Claude Code NÃO vale
        self.rodar(alerta)
        os.environ.pop("SMALLTV_CHAVE")
        self.criar_chave(CHAVE)
        ip = os.environ.pop("SMALLTV_IP")                         # sem relógio configurado
        self.rodar(alerta)
        ts.destino_seguro = self.destino                          # destino de verdade: fora da rede local é recusado
        os.environ["SMALLTV_IP"] = "8.8.8.8"
        self.rodar(alerta)
        os.environ["SMALLTV_IP"] = ip
        self.assertEqual(visto, [])
        with open(os.path.join(self.tmp.name, "hook.txt"), encoding="utf-8") as f:
            self.assertNotIn(CHAVE, f.read())

    def test_o_ip_pode_vir_de_relogio_txt(self):
        visto = self.servidor()
        ip = os.environ.pop("SMALLTV_IP")
        with open(os.path.join(self.tmp.name, ts.ARQ_RELOGIO), "w", encoding="utf-8") as f:
            f.write(ip + "\n")
        self.rodar(evento("Notification", notification_type="idle_prompt"))
        self.assertEqual(len(visto), 1)

    @unittest.skipIf(os.name == "nt", "permissão de arquivo só vale em Linux e macOS")
    def test_chave_legivel_por_outros_e_recusada(self):
        visto = self.servidor()
        os.chmod(os.path.join(self.tmp.name, ts.ARQ_CHAVE), 0o644)
        self.rodar(evento("Notification", notification_type="idle_prompt"))
        self.assertEqual(visto, [])

    def test_normal_so_vai_ao_relogio_depois_de_um_alerta(self):
        """Stop e UserPromptSubmit rodam a cada resposta e a cada mensagem: sem nada aceso, saem sem abrir rede."""
        visto = self.servidor()
        for _ in range(3):
            self.rodar(evento("Stop"))
            self.rodar(evento("UserPromptSubmit"))
        self.assertEqual(visto, [])
        self.rodar(evento("Notification", notification_type="idle_prompt"))
        self.rodar(evento("UserPromptSubmit"))       # apaga
        self.rodar(evento("Stop"))                    # já está apagado: não envia de novo
        self.rodar(evento("UserPromptSubmit"))
        self.assertEqual([json.loads(p["corpo"])["values"]["tk_ale"] for p in visto], ["1", "0"])
        self.rodar(evento("Notification", notification_type="idle_prompt"))
        self.assertEqual(len(visto), 3)

    def test_falha_nao_marca_como_enviado(self):
        visto = self.servidor(status=500)
        self.rodar(evento("Notification", notification_type="idle_prompt"), AGORA)
        self.rodar(evento("Stop"), AGORA + 60)        # o alerta não chegou ao relógio: não há o que apagar
        self.assertEqual(len(visto), 1)

    def test_relogio_fora_do_ar_nao_atrasa_o_proximo_hook(self):
        visto = self.servidor(status=500)
        self.rodar(evento("Notification", notification_type="idle_prompt"), AGORA)
        self.rodar(evento("Notification", notification_type="idle_prompt"), AGORA + 10)       # ainda na espera de 30 s: nem tenta
        self.assertEqual(len(visto), 1)
        self.rodar(evento("Notification", notification_type="idle_prompt"), AGORA + 31)
        self.assertEqual(len(visto), 2)

    def test_chave_recusada_espera_dez_minutos(self):
        visto = self.servidor(status=401)
        self.rodar(evento("Notification", notification_type="idle_prompt"), AGORA)
        self.rodar(evento("Notification", notification_type="idle_prompt"), AGORA + 599)
        self.assertEqual(len(visto), 1)
        self.rodar(evento("Notification", notification_type="idle_prompt"), AGORA + 601)
        self.assertEqual(len(visto), 2)

    def test_porta_fechada_nao_levanta_e_o_timeout_cabe_no_do_claude_code(self):
        os.environ["SMALLTV_IP"] = "127.0.0.1:1"
        self.rodar(evento("Notification", notification_type="idle_prompt"))
        self.assertLessEqual(ts.HOOK_TIMEOUT, 1.5)

    def test_principal_hook_ignora_argumentos_estranhos_e_le_o_stdin(self):
        import contextlib
        import io
        visto = self.servidor()
        antigo = ts.sys.stdin
        try:
            for argv in (["hook"], ["hook", "--qualquer-coisa", "x"]):
                ts.sys.stdin = io.StringIO(evento("Notification", notification_type="idle_prompt"))
                saida = io.StringIO()
                with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
                    self.assertEqual(ts.principal(argv), 0)
                self.assertEqual(saida.getvalue(), "")
            ts.sys.stdin = None
            self.assertEqual(ts.principal(["hook"]), 0)
        finally:
            ts.sys.stdin = antigo
        self.assertEqual(len(visto), 2)

    def test_processo_de_verdade_sai_em_silencio_com_codigo_0(self):
        import subprocess
        import sys
        ambiente = {k: v for k, v in os.environ.items() if k not in ("SMALLTV_IP", "SMALLTV_CHAVE")}
        ambiente["TOKENSMALL_DIR"] = self.tmp.name
        for entrada in (evento("Stop"), "lixo", ""):
            r = subprocess.run([sys.executable, "-I", os.path.join(AQUI, "tokensmall.py"), "hook"], input=entrada,
                               capture_output=True, text=True, env=ambiente, timeout=20)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_codigo_do_hook_nao_imprime_e_so_devolve_zero(self):
        with open(os.path.join(AQUI, "tokensmall.py"), encoding="utf-8") as f:
            arvore = ast.parse(f.read())
        funcao = next(n for n in ast.walk(arvore) if isinstance(n, ast.FunctionDef) and n.name == "cmd_hook")
        for n in ast.walk(funcao):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
                self.assertNotIn(n.func.id, ("print", "input", "exit", "quit"))
            if isinstance(n, ast.Attribute) and n.attr == "write":
                self.fail("cmd_hook não escreve em stream nenhum")
            if isinstance(n, ast.Return):
                self.assertTrue(isinstance(n.value, ast.Constant) and n.value.value == 0)
            self.assertNotIsInstance(n, ast.Raise)


class SettingsDoClaudeCode(Ambiente):
    """Instalar e remover os hooks. Só em arquivos temporários: o settings.json do PC nunca é aberto."""

    def arquivo(self, conteudo=None, nome="settings.json"):
        caminho = os.path.join(self.tmp.name, "claude", nome)
        if conteudo is not None:
            os.makedirs(os.path.dirname(caminho), exist_ok=True)
            with open(caminho, "w", encoding="utf-8") as f:
                f.write(conteudo if isinstance(conteudo, str) else json.dumps(conteudo, indent=2, ensure_ascii=False))
        return caminho

    def ler(self, caminho):
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)

    def args(self, acao, caminho, sim=True):
        return types.SimpleNamespace(acao=acao, settings=caminho, sim=sim)

    def rodar(self, args, **kw):
        import contextlib
        import io
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
            codigo = ts.cmd_hooks(args, agora=AGORA, **kw)
        return codigo, saida.getvalue()

    DONO = {"theme": "dark", "env": {"FOO": "1"}, "permissions": {"allow": ["Bash(ls)"]},
            "statusLine": {"type": "command", "command": "meu-script"},
            "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "notificar-no-slack"}]}],
                      "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "auditar"}]}]}}

    def test_mescla_sem_apagar_o_que_ja_existe(self):
        import copy
        novo = ts.mesclar_hooks(copy.deepcopy(self.DONO), '"py" "x/tokensmall.py" hook')
        for chave in ("theme", "env", "permissions", "statusLine"):
            self.assertEqual(novo[chave], self.DONO[chave])
        self.assertEqual(novo["hooks"]["PreToolUse"], self.DONO["hooks"]["PreToolUse"])
        self.assertEqual(novo["hooks"]["Stop"][0], self.DONO["hooks"]["Stop"][0])      # o hook dele continua primeiro
        self.assertEqual(len(novo["hooks"]["Stop"]), 2)
        for ev in ts.EVENTOS_HOOK:
            nossos = [h for g in novo["hooks"][ev] for h in g["hooks"] if ts._nosso(h)]
            self.assertEqual(len(nossos), 1, ev)
            self.assertEqual((nossos[0]["type"], nossos[0]["timeout"]), ("command", 2))

    def test_instalar_duas_vezes_nao_duplica(self):
        import copy
        uma = ts.mesclar_hooks(copy.deepcopy(self.DONO), '"py" "x/tokensmall.py" hook')
        duas = ts.mesclar_hooks(copy.deepcopy(uma), '"py" "x/tokensmall.py" hook')
        self.assertEqual(uma, duas)
        outra = ts.mesclar_hooks(copy.deepcopy(uma), '"py2" "y/tokensmall.py" hook')   # mudou de lugar: troca, não soma
        self.assertEqual(sum(ts._nosso(h) for g in outra["hooks"]["Stop"] for h in g["hooks"]), 1)

    def test_remover_devolve_o_original(self):
        import copy
        for original in (self.DONO, {}, {"theme": "light"},
                         {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "a"}]}]}}):
            com = ts.mesclar_hooks(copy.deepcopy(original), '"py" "x/tokensmall.py" hook')
            self.assertGreaterEqual(ts.tirar_hooks(com), 3)
            self.assertEqual(com, original)
            self.assertEqual(ts.tirar_hooks(com), 0)

    def test_remover_poupa_o_handler_dele_no_mesmo_grupo(self):
        dados = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "dele"},
                                               {"type": "command", "command": '"py" "x/tokensmall.py" hook'}]}]}}
        self.assertEqual(ts.tirar_hooks(dados), 1)
        self.assertEqual(dados, {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "dele"}]}]}})
        # comando parecido, mas que não é o nosso, nunca é removido
        parecido = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python outro/tokensmall.py hook --x"},
                                                  {"type": "command", "command": "echo tokensmall.py hook ok"}]}]}}
        self.assertEqual(ts.tirar_hooks(parecido), 0)

    def test_estrutura_estranha_recusa_sem_alterar(self):
        for ruim in ({"hooks": []}, {"hooks": {"Stop": {"a": 1}}}, {"hooks": {"Stop": ["texto"]}},
                     {"hooks": {"Stop": [{"hooks": 3}]}}):
            c = self.arquivo(ruim)
            antes = lido(c)
            with self.assertRaises(ValueError):
                self.rodar(self.args("instalar", c))
            self.assertEqual(lido(c), antes)
            self.assertEqual(os.listdir(os.path.dirname(c)), ["settings.json"])   # nem backup nem sobra

    def test_json_invalido_nao_e_tocado(self):
        c = self.arquivo("{ isto não é json")
        with self.assertRaises(ValueError):
            self.rodar(self.args("instalar", c))
        self.assertEqual(lido(c, "utf-8"), "{ isto não é json")
        self.assertEqual(ts.principal(["hooks", "instalar", "--sim", "--settings", c]), 2)   # erro limpo, sem traceback
        self.assertEqual(lido(c, "utf-8"), "{ isto não é json")

    def test_instalar_faz_backup_igual_ao_original_e_grava_json_valido(self):
        c = self.arquivo(self.DONO)
        original = lido(c)
        codigo, saida = self.rodar(self.args("instalar", c))
        self.assertEqual(codigo, 0)
        backups = [n for n in os.listdir(os.path.dirname(c)) if n.endswith(".bak")]
        self.assertEqual(len(backups), 1)
        self.assertEqual(lido(os.path.join(os.path.dirname(c), backups[0])), original)
        dados = self.ler(c)
        self.assertEqual(dados["statusLine"], self.DONO["statusLine"])
        self.assertEqual(sorted(dados["hooks"]), sorted(set(ts.EVENTOS_HOOK) | {"PreToolUse"}))
        self.assertEqual([n for n in os.listdir(os.path.dirname(c)) if n.endswith(".tmp")], [])
        # o comando instalado: sem chave, sem IP, com barras normais, apontando para este tokensmall.py
        texto = lido(c, "utf-8")
        for proibido in (CHAVE, "SMALLTV_CHAVE", "Bearer", "192.168"):
            self.assertNotIn(proibido, texto)
        comando = next(h["command"] for g in dados["hooks"]["Notification"] for h in g["hooks"] if ts._nosso(h))
        self.assertTrue(comando.endswith('tokensmall.py" hook'))
        self.assertNotIn("\\", comando)
        # desinstalar: outro backup, e o conteúdo volta ao de antes
        codigo, _ = self.rodar(self.args("remover", c))
        self.assertEqual(codigo, 0)
        self.assertEqual(self.ler(c), self.DONO)
        self.assertEqual(len([n for n in os.listdir(os.path.dirname(c)) if n.endswith(".bak")]), 2)

    def test_sem_arquivo_cria_sem_backup(self):
        c = self.arquivo()
        codigo, _ = self.rodar(self.args("instalar", c))
        self.assertEqual((codigo, os.listdir(os.path.dirname(c))), (0, ["settings.json"]))
        self.assertEqual(sorted(self.ler(c)["hooks"]), sorted(ts.EVENTOS_HOOK))

    def test_confirmacao_explicita(self):
        c = self.arquivo(self.DONO)
        original = lido(c)
        # sem --sim e sem terminal (como num script): recusa
        codigo, saida = self.rodar(self.args("instalar", c, sim=False), interativo=False)
        self.assertEqual(codigo, 2)
        self.assertEqual(lido(c), original)
        # com terminal: qualquer resposta que não seja SIM cancela
        for resposta in ("", "n", "não", "sim senhor", "s"):
            codigo, saida = self.rodar(self.args("instalar", c, sim=False), interativo=True,
                                       perguntar=lambda t, r=resposta: r)
            self.assertEqual(codigo, 1, resposta)
            self.assertEqual(lido(c), original)
        self.assertEqual([n for n in os.listdir(os.path.dirname(c)) if n != "settings.json"], [])
        codigo, _ = self.rodar(self.args("instalar", c, sim=False), interativo=True, perguntar=lambda t: " sim ")
        self.assertEqual(codigo, 0)
        self.assertNotEqual(lido(c), original)

    def test_remover_sem_nada_nosso_nao_mexe(self):
        c = self.arquivo(self.DONO)
        original = lido(c)
        codigo, saida = self.rodar(self.args("remover", c))
        self.assertEqual(codigo, 0)
        self.assertIn("nada a remover", saida)
        self.assertEqual(lido(c), original)
        self.assertEqual(os.listdir(os.path.dirname(c)), ["settings.json"])

    def test_o_padrao_e_o_settings_do_usuario(self):
        self.assertEqual(ts.caminho_settings(None).replace("\\", "/").split("/")[-2:], [".claude", "settings.json"])
        self.assertEqual(ts.caminho_settings("x.json"), "x.json")

    def test_caminho_que_o_shell_interpretaria_e_recusado(self):
        antigo = ts.__file__
        try:
            for ruim in ('C:/a"b/tokensmall.py', "C:/a$b/tokensmall.py", "C:/a`b/tokensmall.py"):
                ts.__file__ = ruim
                with self.assertRaises(ValueError):
                    ts.comando_hook()
        finally:
            ts.__file__ = antigo


class EstimativaClaude(unittest.TestCase):
    """Desktop por conta e estimativa local da janela de 5 h (--estimar-claude)."""

    @staticmethod
    def _iso(t):
        import datetime
        return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat().replace("+00:00", "Z")

    def _resposta(self, t, saida, rid):
        # 400.000 tokens de saída no Opus = peso 10
        return json.dumps({"type": "assistant", "timestamp": self._iso(t), "requestId": "req_" + rid, "sessionId": SEGREDO,
                           "cwd": "C:/clientes/" + SEGREDO,
                           "message": {"id": "msg_" + rid, "model": "claude-opus-5-5",
                                       "content": [{"type": "text", "text": "a senha é " + SEGREDO}],
                                       "usage": {"input_tokens": 0, "output_tokens": saida,
                                                 "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}}})

    def _cenario(self, d, agora=AGORA):
        """Conta X calibrada (3 dias batendo 100 % com peso 10), um intervalo na conta Y com uso pesado que não pode
        contar, e a janela atual da conta X com peso 5 (= 50 %)."""
        amostras, linhas = [], []
        for dia in (3, 2, 1):
            t = agora - dia * 86400
            linhas.append(self._resposta(t - 3600, 400000, "cal%d" % dia))
            amostras.append({"t": (t + 60) * 1000, "org": "org-X-" + SEGREDO, "u": {"fh": 100, "sd": 30}})
        t1 = agora - 86400
        amostras.append({"t": (t1 + 3600) * 1000, "org": "org-Y", "u": {"fh": 0, "sd": 5}})
        linhas.append(self._resposta(t1 + 7200, 4000000, "y"))
        amostras.append({"t": (t1 + 4 * 3600) * 1000, "org": "org-X-" + SEGREDO, "u": {"fh": 0, "sd": 40}})
        amostras.append({"t": (agora - 7200) * 1000, "org": "org-X-" + SEGREDO, "u": {"fh": 0, "sd": 41}})
        atual = agora - 1800
        linhas.append(self._resposta(atual, 200000, "agora"))
        linhas.append(self._resposta(atual, 200000, "agora"))   # mesma resposta repetida: conta uma vez
        linhas.append(json.dumps({"type": "user", "usage": SEGREDO, "message": {"content": SEGREDO}}))
        linhas.append('{"type": "assistant", "usage": quebrado ' + SEGREDO)
        linhas.append("[1, 2, 3]")
        proj = os.path.join(d, "claude", "projects", "C--clientes-" + SEGREDO)
        os.makedirs(proj)
        with open(os.path.join(proj, "sessao.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(linhas) + "\n")
        desk = os.path.join(d, "desk")
        os.makedirs(desk)
        with open(os.path.join(desk, "plan-usage-history.json"), "w", encoding="utf-8") as f:
            json.dump({"version": 1, "samples": amostras}, f)
        return os.path.join(d, "claude", "projects"), desk, atual - atual % 3600 + 5 * 3600

    def test_desktop_usa_so_a_conta_em_uso(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "plan-usage-history.json"), "w", encoding="utf-8") as f:
                json.dump({"samples": [
                    {"t": (AGORA - 1200) * 1000, "org": "A", "u": {"fh": 100, "sd": 94}},
                    {"t": (AGORA - 600) * 1000, "org": "B", "u": {"fh": 0, "sd": 34}},
                    {"t": (AGORA - 300) * 1000, "org": "B", "u": {"fh": 12}}]}, f)
            self.assertEqual(ts.ler_claude_desktop(d, AGORA), {"5": (12.0, ts.SEM_RESET), "7": (34.0, ts.SEM_RESET)})

    def test_estima_a_janela_atual_da_conta(self):
        with tempfile.TemporaryDirectory() as d:
            proj, desk, reinicio = self._cenario(d)
            est = ts.estimar_claude(AGORA, proj, desk)
            self.assertEqual(est, {"5": (50.0, reinicio)})
            # sem 3 leituras de 100 % da própria conta, não estima
            with open(os.path.join(desk, "plan-usage-history.json"), encoding="utf-8") as f:
                dados = json.load(f)
            dados["samples"] = dados["samples"][2:]
            with open(os.path.join(desk, "plan-usage-history.json"), "w", encoding="utf-8") as f:
                json.dump(dados, f)
            self.assertEqual(ts.estimar_claude(AGORA, proj, desk), {})

    def test_janela_vencida_e_zero(self):
        with tempfile.TemporaryDirectory() as d:
            proj, desk, reinicio = self._cenario(d)
            self.assertEqual(ts.estimar_claude(reinicio + 60, proj, desk), {"5": (0.0, ts.SEM_RESET)})

    def test_prioridades_em_ler_claude(self):
        orig = (ts.ESTIMAR_CLAUDE, ts.estimar_claude, ts._desktop_com_horario, ts.ler_claude_desktop, ts.pasta_estado)
        anterior = os.environ.pop("TOKENSMALL_DIR", None)
        with tempfile.TemporaryDirectory() as d:
            try:
                ts.pasta_estado = lambda: d
                ts.estimar_claude = lambda agora: {"5": (30.0, AGORA + 600)}
                ts._desktop_com_horario = lambda agora=None: {"5": (45.0, ts.SEM_RESET, AGORA - 600),
                                                              "7": (20.0, ts.SEM_RESET, AGORA - 600)}
                ts.ler_claude_desktop = lambda agora=None: {j: v[:2] for j, v in ts._desktop_com_horario().items()}
                ts.ESTIMAR_CLAUDE = False
                self.assertEqual(ts.ler_claude(None, AGORA)["5"], (45.0, ts.SEM_RESET))
                ts.ESTIMAR_CLAUDE = True
                # a leitura real do Desktop é piso; o reinício vem da estimativa
                self.assertEqual(ts.ler_claude(None, AGORA)["5"], (45.0, AGORA + 600))
                self.assertEqual(ts.FONTE_CLAUDE["5"], "estimado")
                ts.estimar_claude = lambda agora: {"5": (70.0, AGORA + 600)}
                self.assertEqual(ts.ler_claude(None, AGORA)["5"], (70.0, AGORA + 600))
                # 100 % gravado antes do início da janela estimada (a anterior, já zerada) não vira piso
                ts._desktop_com_horario = lambda agora=None: {"5": (100.0, ts.SEM_RESET, AGORA - 1200)}
                ts.estimar_claude = lambda agora: {"5": (3.0, AGORA - 900 + ts.JANELA_5H)}
                self.assertEqual(ts.ler_claude(None, AGORA)["5"], (3.0, AGORA - 900 + ts.JANELA_5H))
                # sem janela ativa na estimativa, a leitura real vale como antes
                ts.estimar_claude = lambda agora: {"5": (0.0, ts.SEM_RESET)}
                self.assertEqual(ts.ler_claude(None, AGORA)["5"], (100.0, ts.SEM_RESET))
                # o statusLine real vence a estimativa
                ts.gravar_claude(ts.limites_do_statusline(statusline_json()), AGORA, d)
                self.assertEqual(ts.ler_claude(None, AGORA)["5"], (23.5, AGORA + 7380))
                self.assertEqual(ts.FONTE_CLAUDE["5"], "statusline")
            finally:
                (ts.ESTIMAR_CLAUDE, ts.estimar_claude, ts._desktop_com_horario, ts.ler_claude_desktop,
                 ts.pasta_estado) = orig
                if anterior is not None:
                    os.environ["TOKENSMALL_DIR"] = anterior

    def test_segredo_da_transcricao_nao_sai(self):
        """Transcrição com segredo, ids e caminho de cliente: nada disso aparece na saída, nos erros, no disco de
        estado nem no que fica em memória."""
        import io
        import contextlib
        orig = (ts.ESTIMAR_CLAUDE, ts._arquivos_claude_desktop, ts.pasta_estado, ts.ler_codex, ts.ler_antigravity)
        anteriores = {k: os.environ.pop(k, None) for k in ("TOKENSMALL_DIR", "CLAUDE_CONFIG_DIR", "TOKENSMALL_ESTIMAR")}
        import time
        with tempfile.TemporaryDirectory() as d:
            proj, desk, _ = self._cenario(d, int(time.time()))
            estado = os.path.join(d, "estado")
            os.makedirs(estado)
            try:
                os.environ["CLAUDE_CONFIG_DIR"] = os.path.dirname(proj)
                ts._arquivos_claude_desktop = lambda base=None: [os.path.join(desk, "plan-usage-history.json")]
                ts.pasta_estado = lambda: estado
                ts.ler_codex = lambda home=None, agora=None: {}
                ts.ler_antigravity = lambda pasta=None, agora=None: {}
                saida, erros = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erros):
                    self.assertEqual(ts.principal(["ver", "--estimar-claude"]), 0)
                texto = saida.getvalue() + erros.getvalue()
                self.assertIn("tk_c5", texto)
                self.assertIn("estimado", texto)
                for proibido in (SEGREDO, "req_", "msg_", "org-", "clientes"):
                    self.assertNotIn(proibido, texto)
                    self.assertNotIn(proibido, repr(ts._TRANSCRICOES.values()))
                for raiz, _, arquivos in os.walk(estado):
                    for nome in arquivos:
                        with open(os.path.join(raiz, nome), encoding="utf-8", errors="replace") as f:
                            self.assertNotIn(SEGREDO, f.read())
            finally:
                (ts.ESTIMAR_CLAUDE, ts._arquivos_claude_desktop, ts.pasta_estado, ts.ler_codex,
                 ts.ler_antigravity) = orig
                for k, v in anteriores.items():
                    os.environ.pop(k, None)
                    if v is not None:
                        os.environ[k] = v


class Regra1(unittest.TestCase):
    """A regra nº 1 da K13 vigiada no código: nada de arquivo de login nem API de assinatura no tokensmall.py."""

    def test_codigo_sem_credencial(self):
        with open(os.path.join(AQUI, "tokensmall.py"), encoding="utf-8") as f:
            src = f.read()
        arvore = ast.parse(src)
        texto = ast.get_docstring(arvore) or ""
        sem_doc = src.replace(texto, "", 1)
        proibidos = ["auth.json", ".credentials", "accessToken", "access_token", "refresh_token", "oauth", "SMALLTV_SENHA", "Basic ",
                     "api.anthropic.com", "/api/oauth", "claude-code/", "chatgpt.com", "security find", "keychain", "cookie"]
        for p in proibidos:
            self.assertNotIn(p.lower(), sem_doc.lower(), p)

    def test_unico_segredo_e_a_chave_do_relogio(self):
        with open(os.path.join(AQUI, "tokensmall.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertEqual(src.count("os.environ.get(\"SMALLTV_CHAVE\")"), 1)
        self.assertEqual(src.count("\"Bearer \""), 1)  # só em autenticacao()
        self.assertNotIn("print(chave", src)


if __name__ == "__main__":
    unittest.main()
