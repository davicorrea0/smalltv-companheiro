"""Abre a janela de verdade, espera ela desenhar e salva um print: python conferir_janela.py saida.png

Usado no CI do Mac e do Linux. Usa uma pasta de dados temporária e não envia nada ao relógio."""
import os
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)


def principal(saida):
    from PIL import ImageGrab

    with tempfile.TemporaryDirectory() as pasta:
        os.environ["SMALLTV_COMPANHEIRO_DIR"] = pasta
        import config_comp
        import janela
        import motor

        eng = motor.MotorCompanheiro(cfg=dict(config_comp.CONFIG_PADRAO), chave_fn=lambda: (None, "ausente"))
        app = janela.JanelaCompanheiro(eng)
        raiz = app.root
        erro = []

        def foto():
            try:
                raiz.update()
                x, y, larg, alt = raiz.winfo_rootx(), raiz.winfo_rooty(), raiz.winfo_width(), raiz.winfo_height()
                tela = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY") if sys.platform == "linux" else None)
                esc = tela.width / raiz.winfo_screenwidth()  # tela Retina: o print tem mais pixels que o Tk conta
                tela.crop([int(v * esc) for v in (x, y, x + larg, y + alt)]).convert("RGB").save(saida)
                print(f"{saida}: {larg}x{alt}, fonte {app._familia}")
            except Exception as err:
                erro.append(err)
            app.sair()

        raiz.after(2000, foto)
        app.executar()
        if erro:
            raise erro[0]


if __name__ == "__main__":
    principal(sys.argv[1])
