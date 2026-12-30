"""Interface grafica limpa (Tkinter dark-mode) do SmallTV Companheiro."""
import os
import threading
import time
import tkinter as tk
from tkinter import font as tkfont, messagebox, ttk
import webbrowser

try:
    from . import bandeja, config_comp, credenciais, motor, sistema, visual
except ImportError:
    import bandeja
    import config_comp
    import credenciais
    import motor
    import sistema
    import visual

GREEN, WARN, ERR, MUTED = visual.VERDE, visual.AVISO, visual.ERRO, visual.SUAVE
LARGURA = 600
IA_PADRAO = "O Claude Desktop atualiza de vez em quando; no terminal é na hora."
NOMES_TELA = {"musica-vidro": "Vidro", "musica-player": "Barra", "musica-mini": "Mini"}

PRESET_TODOS = "Spotify ou app Música" if sistema.MAC else f"Qualquer player do {sistema.NOME}"
PRESET_SPOTIFY = "Somente Spotify"
PRESET_CUSTOM = "Personalizado"


class JanelaCompanheiro:
    """Janela principal de configuracao e status, conectada a MotorCompanheiro e bandeja."""

    def __init__(self, motor_comp, pasta=None, bandeja_ref=None, minimizado=False, script_entrada=None, ao_sair=None):
        self.motor = motor_comp
        self.pasta = pasta
        self.bandeja = bandeja_ref
        self.script_entrada = script_entrada or os.path.abspath(__file__)
        self.ao_sair = ao_sair
        self.cfg = config_comp.carregar_config(self.pasta)
        self._fechado = False
        self._sincronizando_ui = False

        visual.preparar_tela()
        self.root = tk.Tk()
        self.root.withdraw()  # monta escondida: aparece pronta, sem piscar
        self.root.title("SmallTV Companheiro " + config_comp.VERSAO)
        self.root.configure(bg=visual.FUNDO)
        self._familia = self._escolher_familia()
        self.v = visual.Visual(self.root, self._f)
        self._aplicar_icone_janela()
        visual.barra_de_titulo_escura(self.root)

        self.var_ip = tk.StringVar(value=self.cfg["relogio"])
        self.var_chave = tk.StringVar(value="")
        self.var_teste = tk.StringVar(value="")
        self.var_resumo_topo = tk.StringVar(value="Iniciando...")

        self.var_musica_ativa = tk.BooleanVar(value=self.cfg["musica_ativa"])
        self.var_pacote = tk.StringVar(value=self.cfg["musica_pacote"])
        self.var_preset = tk.StringVar(value=self._inferir_preset(self.cfg["musica_app"], self.cfg["musica_ignorar"]))
        self.var_app = tk.StringVar(value=self.cfg["musica_app"])
        self.var_ignorar = tk.StringVar(value=self.cfg["musica_ignorar"])
        self.var_mostrar = tk.BooleanVar(value=self.cfg["musica_mostrar_agora"])
        self.var_musica_status = tk.StringVar(value="Aguardando leitura...")

        self.var_ia_ativa = tk.BooleanVar(value=self.cfg["ia_ativa"])
        self.var_estimar = tk.BooleanVar(value=self.cfg["ia_estimar_claude"])
        self._ia_msg = IA_PADRAO
        self.var_ia_msg = tk.StringVar(value=self._ia_msg)

        self.var_startup = tk.BooleanVar(value=credenciais.inicializacao_ativa() if os.name == "nt" else False)

        self._minimo = self._posto = None
        self._relogio_aberto = None  # None: abre sozinha enquanto falta a chave
        self._montar_ui()
        self._alternar_preset_ui()
        self.atualizar_status()
        self._ajustar_tamanho(inicial=True)
        self.root.protocol("WM_DELETE_WINDOW", self.esconder)

        if minimizado:
            self.esconder()
        else:
            self.root.deiconify()
        self._proximo = self.root.after(1000, self._tick)

    def _escolher_familia(self):
        if sistema.WINDOWS:
            return "Segoe UI"
        if sistema.MAC:
            return tkfont.nametofont("TkDefaultFont", root=self.root).actual("family")  # a do próprio sistema
        tem = set(tkfont.families(self.root))
        return next((f for f in ("Ubuntu", "Noto Sans", "Cantarell", "DejaVu Sans") if f in tem), "Helvetica")

    def _f(self, tamanho, *estilo):
        """Tamanho em pixels do desenho: o mesmo nos três sistemas."""
        t = -round(tamanho * visual.escala(self.root))
        if sistema.WINDOWS and estilo:
            return ("Segoe UI Semibold", t)
        return (self._familia, t, *estilo)

    def _ajustar_tamanho(self, inicial=False):
        """A fonte, a escala da tela e as mensagens variam: a janela cresce até caber tudo, e nunca passa da tela."""
        self.root.update_idletasks()
        larg = max(self.v.px(LARGURA), self.root.winfo_reqwidth())
        alt = min(self.root.winfo_reqheight(), self.root.winfo_screenheight() - 80)
        if (larg, alt) == self._minimo or (sistema.WINDOWS and self.root.state() == "zoomed"):
            return
        self._minimo = (larg, alt)
        self.root.minsize(larg, alt)
        atual = (self.root.winfo_width(), self.root.winfo_height())
        if not inicial and atual != self._posto:  # a pessoa mudou o tamanho: só cresce se faltar espaço
            larg, alt = max(larg, atual[0]), max(alt, atual[1])
        self._posto = (larg, alt)
        self.root.geometry(f"{larg}x{alt}")

    def _quebrar_linha(self, rotulo):
        """Mensagem longa ocupa mais linhas em vez de sair cortada."""
        rotulo.configure(wraplength=self.v.px(500), justify="left")
        rotulo.bind("<Configure>", lambda e: rotulo.configure(wraplength=max(200, e.width - 4)))
        return rotulo

    def _aplicar_icone_janela(self):
        if not sistema.WINDOWS:
            self._aplicar_icone_png()
            return
        try:
            ico_path = os.path.join(self.pasta or config_comp.pasta_dados(), "smalltv.ico")
            bandeja.salvar_ico(ico_path, "OK_MUSICA")
            self.root.iconbitmap(ico_path)
        except Exception:
            pass

    def _aplicar_icone_png(self):
        """.ico só existe no Windows: o mesmo tomate vira uma imagem do Tk, ampliada 4x."""
        try:
            self._icone = self._imagem_tomate(4)  # sem esta referência o Tk perde a imagem
            self.root.iconphoto(True, self._icone)
        except tk.TclError:
            pass

    def _imagem_tomate(self, vezes):
        img = tk.PhotoImage(master=self.root, width=16 * vezes, height=16 * vezes)
        for y, linha in enumerate(bandeja.tomate_rgba()):
            for x, (r, g, b, a) in enumerate(linha):
                if a:
                    img.put(f"#{r:02x}{g:02x}{b:02x}", to=(x * vezes, y * vezes, x * vezes + vezes, y * vezes + vezes))
        return img

    def _cartao(self):
        fora = ttk.Frame(self.corpo, style="Cartao.TFrame")
        fora.pack(fill="x", padx=self.v.px(16), pady=(0, self.v.px(8)))
        dentro = ttk.Frame(fora, style="Dentro.TFrame")
        dentro.pack(fill="both", expand=True, padx=self.v.px(16), pady=self.v.px(10))
        return dentro

    def _linha(self, pai, estilo="Dentro.TFrame", acima=0):
        r = ttk.Frame(pai, style=estilo)
        r.pack(fill="x", pady=(self.v.px(acima), 0))
        return r

    def _cabeca(self, cartao, titulo, var, comando):
        """Título do cartão à esquerda e a chave que liga ou desliga à direita; o título também clica."""
        r = self._linha(cartao)
        rotulo = ttk.Label(r, text=titulo, style="Titulo.TLabel")
        rotulo.pack(side="left")
        chave = ttk.Checkbutton(r, variable=var, command=comando, style="So.TCheckbutton", cursor="hand2")
        chave.pack(side="right")
        rotulo.bind("<Button-1>", lambda _e: chave.invoke())

    def _btn(self, pai, texto, cmd, estilo="TButton"):
        return ttk.Button(pai, text=texto, command=cmd, style=estilo, cursor="hand2", width=0)

    def _campo(self, pai, var, larg, show=""):
        return ttk.Entry(pai, textvariable=var, width=larg, show=show, font=self._f(13))

    def _montar_ui(self):
        px = self.v.px
        # Rodapé primeiro na fila do espaço: numa tela baixa, quem encolhe são os cartões, e o Sair continua à vista
        pe = ttk.Frame(self.root, style="Fundo.TFrame")
        pe.pack(side="bottom", fill="x", padx=px(16), pady=(px(2), px(12)))
        if os.name == "nt":
            ttk.Checkbutton(pe, text="Iniciar junto com o Windows", variable=self.var_startup, command=self._alternar_startup,
                            style="Fundo.TCheckbutton", cursor="hand2").pack(side="left")
        minimizar = self._btn(pe, "Minimizar", self.esconder, "Fundo.TButton")
        self._btn(pe, "Sair", self.sair, "Fundo.TButton").pack(side="right")
        minimizar.pack(side="right", padx=(0, px(8)))

        topo = ttk.Frame(self.root, style="Fundo.TFrame")
        topo.pack(fill="x", padx=px(18), pady=(px(10), px(10)))
        self._logo = self._imagem_tomate(px(40) // 16)
        ttk.Label(topo, image=self._logo, background=visual.FUNDO).pack(side="left", padx=(0, px(12)))
        nome = ttk.Frame(topo, style="Fundo.TFrame")
        nome.pack(side="left", fill="x", expand=True)
        ttk.Label(nome, text="SmallTV Companheiro", style="Nome.TLabel").pack(anchor="w")
        self.lbl_estado = ttk.Label(nome, textvariable=self.var_resumo_topo, style="Estado.TLabel", compound="left")
        self.lbl_estado.pack(anchor="w")

        self._montar_corpo()
        pe.lift()  # a tecla Tab segue a ordem de empilhamento: o rodapé vem por último
        self._montar_relogio(self._cartao())
        c_musica = self._cartao()
        self._montar_musica(c_musica)
        if not self.motor.tem_musica:
            c_musica.master.pack_forget()
        self._montar_ia(self._cartao())

    def _montar_corpo(self):
        """Os cartões ficam numa área que rola quando a tela é mais baixa que o conteúdo."""
        fora = ttk.Frame(self.root, style="Fundo.TFrame")
        fora.pack(fill="both", expand=True)
        self.tela = tk.Canvas(fora, bg=visual.FUNDO, highlightthickness=0, borderwidth=0, yscrollincrement=1)
        self.rolagem = ttk.Scrollbar(fora, orient="vertical", command=self.tela.yview, style="Rolagem.TScrollbar")
        self.tela.configure(yscrollcommand=self._rolou)
        self.tela.pack(side="left", fill="both", expand=True)
        self.corpo = ttk.Frame(self.tela, style="Fundo.TFrame")
        item = self.tela.create_window(0, 0, window=self.corpo, anchor="nw")
        self.corpo.bind("<Configure>", lambda _e: self.tela.configure(
            width=self.corpo.winfo_reqwidth(), height=self.corpo.winfo_reqheight(),
            scrollregion=(0, 0, 1, self.corpo.winfo_reqheight())))
        self.tela.bind("<Configure>", lambda e: self.tela.itemconfigure(item, width=e.width))
        self.root.bind("<MouseWheel>", lambda e: self._rolar(-1 if e.delta > 0 else 1))
        self.root.bind("<Button-4>", lambda _e: self._rolar(-1))  # roda do mouse no Linux
        self.root.bind("<Button-5>", lambda _e: self._rolar(1))
        self.root.bind("<FocusIn>", self._mostrar_foco)

    def _rolou(self, ini, fim):
        """A barra fica por cima da margem dos cartões, e só aparece quando há o que rolar."""
        self.rolagem.set(ini, fim)
        if float(ini) <= 0 and float(fim) >= 1:
            self.rolagem.place_forget()
        else:
            self.rolagem.place(relx=1, x=-self.v.px(4), y=0, relheight=1, width=self.v.px(6), anchor="ne")

    def _rolar(self, passos):
        if self.tela.yview() != (0.0, 1.0):
            self.tela.yview_scroll(passos * self.v.px(40), "units")

    def _mostrar_foco(self, e):
        """Tab até um botão fora da vista: rola até ele."""
        if not str(e.widget).startswith(str(self.corpo) + ".") or self.tela.yview() == (0.0, 1.0):
            return
        y, total = e.widget.winfo_rooty() - self.corpo.winfo_rooty(), max(1, self.corpo.winfo_reqheight())
        ini, fim = (v * total for v in self.tela.yview())
        if y < ini or y + e.widget.winfo_height() > fim:
            self.tela.yview_moveto(max(0, y - self.v.px(40)) / total)

    def _montar_relogio(self, c):
        px = self.v.px
        r = self._linha(c)
        ttk.Label(r, text="Relógio", style="Titulo.TLabel").pack(side="left")
        self.lbl_endereco = ttk.Label(r, style="Suave.TLabel")
        self.lbl_endereco.pack(side="left", padx=(px(10), 0))
        self._btn(r, "Abrir painel", self._abrir_painel).pack(side="right")
        self.btn_relogio = self._btn(r, "Configurar", self._alternar_relogio)
        self.btn_relogio.pack(side="right", padx=(0, px(8)))
        self.lbl_sem_resposta = self._quebrar_linha(ttk.Label(c, style="Suave.TLabel", foreground=visual.AVISO))

        self.area_relogio = g = ttk.Frame(c, style="Dentro.TFrame")
        g.columnconfigure(1, weight=1)
        for i, (rotulo, var, show, botoes) in enumerate((
            ("Endereço", self.var_ip, "", (("Salvar", self._salvar_ip_clicado, "TButton"), ("Testar", self._testar_clicado, "TButton"))),
            ("Chave", self.var_chave, "•", (("Salvar", self._salvar_chave_clicado, "Acao.TButton"), ("Apagar", self._apagar_chave_clicado, "TButton"))),
        )):
            ttk.Label(g, text=rotulo, style="Suave.TLabel").grid(row=i, column=0, sticky="w", padx=(0, px(12)), pady=(px(8), 0))
            campo = self._campo(g, var, 24, show)
            campo.grid(row=i, column=1, sticky="ew", pady=(px(8), 0))
            campo.bind("<Return>", lambda _e, salvar=botoes[0][1]: salvar())
            for j, (texto, cmd, estilo) in enumerate(botoes):
                self._btn(g, texto, cmd, estilo).grid(row=i, column=2 + j, sticky="ew", padx=(px(8), 0), pady=(px(8), 0))
        self.lbl_ajuda = ttk.Label(g, style="Suave.TLabel")
        self._quebrar_linha(self.lbl_ajuda).grid(row=2, column=0, columnspan=4, sticky="ew", pady=(px(8), 0))
        self.lbl_teste = ttk.Label(g, textvariable=self.var_teste, style="Suave.TLabel")
        self._quebrar_linha(self.lbl_teste).grid(row=3, column=0, columnspan=4, sticky="ew", pady=(px(4), 0))
        self.lbl_teste.grid_remove()
        self.var_teste.trace_add("write", lambda *_: (self.lbl_teste.grid() if self.var_teste.get() else self.lbl_teste.grid_remove()))

    def _montar_musica(self, c):
        px = self.v.px
        self._cabeca(c, "Música", self.var_musica_ativa, self._salvar_preferencias)
        r = self._linha(c, acima=8)
        self.lbl_capa = ttk.Label(r)
        self.lbl_capa.pack(side="left", padx=(0, px(16)))
        col = ttk.Frame(r, style="Dentro.TFrame")
        col.pack(side="left", fill="x", expand=True)
        self.lbl_faixa = ttk.Label(col, style="Faixa.TLabel")
        self.lbl_faixa.pack(anchor="w")
        self.lbl_artista = ttk.Label(col, style="Suave.TLabel")
        self.lbl_artista.pack(anchor="w")
        self.area_tempo = ttk.Frame(col, style="Dentro.TFrame")
        self.lbl_barra = ttk.Label(self.area_tempo)
        self.lbl_barra.pack(side="left")
        self.lbl_tempo = ttk.Label(self.area_tempo, style="Suave.TLabel")
        self.lbl_tempo.pack(side="left", padx=(px(10), 0))

        r = self._linha(c, acima=12)
        trilho = ttk.Frame(r, style="Trilho.TFrame")
        trilho.pack(side="left")
        ultimo = len(config_comp.PACOTES_MUSICA) - 1
        for i, (pkg, _, _) in enumerate(config_comp.PACOTES_MUSICA):
            ttk.Radiobutton(trilho, text=NOMES_TELA[pkg], value=pkg, variable=self.var_pacote, command=self._trocar_pacote,
                            cursor="hand2").pack(side="left", padx=(px(3), px(3) if i == ultimo else 0), pady=px(3))
        fonte = ttk.Combobox(r, textvariable=self.var_preset, values=(PRESET_TODOS, PRESET_SPOTIFY, PRESET_CUSTOM),
                             state="readonly", width=26, font=self._f(13))
        fonte.pack(side="right")
        fonte.bind("<<ComboboxSelected>>", lambda _e: self._on_preset_mudou())

        self.row_custom = ttk.Frame(c, style="Dentro.TFrame")
        for rotulo, var in (("Só do app", self.var_app), ("Ignorar", self.var_ignorar)):
            ttk.Label(self.row_custom, text=rotulo, style="Suave.TLabel").pack(side="left", padx=(0, px(8)))
            self._campo(self.row_custom, var, 12).pack(side="left", fill="x", expand=True, padx=(0, px(12)))
        self._btn(self.row_custom, "Aplicar", self._salvar_preferencias).pack(side="left")

        self.lin_mostrar = self._linha(c, acima=10)
        ttk.Checkbutton(self.lin_mostrar, text="Ir para a tela de música quando começar a tocar", variable=self.var_mostrar,
                        command=self._salvar_preferencias, cursor="hand2").pack(side="left")
        self.lbl_musica = self._quebrar_linha(ttk.Label(c, textvariable=self.var_musica_status, style="Suave.TLabel"))
        if not motor.PIL_DISPONIVEL:
            self._quebrar_linha(ttk.Label(c, text=f"As capas precisam do Pillow: {sistema.DICA_PILLOW}.", style="Suave.TLabel",
                                          foreground=visual.AVISO)).pack(fill="x", pady=(px(8), 0))

    def _montar_ia(self, c):
        px = self.v.px
        self._cabeca(c, "Uso de IA", self.var_ia_ativa, self._salvar_preferencias)
        g = ttk.Frame(c, style="Dentro.TFrame")
        g.pack(fill="x", pady=(px(6), 0))
        for col in (3, 6):
            g.columnconfigure(col, weight=1)
        for col, texto in ((1, "5 horas"), (4, "Semana")):
            ttk.Label(g, text=texto, style="Suave.TLabel").grid(row=0, column=col, columnspan=3, sticky="w")
        self.linhas_ia = {}
        for i, (nome, rotulo, cor) in enumerate((("claude", "Claude", visual.CLAUDE), ("codex", "Codex", visual.CODEX),
                                                 ("antigravity", "Antigravity", visual.AGY)), 1):
            ttk.Label(g, text=rotulo, style="Forte.TLabel", foreground=cor).grid(row=i, column=0, sticky="w", padx=(0, px(18)), pady=px(1))
            partes = []
            for col in (1, 4):
                barra, pct, volta = ttk.Label(g), ttk.Label(g, style="Forte.TLabel"), ttk.Label(g, style="Suave.TLabel")
                barra.grid(row=i, column=col, sticky="w", padx=(0, px(8)))
                pct.grid(row=i, column=col + 1, sticky="w")
                volta.grid(row=i, column=col + 2, sticky="w", padx=(px(6), px(8)))
                partes.append((barra, pct, volta))
            self.linhas_ia[nome] = (cor, partes)
        self.lbl_ia = ttk.Label(c, textvariable=self.var_ia_msg, style="Suave.TLabel")
        self._quebrar_linha(self.lbl_ia).pack(fill="x", pady=(px(6), 0))
        ttk.Checkbutton(self._linha(c, acima=8), text="Estimar o Claude Desktop (lê as transcrições deste PC)",
                        variable=self.var_estimar, command=self._salvar_preferencias, cursor="hand2").pack(side="left")
        r = self._linha(c, acima=10)
        self._btn(r, "Configurar hooks", self._configurar_hooks_clicado).pack(side="left")
        self._btn(r, "Restaurar hooks", self._restaurar_hooks_clicado).pack(side="left", padx=(px(8), 0))
        self._btn(r, "Atualizar agora", self.motor.forcar_atualizacao).pack(side="right")

    def _alternar_relogio(self):
        self._relogio_aberto = not self.area_relogio.winfo_manager()
        self.atualizar_status()
        self._ajustar_tamanho()

    def _mostrar_area_relogio(self, chave_ok):
        """Aberta enquanto falta a chave; depois, só quando a pessoa pede."""
        aberta = self._relogio_aberto if self._relogio_aberto is not None else not chave_ok
        if aberta != bool(self.area_relogio.winfo_manager()):
            if aberta:
                self.area_relogio.pack(fill="x", pady=(self.v.px(4), 0))
            else:
                self.area_relogio.pack_forget()
        self.btn_relogio.configure(text="Fechar" if aberta else "Configurar")

    def _inferir_preset(self, app, ignorar):
        a = (app or "").strip().lower()
        i = (ignorar or "").strip()
        if not a and not i:
            return PRESET_TODOS
        if a == "spotify" and not i:
            return PRESET_SPOTIFY
        return PRESET_CUSTOM

    def _alternar_preset_ui(self):
        if self.var_preset.get() == PRESET_CUSTOM:
            self.row_custom.pack(fill="x", pady=(self.v.px(10), 0), before=self.lin_mostrar)
        else:
            self.row_custom.pack_forget()

    def _on_preset_mudou(self):
        p = self.var_preset.get()
        if p == PRESET_TODOS:
            self.var_app.set("")
            self.var_ignorar.set("")
        elif p == PRESET_SPOTIFY:
            self.var_app.set("spotify")
            self.var_ignorar.set("")
        self._alternar_preset_ui()
        self._ajustar_tamanho()
        self._salvar_preferencias()

    def _trocar_pacote(self):
        pkg = self.var_pacote.get()
        self.cfg["musica_pacote"] = pkg
        self.cfg["musica_estilo"] = config_comp.ESTILO_POR_PACOTE.get(pkg, "vidro")
        self._salvar_preferencias()

    def _salvar_preferencias(self):
        if self._sincronizando_ui:
            return
        try:
            ip = config_comp.destino_seguro(self.var_ip.get())
        except ValueError:
            ip = self.cfg["relogio"]
        pkg = self.var_pacote.get()
        nova = {
            "relogio": ip,
            "musica_ativa": bool(self.var_musica_ativa.get()),
            "musica_pacote": pkg,
            "musica_estilo": config_comp.ESTILO_POR_PACOTE.get(pkg, "vidro"),
            "musica_app": self.var_app.get().strip(),
            "musica_ignorar": self.var_ignorar.get().strip(),
            "musica_mostrar_agora": bool(self.var_mostrar.get()),
            "musica_intervalo": self.cfg.get("musica_intervalo", 1.0),
            "ia_ativa": bool(self.var_ia_ativa.get()),
            "ia_intervalo": self.cfg.get("ia_intervalo", 60),
            "ia_estimar_claude": bool(self.var_estimar.get()),
            "iniciar_minimizado": bool(self.var_startup.get()),
        }
        self.cfg = config_comp.salvar_config(nova, self.pasta)
        self.motor.atualizar_config(self.cfg)
        self.atualizar_status()

    def _salvar_ip_clicado(self):
        try:
            ip = config_comp.destino_seguro(self.var_ip.get())
        except ValueError as err:
            self.lbl_teste.configure(foreground=ERR)
            self.var_teste.set(str(err))
            return
        self.var_ip.set(ip)
        self.cfg["relogio"] = ip
        self._salvar_preferencias()
        self.lbl_teste.configure(foreground=GREEN)
        self.var_teste.set(f"Endereço salvo: {ip}")

    def _guardar_testado(self, endereco):
        """Testar que deu certo também salva: senão o endereço antigo continuaria valendo sem a pessoa perceber."""
        self.var_ip.set(endereco)
        if endereco != self.cfg["relogio"]:
            self._salvar_preferencias()
            self.var_teste.set(f"{self.var_teste.get()} Endereço salvo: {endereco}")

    def _com_o_cofre(self, fazer, sucesso):
        """Fora do Windows o cofre pode pedir desbloqueio e demorar: roda numa thread, para a janela não travar."""
        self._relogio_aberto = True  # o resultado aparece ali

        def _fim(err):
            if self._fechado:
                return
            if err:
                self.lbl_teste.configure(foreground=ERR)
                self.var_teste.set(str(err))
            else:
                sucesso()

        def _tentar():
            try:
                fazer()
            except Exception as err:
                return err
            return None

        if sistema.WINDOWS:
            _fim(_tentar())
            return
        self.lbl_teste.configure(foreground=MUTED)
        self.var_teste.set(f"Falando com o {sistema.COFRE}...")

        def _worker():
            err = _tentar()
            try:
                self.root.after(0, lambda: _fim(err))
            except (tk.TclError, RuntimeError):
                pass  # a janela fechou no meio

        threading.Thread(target=_worker, daemon=True).start()

    def _salvar_chave_clicado(self):
        bruto = self.var_chave.get().strip()
        if not bruto:
            self.lbl_teste.configure(foreground=WARN)
            self.var_teste.set("Cole a chave de escrita (32 caracteres) no campo antes de salvar.")
            return

        def _sucesso():
            self.var_chave.set("")
            self._relogio_aberto = None  # configurado: a área se recolhe
            self._salvar_preferencias()
            self.motor.forcar_atualizacao()
            self.lbl_teste.configure(foreground=GREEN)
            self.var_teste.set(f"Chave salva com segurança no {sistema.COFRE}.")

        self._com_o_cofre(lambda: credenciais.guardar_chave(bruto), _sucesso)

    def _apagar_chave_clicado(self):
        def _apagar():
            credenciais.apagar_chave(credenciais.ALVO_PADRAO)
            credenciais.apagar_chave(credenciais.ALVO_LEGADO)

        def _sucesso():
            self.motor.forcar_atualizacao()
            self.lbl_teste.configure(foreground=MUTED)
            self.var_teste.set(f"Chave removida do {sistema.COFRE}.")

        self._com_o_cofre(_apagar, _sucesso)

    def _atualizar_relogio(self, snap):
        # vem do motor: esta função roda a cada segundo, e no Mac e no Linux ler o cofre poderia travar a janela
        if snap["chave_origem"] == "env":
            chave, cor = "chave da SMALLTV_CHAVE", visual.SUAVE
        elif snap["chave_ok"]:
            chave, cor = f"chave salva no {sistema.NOME}", visual.SUAVE
        elif snap["chave_origem"] == "erro":
            chave, cor = "não consegui ler a chave", visual.ERRO
        else:
            chave, cor = "sem chave", visual.AVISO
        texto = f"{snap['relogio']}, {chave}"
        self.lbl_endereco.configure(text=self._cortar(texto, self._f(12), self.v.px(LARGURA) - self.v.px(330)), foreground=cor)
        self.lbl_ajuda.configure(text=(
            f"O {sistema.COFRE} não respondeu. Desbloqueie e clique em Atualizar agora." if snap["chave_origem"] == "erro"
            else "Crie a chave no painel do relógio: Miniapps, Home Assistant, Criar chave."))
        self._mostrar_area_relogio(snap["chave_ok"])
        mudo = snap["chave_ok"] and any(snap[p]["ativa"] and "sem resposta do rel" in snap[p]["erro"] for p in ("musica", "ia"))
        if mudo:
            self.lbl_sem_resposta.configure(text=config_comp.dica_sem_resposta(snap["relogio"]))
        self._mostrar(self.lbl_sem_resposta, mudo, fill="x", pady=(self.v.px(8), 0))

    def _testar_clicado(self):
        ip = self.var_ip.get().strip()
        chave_dig = self.var_chave.get().strip()
        self.lbl_teste.configure(foreground=MUTED)
        self._relogio_aberto = True
        self.var_teste.set("Testando conexão com o relógio...")

        def _worker():
            res = motor.testar_conexao(ip, chave_dig or credenciais.ler_chave()[0])
            def _aplicar():
                if not self._fechado:
                    self.lbl_teste.configure(foreground=GREEN if res.get("chave_ok") else (WARN if res.get("ok") else ERR))
                    self.var_teste.set((res.get("mensagem") or "")
                                       + (" Falta salvar a chave." if chave_dig and res.get("chave_ok") else ""))
                    # só salva o que se mostrou um relógio: a chave foi aceita ou ele disse a versão
                    if (res.get("chave_ok") or res.get("versao")) and self.var_ip.get().strip() == ip:
                        self._guardar_testado(config_comp.destino_seguro(ip))
            try:
                self.root.after(0, _aplicar)
            except tk.TclError:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _configurar_hooks_clicado(self):
        try:
            est = motor.estado_hooks_ia()
        except Exception as err:
            messagebox.showerror("Hooks de IA", f"Não foi possível ler as configurações:\n{err}", parent=self.root)
            return
        linhas = []
        alheio = False
        for nome, rot in (("claude", "Claude CLI"), ("antigravity", "Antigravity CLI")):
            e = est[nome]
            if e["ilegivel"]:
                messagebox.showerror("Hooks de IA", f"Não consegui ler {e['arquivo']}. Nada foi alterado.", parent=self.root)
                return
            atual = e["atual"] or "(nenhum)"
            linhas.append(f"{rot}: {e['arquivo']}\n  statusLine atual: {atual}")
            alheio = alheio or e["alheio"]
        aviso = (
            "\n\nATENÇÃO: já existe um statusLine que não é do SmallTV. Ele será substituído; "
            "o arquivo original fica guardado (.bak-tokensmall) e o botão Restaurar traz o statusLine de volta."
            if alheio else
            "\n\nUma cópia de cada arquivo fica guardada (.bak-tokensmall); o botão Restaurar usa essa cópia para desfazer o statusLine."
        )
        if not messagebox.askyesno(
            "Configurar hooks de IA",
            "O SmallTV vai pôr o próprio statusLine nestes arquivos:\n\n" + "\n\n".join(linhas) + aviso + "\n\nContinuar?",
            icon="warning" if alheio else "question",
            parent=self.root,
        ):
            return
        try:
            res = motor.configurar_hooks_ia(substituir_alheio=alheio)
        except Exception as err:
            messagebox.showerror("Hooks de IA", f"Não foi possível configurar os hooks:\n{err}", parent=self.root)
            return
        self._ia_msg = "Hooks do Claude e do Antigravity configurados (cópia de segurança em .bak-tokensmall)."
        self.atualizar_status()
        self.motor.forcar_atualizacao()
        messagebox.showinfo(
            "Hooks configurados",
            f"statusLine atualizado em:\n- {res['claude']}\n- {res['antigravity']}",
            parent=self.root,
        )

    def _restaurar_hooks_clicado(self):
        if not messagebox.askyesno(
            "Restaurar hooks de IA",
            "Voltar o statusLine do Claude CLI e do Antigravity CLI ao que era antes do SmallTV? "
            "As outras configurações ficam como estão.",
            parent=self.root,
        ):
            return
        try:
            feitos = motor.restaurar_hooks_ia()
        except Exception as err:
            messagebox.showerror("Hooks de IA", f"Não foi possível restaurar:\n{err}", parent=self.root)
            return
        self._ia_msg = "Hooks restaurados." if feitos else "Nada para restaurar."
        self.atualizar_status()

    def _alternar_startup(self):
        if os.name != "nt":
            return
        try:
            if self.var_startup.get():
                ico = os.path.join(self.pasta or config_comp.pasta_dados(), "smalltv.ico")
                bandeja.salvar_ico(ico, "OK_MUSICA")
                credenciais.ativar_inicializacao(self.script_entrada, icone=ico)
            else:
                credenciais.desativar_inicializacao()
            self._salvar_preferencias()
        except Exception as err:
            self.var_startup.set(credenciais.inicializacao_ativa())
            messagebox.showerror("Inicialização", f"Não foi possível ajustar a inicialização:\n{err}", parent=self.root)

    def _abrir_painel(self):
        try:
            ip = config_comp.destino_seguro(self.var_ip.get())
        except ValueError:
            ip = self.cfg.get("relogio", "smalltv.local")
        webbrowser.open(f"http://{ip}/")

    def sincronizar_da_config(self, cfg):
        """Reflete alteracoes vindas da bandeja nos controles sem loop de eventos."""
        self._sincronizando_ui = True
        try:
            self.cfg = dict(cfg)
            self.var_musica_ativa.set(bool(cfg.get("musica_ativa", True)))
            self.var_pacote.set(cfg.get("musica_pacote", "musica-vidro"))
            self.var_ia_ativa.set(bool(cfg.get("ia_ativa", True)))
            self.var_estimar.set(bool(cfg.get("ia_estimar_claude", False)))
        finally:
            self._sincronizando_ui = False

    def _cortar(self, texto, fonte, larg):
        """Uma linha só, com reticências quando não cabe."""
        f = tkfont.Font(root=self.root, font=fonte)
        if f.measure(texto) <= larg:
            return texto
        while texto and f.measure(texto + "…") > larg:
            texto = texto[:-1]
        return texto.rstrip() + "…"

    def atualizar_status(self):
        snap = self.motor.estado_snapshot()
        icone = snap.get("icone_estado")
        cor = {"CONFIG": visual.AVISO, "ERRO": visual.ERRO, "PAUSADO": visual.SUAVE}.get(icone, visual.VERDE)
        if icone == "CONFIG":
            resumo = "Falta a chave do relógio"
        elif icone == "PAUSADO":
            resumo = "Tudo desligado"
        elif any(snap[p]["ativa"] and snap[p]["erro"] for p in ("musica", "ia")):
            resumo, cor = f"Problema ao enviar para {snap['relogio']}", visual.ERRO
        else:
            resumo = f"Enviando para {snap['relogio']}"
        self.var_resumo_topo.set("  " + resumo)
        self.lbl_estado.configure(image=self.v.ponto(cor))
        self._atualizar_relogio(snap)
        self._atualizar_musica(snap)
        self._atualizar_ia(snap)

    def _atualizar_musica(self, snap):
        mus, px = snap["musica"], self.v.px
        tocando = mus["estado"] == "PLAY"
        titulo, artista, erro = "", "", ""
        if not mus["ativa"]:
            titulo, artista = "Música desligada", "Ligue para o relógio mostrar o que está tocando."
        else:
            erro = mus["erro"] if snap["chave_ok"] else ""
            if mus["estado"] in ("PLAY", "PAUSE") and mus["titulo"]:
                titulo, artista = mus["titulo"], mus["artista"]
            else:
                onde = "no Spotify ou no app Música" if sistema.MAC else "no Spotify ou em outro player"
                titulo, artista = "Nada tocando", f"Dê o play {onde}."
        toca = bool(mus["ativa"] and mus["estado"] in ("PLAY", "PAUSE") and mus["titulo"])
        larg = px(LARGURA) - px(200)
        self.lbl_faixa.configure(text=self._cortar(titulo, self._f(17, "bold"), larg),
                                 foreground=visual.TEXTO if tocando and toca else visual.SUAVE)
        self.lbl_artista.configure(text=self._cortar(artista or " ", self._f(12), larg))
        self._por_imagem(self.lbl_capa, self.v.telinha(92, mus.get("capa") if toca else None, bandeja.tomate_rgba(), apagada=not tocando))
        dur = mus.get("dur") or 0
        if toca and dur:
            pos = min(dur, mus["pos"] + (max(0, time.time() - mus["lido_em"]) if tocando else 0))
            self._por_imagem(self.lbl_barra, self.v.barra(210, 5, pos / dur, visual.VERDE if tocando else visual.SUAVE))
            relogio = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"  # noqa: E731
            self.lbl_tempo.configure(text=f"{relogio(pos)} / {relogio(dur)}" + ("" if tocando else ", pausada"))
        self._mostrar(self.area_tempo, toca and dur, anchor="w", pady=(px(10), 0))
        self.var_musica_status.set(erro)
        self.lbl_musica.configure(foreground=visual.ERRO)
        self._mostrar(self.lbl_musica, erro, fill="x", pady=(px(8), 0))

    def _atualizar_ia(self, snap):
        ia = snap["ia"]
        for nome, (cor, partes) in self.linhas_ia.items():
            janelas = ia["janelas"].get(nome) if ia["ativa"] else None
            for i, (barra, pct, volta) in enumerate(partes):
                valor, reinicia = (janelas or {}).get(("5", "7")[i], (None, ""))
                if valor is None and i and janelas:
                    self._por_imagem(barra, "")  # o Antigravity só informa a janela de 5 h
                else:
                    self._por_imagem(barra, self.v.barra(92, 6, (valor or 0) / 100, cor))
                pct.configure(text="" if valor is None else f"{valor}%")
                texto = (f"volta em {reinicia}" if reinicia else "") if valor is not None else (
                    "" if i or not ia["ativa"] else "sem dados")
                if nome == "claude" and not i and valor is not None and ia.get("claude_estimado"):
                    texto = f"estimado, {reinicia}" if reinicia else "estimado"
                volta.configure(text=texto)
        erro = ia["erro"] if ia["ativa"] and snap["chave_ok"] else ""
        falta_claude = ia["ativa"] and not ia["janelas"].get("claude") and self._ia_msg == IA_PADRAO
        self.var_ia_msg.set(erro or ("Sem dados do Claude? Clique em Configurar hooks e use o Claude Code uma vez."
                                     if falta_claude else self._ia_msg))
        self.lbl_ia.configure(foreground=visual.ERRO if erro else visual.SUAVE)

    @staticmethod
    def _por_imagem(rotulo, img):
        rotulo.configure(image=img)
        rotulo.imagem = img  # a referência segura a imagem em uso quando o Visual descarta as antigas

    @staticmethod
    def _mostrar(w, sim, **pack):
        if bool(sim) != bool(w.winfo_manager()):
            w.pack(**pack) if sim else w.pack_forget()

    def _tick(self):
        if self._fechado:
            return
        self.atualizar_status()
        self._ajustar_tamanho()
        if self.bandeja:
            self.bandeja.atualizar()
        self._proximo = self.root.after(1000, self._tick)

    def mostrar(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.atualizar_status()

    def esconder(self):
        if sistema.WINDOWS:
            self.root.withdraw()
        else:
            self.root.iconify()  # sem ícone na bandeja, uma janela escondida não teria como voltar

    def sair(self):
        if self._fechado:
            return
        self._fechado = True
        if self.ao_sair:
            self.ao_sair()
        try:
            self.root.after_cancel(self._proximo)
            self.root.quit()
            self.root.destroy()
        except tk.TclError:
            pass

    def executar(self):
        self.root.mainloop()
