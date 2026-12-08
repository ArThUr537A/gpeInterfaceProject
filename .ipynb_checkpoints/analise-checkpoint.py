"""Núcleo da análise GPE: leitura flexível de arquivos, cálculos e exportação.

Substitui o antigo main.py. Não depende de como o usuário organiza as pastas
nem do formato do arquivo: tudo é guiado por um Perfil (ver perfis.py).
"""
import os
import re
import shutil
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

NOME_PASTA_SAIDA = "dados_analisados"
EXTENSOES_TEXTO = {".csv", ".tsv", ".txt", ".dat"}
EXTENSOES_EXCEL = {".xlsx", ".xlsm", ".xls"}
EXTENSOES = EXTENSOES_TEXTO | EXTENSOES_EXCEL

# Ao adicionar uma pasta, qualquer arquivo é aceito (inclusive sem extensão ou com
# extensões próprias do equipamento), exceto estes tipos que claramente não são dados.
EXTENSOES_IGNORADAS = {
    ".py", ".pyc", ".pyw", ".exe", ".dll", ".bat", ".lnk", ".ini", ".db", ".tmp", ".log",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".svg", ".tif", ".tiff",
    ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".odt", ".zip", ".rar", ".7z", ".gz", ".tar",
}


def eh_arquivo_de_dados(caminho):
    """False para arquivos ocultos/temporários e tipos que claramente não são dados."""
    caminho = Path(caminho)
    nome = caminho.name
    if nome.startswith((".", "~$")) or nome.lower() in ("thumbs.db", "desktop.ini"):
        return False
    return caminho.suffix.lower() not in EXTENSOES_IGNORADAS


# ---------------------------------------------------------------------------
# Utilidades

def ordenar_natural(caminhos):
    """Ordena respeitando números (arq2 antes de arq10)."""
    def chave(s):
        return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]
    return sorted(caminhos, key=chave)


def _norm(texto):
    for velho, novo in (("´", "'"), ("`", "'"), ("’", "'"), ("′", "'"), ("″", "''")):
        texto = texto.replace(velho, novo)
    return texto.lower()


def sugerir_colunas(colunas):
    """Tenta adivinhar o papel de cada coluna pelo nome (apenas sugestão)."""
    sug = {"freq": "", "zr": "", "zi": "", "tempo": "", "pot": ""}
    for c in colunas:
        n = _norm(str(c))
        if not sug["freq"] and "freq" in n:
            sug["freq"] = c
        elif not sug["zi"] and ("z''" in n or 'z"' in n or "imag" in n or "zim" in n):
            sug["zi"] = c
        elif not sug["zr"] and ("z'" in n or "real" in n or "zre" in n):
            sug["zr"] = c
        elif not sug["tempo"] and ("time" in n or "tempo" in n):
            sug["tempo"] = c
        elif not sug["pot"] and any(k in n for k in ("potenc", "potential", "ewe", "voltage")):
            sug["pot"] = c
    return sug


def validar_perfil(perfil):
    """Lista de problemas no mapeamento de colunas (vazia se estiver ok)."""
    problemas = []
    for rotulo, col in (
        ("Frequência", perfil.col_frequencia),
        ("Z' (real)", perfil.col_zr),
        ("-Z'' (imaginário)", perfil.col_zi),
    ):
        if not col:
            problemas.append(f"Selecione a coluna de {rotulo}.")
    if perfil.linha_cabecalho >= perfil.linha_dados:
        problemas.append("O cabeçalho deve estar antes da primeira linha de dados.")
    usadas = [c for c in (perfil.col_frequencia, perfil.col_zr, perfil.col_zi,
                          perfil.col_tempo, perfil.col_potencial) if c]
    if len(set(usadas)) != len(usadas):
        problemas.append("A mesma coluna foi atribuída a mais de uma função.")
    return problemas


# ---------------------------------------------------------------------------
# Leitura

