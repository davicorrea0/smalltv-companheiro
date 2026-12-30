"""Configuracao local nao sensivel e validacao de destino do SmallTV Companheiro."""
import ipaddress
import json
import os
import tempfile
import time

try:
    from . import sistema
except ImportError:
    import sistema

VERSAO = "0.1.1"

PACOTES_MUSICA = (
    ("musica-vidro", "Música Vidro (desfoque)", "vidro"),
    ("musica-player", "Música (barra + divisória)", "limpo"),
    ("musica-mini", "Música Miniplayer", "limpo"),
)

ESTILO_POR_PACOTE = {pkg: estilo for pkg, _, estilo in PACOTES_MUSICA}

CONFIG_PADRAO = {
    "relogio": "smalltv.local",
    "musica_ativa": True,
    "musica_pacote": "musica-vidro",
    "musica_estilo": "vidro",
    "musica_app": "",
    "musica_ignorar": "",
    "musica_mostrar_agora": True,
    "musica_intervalo": 1.0,
    "ia_ativa": True,
    "ia_intervalo": 60,
    "ia_estimar_claude": False,
    "iniciar_minimizado": False,
}


def pasta_dados():
    """Pasta de estado/preferencias do companheiro (no Windows, %LOCALAPPDATA%\\SmallTV-Companheiro)."""
    if os.environ.get("SMALLTV_COMPANHEIRO_DIR"):
        return os.environ["SMALLTV_COMPANHEIRO_DIR"]
    return sistema.pasta_dados()


def destino_seguro(texto):
    """Aceita apenas IPv4 privado/loopback/link-local (com porta opcional nos testes) ou *.local.

    O endereço copiado do navegador (http://smalltv.local/) também vale: sai o http:// e a barra do fim."""
    t = (texto or "").strip()
    if t.lower().startswith("http://"):
        t = t[7:]
    t = t.rstrip("/")
    if not t:
        raise ValueError("informe o IP do relógio (ex.: 192.168.1.50) ou smalltv.local")
    for ch in t:
        if ch.isspace() or ch in "/\\?#":
            raise ValueError("informe apenas o IP local ou nome .local (sem http:// ou barra)")
    host, sep, porta_txt = t.rpartition(":")
    if sep:
        if not porta_txt.isdigit() or not (1 <= int(porta_txt) <= 65535):
            raise ValueError("porta inválida no endereço do relógio")
        alvo = host
    else:
        alvo = t
    if alvo.lower().endswith(".local") and len(alvo) <= 63 and all(c.isalnum() or c in "-." for c in alvo):
        return t
    try:
        ip = ipaddress.IPv4Address(alvo)
    except ValueError:
        raise ValueError("use o IP do relógio (192.168.x.x) ou o nome .local dele") from None
    if not (ip.is_private or ip.is_loopback or ip.is_link_local):
        raise ValueError("o relógio precisa estar na rede local (IP privado)")
    return t


def dica_sem_resposta(endereco):
    """O que fazer quando o relógio não responde: quase sempre é o IP que mudou."""
    host = endereco.partition(":")[0]
    if host.lower().endswith(".local"):
        return (f"O relógio não respondeu em {endereco}. Confira se ele está ligado e na mesma rede. Se continuar, "
                "clique em Configurar, digite o IP dele (aparece no roteador) e clique em Testar.")
    return (f"O relógio não respondeu em {endereco}. O IP dele pode ter mudado: clique em Configurar, digite "
            "smalltv.local no Endereço e clique em Testar.")


def _normalizar_config(bruto):
    cfg = dict(CONFIG_PADRAO)
    if not isinstance(bruto, dict):
        return cfg
    relogio = str(bruto.get("relogio") or CONFIG_PADRAO["relogio"]).strip()
    cfg["relogio"] = relogio or CONFIG_PADRAO["relogio"]
    cfg["musica_ativa"] = bool(bruto.get("musica_ativa", cfg["musica_ativa"]))
    pkg = str(bruto.get("musica_pacote") or cfg["musica_pacote"]).strip()
    if pkg in ESTILO_POR_PACOTE:
        cfg["musica_pacote"] = pkg
    estilo = str(bruto.get("musica_estilo") or ESTILO_POR_PACOTE.get(cfg["musica_pacote"], "vidro")).strip()
    cfg["musica_estilo"] = estilo if estilo in ("vidro", "limpo") else ESTILO_POR_PACOTE[cfg["musica_pacote"]]
    cfg["musica_app"] = str(bruto.get("musica_app") or "").strip()[:120]
    cfg["musica_ignorar"] = str(bruto.get("musica_ignorar") or "").strip()[:120]
    cfg["musica_mostrar_agora"] = bool(bruto.get("musica_mostrar_agora", cfg["musica_mostrar_agora"]))
    try:
        iv_m = float(bruto.get("musica_intervalo", cfg["musica_intervalo"]))
    except (TypeError, ValueError):
        iv_m = cfg["musica_intervalo"]
    cfg["musica_intervalo"] = max(0.5, min(30.0, iv_m))
    cfg["ia_ativa"] = bool(bruto.get("ia_ativa", cfg["ia_ativa"]))
    try:
        iv_ia = int(bruto.get("ia_intervalo", cfg["ia_intervalo"]))
    except (TypeError, ValueError):
        iv_ia = cfg["ia_intervalo"]
    cfg["ia_intervalo"] = max(10, min(600, iv_ia))
    cfg["ia_estimar_claude"] = bool(bruto.get("ia_estimar_claude", cfg["ia_estimar_claude"]))
    cfg["iniciar_minimizado"] = bool(bruto.get("iniciar_minimizado", cfg["iniciar_minimizado"]))
    return cfg


def carregar_config(pasta=None):
    arq = os.path.join(pasta or pasta_dados(), "config.json")
    try:
        with open(arq, "r", encoding="utf-8") as f:
            bruto = json.load(f)
    except (OSError, ValueError):
        return dict(CONFIG_PADRAO)
    return _normalizar_config(bruto)


def salvar_config(cfg, pasta=None):
    """Grava apenas preferencias permitidas em CONFIG_PADRAO (nunca chaves ou senhas)."""
    pasta_alvo = pasta or pasta_dados()
    os.makedirs(pasta_alvo, exist_ok=True)
    limpo = _normalizar_config(cfg)
    destino = os.path.join(pasta_alvo, "config.json")
    fd, tmp = tempfile.mkstemp(dir=pasta_alvo, prefix=".config-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(limpo, f, indent=2, ensure_ascii=False)
        os.replace(tmp, destino)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return limpo


def gravar_ultimo(resultado, quando=None, pasta=None):
    """Registra apenas horario e status curto sanitizado, sem chaves nem titulos pessoais."""
    pasta_alvo = pasta or pasta_dados()
    tmp = None
    try:
        os.makedirs(pasta_alvo, exist_ok=True)
        agora = time.time() if quando is None else quando
        texto = " ".join(str(resultado or "").split())[:120]
        linha = "%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(agora)), texto)
        fd, tmp = tempfile.mkstemp(dir=pasta_alvo, prefix=".ultimo-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(linha)
        os.replace(tmp, os.path.join(pasta_alvo, "ultimo.txt"))
        tmp = None
    except Exception:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
