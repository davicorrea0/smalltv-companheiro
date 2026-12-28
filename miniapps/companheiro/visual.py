"""Aparência da janela: cores do painel do relógio e os componentes desenhados (cartão, botão, chave, barra, telinha).

O Tk não tem canto arredondado nem borda suave. Aqui cada peça vira um PNG com transparência, feito em Python puro, e o
ttk o estica pelas bordas. Por isso a janela fica igual nos três sistemas e não depende do Pillow."""
import base64
import ctypes
import io
import os
import struct
import tkinter as tk
from tkinter import ttk
import zlib

# as mesmas do painel do relógio (web/index.html do firmware)
FUNDO = "#0e0e10"
CARTAO = "#18181b"
CARTAO2 = "#232327"
LINHA = "#2a2a2f"
APAGADO = "#35353b"
TEXTO = "#f4f4f5"
SUAVE = "#9a9aa3"
TOMATE = "#ff5a47"
VERDE = "#3ecf7a"
AVISO = "#f2b94b"
ERRO = "#ff8b82"
CLAUDE = "#d97757"
CODEX = "#979cff"
AGY = "#5486ea"
MOLDURA = "#2b2b30"


ALTURA = 690  # da janela com a área do relógio aberta
MIOLO = 128  # o Tk estica a peça repetindo o miolo: com 1 pixel, um cartão leva segundos para desenhar


def _rgb(cor):
    return tuple(int(cor[i:i + 2], 16) for i in (1, 3, 5))


def _png(w, h, linhas):
    def bloco(tipo, dados):
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados))
    bruto = b"".join(b"\0" + bytes(li) for li in linhas)
    return (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + bloco(b"IDAT", zlib.compress(bruto)) + bloco(b"IEND", b""))


def _cobertura(x, y, caixa):
    """Quanto do pixel (0 a 1) fica dentro do retângulo arredondado (x0, y0, x1, y1, raio)."""
    x0, y0, x1, y1, r = caixa
    r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
    dx = max(x0 + r - x, x - (x1 - r))
    dy = max(y0 + r - y, y - (y1 - r))
    if dx > 0 and dy > 0:
        dist = (dx * dx + dy * dy) ** 0.5 - r
    else:
        dist = max(dx, dy) - r
    return min(1.0, max(0.0, 0.5 - dist))


def desenhar(w, h, formas, miolo=1):
    """PNG com as formas [(caixa, cor)] uma sobre a outra, em fundo transparente. `miolo` repete a linha e a coluna do meio."""
    formas = [(cx, _rgb(cor)) for cx, cor in formas]
    linhas = []
    for y in range(h):
        li = bytearray()
        for x in range(w):
            r = g = b = a = 0.0
            for cx, (fr, fg, fb) in formas:
                c = _cobertura(x + 0.5, y + 0.5, cx)
                if c:
                    # sobreposição com cor pré-multiplicada
                    r, g, b, a = fr * c + r * (1 - c), fg * c + g * (1 - c), fb * c + b * (1 - c), c + a * (1 - c)
            li.extend((round(r / a), round(g / a), round(b / a), round(a * 255)) if a else (0, 0, 0, 0))
        c = w // 2 * 4
        linhas.append(li[:c] + li[c:c + 4] * miolo + li[c + 4:])
    linhas[h // 2:h // 2 + 1] = [linhas[h // 2]] * miolo
    return _png(w + miolo - 1, h + miolo - 1, linhas)


def preparar_tela():
    """Antes do Tk: sem isto, com a escala do Windows acima de 100%, a janela é ampliada e sai borrada."""
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass


def barra_de_titulo_escura(raiz):
    if os.name != "nt":
        return
    try:
        raiz.update_idletasks()
        hwnd = int(raiz.wm_frame(), 16)
        r, g, b = _rgb(FUNDO)
        for atributo, valor in ((20, 1), (35, b << 16 | g << 8 | r)):  # modo escuro; cor da barra (só no Windows 11)
            v = ctypes.c_int(valor)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), atributo, ctypes.byref(v), ctypes.sizeof(v))
    except (AttributeError, OSError):
        pass


