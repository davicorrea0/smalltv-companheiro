"""Armazenamento seguro da chave de escrita e atalho de inicializacao no Windows.

A chave de escrita (32 caracteres hexadecimais) fica apenas no Gerenciador de
Credenciais do Windows (advapi32 CredWriteW/CredReadW) ou na variavel de ambiente
SMALLTV_CHAVE. Nunca e gravada em arquivo de configuracao, atalho (.lnk) ou log.
"""
import ctypes
from ctypes import wintypes
import os
import re
import shutil
import subprocess
import sys

ALVO_PADRAO = "SmallTV-Pomodoro/companheiro"
ALVO_LEGADO = "SmallTV-Pomodoro/tokensmall"
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168

_RE_CHAVE = re.compile(r"^[0-9a-fA-F]{32}$")


def normalizar_chave(texto):
    """Valida e normaliza a chave de 32 hex para minusculas, sem expor o valor no erro."""
    limpo = (texto or "").strip()
    if not _RE_CHAVE.fullmatch(limpo):
        raise ValueError(
            "a chave de escrita precisa ter 32 caracteres hexadecimais "
            "(Miniapps -> Home Assistant -> Criar chave); a senha do painel nao serve"
        )
    return limpo.lower()


if os.name == "nt":
    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", _FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    _PCREDENTIALW = ctypes.POINTER(_CREDENTIALW)
    _ADVAPI32 = ctypes.WinDLL("advapi32", use_last_error=True)
    _ADVAPI32.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(_PCREDENTIALW)]
    _ADVAPI32.CredReadW.restype = wintypes.BOOL
    _ADVAPI32.CredWriteW.argtypes = [_PCREDENTIALW, wintypes.DWORD]
    _ADVAPI32.CredWriteW.restype = wintypes.BOOL
    _ADVAPI32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _ADVAPI32.CredDeleteW.restype = wintypes.BOOL
    _ADVAPI32.CredFree.argtypes = [ctypes.c_void_p]
    _ADVAPI32.CredFree.restype = None


def _decodificar_blob(raw_bytes):
    if not raw_bytes:
        return None
    candidatos = []
    if len(raw_bytes) % 2 == 0:
        try:
            candidatos.append(raw_bytes.decode("utf-16-le").rstrip("\x00"))
        except UnicodeDecodeError:
            pass
    try:
        candidatos.append(raw_bytes.decode("utf-8").rstrip("\x00"))
    except UnicodeDecodeError:
        pass
    for item in candidatos:
        limpo = item.strip()
        if _RE_CHAVE.fullmatch(limpo):
            return limpo.lower()
    return None


def _ler_credencial_windows(alvo):
    if os.name != "nt":
        return None
    pcred = _PCREDENTIALW()
    ok = _ADVAPI32.CredReadW(alvo, CRED_TYPE_GENERIC, 0, ctypes.byref(pcred))
    if not ok:
        err = ctypes.get_last_error()
        if err == ERROR_NOT_FOUND:
            return None
        raise OSError(err, "falha ao ler credencial no Windows")
    try:
        cred = pcred.contents
        tam = int(cred.CredentialBlobSize)
        if tam <= 0 or not cred.CredentialBlob:
            return None
        bruto = ctypes.string_at(cred.CredentialBlob, tam)
        return _decodificar_blob(bruto)
    finally:
        _ADVAPI32.CredFree(pcred)


def ler_chave(alvo=ALVO_PADRAO, aceitar_env=True, incluir_legado=True):
    """Retorna (chave_ou_None, origem) com prioridade: env > credencial principal > legado."""
    if aceitar_env:
        env_val = (os.environ.get("SMALLTV_CHAVE") or "").strip()
        if _RE_CHAVE.fullmatch(env_val):
            return env_val.lower(), "env"
    if os.name == "nt":
        principal = _ler_credencial_windows(alvo)
        if principal:
            return principal, "windows"
        if incluir_legado and alvo == ALVO_PADRAO:
            legado = _ler_credencial_windows(ALVO_LEGADO)
            if legado:
                return legado, "windows_legado"
    return None, "ausente"


def guardar_chave(chave, alvo=ALVO_PADRAO):
    """Salva a chave normalizada (32 hex) apenas no Gerenciador de Credenciais do Windows."""
    if os.name != "nt":
        raise RuntimeError("Gerenciador de Credenciais disponivel somente no Windows")
    normalizada = normalizar_chave(chave)
    blob = normalizada.encode("utf-16-le")
    buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
    cred = _CREDENTIALW()
    cred.Flags = 0
    cred.Type = CRED_TYPE_GENERIC
    cred.TargetName = alvo
    cred.Comment = "Chave de escrita SmallTV Pomodoro"
    cred.CredentialBlobSize = len(blob)
    cred.CredentialBlob = buf
    cred.Persist = CRED_PERSIST_LOCAL_MACHINE
    cred.AttributeCount = 0
    cred.Attributes = None
    cred.TargetAlias = None
    cred.UserName = "smalltv"
    ok = _ADVAPI32.CredWriteW(ctypes.byref(cred), 0)
    if not ok:
        raise OSError(ctypes.get_last_error(), "nao foi possivel gravar a credencial no Windows")


