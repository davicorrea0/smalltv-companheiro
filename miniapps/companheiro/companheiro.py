#!/usr/bin/env python3
"""SmallTV Companheiro: sincroniza musica (Spotify e outros players) e uso de IAs no SmallTV Pomodoro."""
import argparse
import ctypes
import json
import os
import sys
import threading
import webbrowser

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

if sys.argv[1:2] == ["statusline"]:
    # O Claude Code chama isto a cada mensagem: sem carregar a janela, a bandeja nem o Pillow.
    bandeja = config_comp = credenciais = motor = sistema = None
else:
    import bandeja
    import config_comp
    import credenciais
    import motor
    import sistema

_MUTEX_NOME = "Local\\SmallTVPomodoroCompanheiro"


def _adquirir_mutex():
    if os.name != "nt":
        return sistema.travar_instancia(config_comp.pasta_dados())
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = ctypes.c_bool
    h = k32.CreateMutexW(None, False, _MUTEX_NOME)
    if h and ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        k32.CloseHandle(h)
        return False
    return h


def _liberar_mutex(handle):
    if os.name == "nt" and handle:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.restype = ctypes.c_bool
        k32.CloseHandle(handle)
    elif handle:
        handle.close()


def _avisar_ja_aberto():
    if os.name != "nt":
        print("O SmallTV Companheiro já está aberto.", file=sys.stderr)
        return
    ctypes.WinDLL("user32").MessageBoxW(
        None,
        "O SmallTV Companheiro já está aberto.\nProcure o ícone do tomate na bandeja, perto do relógio do Windows.\n"
        "Se o ícone não aparecer, encerre o programa pelo Gerenciador de Tarefas e abra de novo.",
        "SmallTV Companheiro",
        0x40 | 0x10000,  # ícone de informação, à frente das outras janelas
    )


def _executar_ver():
    m = motor.MotorCompanheiro()
    snap = m.estado_snapshot()
    m._musica_mod, m._tokensmall_mod = motor.carregar_modulos()
    ia = m._tokensmall_mod.coletar(int(__import__("time").time()))
    mus_dados = {}
    if m.tem_musica:
        try:
            leitor = m._leitor_factory("", "")
            try:
                mus_dados = leitor.ler(com_capa=False)
            finally:
                leitor.close()
        except Exception as err:
            mus_dados = {"erro": str(err)}
    saida = {
        "relogio": snap["relogio"],
        "chave": credenciais.estado_chave(),
        "pillow": motor.PIL_DISPONIVEL,
        "musica": {k: mus_dados.get(k) for k in ("app", "estado", "titulo", "artista", "pos", "dur", "erro") if k in mus_dados},
        "ia_lida": sorted(ia.keys()),
    }
    print(json.dumps(saida, indent=2, ensure_ascii=False))
    return 0


def _executar_statusline(silencioso=False):
    pasta = os.path.join(os.path.dirname(AQUI), "tokensmall")
    if not getattr(sys, "frozen", False) and pasta not in sys.path:
        sys.path.insert(0, pasta)
    import tokensmall as tokensmall_mod  # no .exe vem do pacote (--hidden-import no empacotar.ps1)

    ns = argparse.Namespace(silencioso=silencioso)
    return tokensmall_mod.cmd_statusline(ns)