def _ler_linhas(caminho, encoding, nrows=None):
    codificacoes = ["utf-8-sig", "latin-1"] if encoding == "auto" else [encoding]
    ultimo_erro = None
    for enc in codificacoes:
        try:
            linhas = []
            with open(caminho, encoding=enc) as f:
                for i, linha in enumerate(f):
                    if nrows is not None and i >= nrows:
                        break
                    linhas.append(linha.rstrip("\r\n"))
            return linhas
        except UnicodeDecodeError as erro:
            ultimo_erro = erro
    raise ultimo_erro


def _separador_efetivo(linhas, sep):
    """Se o separador for 'auto', escolhe o que aparece de forma mais regular."""
    if sep != "auto":
        return sep
    amostra = [l for l in linhas if l.strip()][-200:]
    melhor, pontos = "ws", 0
    for cand in ("\t", ";", ",", "|"):
        contagens = Counter(l.count(cand) for l in amostra)
        for qtd, freq in contagens.items():
            if qtd > 0 and freq > pontos:
                melhor, pontos = cand, freq
    return melhor


def _dividir(linha, sep):
    partes = linha.split() if sep == "ws" else linha.split(sep)
    return [p.strip() or None for p in partes] or [None]


def ler_bruto(caminho, perfil, nrows=None):
    """Lê o arquivo SEM interpretar cabeçalho: cada linha do arquivo é uma
    linha do DataFrame e as colunas são numeradas 0, 1, 2..."""
    caminho = Path(caminho)
    if caminho.suffix.lower() in EXTENSOES_EXCEL:
        aba = (perfil.aba or "0").strip()
        aba = int(aba) if aba.isdigit() else aba
        df = pd.read_excel(caminho, sheet_name=aba, header=None, nrows=nrows)
    else:
        linhas = _ler_linhas(caminho, perfil.encoding, nrows)
        sep = _separador_efetivo(linhas, perfil.separador)
        df = pd.DataFrame([_dividir(l, sep) for l in linhas], dtype=object)
    df = df.dropna(axis=1, how="all")
    df.columns = range(df.shape[1])
    return df


def nomes_colunas(bruto, perfil):
    """Nomes das colunas a partir da linha de cabeçalho escolhida."""
    h = perfil.linha_cabecalho
    nomes = []
    for i in range(bruto.shape[1]):
        v = bruto.iat[h, i] if 0 <= h < len(bruto) else None
        nome = "" if pd.isna(v) else str(v).strip()
        nomes.append(nome or f"Coluna {i + 1}")
    vistos = {}
    for i, nome in enumerate(nomes):
        if nome in vistos:
            vistos[nome] += 1
            nomes[i] = f"{nome}.{vistos[nome]}"
        else:
            vistos[nome] = 0
    return nomes


def _converter(serie, decimal):
    """Converte a coluna para número quando todos os valores forem numéricos."""
    if pd.api.types.is_datetime64_any_dtype(serie):
        return serie
    texto = serie.map(lambda v: v.replace(",", ".") if decimal == "," and isinstance(v, str) else v)
    num = pd.to_numeric(texto, errors="coerce")
    return num if (num.notna() == serie.notna()).all() else serie


def aplicar_estrutura(bruto, perfil):
    """Aplica linha de cabeçalho / início dos dados e converte os números."""
    nomes = nomes_colunas(bruto, perfil)
    dados = bruto.iloc[max(0, perfil.linha_dados):].copy()
    dados.columns = nomes
    dados = dados.dropna(how="all")
    dados = dados.loc[:, dados.notna().any()].reset_index(drop=True)
    for col in dados.columns:
        dados[col] = _converter(dados[col], perfil.decimal)
    return dados


def ler_arquivo(caminho, perfil, nrows=None):
    """Lê um arquivo (csv/tsv/txt/xlsx/xls...) segundo o perfil."""
    return aplicar_estrutura(ler_bruto(caminho, perfil, nrows), perfil)


# ---------------------------------------------------------------------------
# Cálculos

