#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Script standalone para calcular satisfação de stakeholders a partir de:
- comparativo_cenarios.json (gerado pelo comparar_metricas)
- CSVs na pasta raiz com padrão: Stakeholder_*.csv

Saída:
- output_json/scripts_gmat_completos/indice_satisfacao.json
- arquivos por stakeholder: output_json/scripts_gmat_completos/<Stakeholder>_Satisfacao.json
"""

import os
import re
import json
from typing import Dict, Any, List, Optional
import pandas as pd
import unicodedata

# === Caminhos padrão (ajuste se necessário) ===
PASTA_CENARIOS_PADRAO = os.path.join("output_json", "scripts_gmat_completos")
ARQUIVO_COMPARATIVO  = "comparativo_cenarios.json"

# === Mapeamento de interesses → caminho da métrica no comparativo ===
# Use estes nomes (lado esquerdo) na coluna "Interesse" ou deixe a coluna "Metrica" vazia
# para o script usar o caminho da métrica (lado direito) automaticamente.
MAPA_METRICAS: Dict[str, str] = {
    # ---- Revisitas (globais) ----
    "Tempo máximo revisita": "por_cenario/RevisitaMaxSemRevisita_d",
    "Tempo médio revisita":  "por_cenario/RevisitaMedia_d",

    # ---- Cobertura / Confiabilidade ----
    "Cobertura percentual":  "por_cenario/CoberturaUsuarios_pct",
    "Confiabilidade":        "por_cenario/Confiabilidade_pct",

    # ---- Diversidade ----
    "Diversidade (caminhos média)": "por_cenario/DiversidadeCaminhosMedia",
    "Diversidade (enlaces abs)":    "por_cenario/DiversidadeEnlacesAbs",
    "Diversidade (enlaces pct)":    "por_cenario/DiversidadeEnlaces_pct",
    "Diversidade (satélites)":      "por_cenario/DiversidadeSatelites",
    "Diversidade (usuários)":       "por_cenario/DiversidadeUsuarios",

    # ---- Eficiência / Utilização / Ociosidade ----
    "Eficiência de recepção (%)": "por_cenario/EficienciaRecepcao_pct",
    "Taxa de utilização total (%)": "por_cenario/TaxaUtilizacaoTotal_pct",
    "Percentual ocioso (%)":        "por_cenario/PercentualOcioso_pct",

    # ---- Interseções / Comunicação ----
    "Interseções múltiplas total (dias)": "por_cenario/IntersecoesMultiplasTotal_d",
    "Interseções múltiplas total (%)":    "por_cenario/IntersecoesMultiplasTotal_pct",
    "Tempo comunicação solo total (dias)": "por_cenario/TempoComunicacaoSoloTotal_d",
    "Tempo interseção entre estações (dias)": "por_cenario/TempoIntersecaoEntreEstacoes_d",
    "Tempo interseção solo-usuário total (dias)": "por_cenario/TempoIntersecaoSoloUsuarioTotal_d",
    "Tempo interseção total (dias)": "por_cenario/TempoIntersecaoTotal_d",
    "Tempo ocioso (dias)": "por_cenario/TempoOcioso_d",

    # ---- Volume ----
    # Média por dia (chave com subnível "d" no comparativo)
    "Volume (médio) B/d": "por_cenario/VolumeMedio_B/d",
    # Total agregado (por cenário)
    "Volume retransmitido": "por_cenario/VolumeTotal_B",   # solicitado por você
    "Volume total (B)":     "por_cenario/VolumeTotal_B",

    # ---- Casos específicos já usados nos CSVs (garantia) ----
    "Participação": "constante_T",
    "Participacao": "constante_T",

    # ---- Aliases “alternativos” por segurança (mesma métrica, outros rótulos de interesse) ----
    "Diversidade": "por_cenario/DiversidadeSatelites",
    "Volume":      "por_cenario/VolumeMedio_B/d",
}

# === Aliases de caminhos vindos do CSV → caminho correto do comparativo ===
# Normaliza nomes que chegam com '.' vs '/' e corrige variantes como *_proxy_*.
ALIASES_METRICAS: Dict[str, str] = {
    # Cobertura
    "por_cenario.CoberturaUsuarios_pct": "por_cenario/CoberturaUsuarios_pct",

    # Confiabilidade (alguns CSVs usam "_proxy")
    "por_cenario/Confiabilidade_proxy_pct": "por_cenario/Confiabilidade_pct",
    "por_cenario.Confiabilidade_proxy_pct": "por_cenario/Confiabilidade_pct",
    "por_cenario.Confiabilidade_pct":       "por_cenario/Confiabilidade_pct",

    # Diversidades
    "por_cenario.DiversidadeCaminhosMedia": "por_cenario/DiversidadeCaminhosMedia",
    "por_cenario.DiversidadeEnlacesAbs":    "por_cenario/DiversidadeEnlacesAbs",
    "por_cenario.DiversidadeEnlaces_pct":   "por_cenario/DiversidadeEnlaces_pct",
    "por_cenario.DiversidadeSatelites":     "por_cenario/DiversidadeSatelites",
    "por_cenario.DiversidadeUsuarios":      "por_cenario/DiversidadeUsuarios",

    # Eficiência / Utilização / Ociosidade
    "por_cenario.EficienciaRecepcao_pct":      "por_cenario/EficienciaRecepcao_pct",
    "por_cenario.TaxaUtilizacaoTotal_pct":     "por_cenario/TaxaUtilizacaoTotal_pct",
    "por_cenario.PercentualOcioso_pct":        "por_cenario/PercentualOcioso_pct",

    # Interseções / Comunicação
    "por_cenario.IntersecoesMultiplasTotal_d":   "por_cenario/IntersecoesMultiplasTotal_d",
    "por_cenario.IntersecoesMultiplasTotal_pct": "por_cenario/IntersecoesMultiplasTotal_pct",
    "por_cenario.TempoComunicacaoSoloTotal_d":   "por_cenario/TempoComunicacaoSoloTotal_d",
    "por_cenario.TempoIntersecaoEntreEstacoes_d":"por_cenario/TempoIntersecaoEntreEstacoes_d",
    "por_cenario.TempoIntersecaoSoloUsuarioTotal_d":"por_cenario/TempoIntersecaoSoloUsuarioTotal_d",
    "por_cenario.TempoIntersecaoTotal_d":       "por_cenario/TempoIntersecaoTotal_d",
    "por_cenario.TempoOcioso_d":                "por_cenario/TempoOcioso_d",

    # Revisitas (globais)
    "por_cenario.RevisitaMaxSemRevisita_d": "por_cenario/RevisitaMaxSemRevisita_d",
    "por_cenario.RevisitaMedia_d":          "por_cenario/RevisitaMedia_d",

    # Volume
    "por_cenario.VolumeMedio_B/d": "por_cenario/VolumeMedio_B/d",
    "por_cenario.VolumeTotal_B":   "por_cenario/VolumeTotal_B",
}
# ============== Utilitários ==============

def ler_csv_robusto(path: str) -> pd.DataFrame:
    """Lê CSV com detecção de separador e fallback de encoding; normaliza nomes; remove linhas sem 'Interesse'."""
    try:
        df = pd.read_csv(path, sep=None, engine="python", encoding="utf-8-sig")
    except UnicodeDecodeError:
        df = pd.read_csv(path, sep=None, engine="python", encoding="latin-1")

    # Normaliza nomes de colunas
    df.columns = [c.strip().replace(" ", "_") for c in df.columns]
    # Remove linhas sem Interesse
    col_int = next((c for c in df.columns if c.lower() == "interesse"), None)
    if col_int:
        df = df[~df[col_int].isna()].copy()
    return df


def parse_num(x: Any) -> Optional[float]:
    """Converte valores com vírgula, % e 'NA' para float (None se não der)."""
    if x is None:
        return None
    if isinstance(x, float) and pd.isna(x):
        return None
    s = str(x).strip()
    if s == "" or s.upper() == "NA":
        return None

    pct = s.endswith("%")
    if pct:
        s = s[:-1].strip()

    # Se tem vírgula decimal (pt-BR) e não tem ponto, troca
    if s.count(",") >= 1 and s.count(".") == 0:
        s = s.replace(".", "").replace(",", ".")

    try:
        v = float(s)
        return v / 100.0 if pct else v
    except ValueError:
        return None

def _any_leaf_has_cenario_val(d: dict, nome_cenario: str) -> bool:
    """Percorre um dict aninhado e retorna True se achar algum nó do tipo
    {..., <Cenario_X>: {"valor": num|None, ...}, ...} com 'valor' não None.
    """
    if not isinstance(d, dict):
        return False
    # caso 'd' já seja o nó folha por cenário
    entry = d.get(nome_cenario)
    if isinstance(entry, dict) and entry.get("valor") is not None:
        return True
    # senão, desce
    for v in d.values():
        if isinstance(v, dict) and _any_leaf_has_cenario_val(v, nome_cenario):
            return True
    return False


def relacao_presente_no_cenario(comparativo: dict, relacao: str, nome_cenario: str) -> bool:
    """Retorna True se a 'relacao' (estação ou satélite) tiver pelo menos UMA métrica
    com valor não nulo para 'nome_cenario'."""
    # por_estacao
    node_est = comparativo.get("por_estacao", {}).get(relacao)
    if isinstance(node_est, dict) and _any_leaf_has_cenario_val(node_est, nome_cenario):
        return True

    # por_spacecraft
    node_sc = comparativo.get("por_spacecraft", {}).get(relacao)
    if isinstance(node_sc, dict) and _any_leaf_has_cenario_val(node_sc, nome_cenario):
        return True

    return False


def get_valor_metrica(comparativo: dict, metrica_path: str, nome_cenario: str, relacao: Optional[str] = None) -> Optional[float]:
    """
    Retorna o valor numérico da métrica para um cenário, aceitando caminhos:
      - "por_cenario/…"
      - "por_estacao/<ESTACAO>/…"
      - "por_spacecraft/<SAT>/…"
    Se 'relacao' vier no CSV, ela indica o nó a usar em por_estacao ou por_spacecraft.
    Também aceita caminhos com '.' em vez de '/' e remove prefixos redundantes.
    """
    if not metrica_path:
        return None

    # Constantes (a lógica principal já trata, aqui apenas proteção extra)
    mlow = str(metrica_path).strip().lower()
    if mlow in ("constante_t", "constante_f"):
        return 1.0 if "t" in mlow else 0.0

    # Normaliza aliases (pontos → barras, proxy → definitivo etc.)
    metrica_path = ALIASES_METRICAS.get(metrica_path, metrica_path)
    metrica_path = metrica_path.replace(".", "/")

    parts = [p for p in metrica_path.split("/") if p]

    # Se veio uma 'Relacao' no CSV, vamos usá-la para decidir a seção.
    # Ex.: Relacao="EMMN"  → procurar em comparativo["por_estacao"]["EMMN"]
    #     Relacao="SCD1"   → se existir em por_spacecraft, usar lá.
    if relacao:
        relacao = relacao.strip()
        # Se caminho inclui "por_estacao/<relacao>/...", removemos esse prefixo redundante
        if len(parts) >= 3 and parts[0] == "por_estacao" and parts[1] == relacao:
            parts = parts[2:]
        # Idem para por_spacecraft/<relacao>/...
        if len(parts) >= 3 and parts[0] == "por_spacecraft" and parts[1] == relacao:
            parts = parts[2:]

        # Tenta por_estacao
        nodo_est = comparativo.get("por_estacao", {}).get(relacao)
        if isinstance(nodo_est, dict):
            folha = nodo_est
        else:
            # Tenta por_spacecraft
            nodo_sc = comparativo.get("por_spacecraft", {}).get(relacao)
            if isinstance(nodo_sc, dict):
                folha = nodo_sc
            else:
                # Relação não existe neste comparativo
                return None

        # Agora, em 'folha' esperamos chaves do tipo: MetricKey → { Cenario_X: {valor, difMinimo_pct} }
        # 'parts' deve conter apenas o nome da métrica (e subníveis, ex.: "Revisita/PI/max" se for o caso).
        # Navega até a folha de métricas.
        cur = folha
        for p in parts:
            if not isinstance(cur, dict) or p not in cur:
                return None
            cur = cur[p]

        if not isinstance(cur, dict):
            return None
        entry = cur.get(nome_cenario)
        if isinstance(entry, dict):
            return entry.get("valor")
        return None

    # Sem 'Relacao': usar caminho completo, tentando se começa com por_cenario / por_estacao / por_spacecraft.
    if not parts:
        return None

    root_key = parts[0]
    rest = parts[1:]

    if root_key in ("por_cenario", "por_estacao", "por_spacecraft"):
        cur = comparativo.get(root_key, {})
        # Nota: para por_estacao/por_spacecraft sem 'Relacao', o caminho deve incluir o nome (ex.: por_estacao/EMMN/Metric)
        for p in rest:
            if not isinstance(cur, dict) or p not in cur:
                return None
            cur = cur[p]
        if not isinstance(cur, dict):
            return None
        entry = cur.get(nome_cenario)
        if isinstance(entry, dict):
            return entry.get("valor")
        return None

    # Compatibilidade: se não veio seção, assume por_cenario/<path>
    cur = comparativo.get("por_cenario", {})
    for p in parts:
        if not isinstance(cur, dict) or p not in cur:
            return None
        cur = cur[p]
    if not isinstance(cur, dict):
        return None
    entry = cur.get(nome_cenario)
    if isinstance(entry, dict):
        return entry.get("valor")
    return None






def satisfacao_por_reta(x, S_max, S_min, x_Smax, x_Smin):
    """piecewise linear com saturação nas extremidades; suporta preferência crescente/decrescente."""
    # faltando algo essencial
    if x is None or S_max is None or S_min is None or x_Smax is None or x_Smin is None:
        return None
    try:
        x = float(x)
        S_max = float(S_max); S_min = float(S_min)
        x_Smax = float(x_Smax); x_Smin = float(x_Smin)
    except Exception:
        return None

    if x_Smax == x_Smin:
        return S_max if x >= x_Smax else S_min

    crescente = x_Smax >= x_Smin
    lo = x_Smin if crescente else x_Smax
    hi = x_Smax if crescente else x_Smin

    if x <= lo:
        return S_min if crescente else S_max
    if x >= hi:
        return S_max if crescente else S_min

    if crescente:
        return S_min + (x - x_Smin) * (S_max - S_min) / (x_Smax - x_Smin)
    else:
        return S_max + (x - x_Smax) * (S_min - S_max) / (x_Smin - x_Smax)



def detectar_constante(row: Dict[str, Any], metrica_path: Optional[str]) -> Optional[bool]:
    """
    Detecta se a linha define uma satisfação constante (True/False).
    Retorna:
      True  -> constante_T / T / TRUE / 1 / Sim
      False -> constante_F / F / FALSE / 0 / Nao/Não
      None  -> não é constante
    """
    def _tok(v: Any) -> Optional[bool]:
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return None
        s = str(v).strip().lower()
        if s in {"constante_t", "t", "true", "1", "sim"}:
            return True
        if s in {"constante_f", "f", "false", "0", "nao", "não"}:
            return False
        return None

    # 1) Tenta pelo conteúdo da coluna 'Metrica' (metrica_path)
    hit = _tok(metrica_path)
    if hit is not None:
        return hit

    # 2) Tenta pela coluna 'Medida' (se existir)
    for k in row.keys():
        if str(k).strip().lower() == "medida":
            hit = _tok(row.get(k))
            if hit is not None:
                return hit

    # 3) Campos alternativos comuns
    for cand in ("constante", "const", "fixar"):
        for k in row.keys():
            if str(k).strip().lower() == cand:
                hit = _tok(row.get(k))
                if hit is not None:
                    return hit

    return None




def extrair_texto(row: Dict[str, Any], nome: str) -> Optional[str]:
    """Pega coluna por nome (tolerante a variações)."""
    for k in row.keys():
        if k.lower() == nome.lower():
            v = row.get(k)
            if v is None or (isinstance(v, float) and pd.isna(v)):
                return None
            s = str(v).strip()
            return s if s != "" else None
    return None


def extrair_num(row: Dict[str, Any], nome: str) -> Optional[float]:
    """Lê coluna como número usando parse_num."""
    for k in row.keys():
        if k.lower() == nome.lower():
            return parse_num(row.get(k))
    return None


def _norm_txt(s):
    if s is None:
        return ""
    s = str(s)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    return re.sub(r"[^a-z0-9]", "", s)

def _tok_bool(v):
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in {"constante_t", "t", "true", "1", "sim"}:
        return True
    if s in {"constante_f", "f", "false", "0", "nao", "não"}:
        return False
    return None

def detectar_constante(row, metrica_path, interesse=None):
    """
    Retorna True/False se a linha indicar constante; None caso contrário.
    Checa: Metrica, Medida, Constante/Const/Fixar e, como fallback,
    o nome do interesse ('Participacao' => True).
    """
    # 1) pelo conteúdo da própria coluna 'Metrica'
    hit = _tok_bool(metrica_path)
    if hit is not None:
        return hit

    # 2) por colunas comuns
    for key in row.keys():
        k = str(key).strip().lower()
        if k in {"medida", "constante", "const", "fixar"}:
            hit = _tok_bool(row.get(key))
            if hit is not None:
                return hit

    # 3) fallback por nome do interesse
    if interesse is not None and _norm_txt(interesse) == "participacao":
        return True

    return None

def _clean_metric_name(name: str) -> str:
    """
    Remove prefixos conhecidos 'por_cenario.' / 'por_cenario/' e 'cenario.' / 'cenario/'.
    Mantém '/' internos que são parte do nome (ex.: 'VolumeMedio_B/d').
    """
    if not isinstance(name, str):
        return name
    s = name.strip()

    prefixes = ("por_cenario.", "por_cenario/", "cenario.", "cenario/")
    lower = s.lower()
    for pref in prefixes:
        if lower.startswith(pref):
            return s[len(pref):]  # remove só o prefixo inicial

    return s

def gerar_relatorio_satisfacao_txt(
    resultados: Dict[str, Any],
    pasta_saida: str,
    nome_arquivo: str = "Relatorio_Satisfacao_Stakeholders.txt",
) -> None:
    """
    Relatório TXT por stakeholder:
    Linha = Interesse (métrica)
    Colunas fixas: S_max | S_min | x_Smax | x_Smin
    Colunas por cenário: "Medida/Satisfação"
    - Se for constante (Metrica = True/False), imprimir "constante" em todas as células da linha.
    """
    import os
    from datetime import datetime

    # ===== LAYOUT =====
    W_INT   = 40   # largura da coluna do interesse
    W_PARAM = 15   # largura das colunas S_max/S_min/x_Smax/x_Smin
    W_CELL  = 25   # largura de cada coluna de cenário (mostra "Medida/Satisfação")
    SEP     = "-"  # char do separador

    def fmt_num(x, casas=3):
        if x is None:
            return "NA".ljust(W_PARAM)
        try:
            return f"{float(x):.{casas}f}".ljust(W_PARAM)
        except Exception:
            return "NA".ljust(W_PARAM)

    def fmt_pair(valor, satisf, casas_val=3, casas_sat=3):
        # "valor/satisf" dentro de W_CELL
        if valor is None and satisf is None:
            s = "NA/NA"
        elif valor is None:
            try:
                s = f"NA/{float(satisf):.{casas_sat}f}"
            except Exception:
                s = "NA/NA"
        elif satisf is None:
            try:
                s = f"{float(valor):.{casas_val}f}/NA"
            except Exception:
                s = "NA/NA"
        else:
            try:
                s = f"{float(valor):.{casas_val}f}/{float(satisf):.{casas_sat}f}"
            except Exception:
                s = "NA/NA"
        return s[:W_CELL].ljust(W_CELL)

    def rule(ncen):
        return SEP * (W_INT + 4*W_PARAM + ncen*W_CELL) + "\n"

    # ===== dados base =====
    if not resultados:
        print("[WARN] Relatório: nenhum resultado para imprimir.")
        return

    # tenta pegar cenários a partir do primeiro stakeholder
    first = next(iter(resultados.values()))
    cenarios = first.get("Cenarios", [])
    if not cenarios:
        print("[WARN] Relatório: lista de cenários ausente.")
        return

    # ===== arquivo de saída =====
    os.makedirs(pasta_saida, exist_ok=True)
    path_out = os.path.join(pasta_saida, nome_arquivo)

    with open(path_out, "w", encoding="utf-8") as f:
        # cabeçalho
        f.write("RELATÓRIO DE SATISFAÇÃO — STAKEHOLDERS POR CENÁRIO\n")
        f.write(f"Gerado em: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")

        # visão geral (global)
        f.write("VISÃO GERAL — SATISFAÇÃO GLOBAL PONDERADA\n")
        header = "Stakeholder".ljust(W_INT) + "".join(c.ljust(W_CELL) for c in cenarios) + "\n"
        f.write(header)
        f.write(rule(len(cenarios)))
        for st in sorted(resultados.keys()):
            glob = resultados[st].get("SatisfacaoGlobalPonderada", {})
            linha = st.ljust(W_INT)
            for c in cenarios:
                v = glob.get(c)
                linha += (f"{float(v):.3f}".ljust(W_CELL) if v is not None else "NA".ljust(W_CELL))
            f.write(linha + "\n")
        f.write("\n")

        # detalhamento por stakeholder
        for st in sorted(resultados.keys()):
            f.write(rule(len(cenarios)))
            f.write(f"STAKEHOLDER: {st}\n")
            f.write(rule(len(cenarios)))

            # cabeçalho da tabela
            head = (
                "Métrica".ljust(W_INT)
                + "S_max".ljust(W_PARAM)
                + "S_min".ljust(W_PARAM)
                + "x_Smax".ljust(W_PARAM)
                + "x_Smin".ljust(W_PARAM)
                + "".join(c.ljust(W_CELL) for c in cenarios)
                + "\n"
            )
            f.write(head)
            f.write(rule(len(cenarios)))

            itens = resultados[st].get("Itens", [])
            for item in itens:
                interesse = str(item.get("Interesse", "N/D"))
                por_cen = item.get("PorCenario", {}) or {}

                # detectar se é constante: se QUALQUER cenário tiver Metrica booleana
                is_const = any(isinstance((por_cen.get(c, {}) or {}).get("Metrica"), bool) for c in cenarios)

                if is_const:
                    # linha inteira com "constante"
                    linha = interesse[:W_INT].ljust(W_INT)
                    linha += "constante".ljust(W_PARAM) * 4
                    for _ in cenarios:
                        linha += "constante".ljust(W_CELL)
                    f.write(linha + "\n")
                    continue

                # parâmetros (pegamos do 1º cenário que tiver todos, caso variem — usa do próprio cenário)
                # aqui, exibimos por conveniência os do Cenario_1 (ou o primeiro disponível)
                # mas a regra do usuário é exibir os parâmetros fixos da linha; se variam, pegue do 1º
                ref_params = None
                for c in cenarios:
                    ref = por_cen.get(c, {}) or {}
                    if any(k in ref for k in ("S_max", "S_min", "x_Smax", "x_Smin")):
                        ref_params = ref
                        break
                S_max = (ref_params or {}).get("S_max")
                S_min = (ref_params or {}).get("S_min")
                x_Smax = (ref_params or {}).get("x_Smax")
                x_Smin = (ref_params or {}).get("x_Smin")

                # monta a linha
                linha = interesse[:W_INT].ljust(W_INT)
                linha += fmt_num(S_max)
                linha += fmt_num(S_min)
                linha += fmt_num(x_Smax)
                linha += fmt_num(x_Smin)

                # células por cenário: "ValorMetrica/SatisfacaoLocal"
                for c in cenarios:
                    cel = por_cen.get(c, {}) or {}
                    linha += fmt_pair(cel.get("ValorMetrica"), cel.get("SatisfacaoLocal"))
                f.write(linha + "\n")

            f.write("\n")

    print(f"[INFO] Relatório de satisfação salvo em: {path_out}")


# --- NOVO helper: navega num dicionário aninhado seguindo uma lista de chaves ---
def _walk(d: dict, parts: list):
    cur = d
    for p in parts:
        if not isinstance(cur, dict) or p not in cur:
            return None
        cur = cur[p]
    return cur



# ============== Núcleo ==============
def calcular_satisfacao_stakeholders(
    pasta_raiz_csv: str = ".",
    pasta_cenarios: str = PASTA_CENARIOS_PADRAO,
    nome_arquivo_comparativo: str = ARQUIVO_COMPARATIVO
) -> Dict[str, Any]:
    """
    Procura CSVs 'Stakeholder_*.csv' na pasta raiz, lê o comparativo,
    e calcula satisfação local e global (ponderada se 'Prioridade' existir).
    """
    comp_path = os.path.join(pasta_cenarios, nome_arquivo_comparativo)
    if not os.path.isfile(comp_path):
        raise FileNotFoundError(f"comparativo_cenarios.json não encontrado em: {comp_path}")

    with open(comp_path, "r", encoding="utf-8") as f:
        comparativo = json.load(f)

    # Descobrir cenários a partir do comparativo
    cenarios = list(comparativo.get("meta", {}).get("cenarios", []))
    if not cenarios:
        # fallback: tentar inferir de uma chave conhecida (por_cenario/CoberturaUsuarios_pct)
        possivel = comparativo.get("por_cenario", {}).get("CoberturaUsuarios_pct", {})
        if isinstance(possivel, dict):
            cenarios = [c for c in possivel.keys() if isinstance(possivel.get(c), dict)]

    if not cenarios:
        raise RuntimeError("Não foi possível identificar a lista de cenários no comparativo.")

    resultados: Dict[str, Any] = {}

    # CSVs alvo (aceita Stakeholder_*.csv e Stakehodler_*.csv para tolerar typos)
    candidatos: List[str] = []
    for nome in os.listdir(pasta_raiz_csv):
        nl = nome.lower()
        if nl.startswith("stakeholder_") and nl.endswith(".csv"):
            candidatos.append(os.path.join(pasta_raiz_csv, nome))
        elif nl.startswith("stakehodler_") and nl.endswith(".csv"):
            candidatos.append(os.path.join(pasta_raiz_csv, nome))

    if not candidatos:
        print("[WARN] Nenhum CSV 'Stakeholder_*.csv' encontrado.")
        return {}

    for caminho_csv in sorted(candidatos):
        base = os.path.basename(caminho_csv)
        stakeholder_nome = os.path.splitext(base)[0].replace("Stakeholder_", "").replace("Stakehodler_", "")

        print(f"[INFO] Processando {base}...")
        df = ler_csv_robusto(caminho_csv)

        # Coletamos linhas como dict preservando capitalização
        linhas = df.to_dict(orient="records")
        registros_stakeholder: List[Dict[str, Any]] = []

        # Acumuladores por cenário
        soma_pesos_por_cenario: Dict[str, float] = {c: 0.0 for c in cenarios}
        soma_ponderada_por_cenario: Dict[str, float] = {c: 0.0 for c in cenarios}

        for row in linhas:
            interesse = extrair_texto(row, "Interesse")
            if not interesse:
                continue

            # Métrica via CSV (coluna 'Metrica') ou via MAPA_METRICAS por 'Interesse'
            metrica_path = extrair_texto(row, "Metrica")
            if metrica_path is not None:
                metrica_path = str(metrica_path).strip()
            if not metrica_path:
                metrica_path = MAPA_METRICAS.get(interesse)

            # 🔹 Normaliza usando aliases, se existir no dicionário
            if metrica_path:
                metrica_path = ALIASES_METRICAS.get(metrica_path, metrica_path)

            # Parâmetros da função de valor (reta)
            S_max = extrair_num(row, "S_max")
            S_min = extrair_num(row, "S_min")
            x_Smax = extrair_num(row, "x_Smax")
            x_Smin = extrair_num(row, "x_Smin")

            prioridade = extrair_num(row, "Prioridade")
            if prioridade is None:
                prioridade = 1.0

            # Detecta constante (T/TRUE/1/constante_T, F/FALSE/0/constante_F),
            # com fallback "Participacao" => True
            constante_flag = detectar_constante(row, metrica_path, interesse)

            por_cenario_res: Dict[str, Any] = {}
            for cenario in cenarios:
                valor: Optional[float] = None
                satisf_local: Optional[float] = None
                metrica_out: Any = metrica_path  # por padrão, reporta o caminho usado

                if constante_flag is not None:
                    # Se houver Relacao, só aplicamos a constante se a relacao EXISTIR no cenário.
                    relacao_csv = extrair_texto(row, "Relacao")
                    presente = True
                    if relacao_csv:
                        presente = relacao_presente_no_cenario(comparativo, relacao_csv, cenario)

                    if not presente:
                        # Ausente no cenário → satisfacao/valor nulos (não contam na média)
                        valor = None
                        metrica_out = None
                        satisf_local = None
                    else:
                        # Constante aplicável
                        valor = 1 if constante_flag else 0
                        metrica_out = True if constante_flag else False
                        smax_eff = S_max if S_max is not None else 1.0
                        smin_eff = S_min if S_min is not None else 0.0
                        satisf_local = smax_eff if constante_flag else smin_eff
                else:
                    # Busca valor no comparativo
                    relacao = extrair_texto(row, "Relacao")
                    if metrica_path:
                        valor = get_valor_metrica(comparativo, metrica_path, cenario, relacao=relacao)
                    else:
                        valor = None

                    if None not in (S_max, S_min, x_Smax, x_Smin):
                        satisf_local = satisfacao_por_reta(valor, S_max, S_min, x_Smax, x_Smin)
                    else:
                        satisf_local = None


                por_cenario_res[cenario] = {
                    "Metrica": metrica_out,
                    "ValorMetrica": valor,
                    "S_max": S_max,
                    "S_min": S_min,
                    "x_Smax": x_Smax,
                    "x_Smin": x_Smin,
                    "Prioridade": prioridade,
                    "SatisfacaoLocal": satisf_local
                }

                # Agregação ponderada por cenário
                if satisf_local is not None and prioridade is not None:
                    soma_pesos_por_cenario[cenario] += float(prioridade)
                    soma_ponderada_por_cenario[cenario] += float(prioridade) * float(satisf_local)

            registros_stakeholder.append({
                "Interesse": interesse,
                "PorCenario": por_cenario_res
            })

        # Satisfação global ponderada por cenário
        satisf_global: Dict[str, Optional[float]] = {}
        for c in cenarios:
            w = soma_pesos_por_cenario[c]
            satisf_global[c] = (soma_ponderada_por_cenario[c] / w) if w > 0 else None

        resultados[stakeholder_nome] = {
            "Stakeholder": stakeholder_nome,
            "Cenarios": cenarios,
            "Itens": registros_stakeholder,
            "SatisfacaoGlobalPonderada": satisf_global
        }

        # Salva por stakeholder
        out_one = os.path.join(pasta_cenarios, f"{stakeholder_nome}_Satisfacao.json")
        with open(out_one, "w", encoding="utf-8") as f:
            json.dump(resultados[stakeholder_nome], f, indent=2, ensure_ascii=False)
        print(f"[INFO] Arquivo por stakeholder salvo: {out_one}")

    # Consolida geral
    out_all = os.path.join(pasta_cenarios, "indice_satisfacao.json")
    with open(out_all, "w", encoding="utf-8") as f:
        json.dump(resultados, f, indent=2, ensure_ascii=False)
    print(f"[INFO] Cálculo finalizado e salvo em: {out_all}")

    # 🔹 Relatório TXT de satisfação (usa o dicionário 'resultados' em memória)
    gerar_relatorio_satisfacao_txt(resultados, pasta_cenarios)
    
    return resultados

# ============== Execução direta ==============
if __name__ == "__main__":
    calcular_satisfacao_stakeholders(
        pasta_raiz_csv=".",  # onde estão os Stakeholder_*.csv
        pasta_cenarios=PASTA_CENARIOS_PADRAO,
        nome_arquivo_comparativo=ARQUIVO_COMPARATIVO
    )
