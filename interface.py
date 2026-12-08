"""Interface gráfica – Análise GPE

Fluxo em três passos (abas à esquerda), com o preview dos dados sempre
visível à direita:
  1. Dados   – arquivos, separador/decimal e estrutura (cabeçalho / início dos dados)
  2. Colunas – Frequência, Z', -Z'', Tempo e Potencial
  3. Análise – área, pasta de saída e execução
"""
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from collections import Counter
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

import analise
import perfis
from perfis import Perfil

# ----------------------------------------------------------------------------
# Constantes

SEPARADORES = {
    "Automático": "auto",
    "Tabulação": "\t",
    "Vírgula ( , )": ",",
    "Ponto e vírgula ( ; )": ";",
    "Espaços": "ws",
}
DECIMAIS = {"Ponto (1.5)": ".", "Vírgula (1,5)": ","}
CODIFICACOES = ["auto", "utf-8", "latin-1", "cp1252", "utf-16"]
NENHUMA = "(nenhuma)"
PREVIEW_LINHAS = 150   # linhas do arquivo mostradas no preview
MAX_COLUNAS = 40       # colunas desenhadas no preview (mantém o redimensionamento leve)

# Paletas de cores (tema claro e escuro)
PALETAS = {
    "claro": dict(
        bg="#ffffff", campo="#ffffff", cinza="#f3f4f6", borda="#e5e7eb",
        texto="#1f2937", muted="#6b7280", azul="#2563eb", azul_hover="#1d4ed8",
        link="#2563eb", link_hover="#1d4ed8", info="#1d4ed8", azul_claro="#dbeafe",
        selecao="#cbd5e1", aviso="#b45309", desab="#9ca3af", acento_desab="#93c5fd",
        ignorada="#9ca3af"),
    "escuro": dict(
        bg="#1b1d21", campo="#262a31", cinza="#2a2e35", borda="#3a3f48",
        texto="#e5e7eb", muted="#9aa1ac", azul="#3b82f6", azul_hover="#2563eb",
        link="#60a5fa", link_hover="#93c5fd", info="#93c5fd", azul_claro="#1e3a5f",
        selecao="#3f4755", aviso="#fbbf24", desab="#6b7280", acento_desab="#1e3a8a",
        ignorada="#6b7280"),
}


def _rotulo(dicionario, valor, padrao):
    for rotulo, v in dicionario.items():
        if v == valor:
            return rotulo
    return padrao


def _fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return "" if v != v else f"{v:.6g}"
    return str(v)


