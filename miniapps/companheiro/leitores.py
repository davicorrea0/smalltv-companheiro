"""Leitura da música tocando no Mac e no Linux, com a mesma resposta do LeitorWindows de musica.py.

Mac: AppleScript no Spotify e no app Música, só quando já estão abertos. Desde o macOS 15.4 a Apple não deixa
     programas comuns lerem o "tocando agora" geral do sistema.
Linux: MPRIS, o padrão que Spotify, navegadores, VLC e outros players publicam no D-Bus, lido pelo busctl do systemd.

Só há leitura local: capa que o player informa como endereço da internet é ignorada."""
import io
import json
import os
import re
import shutil
import stat
import subprocess
import time
import urllib.parse

try:
    from . import sistema
except ImportError:
    import sistema

MAX_CAPA = 4 * 1024 * 1024
SEP = "\x1f"


def _imagem_boa(dados):
    """None para o que o Pillow não abre (SVG, arquivo cortado): a capa ruim não pode segurar título e progresso."""
    if not dados:
        return None
    try:
        from PIL import Image
    except ImportError:
        return None  # sem Pillow nenhuma capa é enviada
    try:
        with Image.open(io.BytesIO(dados)) as im:
            im.load()
        return dados
    except Exception:  # cada formato quebrado falha de um jeito
        return None


class FalhaLeitura(RuntimeError):
    """Mensagem pronta para a janela."""


def disponivel():
    return sistema.MAC or shutil.which("busctl") is not None


def criar(filtro_app="", ignorar_app=""):
    return (LeitorMac if sistema.MAC else LeitorLinux)(filtro_app, ignorar_app)


def _rodar(args, prazo):
    try:
        return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=prazo)
    except (FileNotFoundError, PermissionError):
        raise FalhaLeitura(f"não encontrei o programa {os.path.basename(args[0])}") from None


def _aceito(app, incluir, ignorar):
    tokens = lambda t: [x.strip().lower() for x in (t or "").split(",") if x.strip()]  # noqa: E731
    app, inc = app.lower(), tokens(incluir)
    return not any(t in app for t in tokens(ignorar)) and (not inc or any(t in app for t in inc))


class _Leitor:
    intervalo = 1.0  # s entre consultas; no meio, a posição anda sozinha

    def __init__(self, filtro_app="", ignorar_app=""):
        self.filtro_app = filtro_app
        self.ignorar_app = ignorar_app
        self._meta = None
        self._quando = 0.0
        self._filtro_lido = None

    def ler(self, com_capa=False):
        agora, filtro = time.monotonic(), (self.filtro_app, self.ignorar_app)
        idade = agora - self._quando
        # a capa é pedida logo depois da faixa: usa a mesma leitura, para não juntar a capa de uma com o título da outra
        if self._meta is None or filtro != self._filtro_lido or idade >= (5 if com_capa else self.intervalo):
            self._meta = self._escolher()
            self._quando, self._filtro_lido, idade = time.monotonic(), filtro, 0
        d = {k: v for k, v in self._meta.items() if not k.startswith("_")}
        if d.get("estado") == "PLAY":
            d["pos"] = int(d["pos"] + idade)
            if d["dur"]:
                d["pos"] = min(d["pos"], d["dur"])
        d["thumb_bytes"] = _imagem_boa(self._capa(self._meta)) if com_capa and d.get("estado") else None
        return d

    def _escolher(self):
        """Quem está tocando vem antes de quem está pausado. A falha de um player só aparece se nenhum outro responder."""
        pausado, falha = None, None
        for app in self._apps():
            if not _aceito(app, self.filtro_app, self.ignorar_app):
                continue
            try:
                meta = self._ler_app(app)
            except FalhaLeitura as err:
                falha = falha or err
                continue
            if meta and meta["estado"] == "PLAY":
                return meta
            pausado = pausado or meta
        if pausado is None and falha:
            raise falha
        return pausado or {"estado": ""}

    def close(self):
        self._meta = None


def _meta(app, estado, titulo, artista, pos, dur, **extra):
    if estado not in ("PLAY", "PAUSE") or not titulo:
        return None
    pos, dur = max(0, int(pos)), max(0, int(dur))
    return dict(app=app, estado=estado, titulo=titulo, artista=artista, pos=min(pos, dur) if dur else pos, dur=dur, **extra)


# --- Mac

# Um script por app: sem o app instalado, o AppleScript nem compila. round evita a vírgula decimal do sistema
# em português, e o try cobre rádio, que não tem duração.
_ROTEIRO = """
if application "%(app)s" is not running then return ""
tell application "%(app)s"
  set estadoAtual to player state as string
  if estadoAtual is "stopped" then return ""
  set sep to character id 31
  set faixa to current track
  set duracao to 0
  set posicao to 0
  try
    set duracao to round (duration of faixa)
    set posicao to round (player position)
  end try
  return estadoAtual & sep & (name of faixa) & sep & (artist of faixa) & sep & duracao & sep & posicao
end tell
"""
_ROTEIRO_CAPA = """
if application "Music" is not running then return ""
tell application "Music"
  try
    return raw data of artwork 1 of current track
  end try
end tell
return ""
"""


