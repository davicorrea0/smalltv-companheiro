#!/usr/bin/env python3
"""musica: mostra no SmallTV Pomodoro o que esta tocando no Windows (Spotify, YouTube Music, etc.).

Usa os controles de midia nativos do proprio Windows (GSMTC via PowerShell/WinRT), sem pedir login,
cookies nem chave de API do Spotify. Redimensiona a capa do album para 240x240 JPEG (<= 64 KB) com Pillow,
aplica o acabamento em vidro fosco opcional (--estilo vidro), envia para POST /api/apps/image ($live) e empurra
titulo, artista, duracao e posicao viva ("live") para POST /api/apps/data (musica-vidro.json / musica-player.json).

Uso:
  musica.py ver [--app FILTRO] [--estilo {vidro,limpo}] [--salvar-capa capa.jpg]
  musica.py enviar --relogio IP [--app FILTRO] [--estilo {vidro,limpo}] [--mostrar-agora] [--uma-vez]

Requer:
  - Windows 10/11 (GSMTC nativo via powershell.exe)
  - Pillow (`pip install pillow`) apenas para redimensionar a capa (sem ela, ou com `--sem-capa`, funciona so com texto)
  - Variavel de ambiente SMALLTV_CHAVE (chave de escrita de 32 hex criada no painel em Ajustes -> Home Assistant)
"""
import argparse
import base64
import hashlib
import http.client
import io
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import time
import uuid

MAX_CORPO = 768
MAX_VALOR = 24
MAX_TITULO = 18       # cabe em pixel size 2 da barra de musica-vidro.json / musica-player.json
MAX_NOME = 8
MAX_CAPA_BYTES = 65536
CAPA_DOWNLOAD_MAX = 4 * 1024 * 1024
TTL_PADRAO = 180      # renova na metade (~90 s); tolera quedas curtas da rede
ESPERA_RECUSA = 600   # 10 min de espera apos 401/403/404/429
DESVIO_SEEK = 3       # segundos de diferenca entre relogio estimado e leitor para reenviar
ESTILOS_CAPA = ("vidro", "limpo")

APPS_MUSICA = ("spotify", "music", "tidal", "deezer", "apple", "foobar", "vlc", "aimp", "itunes")

# Script PowerShell persistente: carrega o WinRT uma unica vez e responde a cada linha "POLL <thumb> <filtro>".
_PS_LEITOR = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.RandomAccessStreamReference, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStreamWithContentType, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IInputStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$tRas = [Windows.Storage.Streams.IRandomAccessStream]
$pRasSize = $tRas.GetProperty('Size')
$mRasInput = $tRas.GetMethod('GetInputStreamAt')
$mAsStream = [System.IO.WindowsRuntimeStreamExtensions].GetMethod('AsStreamForRead', [type[]]@([Windows.Storage.Streams.IInputStream]))
$mDispose = [IDisposable].GetMethod('Dispose')
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
  $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
  $netTask.Wait(-1) | Out-Null
  return $netTask.Result
}
$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
$musicHint = @('spotify','music','tidal','deezer','apple','foobar','vlc','aimp','itunes')

function AppAceito($appId, $incList, $ignList) {
  if (-not $appId) { return $false }
  $id = $appId.ToLowerInvariant()
  foreach ($t in $ignList) { if ($t -and $id.Contains($t)) { return $false } }
  if ($incList.Count -gt 0) {
    foreach ($t in $incList) { if ($t -and $id.Contains($t)) { return $true } }
    return $false
  }
  return $true
}

function EscolheSessao($incluir, $ignorar) {
  $incList = @($incluir -split ',' | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ })
  $ignList = @($ignorar -split ',' | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ })
  $sessions = $mgr.GetSessions()
  $list = @()
  foreach ($s in $sessions) {
    if ($s -and $s.SourceAppUserModelId -and (AppAceito $s.SourceAppUserModelId $incList $ignList)) {
      $list += $s
    }
  }
  if ($list.Count -eq 0) { return $null }
  foreach ($s in $list) {
    if ($s.GetPlaybackInfo().PlaybackStatus.ToString() -eq 'Playing') {
      $id = $s.SourceAppUserModelId.ToLowerInvariant()
      foreach ($h in $musicHint) { if ($id.Contains($h)) { return $s } }
    }
  }
  foreach ($s in $list) { if ($s.GetPlaybackInfo().PlaybackStatus.ToString() -eq 'Playing') { return $s } }
  $cur = $mgr.GetCurrentSession()
  if ($cur -and (AppAceito $cur.SourceAppUserModelId $incList $ignList)) {
    if ($cur.GetPlaybackInfo().PlaybackStatus.ToString() -eq 'Paused') { return $cur }
  }
  foreach ($s in $list) { if ($s.GetPlaybackInfo().PlaybackStatus.ToString() -eq 'Paused') { return $s } }
  return $null
}

