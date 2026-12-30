"""Motor unificado do SmallTV Companheiro (Musica via GSMTC + IAs via tokensmall)."""
import http.client
import importlib.util
import json
import os
import re
import shlex
import shutil
import socket
import sys
import tempfile
import threading
import time

try:
    from . import config_comp, credenciais, leitores, sistema
except ImportError:
    import config_comp
    import credenciais
    import leitores
    import sistema

AQUI = os.path.dirname(os.path.abspath(__file__))
MINIAPPS_DIR = os.path.dirname(AQUI)


def _pil_disponivel():
    try:
        from PIL import Image, ImageFilter, ImageOps  # noqa: F401
        return True
    except ImportError:
        return False


PIL_DISPONIVEL = _pil_disponivel()


def _caminho_modulo(subpasta, nome_arq):
    candidatos = [
        os.path.join(MINIAPPS_DIR, subpasta, nome_arq),
        os.path.join(AQUI, nome_arq),
    ]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidatos.extend([
            os.path.join(meipass, "miniapps", subpasta, nome_arq),
            os.path.join(meipass, subpasta, nome_arq),
            os.path.join(meipass, nome_arq),
        ])
    for cam in candidatos:
        if os.path.isfile(cam):
            return cam
    raise FileNotFoundError(f"módulo {subpasta}/{nome_arq} não encontrado")