class LeitorMac(_Leitor):
    intervalo = 2.0  # cada consulta abre um osascript
    PRAZO = 30       # s: na primeira vez o macOS pergunta se o programa pode controlar o app

    def _apps(self):
        return [a for a in ("Spotify", "Music") if _rodar(["/usr/bin/pgrep", "-x", a], 5).returncode == 0]

    def _osascript(self, app, roteiro):
        try:
            r = _rodar(["/usr/bin/osascript", "-e", roteiro], self.PRAZO)
        except subprocess.TimeoutExpired:
            raise FalhaLeitura(f"o {app} não respondeu; veja se há um pedido de permissão aberto") from None
        if r.returncode != 0:
            erro = r.stderr.decode("utf-8", "replace")
            if "-1743" in erro:
                raise FalhaLeitura(f"o Mac bloqueou a leitura do {app}: libere em Ajustes do Sistema, "
                                   "Privacidade e Segurança, Automação")
            codigo = re.search(r"\((-?\d+)\)\s*$", erro)
            raise FalhaLeitura(f"o {app} recusou a leitura (código {codigo.group(1) if codigo else r.returncode})")
        return r.stdout.decode("utf-8", "replace").rstrip("\n")

    def _ler_app(self, app):
        partes = self._osascript(app, _ROTEIRO % {"app": app}).split(SEP)
        if len(partes) != 5:
            return None
        st, titulo, artista, dur, pos = partes
        try:
            dur, pos = float(dur.replace(",", ".")), float(pos.replace(",", "."))
        except ValueError:
            dur = pos = 0
        if app == "Spotify":
            dur /= 1000  # o Spotify informa a duração em milissegundos e a posição em segundos
        return _meta(app, "PAUSE" if st == "paused" else "PLAY", titulo.strip(), artista.strip(), pos, dur)

    def _capa(self, meta):
        if meta["app"] != "Music":
            return None
        try:
            achado = re.search(r"«data ....([0-9A-Fa-f]+)»", self._osascript("Music", _ROTEIRO_CAPA))
        except FalhaLeitura:
            return None  # sem capa, título e progresso continuam
        if not achado or len(achado.group(1)) > 2 * MAX_CAPA or len(achado.group(1)) % 2:
            return None
        return bytes.fromhex(achado.group(1))


# --- Linux

_PREFIXO = "org.mpris.MediaPlayer2."


def _arquivo_da_capa(url):
    """Bytes de uma capa file://. Só arquivo comum e até MAX_CAPA: abrir um FIFO ou dispositivo travaria a leitura."""
    u = urllib.parse.urlsplit(url or "")
    if u.scheme != "file" or u.netloc not in ("", "localhost"):
        return None
    try:
        fd = os.open(urllib.parse.unquote(u.path), os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= MAX_CAPA:
                return None
            return f.read(MAX_CAPA)
    except (OSError, ValueError):
        return None


class LeitorLinux(_Leitor):
    PRAZO = 5

    def _busctl(self, *args):
        try:
            r = _rodar(["busctl", "--user", "--json=short", *args], self.PRAZO)
        except subprocess.TimeoutExpired:
            raise FalhaLeitura("o player não respondeu") from None
        if r.returncode != 0:
            raise FalhaLeitura("não consegui falar com o D-Bus da sessão")
        try:
            return json.loads(r.stdout)
        except ValueError:
            raise FalhaLeitura("resposta inesperada do busctl") from None

    def _apps(self):
        self._nomes = {}
        for item in self._busctl("list"):
            nome = item.get("name") or ""
            # sem pid: o player só poderia ser aberto pelo D-Bus. playerctld repete os outros players.
            if nome.startswith(_PREFIXO) and item.get("pid") and not nome.endswith(".playerctld"):
                self._nomes.setdefault(re.sub(r"\.instance[\w-]*$", "", nome[len(_PREFIXO):]), []).append(nome)
        return sorted(self._nomes, key=lambda a: ("spotify" not in a.lower(), a))

    def _ler_app(self, app):
        """Um navegador pode publicar mais de uma aba: vale a que estiver tocando."""
        pausado = None
        for nome in self._nomes[app]:
            resp = self._busctl("call", nome, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties",
                                "GetAll", "s", "org.mpris.MediaPlayer2.Player")
            try:
                props = {k: v.get("data") for k, v in resp["data"][0].items()}
                m = {k: v.get("data") for k, v in (props.get("Metadata") or {}).items()}
                art = m.get("xesam:artist") or []
                meta = _meta(app, {"Playing": "PLAY", "Paused": "PAUSE"}.get(props.get("PlaybackStatus")),
                             str(m.get("xesam:title") or "").strip(),
                             ", ".join(map(str, art)) if isinstance(art, list) else str(art),
                             (props.get("Position") or 0) / 1e6, (m.get("mpris:length") or 0) / 1e6,
                             _capa_url=str(m.get("mpris:artUrl") or ""))
            except (AttributeError, IndexError, KeyError, TypeError, ValueError):
                continue
            if meta and meta["estado"] == "PLAY":
                return meta
            pausado = pausado or meta
        return pausado

    def _capa(self, meta):
        return _arquivo_da_capa(meta.get("_capa_url"))