function LerThumbB64($thumb) {
  if (-not $thumb) { return $null }
  $raw = $null
  $inRaw = $null
  $inStream = $null
  $ms = $null
  try {
    $raw = Await ($thumb.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
    if (-not $raw) { return $null }
    $size = [uint64]$pRasSize.GetValue($raw)
    if ($size -le 0 -or $size -gt 4194304) { return $null }
    $inRaw = $mRasInput.Invoke($raw, @([uint64]0))
    $inStream = $mAsStream.Invoke($null, @($inRaw))
    $ms = [System.IO.MemoryStream]::new()
    $buf = New-Object byte[] 16384
    $total = 0
    while (($n = $inStream.Read($buf, 0, $buf.Length)) -gt 0) {
      $total += $n
      if ($total -gt 4194304) { return $null }
      [void]$ms.Write($buf, 0, $n)
    }
    return ([Convert]::ToBase64String($ms.ToArray()))
  } catch {
    return $null
  } finally {
    foreach ($obj in @($inStream, $inRaw, $raw, $ms)) {
      if ($obj -is [IDisposable]) { try { [void]$mDispose.Invoke($obj, $null) } catch {} }
    }
  }
}

Write-Output '{"ok":true,"ready":true}'
[Console]::Out.Flush()
while ($null -ne ($line = [Console]::ReadLine())) {
  $line = $line.Trim()
  if (-not $line) { continue }
  $parts = $line.Split(' ', 3)
  if ($parts[0] -eq 'QUIT') { break }
  if ($parts[0] -eq 'LIST') {
    try {
      $arr = @()
      foreach ($s in $mgr.GetSessions()) {
        if (-not $s) { continue }
        $pb = $s.GetPlaybackInfo().PlaybackStatus.ToString()
        $tit = ''
        try {
          $mp = Await ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
          if ($mp) { $tit = [string]$mp.Title }
        } catch {}
        $arr += [ordered]@{ app = [string]$s.SourceAppUserModelId; estado = $pb; titulo = $tit }
      }
      Write-Output (@{ ok = $true; sessoes = @($arr) } | ConvertTo-Json -Compress)
    } catch {
      Write-Output (@{ ok = $false; erro = $_.Exception.Message } | ConvertTo-Json -Compress)
    }
    [Console]::Out.Flush()
    continue
  }
  $wantThumb = if ($parts.Count -ge 2) { [int]$parts[1] } else { 0 }
  $argStr = if ($parts.Count -ge 3) { $parts[2] } else { '' }
  $tabPair = $argStr.Split([char]9, 2)
  $pair = $tabPair[0].Split('|', 2)
  $incluir = $pair[0].Trim()
  $ignorar = if ($pair.Count -ge 2) { $pair[1].Trim() } else { '' }
  $syncedKey = if ($tabPair.Count -ge 2) { $tabPair[1].Trim() } else { '' }
  try {
    $s = EscolheSessao $incluir $ignorar
    if (-not $s) {
      Write-Output '{"ok":true,"estado":""}'
      [Console]::Out.Flush()
      continue
    }
    $pb = $s.GetPlaybackInfo()
    $st = $pb.PlaybackStatus.ToString()
    $estado = if ($st -eq 'Playing') { 'PLAY' } elseif ($st -eq 'Paused') { 'PAUSE' } else { '' }
    $p = Await ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
    $tl = $s.GetTimelineProperties()
    $dur = [int][Math]::Max(0, [Math]::Round($tl.EndTime.TotalSeconds))
    $pos = [double]$tl.Position.TotalSeconds
    if ($estado -eq 'PLAY' -and $tl.LastUpdatedTime.Year -ge 2000) {
      $dt = ([DateTimeOffset]::UtcNow - $tl.LastUpdatedTime).TotalSeconds
      if ($dt -gt 0 -and $dt -lt 43200) { $pos += $dt }
    }
    if ($pos -lt 0) { $pos = 0 }
    if ($dur -gt 0 -and $pos -gt $dur) { $pos = $dur }
    $cleanApp = ([string]$s.SourceAppUserModelId).Trim().ToLowerInvariant() -replace "[\t\r\n]+", ' '
    $cleanTit = ([string]$p.Title).Trim() -replace "[\t\r\n]+", ' '
    $cleanArt = ([string]$p.Artist).Trim() -replace "[\t\r\n]+", ' '
    $trackKey = if ($estado -and $cleanTit) { "$cleanApp|$cleanTit|$cleanArt" } else { '' }
    $needThumb = ($wantThumb -eq 1) -or ($wantThumb -eq 2 -and $trackKey -and $trackKey -ne $syncedKey)
    $thumbB64 = $null
    if ($needThumb -and $estado) {
      $tb = LerThumbB64 $p.Thumbnail
      if ($tb -is [Array]) { $tb = ($tb | Where-Object { $_ -is [string] -and $_ } | Select-Object -First 1) }
      if ($tb -is [string] -and $tb.Length -gt 0) { $thumbB64 = $tb }
    }
    $obj = [ordered]@{
      ok = $true
      app = [string]$s.SourceAppUserModelId
      estado = $estado
      titulo = [string]$p.Title
      artista = [string]$p.Artist
      pos = [int][Math]::Round($pos)
      dur = $dur
      tem_thumb = ($null -ne $p.Thumbnail)
      thumb_b64 = $thumbB64
    }
    Write-Output ($obj | ConvertTo-Json -Compress)
  } catch {
    Write-Output (@{ ok = $false; erro = $_.Exception.Message } | ConvertTo-Json -Compress)
  }
  [Console]::Out.Flush()
}
"""


def limpar_texto(texto, max_chars, max_bytes=MAX_VALOR):
    """Normaliza espacos, tira caracteres fora do BMP/controles e limita por caracteres e bytes UTF-8."""
    bruto = "".join(c for c in (texto or "") if ord(c) >= 32 and ord(c) <= 0xFFFF)
    s = " ".join(bruto.split())
    if not s or max_chars <= 0 or max_bytes <= 0:
        return ""
    cortado = False
    if len(s) > max_chars:
        cortado = True
        s = s[: max(1, max_chars - 3)].rstrip() + "..." if max_chars >= 4 else s[:max_chars]
    while len(s.encode("utf-8")) > max_bytes:
        if cortado and s.endswith("...") and len(s) > 4:
            s = s[:-4].rstrip() + "..."
        else:
            s = s[:-1].rstrip()
    return s


def _sem_tab(texto):
    return re.sub(r"[\t\r\n]+", " ", texto or "")


def chave_faixa(leitura):
    """Identifica a faixa atual para decidir quando reenviar a capa ($live)."""
    if not leitura or not leitura.get("estado") or not (leitura.get("titulo") or "").strip():
        return None
    return "|".join((
        _sem_tab(leitura.get("app") or "").strip().lower(),
        _sem_tab(leitura.get("titulo") or "").strip(),
        _sem_tab(leitura.get("artista") or "").strip(),
    ))


def montar_payload(leitura, ttl=TTL_PADRAO):
    """Monta o JSON para POST /api/apps/data (<= 768 B) e o dicionario de valores normalizados."""
    estado = (leitura or {}).get("estado") or ""
    titulo = limpar_texto((leitura or {}).get("titulo"), MAX_TITULO)
    if estado not in ("PLAY", "PAUSE") or not titulo:
        valores = {"mu_st": "", "mu_tit": "", "mu_art": "", "mu_pos": 0, "mu_dur": 0}
        corpo = json.dumps({"ttl": 10, "values": valores}, separators=(",", ":"), ensure_ascii=False)
        return corpo, valores, ""

    artista = limpar_texto((leitura or {}).get("artista"), MAX_VALOR)
    dur = max(0, min(359999, int((leitura or {}).get("dur") or 0)))
    pos = max(0, min(359999, int((leitura or {}).get("pos") or 0)))
    if dur > 0 and pos > dur:
        pos = dur
    hi = dur if dur > 0 else 359999
    valores = {
        "mu_st": estado,
        "mu_tit": titulo,
        "mu_art": artista,
        "mu_pos": pos,
        "mu_dur": dur,
    }
    pacote = {"ttl": int(ttl), "values": valores}
    if estado == "PLAY":
        pacote["live"] = {"mu_pos": [1, 0, hi]}
    corpo = json.dumps(pacote, separators=(",", ":"), ensure_ascii=False)
    if len(corpo.encode("utf-8")) > MAX_CORPO:
        raise ValueError("corpo JSON excede %d bytes" % MAX_CORPO)
    return corpo, valores, estado


def _degrade_vidro(im):
    """Aplica desfoque sutil de baixo para cima + vinheta suave no topo, sem caixas nem bordas."""
    from PIL import Image, ImageFilter

    w, h = im.size
    # Rodape: desfoque progressivo + escurecimento suave (y = 148..240)
    y0, bh = 148, h - 148
    pad = 18
    reg = im.crop((0, y0 - pad, w, h)).filter(ImageFilter.GaussianBlur(radius=8))
    blur_strip = reg.crop((0, pad, w, pad + bh))

    mask_blur = Image.new("L", (1, bh))
    mask_dark = Image.new("L", (1, bh))
    mb, md = mask_blur.load(), mask_dark.load()
    for dy in range(bh):
        t = dy / float(bh - 1)
        mb[0, dy] = int(min(255, round(255 * (t ** 1.15) * 1.15)))
        md[0, dy] = int(round(205 * (t ** 1.45)))

    im.paste(blur_strip, (0, y0), mask_blur.resize((w, bh)))
    im.paste(Image.new("RGB", (w, bh), (6, 8, 14)), (0, y0), mask_dark.resize((w, bh)))

    # Topo: vinheta bem sutil (y = 0..42) para leitura da hora branca sobre capas claras
    th = 42
    mask_top = Image.new("L", (1, th))
    mt = mask_top.load()
    for dy in range(th):
        t = 1.0 - (dy / float(th - 1))
        mt[0, dy] = int(round(115 * (t ** 1.7)))
    im.paste(Image.new("RGB", (w, th), (6, 8, 14)), (0, 0), mask_top.resize((w, th)))


def preparar_capa(raw_bytes, max_bytes=MAX_CAPA_BYTES, estilo="vidro"):
    """Recorta e redimensiona uma imagem para JPEG 240x240 <= max_bytes usando Pillow."""
    if not raw_bytes or len(raw_bytes) > CAPA_DOWNLOAD_MAX:
        return None
    if estilo not in ESTILOS_CAPA:
        raise ValueError("estilo de capa invalido: %s" % estilo)
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise RuntimeError("Pillow nao instalado (rode: pip install pillow, ou use --sem-capa)") from None

    resample = Image.Resampling.BICUBIC if hasattr(Image, "Resampling") else Image.BICUBIC
    with Image.open(io.BytesIO(raw_bytes)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        quad = ImageOps.fit(im, (240, 240), method=resample)
        if estilo == "vidro":
            _degrade_vidro(quad)
        for q in (74, 62, 50, 38, 28, 20):
            out = io.BytesIO()
            quad.save(out, format="JPEG", quality=q, subsampling=2)
            jpg = out.getvalue()
            if len(jpg) <= max_bytes:
                return jpg
        return None


def montar_multipart(jpg_bytes, campo="file", nome="cover.jpg"):
    """Monta corpo multipart/form-data com biblioteca padrao para POST /api/apps/image."""
    boundary = "----smalltv-" + uuid.uuid4().hex
    cab = (
        "--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\n"
        "Content-Type: image/jpeg\r\n\r\n" % (boundary, campo, nome)
    ).encode("ascii")
    rodape = ("\r\n--%s--\r\n" % boundary).encode("ascii")
    return "multipart/form-data; boundary=" + boundary, cab + jpg_bytes + rodape


def precisa_enviar(anterior, agora, valores, ttl=TTL_PADRAO):
    """Decide se precisa atualizar /api/apps/data: so em mudanca de faixa/estado, seek (>= 3 s) ou renovacao."""
    if anterior is None:
        return bool(valores.get("mu_st"))
    if (anterior["mu_st"], anterior["mu_tit"], anterior["mu_art"], anterior["mu_dur"]) != (
        valores["mu_st"], valores["mu_tit"], valores["mu_art"], valores["mu_dur"]
    ):
        return True
    if not valores["mu_st"]:
        return False
    if valores["mu_st"] == "PLAY":
        dt = max(0, int(agora - anterior["t"]))
        hi = valores["mu_dur"] if valores["mu_dur"] > 0 else 359999
        estimado = min(hi, anterior["mu_pos"] + dt)
        if abs(valores["mu_pos"] - estimado) >= DESVIO_SEEK:
            return True
    elif valores["mu_pos"] != anterior["mu_pos"]:
        return True
    return (agora - anterior["t"]) >= max(5, int(ttl) // 2)


# ---------- seguranca e envio HTTP ----------

def destino_seguro(texto):
    """So IPv4 da rede local (privado, loopback ou link-local) ou nome .local (opcional http(s)://, :porta e /)."""
    t = (texto or "").strip()
    lo = t.lower()
    if lo.startswith("http://"):
        t = t[7:]
    elif lo.startswith("https://"):
        t = t[8:]
    t = t.rstrip("/")
    if not t or any(c in t for c in "/?#@\\ "):
        raise ValueError("use o IP do relogio (192.168.x.x) ou o nome .local dele")
    host, sep, porta = t.rpartition(":")
    if sep:
        if not porta.isdigit() or not (1 <= int(porta) <= 65535):
            raise ValueError("porta invalida no destino")
    else:
        host = t
    if host.lower().endswith(".local") and all(c.isalnum() or c in "-." for c in host) and len(host) <= 63:
        return t
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError:
        raise ValueError("use o IP do relogio (192.168.x.x) ou o nome .local dele") from None
    if not (ip.is_private or ip.is_loopback or ip.is_link_local):
        raise ValueError("o relogio tem de estar na rede local (IP privado)")
    return t


def chave_do_ambiente():
    chave = (os.environ.get("SMALLTV_CHAVE") or "").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{32}", chave):
        raise ValueError("defina SMALLTV_CHAVE com a chave de escrita do relogio (32 caracteres hex, criada no painel em "
                         "Ajustes -> Home Assistant); a senha do painel nao serve")
    return chave


class Recusa(str):
    def __new__(cls, texto, definitiva=False):
        obj = super().__new__(cls, texto)
        obj.definitiva = definitiva
        return obj


def _post(host, caminho, dados, content_type, chave, timeout=5):
    """Envio HTTP direto (sem proxy e sem seguir redirecionamentos) com TCP_NODELAY."""
    h, sep, porta_txt = host.rpartition(":")
    alvo_host, alvo_porta = (h, int(porta_txt)) if sep else (host, 80)
    conn = http.client.HTTPConnection(alvo_host, alvo_porta, timeout=timeout)
    hdrs = {
        "Host": host,
        "X-SmallTV": "1",
        "Authorization": "Bearer " + chave,
        "Connection": "close",
        "Content-Length": str(len(dados)),
    }
    if content_type:
        hdrs["Content-Type"] = content_type
    try:
        conn.connect()
        if conn.sock is not None:
            conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn.request("POST", caminho, body=dados, headers=hdrs)
        resp = conn.getresponse()
        status = resp.status
        lido = resp.read(256)
    except (OSError, http.client.HTTPException) as e:
        return Recusa("sem resposta do relogio (%s)" % e)
    finally:
        conn.close()

    if 200 <= status < 300:
        return None
    if 300 <= status < 400:
        texto = "o relogio respondeu com redirecionamento (%d): recusado" % status
    elif status == 401:
        texto = "chave recusada (401): confira SMALLTV_CHAVE no painel"
    elif status == 403:
        texto = "recusado (403): crie a chave no painel e use o IP do relogio no Host"
    elif status == 429:
        texto = "o relogio pediu espera (429): tentativas demais com chave errada"
    elif status == 404:
        texto = "rota ausente (404): o relogio precisa do firmware com este suporte"
    elif status == 409:
        texto = "ocupado (409)"
    else:
        detalhe = lido[:80].decode("utf-8", "replace").strip().replace(chave, "[oculto]")
        texto = "recusado (%d): %s" % (status, detalhe)
    return Recusa(texto, status in (401, 403, 404, 429) or 300 <= status < 400)


def enviar_dados(host, corpo, chave, timeout=5):
    return _post(host, "/api/apps/data", corpo.encode("utf-8"), "application/json", chave, timeout=timeout)


def enviar_capa(host, jpg_bytes, chave, timeout=8):
    ctype, body = montar_multipart(jpg_bytes)
    return _post(host, "/api/apps/image", body, ctype, chave, timeout=timeout)


def limpar_capa(host, chave, timeout=5):
    return _post(host, "/api/apps/image?clear=1", b"", None, chave, timeout=timeout)


def mostrar_agora(host, chave, pkg="musica-vidro", secs=60, timeout=5):
    corpo = json.dumps({"pkg": pkg, "s": int(secs)}, separators=(",", ":")).encode("utf-8")
    return _post(host, "/api/apps/show", corpo, "application/json", chave, timeout=timeout)


# os tres estilos do miniapp de musica. O painel deixa um so instalado por vez (trocar de estilo remove o anterior).
# A mesma lista esta em ESTILO (web/index.html)
ESTILOS_PACOTE = ("musica-vidro", "musica-player", "musica-mini")


def mostrar_estilo(host, chave, pkg="musica-vidro", secs=60, timeout=5):
    """Mostra o pacote pedido; se ele for um dos estilos de musica e nao estiver instalado, tenta os outros."""
    outros = [p for p in ESTILOS_PACOTE if p != pkg] if pkg in ESTILOS_PACOTE else []
    for p in [pkg] + outros:
        erro = mostrar_agora(host, chave, pkg=p, secs=secs, timeout=timeout)
        if erro is None or "(404)" not in erro:
            break
    return erro


# ---------- leitor de midia nativo do Windows (GSMTC) ----------

def _tokens_app(texto):
    limpo = (texto or "").replace("|", ",").replace("\n", ",").replace("\r", ",")
    return [t.strip().lower() for t in limpo.split(",") if t.strip()]


def app_aceito(app_id, incluir="", ignorar=""):
    """Verifica se o ID do app de midia atende aos filtros de inclusao e exclusao (separados por virgula)."""
    aid = (app_id or "").strip().lower()
    if not aid:
        return False
    if any(t in aid for t in _tokens_app(ignorar)):
        return False
    inc = _tokens_app(incluir)
    return (not inc) or any(t in aid for t in inc)


class LeitorWindows:
    """Mantem um PowerShell persistente consultando GlobalSystemMediaTransportControlsSessionManager."""

    def __init__(self, filtro_app="", ignorar_app=""):
        self.filtro_app = ",".join(_tokens_app(filtro_app))
        self.ignorar_app = ",".join(_tokens_app(ignorar_app))
        self.proc = None

    def _iniciar(self):
        if os.name != "nt":
            raise RuntimeError("LeitorWindows funciona somente no Windows 10/11")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(
            ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _PS_LEITOR],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=flags,
        )
        banner = self.proc.stdout.readline()
        if not banner or '"ready":true' not in banner:
            err = self.proc.stderr.read().strip() if self.proc.stderr else ""
            self.close()
            raise RuntimeError("falha ao iniciar leitor GSMTC do Windows: %s" % (err or banner.strip()))

    def _executar(self, cmd):
        for tentativa in range(2):
            if self.proc is None or self.proc.poll() is not None:
                self._iniciar()
            try:
                self.proc.stdin.write(cmd)
                self.proc.stdin.flush()
                linha = self.proc.stdout.readline()
                if not linha:
                    raise EOFError("leitor PowerShell encerrou")
                dados = json.loads(linha)
                if not dados.get("ok"):
                    raise RuntimeError(dados.get("erro") or "erro ao consultar GSMTC")
                return dados
            except (OSError, EOFError, ValueError):
                self.close()
                if tentativa == 1:
                    raise

    def ler(self, com_capa=False):
        dados = self._executar("POLL %d %s|%s\n" % (1 if com_capa else 0, self.filtro_app, self.ignorar_app))
        thumb_b64 = dados.pop("thumb_b64", None)
        dados["thumb_bytes"] = base64.b64decode(thumb_b64) if thumb_b64 else None
        return dados

    def ler_rapido(self, faixa_sincronizada=""):
        chave_limpa = _sem_tab(faixa_sincronizada).strip()
        dados = self._executar("POLL 2 %s|%s\t%s\n" % (self.filtro_app, self.ignorar_app, chave_limpa))
        thumb_b64 = dados.pop("thumb_b64", None)
        dados["thumb_bytes"] = base64.b64decode(thumb_b64) if thumb_b64 else None
        return dados

    def listar(self):
        dados = self._executar("LIST\n")
        s = dados.get("sessoes") or []
        return [s] if isinstance(s, dict) else list(s)

    def close(self):
        p = self.proc
        self.proc = None
        if p is not None:
            try:
                if p.stdin and not p.stdin.closed:
                    p.stdin.write("QUIT\n")
                    p.stdin.flush()
            except OSError:
                pass
            try:
                p.terminate()
                p.wait(timeout=2)
            except Exception:
                try:
                    p.kill()
                except OSError:
                    pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


# ---------- laco de sincronizacao e CLI ----------

def sincronizar_passo(leitor, host, chave, estado_sync, agora, ttl=TTL_PADRAO, sem_capa=False, mostrar=False,
                      estilo="vidro", pacote="musica-vidro"):
    """Executa uma iteracao de leitura e envio. Retorna (ok_ou_none, enviou_algo)."""
    estado_sync.setdefault("capa_hash", None)
    synced_key = estado_sync["faixa"] if isinstance(estado_sync["faixa"], str) else ""
    veio_rapido = (not sem_capa) and hasattr(leitor, "ler_rapido")
    meta = leitor.ler_rapido(synced_key) if veio_rapido else leitor.ler(com_capa=False)
    faixa = chave_faixa(meta)
    corpo, valores, st = montar_payload(meta, ttl=ttl)

    # Atualiza a capa quando muda a faixa e a imagem realmente mudou (SHA-256)
    precisa_trocar_capa = (not sem_capa) and (faixa != estado_sync["faixa"])
    enviou_algo = False

    if agora < estado_sync["proxima_tentativa"]:
        return None, False

    if precisa_trocar_capa:
        if faixa is None:
            if estado_sync["tem_capa"]:
                erro = limpar_capa(host, chave)
                if erro:
                    return _registrar_erro(estado_sync, agora, erro), False
                estado_sync["tem_capa"] = False
                estado_sync["capa_hash"] = None
                enviou_algo = True
            estado_sync["faixa"] = None
        else:
            if veio_rapido:
                raw = meta.get("thumb_bytes")
            else:
                completo = leitor.ler(com_capa=True)
                raw = completo.get("thumb_bytes")
            novo_hash = hashlib.sha256(raw).hexdigest() if raw else None
            if novo_hash and novo_hash == estado_sync.get("capa_hash") and estado_sync["tem_capa"]:
                estado_sync["faixa"] = faixa
            else:
                jpg = preparar_capa(raw, estilo=estilo) if raw else None
                if jpg:
                    erro = enviar_capa(host, jpg, chave)
                    if erro:
                        return _registrar_erro(estado_sync, agora, erro), False
                    estado_sync["tem_capa"] = True
                    estado_sync["capa_hash"] = novo_hash
                    enviou_algo = True
                elif estado_sync["tem_capa"]:
                    erro = limpar_capa(host, chave)
                    if erro:
                        return _registrar_erro(estado_sync, agora, erro), False
                    estado_sync["tem_capa"] = False
                    estado_sync["capa_hash"] = None
                    enviou_algo = True
                estado_sync["faixa"] = faixa

    if precisa_enviar(estado_sync["ultimo"], agora, valores, ttl=ttl):
        erro = enviar_dados(host, corpo, chave)
        if erro:
            return _registrar_erro(estado_sync, agora, erro), enviou_algo
        if mostrar and st == "PLAY" and not estado_sync["mostrou"]:
            mostrar_estilo(host, chave, pkg=pacote)
            estado_sync["mostrou"] = True
        elif not st:
            estado_sync["mostrou"] = False
        estado_sync["ultimo"] = dict(valores, t=agora)
        enviou_algo = True

    return None, enviou_algo


def _registrar_erro(estado_sync, agora, erro):
    if getattr(erro, "definitiva", False):
        estado_sync["proxima_tentativa"] = agora + ESPERA_RECUSA
    return erro


def cmd_ver(args):
    if args.listar:
        with LeitorWindows() as leitor:
            sessoes = leitor.listar()
        if not sessoes:
            print("nenhuma sessao de midia aberta no Windows")
        else:
            for s in sessoes:
                tit = limpar_texto(s.get("titulo"), 40, 80) or "-"
                print("app:", s.get("app") or "-", "| estado:", s.get("estado") or "-", "| titulo:", tit)
        return 0
    with LeitorWindows(args.app, args.ignorar) as leitor:
        dados = leitor.ler(com_capa=not args.sem_capa)
    corpo, valores, st = montar_payload(dados, ttl=args.ttl)
    if not st:
        det = []
        if args.app:
            det.append("app: " + args.app)
        if args.ignorar:
            det.append("ignorar: " + args.ignorar)
        suf = (" (" + ", ".join(det) + ")") if det else ""
        print("nada tocando ou em pausa no Windows" + suf)
        print("payload limpeza:", corpo)
        return 0
    print("app:", dados.get("app") or "-")
    print("estado:", st, "| titulo:", valores["mu_tit"], "| artista:", valores["mu_art"])
    print("tempo:", "%d / %d s" % (valores["mu_pos"], valores["mu_dur"]))
    print("payload (%d B):" % len(corpo.encode("utf-8")), corpo)
    raw = dados.get("thumb_bytes")
    if raw and not args.sem_capa:
        try:
            jpg = preparar_capa(raw, estilo=args.estilo)
            print("capa:", "%d B brutos -> %d B JPEG 240x240 (%s)" % (len(raw), len(jpg) if jpg else 0, args.estilo))
            if args.salvar_capa and jpg:
                with open(args.salvar_capa, "wb") as f:
                    f.write(jpg)
                print("capa salva em:", args.salvar_capa)
        except RuntimeError as err:
            print("capa:", err)
    else:
        print("capa:", "ignorada (--sem-capa)" if args.sem_capa else ("ausente" if not dados.get("tem_thumb") else "indisponivel na sessao"))
    return 0


def cmd_enviar(args, agora=time.time, dormir=time.sleep):
    host = destino_seguro(args.relogio or os.environ.get("SMALLTV_IP"))
    chave = chave_do_ambiente()
    estado_sync = {"faixa": object(), "tem_capa": False, "capa_hash": None, "ultimo": None, "proxima_tentativa": 0, "mostrou": False}
    with LeitorWindows(args.app, args.ignorar) as leitor:
        while True:
            t0 = int(agora())
            try:
                erro, enviou = sincronizar_passo(
                    leitor, host, chave, estado_sync, t0,
                    ttl=args.ttl, sem_capa=args.sem_capa, mostrar=args.mostrar_agora,
                    estilo=args.estilo, pacote=args.pacote,
                )
                if erro:
                    extra = "; nova tentativa em 10 min" if getattr(erro, "definitiva", False) else ""
                    print(time.strftime("%H:%M:%S", time.localtime(t0)), "erro:", erro + extra, flush=True)
                elif enviou:
                    u = estado_sync["ultimo"]
                    desc = ("%s %s (%d/%d s)" % (u["mu_st"], u["mu_tit"], u["mu_pos"], u["mu_dur"])) if u and u["mu_st"] else "limpo"
                    print(time.strftime("%H:%M:%S", time.localtime(t0)), "enviado:", desc, flush=True)
            except Exception as err:
                if args.uma_vez:
                    raise
                print(time.strftime("%H:%M:%S", time.localtime(t0)), "erro inesperado:", err, flush=True)
            if args.uma_vez:
                return 1 if estado_sync["proxima_tentativa"] > t0 else 0
            dormir(args.intervalo)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("ver", help="le a midia atual do Windows e mostra payload/capa sem usar a rede")
    v.add_argument("--app", default="", help="limita a apps com estes nomes separados por virgula (ex.: spotify ou spotify,youtube)")
    v.add_argument("--ignorar", default="", help="ignora apps com estes nomes separados por virgula (ex.: edge,vlc)")
    v.add_argument("--listar", action="store_true", help="lista os IDs exatos dos apps de midia abertos no Windows")
    v.add_argument("--ttl", type=int, default=TTL_PADRAO)
    v.add_argument("--sem-capa", action="store_true", help="nao processa a capa do album")
    v.add_argument("--estilo", choices=ESTILOS_CAPA, default="vidro", help="estilo da capa (vidro = desfoque sutil de baixo para cima; limpo = capa pura)")
    v.add_argument("--salvar-capa", help="grava o JPEG 240x240 gerado neste caminho para conferencia")
    v.set_defaults(f=cmd_ver)

    e = sub.add_parser("enviar", help="sincroniza musica/capa ao vivo com o relogio")
    e.add_argument("--relogio", help="IP do relogio ou .local (ou SMALLTV_IP)")
    e.add_argument("--app", default="", help="limita a apps com estes nomes separados por virgula (ex.: spotify ou spotify,youtube)")
    e.add_argument("--ignorar", default="", help="ignora apps com estes nomes separados por virgula (ex.: chrome,edge)")
    e.add_argument("--intervalo", type=float, default=1.0, help="segundos entre consultas locais (padrao 1.0)")
    e.add_argument("--ttl", type=int, default=TTL_PADRAO, help="segundos de validade no relogio (10 a 86400)")
    e.add_argument("--sem-capa", action="store_true", help="envia apenas texto e progresso, sem JPEG")
    e.add_argument("--estilo", choices=ESTILOS_CAPA, default="vidro", help="estilo da capa (vidro = desfoque sutil de baixo para cima; limpo = capa pura)")
    e.add_argument("--pacote", default="musica-vidro", help="pacote aberto com --mostrar-agora (padrao musica-vidro)")
    e.add_argument("--mostrar-agora", action="store_true", help="chama /api/apps/show para abrir musica-vidro (ou --pacote)")
    e.add_argument("--uma-vez", action="store_true", help="sincroniza uma vez e sai")
    e.set_defaults(f=cmd_enviar)

    args = p.parse_args(argv)
    if args.ttl < 10 or args.ttl > 86400:
        p.error("--ttl vai de 10 a 86400")
    if getattr(args, "intervalo", 1.0) < 0.5:
        p.error("--intervalo minimo e 0.5 s")
    try:
        return args.f(args)
    except (ValueError, RuntimeError) as err:
        print("erro:", err, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(principal())