class Aplicativo(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Análise GPE")
        self.geometry("1180x720")
        self.minsize(980, 600)
        config = perfis.carregar_config()
        self.tema = config.get("tema") if config.get("tema") in PALETAS else "claro"
        self.c = PALETAS[self.tema]
        self.configure(bg=self.c["bg"])
        self._configurar_estilo()

        self.arquivos = []
        self.colunas = []
        self.registro = []
        self._menus = []        # menus persistentes (recoloridos ao trocar o tema)
        self._comboboxes = []   # comboboxes (para recolorir a lista suspensa)
        self.perfis, ultimo = perfis.carregar()
        self.perfil_atual = ""
        self.pasta_resultado = None
        self._carregando = False
        self._sujo = False
        self._after_preview = None
        self.fila = queue.Queue()

        self._criar_variaveis()
        self._criar_widgets()
        self._atualizar_lista_perfis()
        if self.perfis:
            inicial = ultimo if ultimo in self.perfis else sorted(self.perfis, key=str.lower)[0]
            self._selecionar_perfil(inicial)
        else:
            self._aplicar_perfil(Perfil())

    # ------------------------------------------------------------------
    # Estilo

    def _configurar_estilo(self):
        """Aplica a paleta atual (self.c) aos estilos ttk; chamado de novo ao trocar o tema."""
        c = self.c
        estilo = ttk.Style(self)
        if "clam" in estilo.theme_names():
            estilo.theme_use("clam")

        if not hasattr(self, "_familia"):
            familias = set(tkfont.families(self))
            self._familia = next(
                (f for f in ("Segoe UI", "SF Pro Text", "Helvetica Neue", "Ubuntu", "Noto Sans", "DejaVu Sans")
                 if f in familias),
                tkfont.nametofont("TkDefaultFont").actual("family"))
            for nome in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
                tkfont.nametofont(nome).configure(family=self._familia, size=10)
            # contorna bug de tags do Treeview em Tk antigos (guarda o mapa original uma única vez)
            self._mapa_treeview = {
                op: [e for e in estilo.map("Treeview", query_opt=op) if e[:2] != ("!disabled", "!selected")]
                for op in ("foreground", "background")}
        familia = self._familia
        negrito = (familia, 10, "bold")

        estilo.configure(".", background=c["bg"], foreground=c["texto"], bordercolor=c["borda"],
                         lightcolor=c["bg"], darkcolor=c["bg"], troughcolor=c["cinza"],
                         focuscolor=c["bg"], font=(familia, 10))
        estilo.configure("TSeparator", background=c["borda"])

        # Rótulos
        estilo.configure("Titulo.TLabel", font=(familia, 16, "bold"))
        estilo.configure("Secao.TLabel", font=negrito)
        estilo.configure("Muted.TLabel", foreground=c["muted"], font=(familia, 9))
        estilo.configure("Info.TLabel", foreground=c["info"], font=(familia, 9))
        estilo.configure("Aviso.TLabel", foreground=c["aviso"], font=(familia, 9))

        # Botões
        estilo.configure("TButton", padding=(10, 5), background=c["cinza"], bordercolor=c["borda"],
                         relief="flat")
        estilo.map("TButton", background=[("active", c["borda"]), ("disabled", c["cinza"])],
                   foreground=[("disabled", c["desab"])])
        estilo.configure("Accent.TButton", background=c["azul"], foreground="#ffffff",
                         bordercolor=c["azul"], padding=(14, 8), font=negrito)
        estilo.map("Accent.TButton",
                   background=[("disabled", c["acento_desab"]), ("active", c["azul_hover"])],
                   foreground=[("disabled", "#ffffff")])
        estilo.configure("Link.TButton", background=c["bg"], foreground=c["link"],
                         bordercolor=c["bg"], padding=(4, 2))
        estilo.map("Link.TButton", background=[("active", c["bg"])],
                   foreground=[("active", c["link_hover"]), ("disabled", c["desab"])])
        estilo.configure("TMenubutton", padding=(10, 5), background=c["cinza"], foreground=c["texto"],
                         bordercolor=c["borda"], arrowcolor=c["texto"], relief="flat")
        estilo.map("TMenubutton", background=[("active", c["borda"])])
        estilo.configure("TCheckbutton", indicatorbackground=c["campo"], indicatorforeground=c["texto"],
                         upperbordercolor=c["borda"], lowerbordercolor=c["borda"])
        estilo.map("TCheckbutton", background=[("active", c["bg"])],
                   indicatorbackground=[("pressed", c["campo"]), ("selected", c["campo"])])

        # Campos
        estilo.configure("TEntry", padding=5, fieldbackground=c["campo"], foreground=c["texto"],
                         insertcolor=c["texto"], bordercolor=c["borda"])
        estilo.map("TEntry", bordercolor=[("focus", c["azul"])],
                   fieldbackground=[("disabled", c["cinza"])], foreground=[("disabled", c["desab"])])
        estilo.configure("TCombobox", padding=4, fieldbackground=c["campo"], foreground=c["texto"],
                         insertcolor=c["texto"], bordercolor=c["borda"], arrowcolor=c["muted"],
                         background=c["cinza"])
        estilo.map("TCombobox", fieldbackground=[("readonly", c["campo"])],
                   foreground=[("readonly", c["texto"])],
                   selectbackground=[("readonly", c["campo"])],
                   selectforeground=[("readonly", c["texto"])],
                   bordercolor=[("focus", c["azul"])])
        self.option_add("*TCombobox*Listbox.background", c["campo"])
        self.option_add("*TCombobox*Listbox.foreground", c["texto"])
        self.option_add("*TCombobox*Listbox.selectBackground", c["azul_claro"])
        self.option_add("*TCombobox*Listbox.selectForeground", c["texto"])

        # Abas
        estilo.configure("TNotebook", background=c["bg"], bordercolor=c["borda"], tabmargins=(0, 0, 0, 0))
        estilo.configure("TNotebook.Tab", padding=(12, 7), background=c["cinza"], foreground=c["muted"],
                         bordercolor=c["borda"])
        estilo.map("TNotebook.Tab", background=[("selected", c["bg"])],
                   foreground=[("selected", c["link"])])

        # Tabela do preview
        estilo.configure("Treeview", rowheight=24, background=c["bg"], fieldbackground=c["bg"],
                         foreground=c["texto"], borderwidth=0)
        estilo.map("Treeview",
                   foreground=[("selected", c["texto"])] + self._mapa_treeview["foreground"],
                   background=[("selected", c["selecao"])] + self._mapa_treeview["background"])
        estilo.configure("Treeview.Heading", background=c["cinza"], foreground=c["texto"], relief="flat",
                         padding=(6, 6), font=negrito)
        estilo.map("Treeview.Heading", background=[("active", c["borda"])])

        estilo.configure("TScrollbar", background=c["cinza"], troughcolor=c["bg"], bordercolor=c["bg"],
                         arrowcolor=c["muted"], relief="flat")
        estilo.map("TScrollbar", background=[("active", c["borda"])])
        estilo.configure("Horizontal.TProgressbar", troughcolor=c["cinza"], background=c["azul"],
                         bordercolor=c["cinza"], lightcolor=c["azul"], darkcolor=c["azul"], thickness=8)

    # ------------------------------------------------------------------
    # Tema escuro / claro

    def _alternar_tema(self):
        self.tema = "escuro" if self.v_escuro.get() else "claro"
        self.c = PALETAS[self.tema]
        self._configurar_estilo()
        self._recolorir()
        config = perfis.carregar_config()
        config["tema"] = self.tema
        perfis.salvar_config(config)

    def _recolorir(self):
        """Atualiza os widgets que não seguem o estilo ttk (Listbox, rodapé, menus...)."""
        c = self.c
        self.configure(bg=c["bg"])
        self.lb.config(bg=c["campo"], fg=c["texto"], selectbackground=c["azul_claro"],
                       selectforeground=c["texto"], highlightbackground=c["borda"],
                       highlightcolor=c["azul"])
        self.rodape.config(bg=c["cinza"])
        self.rodape_lbl.config(bg=c["cinza"], fg=c["muted"])
        self.moldura.config(bg=c["bg"], highlightbackground=c["borda"])
        self.tree.tag_configure("cabecalho", background=c["azul_claro"])
        self.tree.tag_configure("ignorada", foreground=c["ignorada"])
        for menu in self._menus:
            self._pintar_menu(menu)
        for cb in self._comboboxes:
            self._pintar_lista_suspensa(cb)
        self._atualizar_sujo()

    def _pintar_menu(self, menu):
        c = self.c
        menu.config(bg=c["campo"], fg=c["texto"], activebackground=c["azul_claro"],
                    activeforeground=c["texto"], bd=0, relief="flat")

    def _novo_menu(self, pai, persistente=False):
        menu = tk.Menu(pai, tearoff=0)
        self._pintar_menu(menu)
        if persistente:
            self._menus.append(menu)
        return menu

    def _pintar_lista_suspensa(self, cb):
        """A lista suspensa de um Combobox é criada uma vez; recolore se já existir."""
        c = self.c
        lista = f"{cb}.popdown.f.l"
        try:
            if int(self.tk.call("winfo", "exists", lista)):
                self.tk.call(lista, "configure", "-background", c["campo"], "-foreground", c["texto"],
                             "-selectbackground", c["azul_claro"], "-selectforeground", c["texto"])
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    # Variáveis

    def _criar_variaveis(self):
        S = tk.StringVar
        self.v_sep = S(value="Automático")
        self.v_dec = S(value="Ponto (1.5)")
        self.v_enc = S(value="auto")
        self.v_aba = S(value="0")
        self.linha_cab = 0        # linha (a partir de 0) dos nomes das colunas; -1 = sem cabeçalho
        self.linha_dados = 1      # primeira linha de dados (a partir de 0)
        self.bruto = None         # conteúdo bruto do arquivo mostrado no preview

        self.v_freq = S()
        self.v_zr = S()
        self.v_zi = S()
        self.v_zi_inv = tk.BooleanVar(value=False)
        self.v_tempo = S(value=NENHUMA)
        self.v_pot = S(value=NENHUMA)

        self.v_area = S()
        self.v_saida = S()
        self.v_saida_propria = tk.BooleanVar(value=True)   # salvar na pasta de cada arquivo
        self.v_dica_saida = S()
        self.v_estrutura = S()
        self.v_info = S()
        self.v_status = S()
        self.v_vazio = S()
        self.v_contagem = S(value="0 arquivos")
        self.v_barra = S(value="Pronto")

        for v in (self.v_sep, self.v_dec, self.v_enc, self.v_aba):
            v.trace_add("write", self._formato_mudou)
        for v in (self.v_freq, self.v_zr, self.v_zi, self.v_tempo, self.v_pot):
            v.trace_add("write", self._mapeamento_mudou)
        self.v_zi_inv.trace_add("write", self._marcar_sujo)
        self.v_saida_propria.trace_add("write", self._alternar_saida)

        self.papeis = [("Freq", self.v_freq), ("Z'", self.v_zr), ("-Z''", self.v_zi),
                       ("Tempo", self.v_tempo), ("Pot.", self.v_pot)]

    # ------------------------------------------------------------------
    # Construção da interface

    def _criar_widgets(self):
        raiz = ttk.Frame(self)
        raiz.pack(fill="both", expand=True)
        raiz.columnconfigure(0, weight=1)
        raiz.rowconfigure(2, weight=1)

        self._criar_topo(raiz)
        ttk.Separator(raiz).grid(row=1, column=0, sticky="ew")

        corpo = ttk.Frame(raiz)
        corpo.grid(row=2, column=0, sticky="nsew")
        corpo.columnconfigure(2, weight=1)
        corpo.rowconfigure(0, weight=1)
        self._criar_lateral(corpo)
        ttk.Separator(corpo, orient="vertical").grid(row=0, column=1, sticky="ns")
        self._criar_preview(corpo)

        self.rodape = tk.Frame(raiz, bg=self.c["cinza"])
        self.rodape.grid(row=3, column=0, sticky="ew")
        self.rodape_lbl = tk.Label(self.rodape, textvariable=self.v_barra, bg=self.c["cinza"],
                                   fg=self.c["muted"], anchor="w", padx=18, pady=5)
        self.rodape_lbl.pack(fill="x")

    def _criar_topo(self, pai):
        topo = ttk.Frame(pai, padding=(18, 12))
        topo.grid(row=0, column=0, sticky="ew")
        ttk.Label(topo, text="Análise GPE", style="Titulo.TLabel").pack(side="left")
        self.lbl_sujo = ttk.Label(topo, style="Muted.TLabel")
        self.lbl_sujo.pack(side="left", padx=16)

        direita = ttk.Frame(topo)
        direita.pack(side="right")
        self.v_escuro = tk.BooleanVar(value=(self.tema == "escuro"))
        ttk.Checkbutton(direita, text="Modo escuro", variable=self.v_escuro,
                        command=self._alternar_tema).pack(side="left", padx=(0, 20))
        ttk.Label(direita, text="Perfil", style="Muted.TLabel").pack(side="left", padx=(0, 8))
        self.cb_perfil = ttk.Combobox(direita, state="readonly", width=26)
        self.cb_perfil.pack(side="left")
        self._comboboxes.append(self.cb_perfil)
        self.cb_perfil.bind("<<ComboboxSelected>>", self._ao_escolher_perfil)
        ttk.Button(direita, text="Salvar", command=self._salvar_perfil).pack(side="left", padx=(8, 4))
        mb = ttk.Menubutton(direita, text="Mais ▾")
        menu = self._novo_menu(mb, persistente=True)
        menu.add_command(label="Novo perfil…", command=self._novo_perfil)
        menu.add_command(label="Salvar como…", command=self._salvar_como)
        menu.add_separator()
        menu.add_command(label="Excluir perfil", command=self._excluir_perfil)
        mb["menu"] = menu
        mb.pack(side="left")

    def _criar_lateral(self, pai):
        lateral = ttk.Frame(pai, width=350)       # largura fixa: só o preview se redimensiona
        lateral.grid(row=0, column=0, sticky="ns")
        lateral.pack_propagate(False)
        self.abas = ttk.Notebook(lateral)
        self.abas.pack(fill="both", expand=True, padx=(12, 0), pady=12)

        a1 = ttk.Frame(self.abas, padding=14)
        a2 = ttk.Frame(self.abas, padding=14)
        a3 = ttk.Frame(self.abas, padding=14)
        self.abas.add(a1, text="1 · Dados")
        self.abas.add(a2, text="2 · Colunas")
        self.abas.add(a3, text="3 · Análise")
        self._aba_dados(a1)
        self._aba_colunas(a2)
        self._aba_analise(a3)

    def _aba_dados(self, a):
        cab = ttk.Frame(a)
        cab.pack(fill="x")
        ttk.Label(cab, text="Arquivos", style="Secao.TLabel").pack(side="left")
        ttk.Label(cab, textvariable=self.v_contagem, style="Muted.TLabel").pack(side="right")

        quadro = ttk.Frame(a)
        quadro.pack(fill="x", pady=(6, 6))
        self.lb = tk.Listbox(quadro, height=7, selectmode="extended", exportselection=False,
                             activestyle="none", bd=0, relief="flat", highlightthickness=1,
                             highlightbackground=self.c["borda"], highlightcolor=self.c["azul"],
                             bg=self.c["campo"], fg=self.c["texto"],
                             selectbackground=self.c["azul_claro"], selectforeground=self.c["texto"])
        sb = ttk.Scrollbar(quadro, command=self.lb.yview)
        self.lb.config(yscrollcommand=sb.set)
        self.lb.pack(side="left", fill="x", expand=True)
        sb.pack(side="right", fill="y")
        self.lb.bind("<<ListboxSelect>>", lambda e: self._atualizar_preview())

        botoes = ttk.Frame(a)
        botoes.pack(fill="x")
        mb = ttk.Menubutton(botoes, text="Adicionar ▾")
        menu = self._novo_menu(mb, persistente=True)
        menu.add_command(label="Arquivos…", command=self._adicionar_arquivos)
        menu.add_command(label="Pasta…", command=lambda: self._adicionar_pasta(False))
        menu.add_command(label="Pasta com subpastas…", command=lambda: self._adicionar_pasta(True))
        mb["menu"] = menu
        mb.pack(side="left")
        ttk.Button(botoes, text="Limpar", style="Link.TButton", command=self._limpar).pack(side="right")
        ttk.Button(botoes, text="Remover", style="Link.TButton", command=self._remover).pack(side="right")

        ttk.Separator(a).pack(fill="x", pady=14)

        ttk.Label(a, text="Leitura", style="Secao.TLabel").pack(anchor="w")
        g = ttk.Frame(a)
        g.pack(fill="x", pady=(6, 0))
        g.columnconfigure(0, weight=1, uniform="c")
        g.columnconfigure(1, weight=1, uniform="c")
        ttk.Label(g, text="Separador", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(g, text="Decimal", style="Muted.TLabel").grid(row=0, column=1, sticky="w", padx=(8, 0))
        cb_sep = ttk.Combobox(g, textvariable=self.v_sep, values=list(SEPARADORES), state="readonly", width=12)
        cb_sep.grid(row=1, column=0, sticky="ew", pady=(2, 0))
        cb_dec = ttk.Combobox(g, textvariable=self.v_dec, values=list(DECIMAIS), state="readonly", width=12)
        cb_dec.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=(2, 0))
        self._comboboxes += [cb_sep, cb_dec]

        ttk.Label(a, textvariable=self.v_estrutura, style="Info.TLabel", wraplength=310,
                  justify="left").pack(anchor="w", pady=(12, 0))
        ttk.Button(a, text="Opções avançadas…", style="Link.TButton",
                   command=self._opcoes_avancadas).pack(anchor="w", pady=(4, 0))
        ttk.Button(a, text="Avançar ›", command=lambda: self.abas.select(1)).pack(side="bottom", anchor="e")

    def _aba_colunas(self, a):
        ttk.Label(a, text="Colunas dos dados", style="Secao.TLabel").pack(anchor="w")
        ttk.Label(a, text="Escolha abaixo ou clique no título de uma coluna no preview.",
                  style="Muted.TLabel", wraplength=310, justify="left").pack(anchor="w", pady=(2, 12))
        self.combos = []
        for rotulo, var, opcional in (
                ("Frequência", self.v_freq, False),
                ("Z' (parte real)", self.v_zr, False),
                ("-Z'' (parte imaginária)", self.v_zi, False),
                ("Tempo (opcional)", self.v_tempo, True),
                ("Potencial (opcional)", self.v_pot, True)):
            ttk.Label(a, text=rotulo, style="Muted.TLabel").pack(anchor="w")
            cb = ttk.Combobox(a, textvariable=var, state="readonly")
            cb.pack(fill="x", pady=(2, 10))
            self.combos.append((var, cb, opcional))
            self._comboboxes.append(cb)
        ttk.Checkbutton(a, text="A coluna escolhida é Z'' (inverter o sinal)",
                        variable=self.v_zi_inv).pack(anchor="w", pady=(2, 0))
        ttk.Button(a, text="Avançar ›", command=lambda: self.abas.select(2)).pack(side="bottom", anchor="e")

    def _aba_analise(self, a):
        ttk.Label(a, text="Análise", style="Secao.TLabel").pack(anchor="w")
        ttk.Label(a, text="Área do eletrodo (cm²)", style="Muted.TLabel").pack(anchor="w", pady=(12, 0))
        ttk.Entry(a, textvariable=self.v_area).pack(fill="x", pady=(2, 12))

        ttk.Checkbutton(a, text="Salvar na pasta de cada arquivo",
                        variable=self.v_saida_propria).pack(anchor="w")
        ttk.Label(a, textvariable=self.v_dica_saida, style="Muted.TLabel", wraplength=310,
                  justify="left").pack(anchor="w", pady=(2, 10))
        ttk.Label(a, text="Ou salvar tudo em", style="Muted.TLabel").pack(anchor="w")
        linha = ttk.Frame(a)
        linha.pack(fill="x", pady=(2, 2))
        self.ent_saida = ttk.Entry(linha, textvariable=self.v_saida)
        self.ent_saida.pack(side="left", fill="x", expand=True)
        self.btn_saida = ttk.Button(linha, text="…", width=3, command=self._escolher_saida)
        self.btn_saida.pack(side="left", padx=(6, 0))
        self._alternar_saida()

        self.btn_analisar = ttk.Button(a, text="Analisar", style="Accent.TButton", command=self._analisar)
        self.btn_analisar.pack(fill="x", pady=(20, 10))
        self.barra = ttk.Progressbar(a, mode="determinate")
        self.barra.pack(fill="x")

        rodape = ttk.Frame(a)
        rodape.pack(fill="x", pady=(8, 0))
        self.btn_abrir = ttk.Button(rodape, text="Abrir pasta de resultados", style="Link.TButton",
                                    command=self._abrir_pasta, state="disabled")
        self.btn_abrir.pack(side="left")
        ttk.Button(rodape, text="Ver registro", style="Link.TButton",
                   command=self._ver_registro).pack(side="right")

    def _criar_preview(self, pai):
        pv = ttk.Frame(pai, padding=(16, 12, 16, 8))
        pv.grid(row=0, column=2, sticky="nsew")
        pv.columnconfigure(0, weight=1)
        pv.rowconfigure(1, weight=1)

        barra = ttk.Frame(pv)
        barra.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(barra, text="Preview", style="Secao.TLabel").pack(side="left")
        ttk.Label(barra, textvariable=self.v_info, style="Muted.TLabel").pack(side="left", padx=10)
        ttk.Button(barra, text="Sem cabeçalho", command=self._sem_cabecalho).pack(side="right")
        ttk.Button(barra, text="Dados começam aqui", command=self._marcar_inicio_dados).pack(side="right", padx=6)
        ttk.Button(barra, text="Cabeçalho aqui", command=self._marcar_cabecalho).pack(side="right")

        self.moldura = moldura = tk.Frame(pv, bg=self.c["bg"], highlightthickness=1,
                                          highlightbackground=self.c["borda"])
        moldura.grid(row=1, column=0, sticky="nsew")
        moldura.columnconfigure(0, weight=1)
        moldura.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(moldura, show="headings", selectmode="browse")
        sy = ttk.Scrollbar(moldura, orient="vertical", command=self.tree.yview)
        sx = ttk.Scrollbar(moldura, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        self.tree.tag_configure("cabecalho", background=self.c["azul_claro"])
        self.tree.tag_configure("ignorada", foreground=self.c["ignorada"])
        for evento in ("<Button-3>", "<Button-2>", "<Control-Button-1>"):
            self.tree.bind(evento, self._menu_linha)
        self.lbl_vazio = ttk.Label(moldura, textvariable=self.v_vazio, style="Muted.TLabel")

        ttk.Label(pv, textvariable=self.v_status, style="Aviso.TLabel", wraplength=780,
                  justify="left").grid(row=2, column=0, sticky="w", pady=(6, 0))
        ttk.Label(pv, text="Selecione uma linha (ou clique com o botão direito) para marcar o cabeçalho e "
                           "o início dos dados.  Azul = cabeçalho · cinza = linhas ignoradas.",
                  style="Muted.TLabel", wraplength=780, justify="left").grid(row=3, column=0, sticky="w", pady=(2, 0))

    # ------------------------------------------------------------------
    # Janelas auxiliares

    def _opcoes_avancadas(self):
        j = tk.Toplevel(self)
        j.title("Opções avançadas de leitura")
        j.configure(bg=self.c["bg"])
        j.transient(self)
        j.resizable(False, False)
        c = ttk.Frame(j, padding=20)
        c.pack()
        ttk.Label(c, text="Codificação do arquivo", style="Muted.TLabel").pack(anchor="w")
        ttk.Combobox(c, textvariable=self.v_enc, values=CODIFICACOES, state="readonly",
                     width=28).pack(fill="x", pady=(2, 14))
        ttk.Label(c, text="Aba do Excel (número, começando em 0, ou nome)", style="Muted.TLabel").pack(anchor="w")
        ttk.Entry(c, textvariable=self.v_aba).pack(fill="x", pady=(2, 18))
        ttk.Button(c, text="Fechar", command=j.destroy).pack(anchor="e")

    def _ver_registro(self):
        j = tk.Toplevel(self)
        j.title("Registro da análise")
        j.geometry("640x380")
        j.configure(bg=self.c["bg"])
        txt = tk.Text(j, wrap="word", bd=0, padx=14, pady=12, bg=self.c["bg"], fg=self.c["texto"],
                      insertbackground=self.c["texto"], highlightthickness=0)
        sb = ttk.Scrollbar(j, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", "\n".join(self.registro) or "Nenhuma análise executada ainda.")
        txt.config(state="disabled")

    # ------------------------------------------------------------------
    # Perfis

    def _perfil_da_tela(self, nome=""):
        def opc(v):
            return "" if v.get() == NENHUMA else v.get()

        return Perfil(
            nome=nome,
            separador=SEPARADORES.get(self.v_sep.get(), "auto"),
            linha_cabecalho=self.linha_cab,
            linha_dados=self.linha_dados,
            decimal=DECIMAIS.get(self.v_dec.get(), "."),
            encoding=self.v_enc.get(),
            aba=self.v_aba.get(),
            col_frequencia=self.v_freq.get(),
            col_zr=self.v_zr.get(),
            col_zi=self.v_zi.get(),
            zi_invertido=self.v_zi_inv.get(),
            col_tempo=opc(self.v_tempo),
            col_potencial=opc(self.v_pot),
        )

    def _aplicar_perfil(self, p):
        self._carregando = True
        self.v_sep.set(_rotulo(SEPARADORES, p.separador, "Automático"))
        self.linha_cab = p.linha_cabecalho
        self.linha_dados = p.linha_dados
        self.v_dec.set(_rotulo(DECIMAIS, p.decimal, "Ponto (1.5)"))
        self.v_enc.set(p.encoding)
        self.v_aba.set(p.aba)
        self.v_freq.set(p.col_frequencia)
        self.v_zr.set(p.col_zr)
        self.v_zi.set(p.col_zi)
        self.v_zi_inv.set(p.zi_invertido)
        self.v_tempo.set(p.col_tempo or NENHUMA)
        self.v_pot.set(p.col_potencial or NENHUMA)
        self._carregando = False
        self._sujo = False
        self._atualizar_sujo()
        self._atualizar_preview()

    def _atualizar_lista_perfis(self):
        self.cb_perfil["values"] = sorted(self.perfis, key=str.lower)

    def _selecionar_perfil(self, nome):
        self.perfil_atual = nome
        self.cb_perfil.set(nome)
        self._aplicar_perfil(self.perfis[nome])
        perfis.salvar(self.perfis, nome)

    def _confirmar_descarte(self):
        if not self._sujo:
            return True
        quem = f"O perfil «{self.perfil_atual}»" if self.perfil_atual else "A configuração atual"
        return messagebox.askyesno("Alterações não salvas", f"{quem} tem alterações não salvas.\nDescartá-las?")

    def _ao_escolher_perfil(self, _evento=None):
        novo = self.cb_perfil.get()
        if novo == self.perfil_atual:
            return
        if not self._confirmar_descarte():
            self.cb_perfil.set(self.perfil_atual)
            return
        self._selecionar_perfil(novo)

    def _pedir_nome(self, titulo, inicial=""):
        j = tk.Toplevel(self)
        j.title(titulo)
        j.configure(bg=self.c["bg"])
        j.transient(self)
        j.resizable(False, False)
        j.geometry(f"+{self.winfo_rootx() + 220}+{self.winfo_rooty() + 140}")
        resultado = {"nome": None}
        var = tk.StringVar(value=inicial)

        def confirmar(_e=None):
            resultado["nome"] = var.get().strip() or None
            j.destroy()

        corpo = ttk.Frame(j, padding=20)
        corpo.pack()
        ttk.Label(corpo, text="Nome do perfil (ex.: nome do equipamento)", style="Muted.TLabel").pack(anchor="w")
        ent = ttk.Entry(corpo, textvariable=var, width=36)
        ent.pack(fill="x", pady=(2, 16))
        ent.focus_set()
        ent.select_range(0, "end")
        botoes = ttk.Frame(corpo)
        botoes.pack(anchor="e")
        ttk.Button(botoes, text="Cancelar", command=j.destroy).pack(side="left", padx=(0, 8))
        ttk.Button(botoes, text="OK", style="Accent.TButton", command=confirmar).pack(side="left")
        j.bind("<Return>", confirmar)
        j.bind("<Escape>", lambda _e: j.destroy())
        j.wait_visibility()
        j.grab_set()
        self.wait_window(j)
        return resultado["nome"]

    def _novo_perfil(self):
        if not self._confirmar_descarte():
            return
        nome = self._pedir_nome("Novo perfil")
        if not nome:
            return
        if nome in self.perfis and not messagebox.askyesno(
                "Perfil existente", f"Já existe um perfil «{nome}». Substituí-lo por um perfil vazio?"):
            return
        self.perfis[nome] = Perfil(nome=nome)
        self._atualizar_lista_perfis()
        self._selecionar_perfil(nome)

    def _salvar_perfil(self):
        if not self.perfil_atual:
            return self._salvar_como()
        self.perfis[self.perfil_atual] = self._perfil_da_tela(self.perfil_atual)
        perfis.salvar(self.perfis, self.perfil_atual)
        self._sujo = False
        self._atualizar_sujo()
        self._log(f"Perfil «{self.perfil_atual}» salvo.")

    def _salvar_como(self):
        nome = self._pedir_nome("Salvar perfil como", self.perfil_atual)
        if not nome:
            return
        if nome in self.perfis and nome != self.perfil_atual and not messagebox.askyesno(
                "Perfil existente", f"Já existe um perfil «{nome}». Substituí-lo?"):
            return
        self.perfis[nome] = self._perfil_da_tela(nome)
        self.perfil_atual = nome
        perfis.salvar(self.perfis, nome)
        self._atualizar_lista_perfis()
        self.cb_perfil.set(nome)
        self._sujo = False
        self._atualizar_sujo()
        self._log(f"Perfil «{nome}» salvo.")

    def _excluir_perfil(self):
        nome = self.perfil_atual
        if not nome or not messagebox.askyesno("Excluir perfil", f"Excluir o perfil «{nome}»?"):
            return
        self.perfis.pop(nome, None)
        self._atualizar_lista_perfis()
        if self.perfis:
            self._selecionar_perfil(sorted(self.perfis, key=str.lower)[0])
        else:
            self.perfil_atual = ""
            self.cb_perfil.set("")
            perfis.salvar(self.perfis, "")
            self._aplicar_perfil(Perfil())

    def _atualizar_sujo(self):
        if self._sujo:
            self.lbl_sujo.config(text="● alterações não salvas", foreground=self.c["aviso"])
        elif not self.perfil_atual:
            self.lbl_sujo.config(text="Nenhum perfil — configure e clique em Salvar", foreground=self.c["muted"])
        else:
            self.lbl_sujo.config(text="")

    def _marcar_sujo(self, *_):
        if not self._carregando:
            self._sujo = True
            self._atualizar_sujo()

    def _formato_mudou(self, *_):
        if self._carregando:
            return
        self._marcar_sujo()
        if self._after_preview:
            self.after_cancel(self._after_preview)
        self._after_preview = self.after(500, self._atualizar_preview)

    def _mapeamento_mudou(self, *_):
        if self._carregando:
            return
        self._marcar_sujo()
        self._atualizar_titulos()

    # ------------------------------------------------------------------
    # Arquivos

    def _adicionar_arquivos(self):
        caminhos = filedialog.askopenfilenames(
            title="Selecione os arquivos de dados",
            filetypes=[("Arquivos de dados", "*.csv *.tsv *.txt *.dat *.xlsx *.xlsm *.xls"),
                       ("Todos os arquivos", "*.*")])
        self._incluir(caminhos)

    def _adicionar_pasta(self, recursivo):
        pasta = filedialog.askdirectory(title="Selecione a pasta com os dados")
        if not pasta:
            return
        base = Path(pasta)
        itens = base.rglob("*") if recursivo else base.iterdir()
        achados = [str(x) for x in itens
                   if x.is_file() and analise.eh_arquivo_de_dados(x)
                   and analise.NOME_PASTA_SAIDA not in x.relative_to(base).parts]
        if not achados:
            messagebox.showinfo("Nenhum arquivo", "Nenhum arquivo de dados encontrado nessa pasta.")
            return
        self._incluir(achados)

    def _incluir(self, caminhos):
        existentes = set(self.arquivos)
        novos = [c for c in dict.fromkeys(str(c) for c in caminhos) if c not in existentes]
        if not novos:
            return
        self.arquivos = analise.ordenar_natural(self.arquivos + novos)
        self._recarregar_lista()
        if not self.v_saida.get():
            self.v_saida.set(str(Path(self.arquivos[0]).parent))
        if not self.lb.curselection():
            self.lb.selection_set(0)
        self._atualizar_preview()

    def _remover(self):
        for i in reversed(self.lb.curselection()):
            del self.arquivos[i]
        self._recarregar_lista()
        self._atualizar_preview()

    def _limpar(self):
        self.arquivos = []
        self._recarregar_lista()
        self._atualizar_preview()

    def _recarregar_lista(self):
        nomes = [Path(a).name for a in self.arquivos]
        repetidos = {n for n, k in Counter(nomes).items() if k > 1}
        self.lb.delete(0, "end")
        for a, n in zip(self.arquivos, nomes):
            self.lb.insert("end", f"{Path(a).parent.name}/{n}" if n in repetidos else n)
        total = len(self.arquivos)
        self.v_contagem.set(f"{total} arquivo" + ("" if total == 1 else "s"))

    def _alternar_saida(self, *_):
        if not hasattr(self, "btn_saida"):
            return
        propria = self.v_saida_propria.get()
        estado = "disabled" if propria else "normal"
        self.ent_saida.config(state=estado)
        self.btn_saida.config(state=estado)
        pasta = analise.NOME_PASTA_SAIDA
        self.v_dica_saida.set(
            f"Cada pasta de dados é analisada separadamente e recebe a sua própria subpasta «{pasta}»."
            if propria else
            f"Todos os arquivos são analisados juntos, em «{pasta}» dentro da pasta escolhida.")

    def _escolher_saida(self):
        pasta = filedialog.askdirectory(title="Pasta de saída")
        if pasta:
            self.v_saida.set(pasta)

    # ------------------------------------------------------------------
    # Preview

    def _arquivo_preview(self):
        if not self.arquivos:
            return None
        sel = self.lb.curselection()
        return self.arquivos[sel[0] if sel and sel[0] < len(self.arquivos) else 0]

    def _limpar_preview(self, mensagem=""):
        self.bruto = None
        self.tree.delete(*self.tree.get_children())
        self.tree["columns"] = ()
        self._set_colunas([])
        self.v_vazio.set(mensagem)
        self.lbl_vazio.place(relx=0.5, rely=0.5, anchor="center")

    def _atualizar_preview(self):
        """Relê o arquivo selecionado (conteúdo bruto) e redesenha o preview."""
        self._after_preview = None
        self._atualizar_texto_estrutura()
        caminho = self._arquivo_preview()
        if not caminho:
            self._limpar_preview("Adicione arquivos para ver o preview")
            self.v_info.set("")
            self.v_status.set("")
            return
        try:
            self.bruto = analise.ler_bruto(caminho, self._perfil_da_tela(), nrows=PREVIEW_LINHAS)
        except Exception as erro:
            self._limpar_preview("Não foi possível exibir este arquivo")
            self.v_info.set(Path(caminho).name)
            self.v_status.set(f"Não foi possível ler o arquivo com estas configurações: {erro}")
            return
        self.v_info.set(f"{Path(caminho).name} · primeiras {len(self.bruto)} linhas")
        self._renderizar(manter_posicao=False)

    def _renderizar(self, manter_posicao=True):
        """Desenha o conteúdo bruto, destacando cabeçalho e linhas ignoradas."""
        if self.bruto is None:
            return
        self.lbl_vazio.place_forget()
        perfil = self._perfil_da_tela()
        nomes = analise.nomes_colunas(self.bruto, perfil)
        visiveis = min(len(nomes), MAX_COLUNAS)
        topo = self.tree.yview()[0] if manter_posicao else 0
        sel = self.tree.selection() if manter_posicao else ()

        self.tree.delete(*self.tree.get_children())
        ids = ["n"] + [f"c{i}" for i in range(visiveis)]
        self.tree["columns"] = ids
        self.tree.heading("n", text="Linha")
        self.tree.column("n", width=56, stretch=False, anchor="e")
        amostra = self.bruto.head(30)
        for i in range(visiveis):
            nome = nomes[i]
            # largura pelo maior entre título (+ espaço da marca "◄ Freq") e valores de amostra
            maior = max([len(nome) + 9] + [len(_fmt(v)) for v in amostra.iloc[:, i]])
            self.tree.heading(ids[i + 1], text=nome, command=lambda n=nome: self._menu_coluna(n))
            self.tree.column(ids[i + 1], width=max(90, min(280, 8 * maior + 18)),
                             stretch=False, anchor="w")
        cab, dados = perfil.linha_cabecalho, perfil.linha_dados
        for i, linha in enumerate(self.bruto.itertuples(index=False)):
            tags = ("cabecalho",) if i == cab else (("ignorada",) if i < dados else ())
            self.tree.insert("", "end", iid=str(i), tags=tags,
                             values=[i + 1] + [_fmt(v) for v in linha[:visiveis]])
        self.tree.update_idletasks()
        self.tree.yview_moveto(topo)
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
        self._set_colunas(nomes)
        self._atualizar_titulos()

    # --- Estrutura (cabeçalho / início dos dados) definida pelo preview

    def _atualizar_texto_estrutura(self):
        cab = (f"cabeçalho na linha {self.linha_cab + 1}" if self.linha_cab >= 0
               else "sem cabeçalho (colunas numeradas)")
        self.v_estrutura.set(f"Estrutura: {cab}; dados a partir da linha {self.linha_dados + 1}. "
                             "Ajuste clicando nas linhas do preview →")

    def _estrutura_mudou(self):
        self._marcar_sujo()
        self._atualizar_texto_estrutura()
        self._renderizar()

    def _linha_selecionada(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Preview", "Clique primeiro em uma linha do preview.")
            return None
        return int(sel[0])

    def _marcar_cabecalho(self):
        i = self._linha_selecionada()
        if i is None:
            return
        self.linha_cab = i
        if self.linha_dados <= i:
            self.linha_dados = i + 1
        self._estrutura_mudou()

    def _marcar_inicio_dados(self):
        i = self._linha_selecionada()
        if i is None:
            return
        self.linha_dados = i
        if self.linha_cab >= i:
            self.linha_cab = -1
        self._estrutura_mudou()

    def _sem_cabecalho(self):
        self.linha_cab = -1
        self._estrutura_mudou()

    def _menu_linha(self, evento):
        iid = self.tree.identify_row(evento.y)
        if not iid:
            return
        self.tree.selection_set(iid)
        n = int(iid) + 1
        menu = self._novo_menu(self)
        menu.add_command(label=f"Linha {n}: é o cabeçalho (nomes das colunas)", command=self._marcar_cabecalho)
        menu.add_command(label=f"Linha {n}: os dados começam aqui", command=self._marcar_inicio_dados)
        menu.add_separator()
        menu.add_command(label="Sem cabeçalho", command=self._sem_cabecalho)
        menu.tk_popup(evento.x_root, evento.y_root)

    # --- Colunas

    def _set_colunas(self, cols):
        self.colunas = cols
        for _var, cb, opcional in self.combos:
            cb["values"] = ([NENHUMA] if opcional else []) + cols
        if not cols:
            return
        # Perfil ainda sem mapeamento: sugere pelo nome das colunas
        if not (self.v_freq.get() or self.v_zr.get() or self.v_zi.get()):
            s = analise.sugerir_colunas(cols)
            self.v_freq.set(s["freq"])
            self.v_zr.set(s["zr"])
            self.v_zi.set(s["zi"])
            self.v_tempo.set(s["tempo"] or NENHUMA)
            self.v_pot.set(s["pot"] or NENHUMA)
            if any(s.values()):
                self.v_status.set("Colunas sugeridas automaticamente pelo nome — confira na aba 2 · Colunas.")
                return
        faltando = [v.get() for v, _, _ in self.combos
                    if v.get() not in ("", NENHUMA) and v.get() not in cols]
        self.v_status.set(
            "Colunas do perfil não encontradas neste arquivo: " + ", ".join(faltando)
            if faltando else "")

    def _atualizar_titulos(self):
        if not self.tree["columns"]:
            return
        papeis = {}
        for rotulo, var in self.papeis:
            papeis.setdefault(var.get(), []).append(rotulo)
        for i, nome in enumerate(self.colunas[:MAX_COLUNAS]):
            marca = ("  ◄ " + ", ".join(papeis[nome])) if nome in papeis else ""
            self.tree.heading(f"c{i}", text=nome + marca)

    def _menu_coluna(self, nome):
        menu = self._novo_menu(self)
        for rotulo, var in (("Frequência", self.v_freq), ("Z' (real)", self.v_zr),
                            ("-Z'' (imaginário)", self.v_zi), ("Tempo", self.v_tempo),
                            ("Potencial", self.v_pot)):
            menu.add_command(label=f"Usar «{nome}» como {rotulo}", command=lambda v=var: v.set(nome))
        menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    # ------------------------------------------------------------------
    # Análise

    def _analisar(self):
        if not self.arquivos:
            messagebox.showwarning("Aviso", "Adicione ao menos um arquivo.")
            self.abas.select(0)
            return
        perfil = self._perfil_da_tela(self.perfil_atual)
        problemas = analise.validar_perfil(perfil)
        if problemas:
            messagebox.showwarning("Colunas", "\n".join(problemas))
            self.abas.select(1)
            return
        try:
            area = float(self.v_area.get().replace(",", "."))
            if area <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Erro", "Digite um valor numérico positivo para a área.")
            return

        if self.v_saida_propria.get():
            grupos = [(Path(pasta), arqs) for pasta, arqs in analise.agrupar_por_pasta(self.arquivos)]
        else:
            base = self.v_saida.get().strip()
            if not base or not Path(base).is_dir():
                messagebox.showwarning("Aviso", "Escolha uma pasta de saída válida.")
                return
            grupos = [(Path(base), list(self.arquivos))]

        existentes = [g[0] / analise.NOME_PASTA_SAIDA for g in grupos
                      if (g[0] / analise.NOME_PASTA_SAIDA).exists()]
        sobrescrever = False
        if existentes:
            lista = "\n".join(str(d) for d in existentes[:5])
            if len(existentes) > 5:
                lista += f"\n… e mais {len(existentes) - 5}"
            if not messagebox.askyesno(
                    "Pastas existentes",
                    f"Estas pastas já existem e serão APAGADAS e recriadas:\n\n{lista}\n\nContinuar?"):
                return
            sobrescrever = True

        self.btn_analisar.config(state="disabled")
        self.btn_abrir.config(state="disabled")
        self.barra.config(value=0, maximum=1)
        self.registro.clear()
        self._log(f"Analisando {len(self.arquivos)} arquivo(s) em {len(grupos)} pasta(s)…")

        def trabalho():
            try:
                res = analise.processar_grupos(
                    grupos, perfil, area,
                    log=lambda m: self.fila.put(("log", m)),
                    progresso=lambda i, n: self.fila.put(("prog", i, n)),
                    sobrescrever=sobrescrever)
                self.fila.put(("fim", res, None))
            except Exception as erro:
                self.fila.put(("fim", None, erro))

        threading.Thread(target=trabalho, daemon=True).start()
        self.after(100, self._consultar_fila)

    def _consultar_fila(self):
        try:
            while True:
                msg = self.fila.get_nowait()
                if msg[0] == "log":
                    self._log(msg[1])
                elif msg[0] == "prog":
                    self.barra.config(maximum=msg[2], value=msg[1])
                elif msg[0] == "fim":
                    self._finalizar(msg[1], msg[2])
                    return
        except queue.Empty:
            pass
        self.after(100, self._consultar_fila)

    def _finalizar(self, resultado, erro):
        self.btn_analisar.config(state="normal")
        if erro:
            self._log(f"ERRO: {erro}")
            messagebox.showerror("Erro", f"A análise falhou:\n{erro}")
            return
        self.pasta_resultado = resultado["pasta"]
        self.btn_abrir.config(state="normal")
        n = len(resultado["pastas"])
        resumo = f"{resultado['ok']} arquivo(s) analisado(s), {resultado['falhas']} falha(s)."
        self.v_barra.set(f"Concluído — {resumo}")
        onde = (f"Uma subpasta «{analise.NOME_PASTA_SAIDA}» em cada uma das {n} pastas, a partir de:\n"
                f"{resultado['pasta']}" if n > 1 else f"Resultados em:\n{resultado['pasta']}")
        extra = "\n\nVeja os detalhes em «Ver registro»." if resultado["falhas"] else ""
        messagebox.showinfo("Concluído", f"{resumo}\n\n{onde}{extra}")

    def _abrir_pasta(self):
        if not self.pasta_resultado:
            return
        caminho = str(self.pasta_resultado)
        if sys.platform.startswith("win"):
            os.startfile(caminho)
        elif sys.platform == "darwin":
            subprocess.run(["open", caminho])
        else:
            subprocess.run(["xdg-open", caminho])

    def _log(self, texto):
        self.registro.append(texto)
        self.v_barra.set(texto)


if __name__ == "__main__":
    Aplicativo().mainloop()
