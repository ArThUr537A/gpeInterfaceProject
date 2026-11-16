# Importação das Bibliotecas
import pandas as pd 
import os
import numpy as np
import shutil


# -----------------------------------------------------------------------------------------------------------------
# Funções


def derivada(dframe, name, dx, dy):
    ultima_linha = dframe.shape[0]
    dframe[name] = np.nan
    dframe.at[0, name] = (dframe.at[1, dy] - dframe.at[0, dy]) / (dframe.at[1, dx] - dframe.at[0, dx])
    dframe.at[ultima_linha - 1, name] = (dframe.at[ultima_linha - 1, dy] - dframe.at[ultima_linha - 2, dy]) / (
            dframe.at[ultima_linha - 1, dx] - dframe.at[ultima_linha - 2, dx])
    for linha in range(1, ultima_linha - 1):
        dframe.at[linha, name] = (dframe.at[linha + 1, dy] - dframe.at[linha - 1, dy]) / (
                dframe.at[linha + 1, dx] - dframe.at[linha - 1, dx])


# -----------------------------------------------------------------------------------------------------------------
# Interface


# Apresentação:
print(f'🧪🧑‍🔬{"<<<< "}{"Análise GPE":^}{" >>>>"}👩‍🔬⚗️')
print('=-' * 24)

# -----------------------------------------------------------------------------------------------------------------
# Requisição dos dados e Validação:
while True:
    diretorio = str(input('Qual o diretório que contém os arquivos?: '))
    if os.path.isdir(diretorio) is True:
        break
    else:
        print("Diretório inválido! Tente Novamente!")

while True:
    area = str(input('Qual é o valor da área? (cm\u00B2): '))

    try:
        if ',' in area:
            area = float(area.replace(',', '.'))
            break
        elif '.' in area:
            area = float(area)
            break
        area = float(area)
        break
    except ValueError:
        print("Valor inválido! Tente Novamente!")
observacoes = str(input("OBS: "))

# -----------------------------------------------------------------------------------------------------------------
# Criação dos diretórios:
if os.path.isdir(diretorio + r'/dados_analisados') is True:
    print("O diretório dados_analisados já existe!")
    input("Aperte enter para sobrepor o diretório já existente")
    shutil.rmtree(diretorio + r'/dados_analisados')
listadados = os.listdir(diretorio)
dir_Dados_Analisados = diretorio + fr'/dados_analisados'
os.mkdir(diretorio + fr'/dados_analisados')
# os.mkdir(dir_Dados_Analisados + fr'\Freq')

# -----------------------------------------------------------------------------------------------------------------
# Cálculos das novas colunas do método GPE:
for arquivo in listadados:
    dados_df = pd.read_csv(diretorio + f'/{arquivo}', sep='\t', skiprows=1)
    dados_df['logf'] = np.log10(dados_df['Frequency (Hz)'])
    dados_df['logZ``'] = np.log10(dados_df["-Z'' (Ω)"])
    #dados_df['Column 8'] = dados_df["Column 8"][0]
    dados_df.rename(columns={'Column 8': 'Potencial (V)'}, inplace=True)
    derivada(dados_df, 'Derivative Y1', 'logf', 'logZ``')
    dados_df['alfa'] = (-1) * dados_df['Derivative Y1']
    dados_df['Qeff'] = (np.sin(dados_df['alfa'] * np.pi / 2)) / (
            dados_df["-Z'' (Ω)"] * (2 * np.pi * dados_df['Frequency (Hz)']) ** dados_df['alfa'])
    dados_df['kappa'] = (dados_df['Qeff'] ** (1 / dados_df['alfa'])) / area
    dados_df['beta'] = (1 - dados_df['alfa']) / dados_df['alfa']
    dados_df['omega'] = dados_df["Z' (Ω)"] ** ((1 - dados_df['alfa']) / dados_df['alfa'])
    dados_df['C_eff'] = (1 / ((2 * np.pi * dados_df['Frequency (Hz)']) * dados_df["-Z'' (Ω)"])) / area
    dados_df['C_gpe'] = ((dados_df['Qeff'] ** (1 / dados_df['alfa'])) * (
            dados_df["Z' (Ω)"] ** ((1 - dados_df['alfa']) / dados_df['alfa']))) / area
    dados_df['C_gen'] = dados_df['alfa'] * dados_df['C_gpe']
    dados_df['logomega'] = np.log10(dados_df['omega'])
    derivada(dados_df, 'Derivative Y2', 'beta', 'logomega')
    dados_df['logz´'] = np.log10(dados_df["Z' (Ω)"])
    dados_df['Z´norm'] = dados_df["Z' (Ω)"] * area
    dados_df['z´´norm'] = dados_df["-Z'' (Ω)"] * area
    dados_df['1/freq'] = dados_df['Frequency (Hz)'] ** (-1)
    dados_df.to_csv(dir_Dados_Analisados + fr'/{arquivo}', sep='\t', index=False)
# -----------------------------------------------------------------------------------------------------------------

# Extração em Frequência

dados_analisados = os.listdir(dir_Dados_Analisados)
dfs_Dados_Analisados = []

for arquivo in dados_analisados:
    df = pd.read_csv(dir_Dados_Analisados + f'/{arquivo}', sep='\t')
    dfs_Dados_Analisados.append(df)

os.mkdir(dir_Dados_Analisados + fr'/Freq')

for j in range(0, dfs_Dados_Analisados[0].shape[0]):
    df_Freq = pd.DataFrame()
    for i in range(0, len(dados_analisados)):
        linha = pd.DataFrame([dfs_Dados_Analisados[i].iloc[j]])
        df_Freq = pd.concat([df_Freq, linha], ignore_index=True)
    df_Freq = df_Freq.sort_values(by='Time (s)')
    df_Freq.to_csv(dir_Dados_Analisados + fr'/Freq' + fr'/freq{df_Freq.iloc[1, 1]:.2f}', sep='\t', index=False)
# -----------------------------------------------------------------------------------------------------------------
# Informações da Medida

with open(dir_Dados_Analisados + fr'/info.txt', 'w') as f:
    f.write(f'Aréa: {area}\n')
    f.write(f'OBS: {observacoes}')