def carregar_modulos():
    """Carrega musica.py e tokensmall.py sem duplicar modulos ja importados."""
    carregados = {}
    for mod_nome, subpasta, arq in (("musica", "musica", "musica.py"), ("tokensmall", "tokensmall", "tokensmall.py")):
        if mod_nome in sys.modules:
            carregados[mod_nome] = sys.modules[mod_nome]
            continue
        caminho = _caminho_modulo(subpasta, arq)
        spec = importlib.util.spec_from_file_location(mod_nome, caminho)
        if spec is None or spec.loader is None:
            raise ImportError(f"não foi possível carregar {caminho}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_nome] = mod
        spec.loader.exec_module(mod)
        carregados[mod_nome] = mod
    return carregados["musica"], carregados["tokensmall"]


def _partes_host(host):
    h, sep, porta_txt = host.rpartition(":")
    return (h, int(porta_txt)) if sep else (host, 80)


def testar_conexao(host, chave=None, timeout=4):
    """Testa conectividade local com /api/state e, se informada, valida a chave sem alterar dados."""
    try:
        alvo = config_comp.destino_seguro(host)
    except ValueError as err:
        return {"ok": False, "chave_ok": None, "versao": "", "mensagem": str(err)}

    chave_limpa = None
    if chave is not None and str(chave).strip():
        try:
            chave_limpa = credenciais.normalizar_chave(chave)
        except ValueError as err:
            return {"ok": False, "chave_ok": False, "versao": "", "mensagem": str(err)}

    alvo_host, alvo_porta = _partes_host(alvo)
    versao = ""
    conn = http.client.HTTPConnection(alvo_host, alvo_porta, timeout=timeout)
    try:
        conn.connect()
        if conn.sock is not None:
            conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn.request("GET", "/api/state?cfg=0", headers={"Host": alvo, "Connection": "close"})
        resp = conn.getresponse()
        corpo = resp.read(16384)  # "ver" e o ultimo campo: resposta cortada nao mostra a versao
        status = resp.status
    except (OSError, http.client.HTTPException) as err:
        return {"ok": False, "chave_ok": None, "versao": "", "mensagem": f"sem resposta do relógio ({err})"}
    finally:
        conn.close()

    if 300 <= status < 400:
        return {"ok": False, "chave_ok": None, "versao": "", "mensagem": f"redirecionamento ({status}) recusado"}
    if status == 200:
        try:
            dados = json.loads(corpo.decode("utf-8", "replace"))
            if isinstance(dados, dict) and dados.get("ver"):
                versao = str(dados["ver"])
        except ValueError:
            pass
    elif status != 401:
        return {"ok": False, "chave_ok": None, "versao": "", "mensagem": f"relógio respondeu HTTP {status}"}

    if not chave_limpa:
        ver_txt = f" (firmware {versao})" if versao else ""
        return {"ok": True, "chave_ok": None, "versao": versao, "mensagem": f"Relógio acessível{ver_txt}. Falta validar a chave."}

    conn2 = http.client.HTTPConnection(alvo_host, alvo_porta, timeout=timeout)
    try:
        conn2.connect()
        if conn2.sock is not None:
            conn2.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn2.request(
            "POST",
            "/api/apps/data",
            body=b"{}",
            headers={
                "Host": alvo,
                "X-SmallTV": "1",
                "Authorization": "Bearer " + chave_limpa,
                "Content-Type": "application/json",
                "Content-Length": "2",
                "Connection": "close",
            },
        )
        resp2 = conn2.getresponse()
        _ = resp2.read(256)
        st2 = resp2.status
    except (OSError, http.client.HTTPException) as err:
        return {"ok": False, "chave_ok": False, "versao": versao, "mensagem": f"erro ao conferir a chave ({err})"}
    finally:
        conn2.close()

    if 300 <= st2 < 400:
        return {"ok": False, "chave_ok": False, "versao": versao, "mensagem": f"redirecionamento ({st2}) recusado"}
    if st2 in (200, 400):
        ver_txt = f" · v{versao}" if versao else ""
        return {"ok": True, "chave_ok": True, "versao": versao, "mensagem": f"Conectado e chave válida{ver_txt}."}
    if st2 == 401:
        return {"ok": True, "chave_ok": False, "versao": versao, "mensagem": "Relógio encontrado, mas chave recusada (401)."}
    if st2 == 403:
        return {"ok": True, "chave_ok": False, "versao": versao, "mensagem": "Recusado (403): crie a chave no painel e use o IP local."}
    if st2 == 404:
        return {"ok": True, "chave_ok": False, "versao": versao, "mensagem": "Rota /api/apps/data ausente (404): atualize o firmware."}
    if st2 == 429:
        return {"ok": True, "chave_ok": False, "versao": versao, "mensagem": "Muitas tentativas (429): aguarde alguns segundos."}
    return {"ok": False, "chave_ok": False, "versao": versao, "mensagem": f"Resposta inesperada ({st2})."}


def _caminho_cmd(caminho):
    if not sistema.WINDOWS:
        return shlex.quote(str(caminho))  # o statusLine passa pelo shell
    p = str(caminho).replace("\\", "/")
    return f'"{p}"' if " " in p else p


def _python_console_real():
    exe = os.path.abspath(sys.executable)
    if os.name == "nt":
        pasta = os.path.dirname(exe)
        base = os.path.basename(exe).lower()
        if base.startswith("pythonw"):
            irmao = os.path.join(pasta, "python.exe")
            if os.path.isfile(irmao) and not credenciais._eh_atalho_store(irmao):
                return irmao
        if credenciais._eh_atalho_store(exe):
            pyw = credenciais.resolver_pythonw()
            if pyw:
                cand = os.path.join(os.path.dirname(pyw), "python.exe")
                if os.path.isfile(cand):
                    return cand
    return exe


def comando_statusline_padrao():
    """Monta comando de statusLine sem aspas extras quando nao ha espacos no caminho."""
    if getattr(sys, "frozen", False):
        return f"{_caminho_cmd(sys.executable)} statusline --silencioso"
    py = _python_console_real()
    ts_arq = _caminho_modulo("tokensmall", "tokensmall.py")
    return f"{_caminho_cmd(py)} {_caminho_cmd(ts_arq)} statusline --silencioso"


def _atualizar_json_com_backup(caminho, transformar):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    dados = {}
    existia = os.path.isfile(caminho)
    if existia:
        with open(caminho, "r", encoding="utf-8") as f:
            bruto = f.read().strip()
        if bruto:
            parsed = json.loads(bruto)
            if not isinstance(parsed, dict):
                raise ValueError(f"conteúdo inválido em {caminho}")
            dados = parsed
        backup = caminho + SUFIXO_BACKUP
        sl = dados.get("statusLine")
        ja_nosso = _eh_nosso(str((sl.get("command") if isinstance(sl, dict) else sl) or ""))
        # um statusLine alheio e novo renova o backup: é ele que o Restaurar tem de trazer de volta
        if not ja_nosso and (sl or not os.path.exists(backup)):
            shutil.copy2(caminho, backup)
    transformar(dados)
    _gravar_json(caminho, dados)
    return existia


def _ler_json_objeto(caminho):
    """Objeto JSON do arquivo ({} se vazio). ValueError se não der para ler."""
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            bruto = f.read().strip()
        dados = json.loads(bruto) if bruto else {}
    except (OSError, ValueError):
        dados = None
    if not isinstance(dados, dict):
        raise ValueError(f"não consegui ler {caminho}; nada foi alterado")
    return dados


def _gravar_json(caminho, dados):
    """Temporário na mesma pasta e os.replace: o arquivo nunca fica pela metade."""
    pasta = os.path.dirname(os.path.abspath(caminho))
    fd, tmp = tempfile.mkstemp(dir=pasta, prefix=".settings-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dados, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, caminho)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


SUFIXO_BACKUP = ".bak-tokensmall"


def _caminhos_settings(claude_settings=None, agy_settings=None):
    home = os.path.expanduser("~")
    c_path = claude_settings or os.path.join(home, ".claude", "settings.json")
    a_path = agy_settings or os.path.join(home, ".gemini", "antigravity-cli", "settings.json")
    return c_path, a_path


def _statusline_atual(caminho):
    """Comando de statusLine que ja esta no arquivo ('' se nao houver; None se o arquivo nao abre)."""
    if not os.path.isfile(caminho):
        return ""
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            bruto = f.read().strip()
        dados = json.loads(bruto) if bruto else {}
    except (OSError, ValueError):
        return None
    if not isinstance(dados, dict):
        return None
    sl = dados.get("statusLine")
    if isinstance(sl, dict):
        return str(sl.get("command") or "")
    return str(sl or "")


def _eh_nosso(comando):
    return "tokensmall" in comando or "SmallTV-Companheiro" in comando or comando.endswith("statusline --silencioso")


def estado_hooks_ia(claude_settings=None, agy_settings=None):
    """Para a confirmacao: statusLine atual de cada arquivo, se e nosso e se existe backup para restaurar."""
    saida = {}
    for nome, cam in zip(("claude", "antigravity"), _caminhos_settings(claude_settings, agy_settings)):
        atual = _statusline_atual(cam)
        saida[nome] = {
            "arquivo": cam,
            "atual": atual,
            "nosso": bool(atual) and _eh_nosso(atual),
            "alheio": bool(atual) and not _eh_nosso(atual),
            "ilegivel": atual is None,
            "backup": os.path.isfile(cam + SUFIXO_BACKUP),
        }
    return saida


def restaurar_hooks_ia(claude_settings=None, agy_settings=None):
    """Devolve só o statusLine ao que era no backup .bak-tokensmall; as outras chaves ficam como estão hoje.

    Não mexe num statusLine que não é nosso. Se algum arquivo não abrir, levanta ValueError antes de gravar."""
    planos = []
    for cam in _caminhos_settings(claude_settings, agy_settings):
        bak = cam + SUFIXO_BACKUP
        tem_bak = os.path.isfile(bak)
        if not os.path.isfile(cam):
            if tem_bak:
                planos.append((cam, bak, None))
            continue
        dados = _ler_json_objeto(cam)
        sl = dados.get("statusLine")
        atual = str((sl.get("command") if isinstance(sl, dict) else sl) or "")
        if atual and not _eh_nosso(atual):
            continue
        antes = _ler_json_objeto(bak) if tem_bak else {}
        if "statusLine" in antes:
            dados["statusLine"] = antes["statusLine"]
        elif atual:
            del dados["statusLine"]
        elif not tem_bak:
            continue
        planos.append((cam, bak if tem_bak else None, dados))

    for cam, bak, dados in planos:
        if dados is None:
            os.replace(bak, cam)
            continue
        _gravar_json(cam, dados)
        if bak:
            os.remove(bak)
    return [cam for cam, _, _ in planos]


def configurar_hooks_ia(claude_settings=None, agy_settings=None, comando_statusline=None, substituir_alheio=False):
    """Configura statusLine do Claude CLI e do Antigravity CLI preservando backups (.bak-tokensmall).

    Recusa (ValueError) trocar um statusLine que nao e do tokensmall sem substituir_alheio=True,
    que a janela so passa depois de mostrar o comando atual e a pessoa confirmar."""
    c_path, a_path = _caminhos_settings(claude_settings, agy_settings)
    if not substituir_alheio:
        for cam in (c_path, a_path):
            atual = _statusline_atual(cam)
            if atual is None:
                raise ValueError(f"não consegui ler {cam}; nada foi alterado")
            if atual and not _eh_nosso(atual):
                raise ValueError(f"{cam} já tem outro statusLine; nada foi alterado")
    cmd = comando_statusline or comando_statusline_padrao()

    def _set_claude(d):
        d["statusLine"] = {"type": "command", "command": cmd}

    def _set_agy(d):
        d["statusLine"] = {"command": cmd, "stack_with_default": True}

    _atualizar_json_com_backup(c_path, _set_claude)
    _atualizar_json_com_backup(a_path, _set_agy)
    return {"comando": cmd, "claude": c_path, "antigravity": a_path}


def _resumo_ia(v, prefixo):
    pct = v.get(f"tk_{prefixo}5", "")
    rst = v.get(f"tk_{prefixo}5r", "")
    d7 = v.get(f"tk_{prefixo}7", "")
    if pct:
        if rst and rst != "--":
            return f"{pct}% ({rst})"
        if d7 and d7 != "--":
            return f"{pct}% · 7d {d7}"
        return f"{pct}%"
    if d7 and d7 != "--":
        return f"7d {d7}"
    return "--"


def _janelas_ia(v, prefixo):
    """{"5": (42, "2h13"), "7": (71, "3d")} para as barras da janela; None quando não há dado nenhum."""
    achado = {}
    if v.get(f"tk_{prefixo}5", "").isdigit():
        volta = v.get(f"tk_{prefixo}5r", "")
        achado["5"] = (int(v[f"tk_{prefixo}5"]), "" if volta == "--" else volta)
    semana = re.match(r"(\d+)%\s*(.*)", v.get(f"tk_{prefixo}7", ""))
    if semana:
        achado["7"] = (int(semana[1]), semana[2])
    return achado or None


class _GuardaCapa:
    """Repassa tudo ao leitor e entrega cada capa lida, com a leitura dela, para a janela mostrar a mesma do relógio."""

    def __init__(self, leitor, ao_ler_capa):
        self._leitor, self._ao_ler_capa = leitor, ao_ler_capa

    def __getattr__(self, nome):  # ler_rapido só existe em alguns leitores, e musica.py pergunta por ele
        valor = getattr(self._leitor, nome)
        if nome not in ("ler", "ler_rapido"):
            return valor

        def ler(*args, **kw):
            lido = valor(*args, **kw)
            if lido.get("thumb_bytes"):
                self._ao_ler_capa(lido)
            return lido
        return ler


def musica_disponivel():
    return sistema.WINDOWS or leitores.disponivel()


class MotorCompanheiro:
    """Coordena os loops independentes de Musica e Uso de IA em threads daemon."""

    def __init__(self, cfg=None, ao_mudar=None, leitor_factory=None, chave_fn=None, agora=time.time, dormir=time.sleep):
        self._musica_mod, self._tokensmall_mod = carregar_modulos()
        self.tem_musica = leitor_factory is not None or musica_disponivel()
        self._cfg = self._sem_musica_se_nao_ha(dict(cfg) if cfg is not None else config_comp.carregar_config())
        self._ao_mudar = ao_mudar
        self._leitor_factory = leitor_factory or (
            lambda app, ign: (self._musica_mod.LeitorWindows if sistema.WINDOWS else leitores.criar)(app, ign)
        )
        self._chave_fn = chave_fn or (lambda: credenciais.ler_chave())
        # No Mac e no Linux ler o cofre pode demorar ou abrir uma janela do sistema: só as threads do motor leem.
        self._chave_imediata = chave_fn is not None or sistema.WINDOWS
        self._agora = agora
        self._dormir = dormir

        self._lock = threading.Lock()
        self._parar = threading.Event()
        self._acordar_musica = threading.Event()
        self._acordar_ia = threading.Event()
        self._forcar_capa = False
        self._forcar_ia = False
        self._threads = []

        self._pillow = PIL_DISPONIVEL
        self._capa_lida = (None, None)  # ((título, artista), bytes)
        self._snap = {
            "relogio": self._cfg.get("relogio", "smalltv.local"),
            "chave_ok": False,
            "chave_origem": "ausente",
            "pillow": self._pillow,
            "icone_estado": "CONFIG",
            "resumo": "Configure a chave no painel",
            "musica": {
                "ativa": bool(self._cfg.get("musica_ativa", True)),
                "estado": "",
                "titulo": "",
                "artista": "",
                "app": "",
                "pacote": self._cfg.get("musica_pacote", "musica-vidro"),
                "estilo": self._cfg.get("musica_estilo", "vidro"),
                "erro": "",
                "pos": 0,
                "dur": 0,
                "lido_em": 0.0,
                "capa": None,
                "ultimo_envio": 0.0,
            },
            "ia": {
                "ativa": bool(self._cfg.get("ia_ativa", True)),
                "claude": "--",
                "codex": "--",
                "antigravity": "--",
                "janelas": {},
                "claude_estimado": False,
                "erro": "",
                "ultimo_envio": 0.0,
            },
        }
        self._atualizar_chave_snapshot()

    def _sem_musica_se_nao_ha(self, cfg):
        return cfg if self.tem_musica else dict(cfg, musica_ativa=False)

    def definir_callback(self, fn):
        with self._lock:
            self._ao_mudar = fn

    def _atualizar_chave_snapshot(self):
        if not self._chave_imediata:
            return
        chave, origem = self._chave_fn()
        with self._lock:
            self._snap["chave_ok"] = bool(chave)
            self._snap["chave_origem"] = origem
            self._recalcular_resumo_locked()
        return chave, origem

    def _recalcular_resumo_locked(self):
        cfg = self._cfg
        m = self._snap["musica"]
        ia = self._snap["ia"]
        if not self._snap["chave_ok"]:
            self._snap["icone_estado"] = "CONFIG"
            self._snap["resumo"] = "Falta configurar a chave"
            return
        if not cfg.get("musica_ativa") and not cfg.get("ia_ativa"):
            self._snap["icone_estado"] = "PAUSADO"
            self._snap["resumo"] = "Sincronização pausada"
            return
        erros = [e for e in (m.get("erro"), ia.get("erro")) if e]
        if erros and not m.get("ultimo_envio") and not ia.get("ultimo_envio"):
            self._snap["icone_estado"] = "ERRO"
            self._snap["resumo"] = erros[0][:56]
            return
        if cfg.get("musica_ativa") and m.get("estado") in ("PLAY", "PAUSE") and m.get("titulo"):
            ic = ">" if m["estado"] == "PLAY" else "||"
            self._snap["icone_estado"] = "OK_MUSICA"
            txt = f"{ic} {m['titulo']}"
            if m.get("artista"):
                txt += f" - {m['artista']}"
            self._snap["resumo"] = txt[:60]
            return
        if erros:
            self._snap["icone_estado"] = "ERRO"
            self._snap["resumo"] = erros[0][:56]
            return
        if cfg.get("ia_ativa"):
            self._snap["icone_estado"] = "OK_IA"
            self._snap["resumo"] = f"IA C:{ia['claude']} X:{ia['codex']} A:{ia['antigravity']}"[:60]
            return
        self._snap["icone_estado"] = "OK_MUSICA"
        self._snap["resumo"] = f"Aguardando música no {sistema.NOME}"

    def _notificar(self):
        with self._lock:
            cb = self._ao_mudar
            self._recalcular_resumo_locked()
        if cb:
            try:
                cb()
            except Exception:
                pass

    def estado_snapshot(self):
        with self._lock:
            return {
                "relogio": self._snap["relogio"],
                "chave_ok": self._snap["chave_ok"],
                "chave_origem": self._snap["chave_origem"],
                "pillow": self._snap["pillow"],
                "icone_estado": self._snap["icone_estado"],
                "resumo": self._snap["resumo"],
                "musica": dict(self._snap["musica"]),
                "ia": dict(self._snap["ia"]),
            }

    def atualizar_config(self, nova_cfg, reiniciar_capa=False):
        limpa = self._sem_musica_se_nao_ha(config_comp._normalizar_config(nova_cfg))
        with self._lock:
            ant = self._cfg
            mudou_estilo = (
                ant.get("musica_pacote") != limpa.get("musica_pacote")
                or ant.get("musica_estilo") != limpa.get("musica_estilo")
            )
            mudou_alvo = ant.get("relogio") != limpa.get("relogio")
            self._cfg = limpa
            self._snap["relogio"] = limpa["relogio"]
            self._snap["musica"]["ativa"] = limpa["musica_ativa"]
            self._snap["musica"]["pacote"] = limpa["musica_pacote"]
            self._snap["musica"]["estilo"] = limpa["musica_estilo"]
            self._snap["ia"]["ativa"] = limpa["ia_ativa"]
            if reiniciar_capa or mudou_estilo or mudou_alvo:
                self._forcar_capa = True
            if mudou_alvo:
                self._forcar_ia = True
                self._snap["musica"]["erro"] = ""
                self._snap["ia"]["erro"] = ""
        self._atualizar_chave_snapshot()
        self._notificar()
        self._acordar_musica.set()
        self._acordar_ia.set()
        return limpa

    def forcar_atualizacao(self):
        credenciais.esquecer_cache()
        with self._lock:
            self._forcar_capa = True
            self._forcar_ia = True
            self._snap["musica"]["erro"] = ""
            self._snap["ia"]["erro"] = ""
        self._atualizar_chave_snapshot()
        self._notificar()
        self._acordar_musica.set()
        self._acordar_ia.set()

    def iniciar(self):
        if self._threads:
            return
        self._parar.clear()
        t_m = threading.Thread(target=self._loop_musica, name="smalltv-musica", daemon=True)
        t_i = threading.Thread(target=self._loop_ia, name="smalltv-ia", daemon=True)
        self._threads = [t_m, t_i] if self.tem_musica else [t_i]
        for t in self._threads:
            t.start()

    def parar(self, timeout=3):
        self._parar.set()
        self._acordar_musica.set()
        self._acordar_ia.set()
        for t in list(self._threads):
            t.join(timeout=timeout)
        self._threads = []

    def executar_passo_musica(self, leitor_ref, estado_sync):
        with self._lock:
            cfg = dict(self._cfg)
            reset_capa = self._forcar_capa
            self._forcar_capa = False
        chave, origem = self._chave_fn()
        with self._lock:
            self._snap["chave_ok"] = bool(chave)
            self._snap["chave_origem"] = origem

        if not cfg["musica_ativa"]:
            if leitor_ref[0] is not None:
                try:
                    leitor_ref[0].close()
                except Exception:
                    pass
                leitor_ref[0] = None
            with self._lock:
                self._snap["musica"]["estado"] = "PAUSADO"
                self._snap["musica"]["erro"] = ""
            self._notificar()
            return

        if not chave:
            with self._lock:
                self._snap["musica"]["erro"] = "Configure a chave de escrita"
            self._notificar()
            return

        try:
            host = config_comp.destino_seguro(cfg["relogio"])
        except ValueError as err:
            with self._lock:
                self._snap["musica"]["erro"] = str(err)
            self._notificar()
            return

        if reset_capa:
            # object() difere até de "nada tocando" (None): a capa velha é limpa. t=0 reenvia os dados sem esquecer
            # o título que está no relógio, para ele também ser limpo se nada estiver tocando.
            estado_sync["faixa"] = object()
            estado_sync["capa_hash"] = None
            ultimo = estado_sync.get("ultimo")
            estado_sync["ultimo"] = dict(ultimo, t=0) if ultimo else None
            estado_sync["mostrou"] = False
            estado_sync["proxima_tentativa"] = 0
            estado_sync["capa_proxima"] = 0
            estado_sync["capa_falhas"] = 0

        if estado_sync.get("alvo") not in (None, host):
            # outro relógio: nada do que se sabia da capa e do boot do anterior vale
            estado_sync.update(tem_capa=False, boot=None, boot_checado=None, boot_legivel=None)
        estado_sync["alvo"] = host

        if leitor_ref[0] is None:
            leitor_ref[0] = self._leitor_factory(cfg["musica_app"], cfg["musica_ignorar"])
        else:
            leitor = leitor_ref[0]
            if hasattr(self._musica_mod, "_tokens_app"):
                inc_norm = ",".join(self._musica_mod._tokens_app(cfg["musica_app"]))
                ign_norm = ",".join(self._musica_mod._tokens_app(cfg["musica_ignorar"]))
            else:
                inc_norm = cfg["musica_app"]
                ign_norm = cfg["musica_ignorar"]
            if getattr(leitor, "filtro_app", "") != inc_norm or getattr(leitor, "ignorar_app", "") != ign_norm:
                leitor.filtro_app = inc_norm
                leitor.ignorar_app = ign_norm
                estado_sync["faixa"] = object()
                estado_sync["capa_hash"] = None

        agora = self._agora()

        def _ao_ler_capa(lido):
            _, lidos, _ = self._musica_mod.montar_payload(lido)
            self._capa_lida = ((lidos["mu_tit"], lidos["mu_art"]), lido["thumb_bytes"])

        erro, enviou = self._musica_mod.sincronizar_passo(
            _GuardaCapa(leitor_ref[0], _ao_ler_capa),
            host,
            chave,
            estado_sync,
            agora,
            ttl=self._musica_mod.TTL_PADRAO,
            sem_capa=not self._pillow,
            mostrar=cfg["musica_mostrar_agora"],
            estilo=cfg["musica_estilo"],
            pacote=cfg["musica_pacote"],
        )
        ult = estado_sync.get("ultimo") or {}
        # durante a espera o passo volta sem erro: o motivo continua na tela
        if erro:
            estado_sync["erro_capa" if getattr(erro, "capa", False) else "erro_dados"] = str(erro)
            texto_erro = str(erro)
        elif agora < estado_sync.get("proxima_tentativa", 0):
            texto_erro = estado_sync.get("erro_dados", "")
        elif agora < estado_sync.get("capa_proxima", 0):
            texto_erro = estado_sync.get("erro_capa", "")
        else:
            texto_erro = ""
        with self._lock:
            self._snap["musica"]["estado"] = str(ult.get("mu_st") or ("ERRO" if erro else ""))
            # o envio pode falhar depois de a capa ser lida: ela só aparece junto da própria faixa
            de_quem, capa = self._capa_lida
            self._snap["musica"]["capa"] = capa if de_quem == (ult.get("mu_tit"), ult.get("mu_art")) else None
            self._snap["musica"].update(pos=ult.get("mu_pos") or 0, dur=ult.get("mu_dur") or 0, lido_em=ult.get("t") or 0)
            self._snap["musica"]["titulo"] = str(ult.get("mu_tit") or "")
            self._snap["musica"]["artista"] = str(ult.get("mu_art") or "")
            self._snap["musica"]["erro"] = texto_erro
            if enviou and not erro:
                self._snap["musica"]["ultimo_envio"] = agora
        if enviou and not erro:
            config_comp.gravar_ultimo("musica ok", quando=agora)
        elif erro:
            config_comp.gravar_ultimo(f"musica erro: {erro}", quando=agora)
        self._notificar()

    def _loop_musica(self):
        leitor_ref = [None]
        estado_sync = {
            "faixa": None,
            "tem_capa": False,
            "capa_hash": None,
            "ultimo": None,
            "mostrou": False,
            "proxima_tentativa": 0,
        }
        try:
            while not self._parar.is_set():
                try:
                    self.executar_passo_musica(leitor_ref, estado_sync)
                except Exception as err:
                    texto = str(err) if isinstance(err, leitores.FalhaLeitura) else (
                        f"leitura {sistema.NOME}: {type(err).__name__}: {err}")
                    em_espera = getattr(self._musica_mod, "LeitorEmEspera", ())
                    with self._lock:
                        # a espera do leitor não pode esconder a falha que a causou
                        if not (isinstance(err, em_espera) and self._snap["musica"]["erro"]):
                            self._snap["musica"]["erro"] = texto[:200]
                    self._notificar()
                with self._lock:
                    intervalo = float(self._cfg.get("musica_intervalo", 1.0))
                    ativo = bool(self._cfg.get("musica_ativa", True))
                espera = intervalo if ativo else 5.0
                self._acordar_musica.wait(timeout=espera)
                self._acordar_musica.clear()
        finally:
            if leitor_ref[0] is not None:
                try:
                    leitor_ref[0].close()
                except Exception:
                    pass

    def executar_passo_ia(self, estado_ia):
        with self._lock:
            cfg = dict(self._cfg)
            forcar = self._forcar_ia
            self._forcar_ia = False
        chave, origem = self._chave_fn()
        with self._lock:
            self._snap["chave_ok"] = bool(chave)
            self._snap["chave_origem"] = origem

        if not cfg["ia_ativa"]:
            with self._lock:
                self._snap["ia"]["erro"] = ""
            self._notificar()
            return

        if forcar:
            estado_ia["proxima_tentativa"] = 0
            estado_ia["ultimo"] = None
            estado_ia["reduzido_ate"] = 0

        instante_atual = int(self._agora())
        # só lê as transcrições do Claude Code se a pessoa ligar (na janela ou por TOKENSMALL_ESTIMAR=1)
        self._tokensmall_mod.ESTIMAR_CLAUDE = bool(cfg.get("ia_estimar_claude")) or os.environ.get("TOKENSMALL_ESTIMAR") == "1"
        bruto = self._tokensmall_mod.valores(self._tokensmall_mod.coletar(instante_atual), instante_atual)
        if "tk_a5" in bruto or "tk_a5r" in bruto:
            estado_ia["enviou_antigravity"] = True
        v = self._tokensmall_mod.completar(bruto, incluir_antigravity=estado_ia.get("enviou_antigravity", False))

        estimado = getattr(self._tokensmall_mod, "FONTE_CLAUDE", {}).get("5") == "estimado"
        with self._lock:
            self._snap["ia"]["claude_estimado"] = estimado
            self._snap["ia"]["janelas"] = {n: _janelas_ia(v or {}, p) for n, p in (("claude", "c"), ("codex", "x"), ("antigravity", "a"))}
            self._snap["ia"]["claude"] = _resumo_ia(v, "c") if v else "--"
            self._snap["ia"]["codex"] = _resumo_ia(v, "x") if v else "--"
            self._snap["ia"]["antigravity"] = _resumo_ia(v, "a") if (v and "tk_a5" in v) else "--"

        if not chave:
            with self._lock:
                self._snap["ia"]["erro"] = "Configure a chave de escrita"
            self._notificar()
            return

        try:
            host = config_comp.destino_seguro(cfg["relogio"])
        except ValueError as err:
            with self._lock:
                self._snap["ia"]["erro"] = str(err)
            self._notificar()
            return

        ttl = self._tokensmall_mod.TTL_PADRAO
        so_basicos = getattr(self._tokensmall_mod, "so_basicos", None)
        if so_basicos and instante_atual < estado_ia.get("reduzido_ate", 0):
            v = so_basicos(v)
        if v and instante_atual >= estado_ia["proxima_tentativa"] and (
            v != estado_ia["ultimo"] or instante_atual - estado_ia["ultimo_envio"] >= ttl // 3
        ):
            corpo = self._tokensmall_mod.montar(v, ttl)
            erro = self._tokensmall_mod.enviar(host, corpo, chave)
            recusa_tamanho = getattr(self._tokensmall_mod, "RECUSA_POR_TAMANHO", ())
            if (erro and so_basicos and getattr(erro, "codigo", 0) in recusa_tamanho
                    and len(so_basicos(v)) < len(v)):
                # relógio de 18 campos (1.26.x): manda só os básicos e tenta o completo de novo mais tarde
                estado_ia["reduzido_ate"] = instante_atual + getattr(self._tokensmall_mod, "REVER_COMPLETO", 1800)
                v = so_basicos(v)
                erro = self._tokensmall_mod.enviar(host, self._tokensmall_mod.montar(v, ttl), chave)
            if erro:
                if getattr(erro, "definitiva", False):
                    estado_ia["proxima_tentativa"] = instante_atual + self._tokensmall_mod.ESPERA_RECUSA
                with self._lock:
                    self._snap["ia"]["erro"] = str(erro)
                config_comp.gravar_ultimo(f"ia erro: {erro}", quando=instante_atual)
            else:
                estado_ia["ultimo"] = dict(v)
                estado_ia["ultimo_envio"] = instante_atual
                with self._lock:
                    self._snap["ia"]["erro"] = ""
                    self._snap["ia"]["ultimo_envio"] = float(instante_atual)
                config_comp.gravar_ultimo("ia ok", quando=instante_atual)
        self._notificar()

    def _loop_ia(self):
        estado_ia = {
            "ultimo": None,
            "ultimo_envio": 0,
            "proxima_tentativa": 0,
            "enviou_antigravity": False,
        }
        while not self._parar.is_set():
            try:
                self.executar_passo_ia(estado_ia)
            except Exception as err:
                with self._lock:
                    self._snap["ia"]["erro"] = f"erro leitura IA: {type(err).__name__}"
                self._notificar()
            with self._lock:
                intervalo = int(self._cfg.get("ia_intervalo", 60))
                ativo = bool(self._cfg.get("ia_ativa", True))
            espera = float(intervalo) if ativo else 10.0
            self._acordar_ia.wait(timeout=espera)
            self._acordar_ia.clear()