def _executar_app(minimizado=False):
    mutex = _adquirir_mutex()
    if mutex is False:
        if not minimizado:  # no início junto com o Windows ninguém pediu a janela
            _avisar_ja_aberto()
        return 0

    try:
        import janela  # lazy import para permitir CLI sem Tk
    except ImportError as err:
        if sistema.WINDOWS or "tkinter" not in str(err):
            raise
        _liberar_mutex(mutex)
        print(f"Falta o Tk, que desenha a janela: {sistema.DICA_TK}.", file=sys.stderr)
        return 1

    cfg = config_comp.carregar_config()
    # fora do Windows a janela só minimiza e o cofre pode demorar: nem consulta a chave aqui
    iniciar_oculto = bool(minimizado and (not sistema.WINDOWS or credenciais.ler_chave()[0]))

    eng = motor.MotorCompanheiro(cfg=cfg)
    ui_ref = [None]
    tray_ref = [None]

    def _parar_tudo():
        if tray_ref[0]:
            tray_ref[0].fechar()
        eng.parar()

    ui = janela.JanelaCompanheiro(
        eng,
        bandeja_ref=None,
        minimizado=iniciar_oculto,
        script_entrada=sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__),
        ao_sair=_parar_tudo,
    )
    ui_ref[0] = ui

    def _ao_comando_tray(acao):
        def _no_tk():
            if acao == "abrir":
                ui.mostrar()
            elif acao == "toggle_musica":
                nova = dict(ui.cfg, musica_ativa=not ui.cfg.get("musica_ativa", True))
                ui.cfg = config_comp.salvar_config(nova)
                ui.sincronizar_da_config(ui.cfg)
                eng.atualizar_config(ui.cfg)
            elif acao.startswith("pkg:"):
                pkg = acao.split(":", 1)[1]
                if pkg in config_comp.ESTILO_POR_PACOTE:
                    nova = dict(ui.cfg, musica_pacote=pkg, musica_estilo=config_comp.ESTILO_POR_PACOTE[pkg])
                    ui.cfg = config_comp.salvar_config(nova)
                    ui.sincronizar_da_config(ui.cfg)
                    eng.atualizar_config(ui.cfg, reiniciar_capa=True)
            elif acao == "toggle_ia":
                nova = dict(ui.cfg, ia_ativa=not ui.cfg.get("ia_ativa", True))
                ui.cfg = config_comp.salvar_config(nova)
                ui.sincronizar_da_config(ui.cfg)
                eng.atualizar_config(ui.cfg)
            elif acao == "atualizar":
                eng.forcar_atualizacao()
            elif acao == "painel":
                try:
                    alvo = config_comp.destino_seguro(ui.cfg.get("relogio", "smalltv.local"))
                except ValueError:
                    alvo = "smalltv.local"
                webbrowser.open(f"http://{alvo}/")
            elif acao == "sair":
                ui.sair()

        try:
            ui.root.after(0, _no_tk)
        except Exception:
            pass

    tray = bandeja.BandejaCompanheiro(eng.estado_snapshot, _ao_comando_tray)
    tray_ref[0] = tray
    ui.bandeja = tray
    eng.definir_callback(tray.atualizar)

    if os.name == "nt":
        t_tray = threading.Thread(target=tray.executar, name="smalltv-tray", daemon=True)
        t_tray.start()

    eng.iniciar()
    try:
        ui.executar()
    finally:
        _parar_tudo()
        _liberar_mutex(mutex)
    return 0


def principal(argv=None):
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")

    lista = list(sys.argv[1:] if argv is None else argv)
    if lista and lista[0] == "statusline":
        silencioso = "--silencioso" in lista[1:]
        return _executar_statusline(silencioso=silencioso)
    if lista and lista[0] == "ver":
        return _executar_ver()
    if lista and lista[0] == "gerar-ico":
        dest = lista[1] if len(lista) > 1 else os.path.join(AQUI, "smalltv.ico")
        bandeja.salvar_ico(dest, "OK_MUSICA")
        return 0

    p = argparse.ArgumentParser(description="SmallTV Companheiro (Música e Uso de IAs)")
    p.add_argument("--minimizado", action="store_true", help="inicia oculto na bandeja se a chave já estiver salva")
    p.add_argument("--version", action="version", version="SmallTV Companheiro " + config_comp.VERSAO)
    args = p.parse_args(lista)
    return _executar_app(minimizado=args.minimizado)


if __name__ == "__main__":
    sys.exit(principal())
