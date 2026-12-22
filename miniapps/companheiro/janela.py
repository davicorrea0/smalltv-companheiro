"""Interface grafica limpa (Tkinter dark-mode) do SmallTV Companheiro."""
import os
import threading
import tkinter as tk
from tkinter import font as tkfont, messagebox, ttk
import webbrowser

try:
    from . import bandeja, config_comp, credenciais, motor, sistema
except ImportError:
    import bandeja
    import config_comp
    import credenciais
    import motor
    import sistema

BG = "#111217"
CARD = "#1A1C24"
BORDER = "#2B2F3D"
INPUT_BG = "#12141B"
BTN_BG = "#262B38"
BTN_HOVER = "#323849"
TEXT = "#F2EFE6"
MUTED = "#9A9EAD"
GREEN = "#1DB954"
WARN = "#F2B94B"
ERR = "#F06A6A"
CLAUDE = "#D97757"
CODEX = "#979CFF"
AGY = "#5486EA"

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

        self.root = tk.Tk()
        self.root.title("SmallTV Companheiro " + config_comp.VERSAO)
        self.root.configure(bg=BG)
        self.root.geometry("560x640")
        self.root.minsize(520, 600)
        self._familia = self._escolher_familia()
        if not sistema.WINDOWS:
            for classe, cor in (("Button", BORDER), ("Checkbutton", CARD), ("Radiobutton", CARD)):
                self.root.option_add(f"*{classe}.highlightBackground", cor)  # o contorno padrão é branco
        self._aplicar_icone_janela()
        self._configurar_estilos()

        self.var_ip = tk.StringVar(value=self.cfg["relogio"])
        self.var_chave = tk.StringVar(value="")
        self.var_chave_badge = tk.StringVar(value="")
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
        self.var_claude = tk.StringVar(value="--")
        self.var_codex = tk.StringVar(value="--")
        self.var_agy = tk.StringVar(value="--")
        self.var_ia_msg = tk.StringVar(value="Claude Desktop atualiza em saltos (sem reset); no terminal é em tempo real.")

        self.var_startup = tk.BooleanVar(value=credenciais.inicializacao_ativa() if os.name == "nt" else False)

        self._minimo = None
        self._montar_ui()
        self._atualizar_badge_chave()
        self._alternar_preset_ui()
        self._ajustar_tamanho(inicial=True)
        self.root.protocol("WM_DELETE_WINDOW", self.esconder)

        if minimizado:
            self.esconder()
        self.atualizar_status()
        self.root.after(1000, self._tick)

    def _escolher_familia(self):
        if sistema.WINDOWS:
            return "Segoe UI"
        if sistema.MAC:
            return "Helvetica Neue"
        tem = set(tkfont.families(self.root))
        return next((f for f in ("Ubuntu", "Noto Sans", "Cantarell", "DejaVu Sans") if f in tem), "Helvetica")

    def _f(self, tamanho, *estilo):
        # no Mac um ponto é um pixel: o mesmo número sai menor que no Windows
        return (self._familia, tamanho + 3 if sistema.MAC else tamanho, *estilo)

    def _ajustar_tamanho(self, inicial=False):
        """A fonte, a escala da tela e as mensagens variam: a janela cresce até caber tudo, e nunca passa da tela."""
        self.root.update_idletasks()
        larg = max(560, self.root.winfo_reqwidth())
        alt = min(self.root.winfo_reqheight(), self.root.winfo_screenheight() - 80)
        if (larg, alt) == self._minimo:
            return
        self._minimo = (larg, alt)
        self.root.minsize(larg, alt)
        atual = (self.root.winfo_width(), self.root.winfo_height())
        if inicial or larg > atual[0] or alt > atual[1]:
            if not inicial:
                larg, alt = max(larg, atual[0]), max(alt, atual[1])
            self.root.geometry(f"{larg}x{alt}")

    def _quebrar_linha(self, rotulo):
        """Mensagem longa ocupa mais linhas em vez de sair cortada."""
        rotulo.configure(wraplength=500, justify="left")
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
            img = tk.PhotoImage(master=self.root, width=64, height=64)
            for y, linha in enumerate(bandeja.pixels_tomate_rgba("OK_MUSICA")):
                for x, (r, g, b, a) in enumerate(linha):
                    if a:
                        img.put(f"#{r:02x}{g:02x}{b:02x}", to=(x * 4, y * 4, x * 4 + 4, y * 4 + 4))
            self._icone = img  # sem esta referência o Tk perde a imagem
            self.root.iconphoto(True, img)
        except tk.TclError:
            pass

    def _configurar_estilos(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("TCombobox", fieldbackground=INPUT_BG, background=BTN_BG, foreground=TEXT, arrowcolor=TEXT)
        # no estado readonly o tema clam troca o fundo por um claro, e o texto claro some
        st.map("TCombobox", fieldbackground=[("readonly", INPUT_BG)], foreground=[("readonly", TEXT)],
               selectbackground=[("readonly", INPUT_BG)], selectforeground=[("readonly", TEXT)])

    def _card(self, parent, titulo, cor_titulo=TEXT):
        wrap = tk.Frame(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        wrap.pack(fill="x", padx=14, pady=6)
        inner = tk.Frame(wrap, bg=CARD)
        inner.pack(fill="x", padx=12, pady=10)
        tk.Label(inner, text=titulo, bg=CARD, fg=cor_titulo, font=self._f(10, "bold")).pack(anchor="w", pady=(0, 6))
        return inner

    def _btn_mac(self, parent, text, cmd, bg, fg):
        """O tk.Button do Mac ignora a cor de fundo, e o texto claro some: aqui o botão é um rótulo clicável."""
        b = tk.Label(parent, text=text, bg=bg, fg=fg, padx=10, pady=5, cursor="hand2", takefocus=1,
                     font=self._f(9, "bold" if bg == GREEN else "normal"),
                     highlightthickness=1, highlightbackground=bg, highlightcolor=TEXT)
        dentro = [False]

        def _entrar(_e):
            dentro[0] = True
            if bg != GREEN:
                b.configure(bg=BTN_HOVER)

        def _sair(_e):
            dentro[0] = False
            b.configure(bg=bg)

        b.bind("<Enter>", _entrar)
        b.bind("<Leave>", _sair)
        b.bind("<ButtonRelease-1>", lambda _e: cmd() if dentro[0] else None)
        for tecla in ("<Return>", "<space>"):
            b.bind(tecla, lambda _e: cmd())
        return b

    def _btn(self, parent, text, cmd, bg=BTN_BG, fg=TEXT):
        if sistema.MAC:
            return self._btn_mac(parent, text, cmd, bg, fg)
        return tk.Button(
            parent, text=text, command=cmd, bg=bg, fg=fg,
            activebackground=BTN_HOVER, activeforeground=TEXT,
            relief="flat", bd=0, padx=10, pady=5, cursor="hand2",
            font=("Segoe UI", 9, "bold" if bg == GREEN else "normal"),
        )

    def _entry(self, parent, var, width=22, show=""):
        return tk.Entry(
            parent, textvariable=var, width=width, show=show,
            bg=INPUT_BG, fg=TEXT, insertbackground=TEXT,
            relief="flat", highlightbackground=BORDER, highlightthickness=1,
            font=("Consolas", 9) if sistema.WINDOWS else "TkFixedFont",
        )

    def _montar_ui(self):
        # Cabecalho
        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", padx=14, pady=(12, 4))
        left = tk.Frame(top, bg=BG)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="SmallTV Companheiro", bg=BG, fg=TEXT, font=self._f(14, "bold")).pack(anchor="w")
        tk.Label(left, textvariable=self.var_resumo_topo, bg=BG, fg=MUTED, font=self._f(9)).pack(anchor="w")
        self._btn(top, "Abrir painel do relógio", self._abrir_painel).pack(side="right", pady=2)

        # Card 1: Relogio e chave
        c1 = self._card(self.root, "Relógio e chave de escrita")
        r1 = tk.Frame(c1, bg=CARD)
        r1.pack(fill="x", pady=2)
        tk.Label(r1, text="IP ou .local:", bg=CARD, fg=MUTED, width=13, anchor="w", font=self._f(9)).pack(side="left")
        self._entry(r1, self.var_ip, width=22).pack(side="left", ipady=3)
        self._btn(r1, "Salvar IP", self._salvar_ip_clicado).pack(side="left", padx=(6, 0))
        self._btn(r1, "Testar conexão", self._testar_clicado).pack(side="left", padx=(6, 0))

        r2 = tk.Frame(c1, bg=CARD)
        r2.pack(fill="x", pady=(6, 2))
        tk.Label(r2, text="Chave (32 hex):", bg=CARD, fg=MUTED, width=13, anchor="w", font=self._f(9)).pack(side="left")
        self._entry(r2, self.var_chave, width=22, show="•").pack(side="left", ipady=3)
        self._btn(r2, "Salvar chave", self._salvar_chave_clicado, bg=GREEN, fg="#0B0F0D").pack(side="left", padx=(6, 0))
        self._btn(r2, "Apagar", self._apagar_chave_clicado).pack(side="left", padx=(6, 0))

        r3 = tk.Frame(c1, bg=CARD)
        r3.pack(fill="x", pady=(4, 0))
        self.lbl_chave = tk.Label(r3, textvariable=self.var_chave_badge, bg=CARD, fg=WARN, font=self._f(8, "bold"))
        self.lbl_chave.pack(side="left")
        tk.Label(r3, text=" · No painel: Miniapps -> Home Assistant -> Criar chave", bg=CARD, fg=MUTED, font=self._f(8)).pack(side="left")

        self.lbl_teste = tk.Label(c1, textvariable=self.var_teste, bg=CARD, fg=MUTED, font=self._f(8), anchor="w")
        self._quebrar_linha(self.lbl_teste).pack(fill="x", pady=(4, 0))

        # Card 2: Musica
        c2 = self._card(self.root, "Música (Spotify e app Música)" if sistema.MAC else f"Música (Spotify e players do {sistema.NOME})", cor_titulo=GREEN)
        r_m1 = tk.Frame(c2, bg=CARD)
        r_m1.pack(fill="x", pady=(0, 6))
        tk.Checkbutton(
            r_m1, text="Ativar sincronização de música", variable=self.var_musica_ativa,
            command=self._salvar_preferencias, bg=CARD, fg=TEXT, selectcolor=INPUT_BG,
            activebackground=CARD, activeforeground=TEXT, font=self._f(9, "bold"),
        ).pack(side="left")
        tk.Checkbutton(
            r_m1, text="Mostrar no relógio ao trocar", variable=self.var_mostrar,
            command=self._salvar_preferencias, bg=CARD, fg=MUTED, selectcolor=INPUT_BG,
            activebackground=CARD, activeforeground=TEXT, font=self._f(8),
        ).pack(side="right")

        tk.Label(c2, text="Modelo de tela no relógio:", bg=CARD, fg=MUTED, font=self._f(8)).pack(anchor="w")
        r_pkg = tk.Frame(c2, bg=CARD)
        r_pkg.pack(fill="x", pady=(2, 6))
        for pkg_id, rotulo, _ in config_comp.PACOTES_MUSICA:
            tk.Radiobutton(
                r_pkg, text=rotulo.split(" (")[0], value=pkg_id, variable=self.var_pacote,
                command=self._trocar_pacote, bg=CARD, fg=TEXT, selectcolor=INPUT_BG,
                activebackground=CARD, activeforeground=TEXT, font=self._f(9),
            ).pack(side="left", padx=(0, 10))

        r_fil = tk.Frame(c2, bg=CARD)
        r_fil.pack(fill="x", pady=2)
        tk.Label(r_fil, text="Fonte:", bg=CARD, fg=MUTED, width=6, anchor="w", font=self._f(9)).pack(side="left")
        combo = ttk.Combobox(
            r_fil, textvariable=self.var_preset, values=(PRESET_TODOS, PRESET_SPOTIFY, PRESET_CUSTOM),
            state="readonly", width=26,
        )
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda _e: self._on_preset_mudou())

        self.row_custom = tk.Frame(c2, bg=CARD)
        tk.Label(self.row_custom, text="App:", bg=CARD, fg=MUTED, font=self._f(8)).pack(side="left")
        self._entry(self.row_custom, self.var_app, width=14).pack(side="left", padx=(4, 8), ipady=2)
        tk.Label(self.row_custom, text="Ignorar:", bg=CARD, fg=MUTED, font=self._f(8)).pack(side="left")
        self._entry(self.row_custom, self.var_ignorar, width=14).pack(side="left", padx=(4, 6), ipady=2)
        self._btn(self.row_custom, "Aplicar", self._salvar_preferencias).pack(side="left")

        self.lbl_musica = tk.Label(c2, textvariable=self.var_musica_status, bg=CARD, fg=TEXT, font=self._f(9), anchor="w")
        self._quebrar_linha(self.lbl_musica).pack(fill="x", pady=(6, 0))
        if not motor.PIL_DISPONIVEL:
            self._quebrar_linha(tk.Label(
                c2, text=f"Aviso: Pillow ausente, capa desativada ({sistema.DICA_PILLOW}).",
                bg=CARD, fg=WARN, font=self._f(8), anchor="w",
            )).pack(fill="x", pady=(2, 0))

        if not self.motor.tem_musica:
            c2.master.pack_forget()

        # Card 3: IAs
        c3 = self._card(self.root, "Uso de IA (Codex · Antigravity · Claude)", cor_titulo=CODEX)
        r_i1 = tk.Frame(c3, bg=CARD)
        r_i1.pack(fill="x", pady=(0, 6))
        tk.Checkbutton(
            r_i1, text="Ativar envio do uso de IA", variable=self.var_ia_ativa,
            command=self._salvar_preferencias, bg=CARD, fg=TEXT, selectcolor=INPUT_BG,
            activebackground=CARD, activeforeground=TEXT, font=self._f(9, "bold"),
        ).pack(side="left")
        self._btn(r_i1, "Atualizar agora", self.motor.forcar_atualizacao).pack(side="right")
        self._btn(r_i1, "Restaurar hooks", self._restaurar_hooks_clicado).pack(side="right", padx=(0, 6))
        self._btn(r_i1, "Configurar hooks", self._configurar_hooks_clicado).pack(side="right", padx=(0, 6))

        badges = tk.Frame(c3, bg=CARD)
        badges.pack(fill="x", pady=(2, 6))
        for nome, cor, var in (("CLAUDE", CLAUDE, self.var_claude), ("CODEX", CODEX, self.var_codex), ("ANTIGRAVITY", AGY, self.var_agy)):
            box = tk.Frame(badges, bg=INPUT_BG, highlightbackground=BORDER, highlightthickness=1)
            box.pack(side="left", fill="x", expand=True, padx=3)
            tk.Label(box, text=nome, bg=INPUT_BG, fg=cor, font=self._f(8, "bold")).pack(anchor="w", padx=8, pady=(4, 0))
            tk.Label(box, textvariable=var, bg=INPUT_BG, fg=TEXT, font=self._f(9, "bold")).pack(anchor="w", padx=8, pady=(0, 5))

        self._quebrar_linha(tk.Label(c3, textvariable=self.var_ia_msg, bg=CARD, fg=MUTED, font=self._f(8), anchor="w")).pack(fill="x")

        # Rodape
        foot = tk.Frame(self.root, bg=BG)
        # primeiro na fila do espaço: numa tela baixa, quem encolhe são os cartões, e o Sair continua à vista
        foot.pack(side="bottom", fill="x", padx=14, pady=(6, 12), before=self.root.winfo_children()[0])
        if os.name == "nt":
            tk.Checkbutton(
                foot, text="Iniciar junto com o Windows", variable=self.var_startup,
                command=self._alternar_startup, bg=BG, fg=TEXT, selectcolor=INPUT_BG,
                activebackground=BG, activeforeground=TEXT, font=self._f(9),
            ).pack(side="left")
        self._btn(foot, "Sair", self.sair).pack(side="right")
        self._btn(foot, "Minimizar p/ bandeja" if sistema.WINDOWS else "Minimizar", self.esconder).pack(side="right", padx=(0, 8))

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
            self.row_custom.pack(fill="x", pady=(4, 2))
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
            "iniciar_minimizado": bool(self.var_startup.get()),
        }
        self.cfg = config_comp.salvar_config(nova, self.pasta)
        self.motor.atualizar_config(self.cfg)
        self.atualizar_status()

    def _salvar_ip_clicado(self):
        try:
            ip = config_comp.destino_seguro(self.var_ip.get())
        except ValueError as err:
            self.lbl_teste.configure(fg=ERR)
            self.var_teste.set(str(err))
            return
        self.var_ip.set(ip)
        self.cfg["relogio"] = ip
        self._salvar_preferencias()
        self.lbl_teste.configure(fg=GREEN)
        self.var_teste.set(f"Endereço salvo: {ip}")

    def _com_o_cofre(self, fazer, sucesso):
        """Fora do Windows o cofre pode pedir desbloqueio e demorar: roda numa thread, para a janela não travar."""
        def _fim(err):
            if self._fechado:
                return
            if err:
                self.lbl_teste.configure(fg=ERR)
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
        self.lbl_teste.configure(fg=MUTED)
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
            self.lbl_teste.configure(fg=WARN)
            self.var_teste.set("Cole a chave de escrita (32 caracteres) no campo antes de salvar.")
            return

        def _sucesso():
            self.var_chave.set("")
            self._salvar_preferencias()
            self.motor.forcar_atualizacao()
            self.lbl_teste.configure(fg=GREEN)
            self.var_teste.set(f"Chave salva com segurança no {sistema.COFRE}.")

        self._com_o_cofre(lambda: credenciais.guardar_chave(bruto), _sucesso)

    def _apagar_chave_clicado(self):
        def _apagar():
            credenciais.apagar_chave(credenciais.ALVO_PADRAO)
            credenciais.apagar_chave(credenciais.ALVO_LEGADO)

        def _sucesso():
            self.motor.forcar_atualizacao()
            self.lbl_teste.configure(fg=MUTED)
            self.var_teste.set(f"Chave removida do {sistema.COFRE}.")

        self._com_o_cofre(_apagar, _sucesso)

    def _atualizar_badge_chave(self):
        # vem do motor: esta função roda a cada segundo, e no Mac e no Linux ler o cofre poderia travar a janela
        st = self.motor.estado_snapshot()
        if st["chave_origem"] == "env":
            self.lbl_chave.configure(fg=GREEN)
            self.var_chave_badge.set("Chave ativa via SMALLTV_CHAVE")
        elif st["chave_ok"]:
            self.lbl_chave.configure(fg=GREEN)
            self.var_chave_badge.set(f"Chave salva no {sistema.NOME}")
        elif st["chave_origem"] == "erro":
            self.lbl_chave.configure(fg=ERR)
            self.var_chave_badge.set(f"Não consegui ler o {sistema.COFRE}")
        else:
            self.lbl_chave.configure(fg=WARN)
            self.var_chave_badge.set("Chave não configurada")

    def _testar_clicado(self):
        ip = self.var_ip.get().strip()
        chave_dig = self.var_chave.get().strip()
        self.lbl_teste.configure(fg=MUTED)
        self.var_teste.set("Testando conexão com o relógio...")

        def _worker():
            res = motor.testar_conexao(ip, chave_dig or credenciais.ler_chave()[0])
            def _aplicar():
                if not self._fechado:
                    self.lbl_teste.configure(fg=GREEN if res.get("chave_ok") else (WARN if res.get("ok") else ERR))
                    self.var_teste.set(res.get("mensagem") or "")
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
        self.var_ia_msg.set("Hooks de Claude CLI e Antigravity CLI configurados (backup .bak-tokensmall salvo).")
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
        self.var_ia_msg.set("Hooks restaurados." if feitos else "Nada para restaurar.")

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
        finally:
            self._sincronizando_ui = False

    def atualizar_status(self):
        snap = self.motor.estado_snapshot()
        self.var_resumo_topo.set(snap.get("resumo") or "")
        mus = snap.get("musica") or {}
        if not mus.get("ativa"):
            self.lbl_musica.configure(fg=MUTED)
            self.var_musica_status.set("Música pausada")
        elif mus.get("erro"):
            self.lbl_musica.configure(fg=ERR)
            self.var_musica_status.set(f"Erro: {mus['erro']}")
        elif mus.get("estado") in ("PLAY", "PAUSE") and mus.get("titulo"):
            self.lbl_musica.configure(fg=GREEN if mus["estado"] == "PLAY" else TEXT)
            rot = "Tocando" if mus["estado"] == "PLAY" else "Pausada"
            art = f" — {mus['artista']}" if mus.get("artista") else ""
            self.var_musica_status.set(f"{rot}: {mus['titulo']}{art}")
        else:
            self.lbl_musica.configure(fg=MUTED)
            self.var_musica_status.set(f"Aguardando player tocando no {sistema.NOME}...")

        ia = snap.get("ia") or {}
        self.var_claude.set(ia.get("claude", "--") if ia.get("ativa") else "Pausada")
        self.var_codex.set(ia.get("codex", "--") if ia.get("ativa") else "Pausada")
        self.var_agy.set(ia.get("antigravity", "--") if ia.get("ativa") else "Pausada")
        self._atualizar_badge_chave()

    def _tick(self):
        if self._fechado:
            return
        self.atualizar_status()
        self._ajustar_tamanho()
        if self.bandeja:
            self.bandeja.atualizar()
        self.root.after(1000, self._tick)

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
            self.root.quit()
            self.root.destroy()
        except tk.TclError:
            pass

    def executar(self):
        self.root.mainloop()
