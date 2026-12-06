"""Interface gráfica – Análise GPE

Fluxo: escolher arquivos -> ajustar formato de leitura -> ver o preview ->
indicar as colunas (Frequência, Z', -Z'', Tempo, Potencial) -> salvar perfil ->
analisar.
"""
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import analise
import perfis
from perfis import Perfil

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
PREVIEW_LINHAS = 300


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
        self.geometry("1200x780")
        self.minsize(1000, 660)

        self.arquivos = []
        self.colunas = []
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
        inicial = ultimo if ultimo in self.perfis else next(iter(self.perfis))
        self._selecionar_perfil(inicial)

    # ------------------------------------------------------------------
    # Construção da interface

    def _criar_variaveis(self):
        S = tk.StringVar
        self.v_sep = S(value="Automático")
        self.linha_cab = 0        # linha (a partir de 0) dos nomes das colunas; -1 = sem cabeçalho
        self.linha_dados = 1      # primeira linha de dados (a partir de 0)
        self.bruto = None         # conteúdo bruto do arquivo mostrado no preview
        self.v_estrutura = S()
        self.v_dec = S(value="Ponto (1.5)")
        self.v_enc = S(value="auto")
        self.v_aba = S(value="0")

        self.v_freq = S()
        self.v_zr = S()
        self.v_zi = S()
        self.v_zi_inv = tk.BooleanVar(value=False)
        self.v_tempo = S(value=NENHUMA)
        self.v_pot = S(value=NENHUMA)

        self.v_area = S()
        self.v_saida = S()
        self.v_recursivo = tk.BooleanVar(value=False)
        self.v_status = S(value="Adicione arquivos para ver o preview.")
        self.v_info = S()
        self.v_contagem = S(value="0 arquivo(s)")

        for v in (self.v_sep, self.v_dec, self.v_enc, self.v_aba):
            v.trace_add("write", self._formato_mudou)
        for v in (self.v_freq, self.v_zr, self.v_zi, self.v_tempo, self.v_pot):
            v.trace_add("write", self._mapeamento_mudou)
        self.v_zi_inv.trace_add("write", self._marcar_sujo)

        self.papeis = [("Freq", self.v_freq), ("Z'", self.v_zr), ("-Z''", self.v_zi),
                       ("Tempo", self.v_tempo), ("Pot.", self.v_pot)]

    def _criar_widgets(self):
        raiz = ttk.Frame(self, padding=8)
        raiz.pack(fill="both", expand=True)
        raiz.columnconfigure(1, weight=1)
        raiz.rowconfigure(1, weight=1)

        # --- Barra de perfis
        barra = ttk.LabelFrame(raiz, text="Perfil de leitura (por equipamento)", padding=6)
        barra.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Label(barra, text="Perfil:").pack(side="left")
        self.cb_perfil = ttk.Combobox(barra, state="readonly", width=34)
        self.cb_perfil.pack(side="left", padx=6)
        self.cb_perfil.bind("<<ComboboxSelected>>", self._ao_escolher_perfil)
        for texto, cmd in (("Novo…", self._novo_perfil), ("Salvar", self._salvar_perfil),
                           ("Salvar como…", self._salvar_como), ("Excluir", self._excluir_perfil)):
            ttk.Button(barra, text=texto, command=cmd).pack(side="left", padx=2)
        self.lbl_sujo = ttk.Label(barra, foreground="#b45309")
        self.lbl_sujo.pack(side="left", padx=12)

        # --- Coluna esquerda
        esq = ttk.Frame(raiz)
        esq.grid(row=1, column=0, sticky="ns")

        # 1. Arquivos
        f = ttk.LabelFrame(esq, text="1. Arquivos", padding=6)
        f.pack(fill="x")
        quadro = ttk.Frame(f)
        quadro.pack(fill="x")
        self.lb = tk.Listbox(quadro, height=6, width=50, selectmode="extended",
                             exportselection=False)
        sy = ttk.Scrollbar(quadro, command=self.lb.yview)
        sx = ttk.Scrollbar(f, orient="horizontal", command=self.lb.xview)
        self.lb.config(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.lb.grid(row=0, column=0, sticky="ew")
        sy.grid(row=0, column=1, sticky="ns")
        quadro.columnconfigure(0, weight=1)
        sx.pack(fill="x")
        self.lb.bind("<<ListboxSelect>>", lambda e: self._atualizar_preview())

        botoes = ttk.Frame(f)
        botoes.pack(fill="x", pady=(4, 0))
        ttk.Button(botoes, text="Adicionar arquivos…", command=self._adicionar_arquivos).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(botoes, text="Adicionar pasta…", command=self._adicionar_pasta).grid(row=0, column=1, padx=(0, 4))
        ttk.Button(botoes, text="Remover", command=self._remover).grid(row=0, column=2, padx=(0, 4))
        ttk.Button(botoes, text="Limpar", command=self._limpar).grid(row=0, column=3)
        ttk.Checkbutton(f, text="Incluir subpastas ao adicionar uma pasta",
                        variable=self.v_recursivo).pack(anchor="w", pady=(4, 0))
        ttk.Label(f, textvariable=self.v_contagem).pack(anchor="w")

        # 2. Formato
        f = ttk.LabelFrame(esq, text="2. Formato de leitura", padding=6)
        f.pack(fill="x", pady=8)
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="Separador:").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Combobox(f, textvariable=self.v_sep, values=list(SEPARADORES), state="readonly",
                     width=24).grid(row=0, column=1, sticky="w")
        ttk.Label(f, text="Decimal:").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Combobox(f, textvariable=self.v_dec, values=list(DECIMAIS), state="readonly",
                     width=24).grid(row=1, column=1, sticky="w")
        ttk.Label(f, text="Codificação:").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Combobox(f, textvariable=self.v_enc, values=CODIFICACOES, state="readonly",
                     width=24).grid(row=2, column=1, sticky="w")
        ttk.Label(f, text="Aba (Excel):").grid(row=3, column=0, sticky="w", pady=2)
        ttk.Entry(f, textvariable=self.v_aba, width=14).grid(row=3, column=1, sticky="w")
        ttk.Label(f, textvariable=self.v_estrutura, wraplength=300, justify="left",
                  foreground="#1d4ed8").grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))

        # 3. Colunas
        f = ttk.LabelFrame(esq, text="3. Colunas dos dados  (* obrigatórias)", padding=6)
        f.pack(fill="x")
        f.columnconfigure(1, weight=1)
        linhas = [("Frequência *", self.v_freq, False), ("Z' (real) *", self.v_zr, False),
                  ("-Z'' (imag.) *", self.v_zi, False), ("Tempo", self.v_tempo, True),
                  ("Potencial", self.v_pot, True)]
        self.combos = []
        for i, (rotulo, var, opcional) in enumerate(linhas):
            ttk.Label(f, text=rotulo + ":").grid(row=i, column=0, sticky="w", pady=2)
            cb = ttk.Combobox(f, textvariable=var, state="readonly", width=28)
            cb.grid(row=i, column=1, sticky="ew")
            self.combos.append((var, cb, opcional))
        ttk.Checkbutton(f, text="A coluna escolhida é Z'' (inverter sinal para obter -Z'')",
                        variable=self.v_zi_inv).grid(row=5, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(f, text="Dica: clique no título de uma coluna do preview para atribuí-la.",
                  foreground="#555").grid(row=6, column=0, columnspan=2, sticky="w", pady=(4, 0))

        # 4. Análise
        f = ttk.LabelFrame(esq, text="4. Análise", padding=6)
        f.pack(fill="x", pady=8)
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="Área (cm²):").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(f, textvariable=self.v_area, width=14).grid(row=0, column=1, sticky="w")
        ttk.Label(f, text="Pasta de saída:").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(f, textvariable=self.v_saida).grid(row=1, column=1, sticky="ew")
        ttk.Button(f, text="…", width=3, command=self._escolher_saida).grid(row=1, column=2, padx=(4, 0))
        ttk.Label(f, text=f"Os resultados vão para «{analise.NOME_PASTA_SAIDA}» dentro dessa pasta.",
                  foreground="#555").grid(row=2, column=0, columnspan=3, sticky="w")
        self.btn_analisar = ttk.Button(f, text="Analisar", command=self._analisar)
        self.btn_analisar.grid(row=3, column=0, pady=(8, 0), sticky="w")
        self.btn_abrir = ttk.Button(f, text="Abrir pasta de resultados", command=self._abrir_pasta,
                                    state="disabled")
        self.btn_abrir.grid(row=3, column=1, pady=(8, 0), sticky="w", padx=6)
        self.barra = ttk.Progressbar(f, mode="determinate")
        self.barra.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(8, 0))

        # --- Coluna direita: preview + log
        dir_ = ttk.Frame(raiz)
        dir_.grid(row=1, column=1, sticky="nsew", padx=(8, 0))
        dir_.columnconfigure(0, weight=1)
        dir_.rowconfigure(0, weight=3)
        dir_.rowconfigure(1, weight=1)

        pv = ttk.LabelFrame(dir_, text="Preview dos dados", padding=6)
        pv.grid(row=0, column=0, sticky="nsew")
        pv.columnconfigure(0, weight=1)
        pv.rowconfigure(1, weight=1)
        barra_pv = ttk.Frame(pv)
        barra_pv.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        ttk.Label(barra_pv, textvariable=self.v_info).pack(side="left")
        ttk.Button(barra_pv, text="Sem cabeçalho", command=self._sem_cabecalho).pack(side="right")
        ttk.Button(barra_pv, text="Dados começam na linha selecionada",
                   command=self._marcar_inicio_dados).pack(side="right", padx=4)
        ttk.Button(barra_pv, text="Linha selecionada é o cabeçalho",
                   command=self._marcar_cabecalho).pack(side="right")
        self.tree = ttk.Treeview(pv, show="headings", selectmode="browse")
        self.tree.tag_configure("cabecalho", background="#dbeafe")
        self.tree.tag_configure("ignorada", foreground="#9ca3af")
        for evento in ("<Button-3>", "<Button-2>", "<Control-Button-1>"):
            self.tree.bind(evento, self._menu_linha)
        sy = ttk.Scrollbar(pv, orient="vertical", command=self.tree.yview)
        sx = ttk.Scrollbar(pv, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.tree.grid(row=1, column=0, sticky="nsew")
        sy.grid(row=1, column=1, sticky="ns")
        sx.grid(row=2, column=0, sticky="ew")
        ttk.Label(pv, textvariable=self.v_status, foreground="#b91c1c",
                  wraplength=760, justify="left").grid(row=3, column=0, sticky="w", pady=(4, 0))
        ttk.Label(pv, text="Selecione uma linha (ou clique com o botão direito) para definir o cabeçalho "
                           "e onde os dados começam.  Azul = cabeçalho · cinza = linhas ignoradas.",
                  foreground="#555", wraplength=760, justify="left").grid(row=4, column=0, sticky="w")

        lg = ttk.LabelFrame(dir_, text="Registro", padding=6)
        lg.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        lg.columnconfigure(0, weight=1)
        lg.rowconfigure(0, weight=1)
        self.txt_log = tk.Text(lg, height=8, state="disabled", wrap="word")
        sl = ttk.Scrollbar(lg, command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sl.set)
        self.txt_log.grid(row=0, column=0, sticky="nsew")
        sl.grid(row=0, column=1, sticky="ns")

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
        return messagebox.askyesno(
            "Alterações não salvas",
            f"O perfil «{self.perfil_atual}» tem alterações não salvas.\nDescartá-las?")

    def _ao_escolher_perfil(self, _evento=None):
        novo = self.cb_perfil.get()
        if novo == self.perfil_atual:
            return
        if not self._confirmar_descarte():
            self.cb_perfil.set(self.perfil_atual)
            return
        self._selecionar_perfil(novo)

    def _pedir_nome(self, titulo, inicial=""):
        nome = simpledialog.askstring(titulo, "Nome do perfil (ex.: nome do equipamento):",
                                      initialvalue=inicial, parent=self)
        nome = (nome or "").strip()
        return nome or None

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
        if not self.perfis:
            self.perfis["Novo perfil"] = Perfil(nome="Novo perfil")
        self._atualizar_lista_perfis()
        self._selecionar_perfil(sorted(self.perfis, key=str.lower)[0])

    def _atualizar_sujo(self):
        self.lbl_sujo.config(text="● alterações não salvas" if self._sujo else "")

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

    def _adicionar_pasta(self):
        pasta = filedialog.askdirectory(title="Selecione a pasta com os dados")
        if not pasta:
            return
        base = Path(pasta)
        itens = base.rglob("*") if self.v_recursivo.get() else base.iterdir()
        achados = [str(x) for x in itens
                   if x.is_file() and x.suffix.lower() in analise.EXTENSOES
                   and analise.NOME_PASTA_SAIDA not in x.relative_to(base).parts]
        if not achados:
            messagebox.showinfo("Nenhum arquivo", "Nenhum arquivo de dados encontrado nessa pasta.")
            return
        self._incluir(achados)

    def _incluir(self, caminhos):
        novos = [str(c) for c in caminhos if str(c) not in set(self.arquivos)]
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
        self.lb.delete(0, "end")
        for a in self.arquivos:
            self.lb.insert("end", a)
        self.v_contagem.set(f"{len(self.arquivos)} arquivo(s)")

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
        return self.arquivos[sel[0] if sel else 0]

    def _limpar_preview(self):
        self.bruto = None
        self.tree.delete(*self.tree.get_children())
        self.tree["columns"] = ()
        self._set_colunas([])

    def _atualizar_preview(self):
        """Relê o arquivo selecionado (conteúdo bruto) e redesenha o preview."""
        self._after_preview = None
        self._atualizar_texto_estrutura()
        caminho = self._arquivo_preview()
        if not caminho:
            self._limpar_preview()
            self.v_info.set("")
            self.v_status.set("Adicione arquivos para ver o preview.")
            return
        try:
            self.bruto = analise.ler_bruto(caminho, self._perfil_da_tela(), nrows=PREVIEW_LINHAS)
        except Exception as erro:
            self._limpar_preview()
            self.v_info.set(Path(caminho).name)
            self.v_status.set(f"Não foi possível ler o arquivo com estas configurações: {erro}")
            return
        self.v_info.set(f"{Path(caminho).name} — primeiras {len(self.bruto)} linhas")
        self._renderizar(manter_posicao=False)

    def _renderizar(self, manter_posicao=True):
        """Desenha o conteúdo bruto, destacando cabeçalho e linhas ignoradas."""
        if self.bruto is None:
            return
        perfil = self._perfil_da_tela()
        nomes = analise.nomes_colunas(self.bruto, perfil)
        topo = self.tree.yview()[0] if manter_posicao else 0
        sel = self.tree.selection() if manter_posicao else ()

        self.tree.delete(*self.tree.get_children())
        ids = ["n"] + [f"c{i}" for i in range(len(nomes))]
        self.tree["columns"] = ids
        self.tree.heading("n", text="Linha")
        self.tree.column("n", width=55, stretch=False, anchor="e")
        for i, nome in enumerate(nomes):
            self.tree.heading(ids[i + 1], text=nome, command=lambda n=nome: self._menu_coluna(n))
            self.tree.column(ids[i + 1], width=max(90, min(220, 9 * len(nome) + 30)),
                             stretch=False, anchor="w")
        for i, linha in enumerate(self.bruto.itertuples(index=False)):
            if i == perfil.linha_cabecalho:
                tags = ("cabecalho",)
            elif i < perfil.linha_dados:
                tags = ("ignorada",)
            else:
                tags = ()
            self.tree.insert("", "end", iid=str(i), tags=tags,
                             values=[i + 1] + [_fmt(v) for v in linha])
        self.tree.update_idletasks()
        self.tree.yview_moveto(topo)
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
        self._set_colunas(nomes)
        self._atualizar_titulos()

    # --- Definição da estrutura (cabeçalho / início dos dados) pelo preview

    def _atualizar_texto_estrutura(self):
        cab = (f"cabeçalho na linha {self.linha_cab + 1}" if self.linha_cab >= 0
               else "sem cabeçalho (colunas numeradas)")
        self.v_estrutura.set(f"Estrutura: {cab}; dados a partir da linha {self.linha_dados + 1}.")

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
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label=f"Linha {n}: é o cabeçalho (nomes das colunas)",
                         command=self._marcar_cabecalho)
        menu.add_command(label=f"Linha {n}: os dados começam aqui",
                         command=self._marcar_inicio_dados)
        menu.add_separator()
        menu.add_command(label="Sem cabeçalho", command=self._sem_cabecalho)
        menu.tk_popup(evento.x_root, evento.y_root)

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
                self.v_status.set("Colunas sugeridas automaticamente pelo nome — confira antes de analisar.")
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
        for i, nome in enumerate(self.colunas):
            marca = ("  ◄ " + ", ".join(papeis[nome])) if nome in papeis else ""
            self.tree.heading(f"c{i}", text=nome + marca)

    def _menu_coluna(self, nome):
        menu = tk.Menu(self, tearoff=0)
        for rotulo, var in (("Frequência", self.v_freq), ("Z' (real)", self.v_zr),
                            ("-Z'' (imaginário)", self.v_zi), ("Tempo", self.v_tempo),
                            ("Potencial", self.v_pot)):
            menu.add_command(label=f"Usar «{nome}» como {rotulo}",
                             command=lambda v=var: v.set(nome))
        menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    # ------------------------------------------------------------------
    # Análise

    def _analisar(self):
        if not self.arquivos:
            messagebox.showwarning("Aviso", "Adicione ao menos um arquivo.")
            return
        try:
            area = float(self.v_area.get().replace(",", "."))
            if area <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Erro", "Digite um valor numérico positivo para a área.")
            return

        perfil = self._perfil_da_tela(self.perfil_atual)
        problemas = analise.validar_perfil(perfil)
        if problemas:
            messagebox.showwarning("Colunas", "\n".join(problemas))
            return

        base = self.v_saida.get().strip()
        if not base or not Path(base).is_dir():
            messagebox.showwarning("Aviso", "Escolha uma pasta de saída válida.")
            return
        destino = Path(base) / analise.NOME_PASTA_SAIDA
        sobrescrever = False
        if destino.exists():
            if not messagebox.askyesno(
                    "Pasta existente",
                    f"A pasta\n{destino}\njá existe e será APAGADA e recriada. Continuar?"):
                return
            sobrescrever = True

        self.btn_analisar.config(state="disabled")
        self.btn_abrir.config(state="disabled")
        self.barra.config(value=0, maximum=1)
        self._log(f"--- Iniciando análise de {len(self.arquivos)} arquivo(s) ---")
        arquivos = list(self.arquivos)

        def trabalho():
            try:
                res = analise.processar(
                    arquivos, perfil, area, base,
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
        messagebox.showinfo(
            "Concluído",
            f"{resultado['ok']} arquivo(s) analisado(s), {resultado['falhas']} falha(s).\n\n"
            f"Resultados em:\n{resultado['pasta']}")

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
        self.txt_log.config(state="normal")
        self.txt_log.insert("end", texto + "\n")
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")


if __name__ == "__main__":
    Aplicativo().mainloop()