def derivada(x, y):
    """Derivada numérica: diferença progressiva/regressiva nas pontas e
    diferença central (espaçamento não uniforme) no interior."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    d = np.full(len(x), np.nan)
    if len(x) < 2:
        return d
    with np.errstate(all="ignore"):
        d[0] = (y[1] - y[0]) / (x[1] - x[0])
        d[-1] = (y[-1] - y[-2]) / (x[-1] - x[-2])
        if len(x) > 2:
            d[1:-1] = (y[2:] - y[:-2]) / (x[2:] - x[:-2])
    return d


def _checar_colunas(df, perfil):
    pedidas = [perfil.col_frequencia, perfil.col_zr, perfil.col_zi,
               perfil.col_tempo, perfil.col_potencial]
    faltando = [c for c in pedidas if c and c not in df.columns]
    if faltando:
        raise ValueError(
            f"colunas não encontradas: {', '.join(faltando)} "
            f"(disponíveis: {', '.join(map(str, df.columns))})"
        )


def calcular_gpe(df, perfil, area):
    """Adiciona as colunas do método GPE ao DataFrame."""
    _checar_colunas(df, perfil)
    cf, cr, ci = perfil.col_frequencia, perfil.col_zr, perfil.col_zi

    df = df.copy()
    for col in (cf, cr, ci):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=[cf, cr, ci]).reset_index(drop=True)
    if len(df) < 3:
        raise ValueError(
            f"apenas {len(df)} linhas numéricas válidas nas colunas escolhidas "
            "(verifique colunas, separador e separador decimal)"
        )

    f = df[cf]
    zr = df[cr]
    zi = df[ci] * (-1 if perfil.zi_invertido else 1)  # -Z''

    with np.errstate(all="ignore"):
        w = 2 * np.pi * f
        logf = np.log10(f)
        logzi = np.log10(zi)
        d1 = pd.Series(derivada(logf, logzi), index=df.index)
        alfa = -d1
        qeff = np.sin(alfa * np.pi / 2) / (zi * w ** alfa)
        kappa = (qeff ** (1 / alfa)) / area
        beta = (1 - alfa) / alfa
        omega = zr ** ((1 - alfa) / alfa)
        c_eff = (1 / (w * zi)) / area
        c_gpe = ((qeff ** (1 / alfa)) * (zr ** ((1 - alfa) / alfa))) / area
        c_gen = alfa * c_gpe
        logomega = np.log10(omega)
        d2 = pd.Series(derivada(beta, logomega), index=df.index)

        df["logf"] = logf
        df["logZ``"] = logzi
        df["Derivative Y1"] = d1
        df["alfa"] = alfa
        df["Qeff"] = qeff
        df["kappa"] = kappa
        df["beta"] = beta
        df["omega"] = omega
        df["C_eff"] = c_eff
        df["C_gpe"] = c_gpe
        df["C_gen"] = c_gen
        df["logomega"] = logomega
        df["Derivative Y2"] = d2
        df["logz´"] = np.log10(zr)
        df["Z´norm"] = zr * area
        df["z´´norm"] = zi * area
        df["1/freq"] = f ** (-1)

    if perfil.col_potencial and perfil.col_potencial != "Potencial (V)":
        df = df.rename(columns={perfil.col_potencial: "Potencial (V)"})
    return df


def _chave_tempo(serie):
    num = pd.to_numeric(serie, errors="coerce")
    if num.notna().all():
        return num
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        datas = pd.to_datetime(serie, errors="coerce")
    return datas if datas.notna().all() else serie.astype(str)


def _nome_unico(pasta, base, extensao):
    nome, k = f"{base}{extensao}", 2
    while (pasta / nome).exists():
        nome = f"{base}_{k}{extensao}"
        k += 1
    return nome


# ---------------------------------------------------------------------------
# Processamento completo

def processar(arquivos, perfil, area, pasta_base, log=print, progresso=None,
              sobrescrever=False):
    """Analisa os arquivos e grava os resultados em <pasta_base>/dados_analisados.

    Retorna dict com 'pasta', 'ok' e 'falhas'.
    """
    saida = Path(pasta_base) / NOME_PASTA_SAIDA
    if saida.exists():
        if not sobrescrever:
            raise FileExistsError(f"A pasta {saida} já existe.")
        shutil.rmtree(saida)
    saida.mkdir(parents=True)

    total = len(arquivos) + 1
    resultados, falhas = [], 0

    # 1) Cálculo por arquivo
    for i, caminho in enumerate(arquivos, 1):
        caminho = Path(caminho)
        try:
            df = calcular_gpe(ler_arquivo(caminho, perfil), perfil, area)
            nome_saida = _nome_unico(saida, caminho.stem, ".tsv")
            df.to_csv(saida / nome_saida, sep="\t", index=False)
            resultados.append((caminho.name, df))
            log(f"✓ {caminho.name}  ({len(df)} pontos)")
        except Exception as erro:
            falhas += 1
            log(f"✗ {caminho.name}: {erro}")
        if progresso:
            progresso(i, total)

    if not resultados:
        raise RuntimeError("Nenhum arquivo pôde ser processado.")

    # 2) Extração em frequência (um arquivo por ponto de frequência)
    log("Extraindo dados por frequência...")
    dfs = [d for _, d in resultados]
    nomes = [n for n, _ in resultados]
    tamanhos = {len(d) for d in dfs}
    n_pontos = min(tamanhos)
    if len(tamanhos) > 1:
        log(f"⚠ Arquivos com números de pontos diferentes; usando os {n_pontos} primeiros.")

    dir_freq = saida / "Freq"
    dir_freq.mkdir()
    for j in range(n_pontos):
        bloco = pd.concat([d.iloc[[j]] for d in dfs], ignore_index=True)
        bloco.insert(0, "Arquivo", nomes)
        if perfil.col_tempo:
            bloco = bloco.sort_values(by=perfil.col_tempo, key=_chave_tempo,
                                      kind="stable")
        freq = bloco[perfil.col_frequencia].mean()
        nome = _nome_unico(dir_freq, f"freq{freq:.2f}", ".tsv")
        bloco.to_csv(dir_freq / nome, sep="\t", index=False)

    if progresso:
        progresso(total, total)
    log(f"Concluído. Resultados em: {saida}")
    return {"pasta": saida, "ok": len(resultados), "falhas": falhas}


def agrupar_por_pasta(arquivos):
    """Agrupa os arquivos pela pasta onde estão: [(pasta, [arquivos])], pastas em ordem natural."""
    grupos = {}
    for a in arquivos:
        grupos.setdefault(str(Path(a).parent), []).append(a)
    return [(pasta, grupos[pasta]) for pasta in ordenar_natural(grupos)]


def processar_grupos(grupos, perfil, area, log=print, progresso=None, sobrescrever=False):
    """Analisa vários grupos de forma independente.

    grupos: lista de (pasta_base, [arquivos]). Cada grupo gera a sua própria
    <pasta_base>/dados_analisados (inclusive a extração por frequência).
    Um grupo que falhe não impede os demais.
    """
    total = sum(len(arqs) + 1 for _, arqs in grupos)
    feitos, ok, falhas, pastas = 0, 0, 0, []

    for pasta_base, arquivos in grupos:
        if len(grupos) > 1:
            log(f"▶ {pasta_base}")

        def prog(i, _n, base=feitos):
            if progresso:
                progresso(base + i, total)

        try:
            res = processar(arquivos, perfil, area, pasta_base, log=log,
                            progresso=prog, sobrescrever=sobrescrever)
            ok += res["ok"]
            falhas += res["falhas"]
            pastas.append(res["pasta"])
        except Exception as erro:
            falhas += len(arquivos)
            log(f"✗ {pasta_base}: {erro}")
        feitos += len(arquivos) + 1
        if progresso:
            progresso(feitos, total)

    if not pastas:
        raise RuntimeError("Nenhuma pasta pôde ser analisada.")
    pasta = pastas[0]
    if len(pastas) > 1:
        try:
            pasta = Path(os.path.commonpath([str(g[0]) for g in grupos]))
        except ValueError:  # unidades diferentes (Windows)
            pass
    return {"pasta": pasta, "pastas": pastas, "ok": ok, "falhas": falhas}