class Visual:
    """Estilos do ttk e imagens de uma janela. `px` converte a medida do desenho para a escala da tela."""

    def __init__(self, raiz, fonte):
        self.raiz = raiz
        self.fonte = fonte  # função (tamanho, *estilo) -> fonte do Tk
        self._imgs = {}
        self.st = ttk.Style(raiz)
        self.st.theme_use("clam")  # o único tema que aceita as cores nos três sistemas
        self._estilos()

    def px(self, n):
        return max(1, round(n * escala(self.raiz)))

    def imagem(self, chave, png):
        """Guarda a referência: sem ela o Tk perde a imagem. `png` é uma função, chamada só na primeira vez."""
        if chave not in self._imgs:
            self._imgs[chave] = tk.PhotoImage(master=self.raiz, data=base64.b64encode(png()), format="png")
        return self._imgs[chave]

    def _caixa(self, cor, borda=None, raio=10, esp=1, atras=CARTAO):
        """Peça que estica: (imagem, margem que não estica). Já vem com a cor de trás: esticar transparência é lento no Tk."""
        r, e = self.px(raio), self.px(esp)
        t = 2 * r + 3
        formas = [((-9, -9, t + 9, t + 9, 0), atras), ((0, 0, t, t, r), borda or cor)]
        if borda:
            formas.append(((e, e, t - e, t - e, r - e), cor))
        return self.imagem(("caixa", cor, borda, r, e, atras), lambda: desenhar(t, t, formas, MIOLO)), r + 1

    def _elemento(self, nome, normal, *estados):
        img, margem = normal
        self.st.element_create(nome, "image", img, *[(*quando, peca[0]) for *quando, peca in estados],
                               border=margem, width=2 * margem, height=2 * margem, padding=0, sticky="nsew")

    def _interruptor(self, ligado, foco):
        w, h, m = self.px(36), self.px(20), self.px(3)
        d = h - 2 * m
        x = w - m - d if ligado else m
        formas = [((0, 0, w, h, h / 2), TEXTO)] if foco else []
        e = self.px(1.5) if foco else 0
        formas += [((e, e, w - e, h - e, h / 2), VERDE if ligado else APAGADO), ((x, m, x + d, m + d, d / 2), "#ffffff")]
        return self.imagem(("chave", ligado, foco), lambda: desenhar(w, h, formas))

    def _seta(self):
        w, h = self.px(10), self.px(6)
        c, esp = _rgb(SUAVE), self.px(1.6)

        def png():
            linhas = []
            for y in range(h):
                li = bytearray()
                for x in range(w):
                    dist = abs((h - esp) * (1 - abs(2 * (x + .5) / w - 1)) + esp / 2 - (y + .5))
                    li.extend((*c, round(255 * min(1, max(0, esp / 2 + .5 - dist)))))
                linhas.append(li)
            return _png(w, h, linhas)
        return self.imagem("seta", png)

    def _estilos(self):
        st, px, f = self.st, self.px, self.fonte
        st.configure(".", background=CARTAO, foreground=TEXTO, font=f(13), borderwidth=0, focuscolor=CARTAO)
        st.configure("Fundo.TFrame", background=FUNDO)
        st.configure("Dentro.TFrame", background=CARTAO)

        self._elemento("Cartao.borda", self._caixa(CARTAO, LINHA, 16, atras=FUNDO))
        st.layout("Cartao.TFrame", [("Cartao.borda", {"sticky": "nsew"})])
        st.configure("Cartao.TFrame", background=FUNDO)
        self._elemento("Trilho.borda", self._caixa(FUNDO, LINHA, 9))
        st.layout("Trilho.TFrame", [("Trilho.borda", {"sticky": "nsew"})])

        for nome, fundo, cor, tam, estilo in (
            ("Nome", FUNDO, TEXTO, 19, ("bold",)), ("Estado", FUNDO, SUAVE, 13, ()),
            ("Titulo", CARTAO, TEXTO, 15, ("bold",)), ("Faixa", CARTAO, TEXTO, 17, ("bold",)),
            ("TLabel", CARTAO, TEXTO, 13, ()), ("Forte", CARTAO, TEXTO, 13, ("bold",)),
            ("Suave", CARTAO, SUAVE, 12, ()),
        ):
            st.configure(nome if nome == "TLabel" else nome + ".TLabel", background=fundo, foreground=cor, font=f(tam, *estilo))

        def botao(estilo, elem, fundo, cor, texto, por_cima, borda=None):
            self._elemento(elem, self._caixa(cor, borda, atras=fundo), ("focus", self._caixa(cor, TEXTO, esp=1.5, atras=fundo)),
                           ("pressed", self._caixa(cor, borda, atras=fundo)),
                           ("active", self._caixa(por_cima, borda or por_cima, atras=fundo)))
            st.layout(estilo, [(elem, {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
            st.configure(estilo, background=fundo, foreground=texto, padding=(px(14), px(7)), anchor="center",
                         font=f(13, *(("bold",) if cor == TOMATE else ())))
            st.map(estilo, background=[], foreground=[])
        botao("TButton", "Botao.fundo", CARTAO, CARTAO2, TEXTO, APAGADO, LINHA)
        botao("Acao.TButton", "Acao.fundo", CARTAO, TOMATE, "#1c0704", "#ff7564")
        botao("Fundo.TButton", "Rodape.fundo", FUNDO, CARTAO, TEXTO, CARTAO2, LINHA)

        st.element_create("Chave.imagem", "image", self._interruptor(False, False),
                          ("selected", "focus", self._interruptor(True, True)), ("selected", self._interruptor(True, False)),
                          ("focus", self._interruptor(False, True)))
        for estilo, fundo, cor in (("TCheckbutton", CARTAO, TEXTO), ("Fundo.TCheckbutton", FUNDO, SUAVE)):
            st.layout(estilo, [("Chave.imagem", {"side": "left", "sticky": ""}),
                               ("Checkbutton.padding", {"side": "left", "sticky": "nsew", "children": [
                                   ("Checkbutton.label", {"sticky": "nsew"})]})])
            st.configure(estilo, background=fundo, foreground=cor, padding=(px(8), 0), font=f(13))
            st.map(estilo, background=[], foreground=[])
        # sem texto ao lado: não reserva o espaço dele
        st.layout("So.TCheckbutton", [("Chave.imagem", {"side": "left", "sticky": ""})])

        self._elemento("Opcao.fundo", self._caixa(FUNDO, None, 7, 1, FUNDO), ("selected", "focus", self._caixa(APAGADO, TEXTO, 7, 1.5, FUNDO)),
                       ("selected", self._caixa(APAGADO, None, 7, 1, FUNDO)), ("focus", self._caixa(FUNDO, TEXTO, 7, 1.5, FUNDO)))
        st.layout("TRadiobutton", [("Opcao.fundo", {"sticky": "nsew", "children": [
            ("Radiobutton.padding", {"sticky": "nsew", "children": [("Radiobutton.label", {"sticky": ""})]})]})])
        st.configure("TRadiobutton", background=FUNDO, foreground=SUAVE, padding=(px(14), px(5)), font=f(13))
        st.map("TRadiobutton", background=[], foreground=[("selected", TEXTO), ("active", TEXTO)])

        self._elemento("Campo.borda", self._caixa(FUNDO, LINHA, 9), ("focus", self._caixa(FUNDO, SUAVE, 9)))
        self.st.element_create("Campo.seta", "image", self._seta(), sticky="")
        st.layout("TEntry", [("Campo.borda", {"sticky": "nsew", "children": [
            ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
        st.layout("TCombobox", [("Campo.borda", {"sticky": "nsew", "children": [
            ("Combobox.padding", {"sticky": "nsew", "children": [
                ("Campo.seta", {"side": "right", "sticky": ""}), ("Combobox.textarea", {"sticky": "nsew"})]})]})])
        for estilo in ("TEntry", "TCombobox"):
            st.configure(estilo, background=CARTAO, fieldbackground=FUNDO, foreground=TEXTO, insertcolor=TEXTO,
                         selectbackground=APAGADO, selectforeground=TEXTO, padding=(px(11), px(7)))
            st.map(estilo, background=[], fieldbackground=[("readonly", FUNDO)], foreground=[("readonly", TEXTO)])
        st.map("TCombobox", selectbackground=[("readonly", FUNDO)], selectforeground=[("readonly", TEXTO)])
        self.raiz.unbind_class("TCombobox", "<MouseWheel>")  # rolar a janela não pode trocar a opção
        self.raiz.bind_class("TButton", "<Return>", lambda e: e.widget.invoke())
        self._elemento("Rolagem.pega", self._caixa(APAGADO, None, 3, 1, FUNDO))
        st.layout("Rolagem.TScrollbar", [("Rolagem.trilho", {"sticky": "ns", "children": [("Rolagem.pega", {"sticky": "nswe"})]})])
        st.configure("Rolagem.TScrollbar", background=FUNDO)
        for opcao, valor in (("background", CARTAO2), ("foreground", TEXTO), ("selectBackground", APAGADO),
                             ("selectForeground", TEXTO), ("borderWidth", 0), ("highlightThickness", 0), ("font", f(13))):
            self.raiz.option_add("*TCombobox*Listbox." + opcao, valor)

    def ponto(self, cor):
        d = self.px(8)
        return self.imagem(("ponto", cor), lambda: desenhar(d, d, [((0, 0, d, d, d / 2), cor)]))

    def barra(self, larg, alt, fracao, cor):
        """Barra de progresso; fracao None desenha só o trilho."""
        w, h = self.px(larg), self.px(alt)
        cheio = 0 if not fracao else max(h, round(w * min(1, fracao)))
        formas = [((0, 0, w, h, h / 2), APAGADO)] + ([((0, 0, cheio, h, h / 2), cor)] if cheio else [])
        if len(self._imgs) > 400:  # a barra da música muda o tempo todo: descarta as já usadas
            self._imgs = {k: v for k, v in self._imgs.items() if k[0] != "barra"}
        return self.imagem(("barra", w, h, cheio, cor), lambda: desenhar(w, h, formas))

    def telinha(self, lado, capa, tomate, apagada=False):
        """A tela do relógio com a capa dentro. Sem capa (ou sem o Pillow), o tomate."""
        t, m, r = self.px(lado), self.px(5), self.px(14)
        dentro = (m, m, t - m, t - m, r - m)
        if capa:
            try:
                return self._telinha_com_capa(t, dentro, capa, apagada)
            except Exception:  # capa que o Pillow não abre: fica o tomate
                pass
        u = max(1, (t - 2 * m) // 24)
        x0 = y0 = (t - 16 * u) // 2
        formas = [((0, 0, t, t, r), MOLDURA), (dentro, "#000000")]

        def png():
            return desenhar(t, t, formas)
        nova = ("tela", t) not in self._imgs
        img = self.imagem(("tela", t), png)
        if nova:
            for y, linha in enumerate(tomate):
                for x, (vr, vg, vb, a) in enumerate(linha):
                    if a:
                        img.put(f"#{vr:02x}{vg:02x}{vb:02x}", to=(x0 + x * u, y0 + y * u, x0 + x * u + u, y0 + y * u + u))
        return img

    def _telinha_com_capa(self, t, dentro, capa, apagada):
        chave = ("capa", t, hash(capa), apagada)
        if chave not in self._imgs:
            from PIL import Image, ImageOps
            base = Image.open(io.BytesIO(desenhar(t, t, [((0, 0, t, t, self.px(14)), MOLDURA)]))).convert("RGBA")
            masc = Image.open(io.BytesIO(desenhar(t, t, [(dentro, "#ffffff")]))).convert("RGBA").getchannel("A")
            with Image.open(io.BytesIO(capa)) as im:
                lado = t - 2 * dentro[0]
                im = ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), (lado, lado))
            if apagada:
                im = Image.blend(im, Image.new("RGB", im.size), 0.55)
            cheia = Image.new("RGBA", (t, t))
            cheia.paste(im, (dentro[0], dentro[0]))
            base.paste(cheia, (0, 0), masc)
            saida = io.BytesIO()
            base.save(saida, "PNG")
            self._imgs = {k: v for k, v in self._imgs.items() if k[0] != "capa"}  # só a atual
            return self.imagem(chave, saida.getvalue)
        return self._imgs[chave]


def escala(raiz):
    """1 em 100% de escala. No Mac o próprio sistema amplia a janela. Em 150% num notebook Full HD sobram 720 pontos de
    altura: ali a janela sai um pouco menor, para caber inteira."""
    if raiz.tk.call("tk", "windowingsystem") == "aqua":
        return 1.0
    pedida = round(raiz.winfo_fpixels("1i") / 96 * 4) / 4
    return min(3.0, max(1.0, min(pedida, (raiz.winfo_screenheight() - 80) / ALTURA)))
