"""Gerenciamento de perfis de leitura de dados.

Cada perfil descreve como ler os arquivos de um equipamento (separador,
decimal, cabeçalho...) e quais colunas correspondem a frequência, Z', -Z'',
tempo e potencial. Os perfis ficam salvos em um JSON na pasta do usuário.
"""
import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

PASTA_CONFIG = Path.home() / ".analise_gpe"
ARQUIVO_PERFIS = PASTA_CONFIG / "perfis.json"


@dataclass
class Perfil:
    nome: str = ""
    # Formato de leitura
    separador: str = "auto"      # "auto", "\t", ",", ";" ou "ws" (espaços)
    linha_cabecalho: int = 0     # linha (a partir de 0) com os nomes das colunas; -1 = sem cabeçalho
    linha_dados: int = 1         # primeira linha de dados (a partir de 0)
    decimal: str = "."
    encoding: str = "auto"
    aba: str = "0"               # só para Excel (índice ou nome da aba)
    # Mapeamento de colunas (nome da coluna no arquivo)
    col_frequencia: str = ""
    col_zr: str = ""             # Z'
    col_zi: str = ""             # -Z'' (ou Z'' se zi_invertido=True)
    zi_invertido: bool = False   # True: a coluna contém Z'' e o sinal será invertido
    col_tempo: str = ""          # opcional
    col_potencial: str = ""      # opcional

    def para_dict(self):
        return asdict(self)

    @classmethod
    def de_dict(cls, dados):
        dados = dict(dados)
        if "linhas_ignoradas" in dados:  # perfis salvos no formato antigo
            skip = int(dados.pop("linhas_ignoradas"))
            tem = dados.pop("tem_cabecalho", True)
            dados.setdefault("linha_cabecalho", skip if tem else -1)
            dados.setdefault("linha_dados", skip + 1 if tem else skip)
        validos = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in dados.items() if k in validos})


def perfil_padrao():
    """Perfil equivalente ao formato que o programa original esperava."""
    return Perfil(
        nome="Equipamento original",
        separador="\t",
        linha_cabecalho=1,
        linha_dados=2,
        decimal=".",
        col_frequencia="Frequency (Hz)",
        col_zr="Z' (Ω)",
        col_zi="-Z'' (Ω)",
        col_tempo="Time (s)",
        col_potencial="Column 8",
    )


def carregar():
    """Retorna ({nome: Perfil}, nome_do_último_perfil_usado)."""
    try:
        dados = json.loads(ARQUIVO_PERFIS.read_text(encoding="utf-8"))
        perfis = {
            nome: Perfil.de_dict({**d, "nome": nome})
            for nome, d in dados.get("perfis", {}).items()
        }
        ultimo = dados.get("ultimo", "")
    except (FileNotFoundError, ValueError, AttributeError, TypeError):
        perfis, ultimo = {}, ""

    if not perfis:
        padrao = perfil_padrao()
        perfis, ultimo = {padrao.nome: padrao}, padrao.nome
        salvar(perfis, ultimo)
    return perfis, ultimo


def salvar(perfis, ultimo=""):
    PASTA_CONFIG.mkdir(parents=True, exist_ok=True)
    dados = {
        "ultimo": ultimo,
        "perfis": {nome: p.para_dict() for nome, p in perfis.items()},
    }
    ARQUIVO_PERFIS.write_text(
        json.dumps(dados, indent=2, ensure_ascii=False), encoding="utf-8"
    )