def apagar_chave(alvo=ALVO_PADRAO):
    """Remove a credencial do Gerenciador de Credenciais do Windows."""
    if os.name != "nt":
        return False
    ok = _ADVAPI32.CredDeleteW(alvo, CRED_TYPE_GENERIC, 0)
    if ok:
        return True
    err = ctypes.get_last_error()
    if err == ERROR_NOT_FOUND:
        return False
    raise OSError(err, "nao foi possivel remover a credencial do Windows")


def estado_chave(alvo=ALVO_PADRAO, aceitar_env=True):
    """Retorna estado booleano e origem sem nunca retornar a chave."""
    chave, origem = ler_chave(alvo=alvo, aceitar_env=aceitar_env)
    return {"configurada": bool(chave), "origem": origem}


def _eh_atalho_store(caminho):
    return "windowsapps" in (caminho or "").replace("/", "\\").lower()


def resolver_pythonw(candidatos=None):
    """Localiza pythonw.exe real evitando o atalho stub da Microsoft Store (WindowsApps)."""
    lista = list(candidatos) if candidatos is not None else []
    if candidatos is None:
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        for nome in ("pythonw.exe", "python.exe"):
            lista.append(os.path.join(exe_dir, nome))
        for nome in ("pythonw", "python"):
            achado = shutil.which(nome)
            if achado:
                lista.append(achado)
    for item in lista:
        if not item or _eh_atalho_store(item):
            continue
        if candidatos is None and not os.path.isfile(item):
            continue
        base = os.path.basename(item).lower()
        if base.startswith("pythonw"):
            return item
        if base.startswith("python"):
            irmao = os.path.join(os.path.dirname(item), "pythonw.exe" if os.name == "nt" else "pythonw")
            if candidatos is not None:
                return irmao
            if os.path.isfile(irmao) and not _eh_atalho_store(irmao):
                return irmao
            return item
    return None


def atalho_inicializacao_caminho(pasta_startup=None):
    if pasta_startup:
        base = pasta_startup
    elif os.name == "nt":
        appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
        base = os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup")
    else:
        base = os.path.expanduser("~/.config/autostart")
    return os.path.join(base, "SmallTV Companheiro.lnk")


def inicializacao_ativa(pasta_startup=None):
    return os.path.isfile(atalho_inicializacao_caminho(pasta_startup))


def ativar_inicializacao(script_ou_exe, pasta_trabalho=None, icone=None, pasta_startup=None):
    """Cria atalho na pasta Inicializar do Windows sem nenhuma chave ou segredo."""
    if os.name != "nt":
        raise RuntimeError("Atalho de inicializacao disponivel somente no Windows")
    destino = atalho_inicializacao_caminho(pasta_startup)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    alvo_abs = os.path.abspath(script_ou_exe)
    if getattr(sys, "frozen", False) or alvo_abs.lower().endswith(".exe"):
        exe_lnk = alvo_abs
        args_lnk = "--minimizado"
    else:
        exe_lnk = resolver_pythonw() or sys.executable
        args_lnk = '"%s" --minimizado' % alvo_abs
    workdir = os.path.abspath(pasta_trabalho or os.path.dirname(alvo_abs))
    ico_path = os.path.abspath(icone) if icone and os.path.isfile(icone) else ""

    def _ps(val):
        return "'" + str(val).replace("'", "''") + "'"

    linhas = [
        "$ErrorActionPreference = 'Stop'",
        "$wsh = New-Object -ComObject WScript.Shell",
        f"$sc = $wsh.CreateShortcut({_ps(destino)})",
        f"$sc.TargetPath = {_ps(exe_lnk)}",
        f"$sc.Arguments = {_ps(args_lnk)}",
        f"$sc.WorkingDirectory = {_ps(workdir)}",
        "$sc.Description = 'SmallTV Companheiro (Spotify e IAs)'",
    ]
    if ico_path:
        linhas.append(f"$sc.IconLocation = {_ps(ico_path)}")
    linhas.append("$sc.Save()")

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", "; ".join(linhas)],
        check=True, capture_output=True, text=True, creationflags=flags, timeout=15,
    )
    return destino


def desativar_inicializacao(pasta_startup=None):
    destino = atalho_inicializacao_caminho(pasta_startup)
    if os.path.isfile(destino):
        os.unlink(destino)
        return True
    return False
