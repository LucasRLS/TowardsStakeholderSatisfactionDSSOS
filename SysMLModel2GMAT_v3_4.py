# SysMLModel2GMAT - Versão R18
# Autor: Lucas Rafael Leandro Silva, com auxílio do ChatGPT
# Objetivo: Gerar dois arquivos JSON a partir de um modelo SysML exportado do CATIA Magic 2024
# Revisões:
#   - gerar_dicionario_instancias: Rev.10 (congelada – mantida idêntica à R13b)
#   - extrair_cenarios_componentes: Rev.8 (congelada – mantida idêntica à R13b)
#   - R18: Atualização apenas de comentários e documentação. Nenhuma alteração lógica.


from collections import defaultdict
from datetime import datetime
from glob import glob
from typing import Any, Dict, List, Tuple, Optional
import csv
import json
import numpy as np
import os
import pandas as pd
import re
import shutil
import subprocess
import time
import unicodedata
import zipfile



# ==============================
# Função: gerar_dicionario_instancias (Rev.10)
# Status: CONGELADA – NÃO modificar sem solicitação explícita
# Objetivo:
#   - Ler o XML exportado do modelo SysML (dentro de um arquivo .zip)
#   - Extrair:
#       * IDs de instâncias (InstanceSpecifications)
#       * Nome e Classifier de cada instância
#       * IDs e valores de cada slot (Literal ou InstanceValue)
#   - Extrair referências (nomes) de elementos como classifiers e propriedades
#   - Montar um dicionário estruturado:
#       {
#           "Instancias": { <ID>: {Name, Classifier, Slots}},
#           "Referencias": { <ID>: <Nome> }
#       }
#   - Salvar em dicionarioInstancias.json
# Entradas:
#   - arquivo_zip: caminho para o .zip contendo o modelo
#   - pasta_saida: pasta onde será salvo o JSON
# Saída:
#   - dicionarioInstancias.json (com todas as instâncias e referências)
# ==============================
def gerar_dicionario_instancias(arquivo_zip, pasta_saida):
    # 1. Extrair XML do ZIP
    with zipfile.ZipFile(arquivo_zip, 'r') as zip_ref:
        nomes = zip_ref.namelist()
        # Procura o arquivo principal do modelo
        arquivo_xml = [n for n in nomes if n.endswith('.xml') or 'magicdraw.uml_model.model' in n][0]
        with zip_ref.open(arquivo_xml) as f:
            conteudo = f.read().decode('utf-8', errors='ignore')

    # 2. Padrões de captura (Regex)
    instancia_pattern = re.compile(
        r"<packagedElement xmi:type='uml:InstanceSpecification' xmi:id='(.*?)'(?: name='(.*?)')?>(.*?)</packagedElement>",
        re.DOTALL
    )
    classifier_pattern = re.compile(r"<classifier xmi:idref='(.*?)'/>")
    slot_pattern = re.compile(
        r"<slot .*?definingFeature='(.*?)'.*?>(.*?)</slot>",
        re.DOTALL
    )
    valor_pattern = re.compile(r"<value .*?(?:value='(.*?)'|instance='(.*?)').*?/>")

    # Captura nomes de elementos (classifiers, slots etc.)
    referencia_pattern = re.compile(
        r"<packagedElement .*?xmi:id='(.*?)'.*?name='(.*?)'.*?>",
        re.DOTALL
    )
    referencias = {match.group(1).strip(): match.group(2).strip() for match in referencia_pattern.finditer(conteudo)}

    # 3. Construção do dicionário de instâncias
    dicionario = {}
    for match in instancia_pattern.finditer(conteudo):
        instancia_id = match.group(1).strip()
        instancia_name = match.group(2).strip() if match.group(2) else None
        if instancia_name:
            instancia_name = instancia_name.replace("'>", "").replace("\n", "").replace("\t", "").strip()
        bloco_interno = match.group(3)

        # Classifier
        classifier_match = classifier_pattern.search(bloco_interno)
        classifier_id = classifier_match.group(1).strip() if classifier_match else None

        # Slots (feature ID + valor)
        slots = {}
        for slot in slot_pattern.finditer(bloco_interno):
            slot_id = slot.group(1).strip()
            slot_content = slot.group(2)
            valor_matches = valor_pattern.findall(slot_content)
            if valor_matches:
                valores = [v1 if v1 else v2 for v1, v2 in valor_matches]
            else:
                valores = []
            slots[slot_id] = valores

        # Monta a estrutura final da instância
        dicionario[instancia_id] = {
            "Name": instancia_name,
            "Classifier": classifier_id,
            "Slots": slots
        }

    # 4. Adiciona bloco de referências (nomes de classifiers/propriedades)
    resultado_final = {
        "Instancias": dicionario,
        "Referencias": referencias
    }

    # 5. Salva o JSON
    os.makedirs(pasta_saida, exist_ok=True)
    caminho_saida = os.path.join(pasta_saida, "dicionarioInstancias.json")
    with open(caminho_saida, 'w', encoding='utf-8') as f_out:
        json.dump(resultado_final, f_out, indent=2, ensure_ascii=False)

    print(f"[INFO] Dicionário de instâncias salvo em {caminho_saida}")


# ==============================
# Função: extrair_cenarios_componentes (Rev.8)
# Status: CONGELADA – NÃO modificar sem solicitação explícita
# Objetivo:
#   - Ler dicionarioInstancias.json e o XML do modelo
#   - Identificar cenários (InstanceSpecifications com classifier de Cenário)
#   - Para cada cenário:
#       * Incluir apenas componentes cujo classifier == "CS"
#       * Para cada CS:
#           - Incluir apenas slots que representem Segmento Espacial/Solo/Usuário
#           - Para cada segmento: incluir todos os recursos (slots)
#           - Filtrar slots de recursos para incluir apenas valores numéricos
#           - Substituir IDs de slots por seus nomes (usando Referencias)
#   - Salvar em cenarios_componentes_hierarquia.json
# ==============================
def extrair_cenarios_componentes(arquivo_zip, pasta_saida):
    print("[INFO] [Rev.8] Iniciando extração com filtragem e nomes de slots (ajuste para manter todos os valores).")

    # 1. Ler dicionário de instâncias (produzido pela função anterior)
    caminho_dicionario = os.path.join(pasta_saida, "dicionarioInstancias.json")
    with open(caminho_dicionario, 'r', encoding='utf-8') as f:
        dicionario_instancias = json.load(f)
    instancias = dicionario_instancias.get("Instancias", {})
    referencias = dicionario_instancias.get("Referencias", {})

    # Classifiers de interesse (segmentos)
    classifiers_slots_interesse = {
        "_2024x_1_6530219_1748484637341_45207_3570",  # Segmento Espacial
        "_2024x_1_6530219_1748484646669_523527_3571",  # Segmento Solo
        "_2024x_1_6530219_1748484855624_469796_3573"   # Segmento Usuário
    }

    # 2. Ler o modelo XML linha a linha
    with zipfile.ZipFile(arquivo_zip, 'r') as zip_ref:
        for nome_arquivo in zip_ref.namelist():
            if nome_arquivo.endswith('com.nomagic.magicdraw.uml_model.model'):
                linhas = zip_ref.read(nome_arquivo).decode('utf-8').splitlines()
                break

    cenarios = []
    for i, linha in enumerate(linhas):
        # Identificar blocos com classifier de Cenário
        if "<classifier xmi:idref='_2024x_1_6530219_1753746873397_353131_3394'" in linha:
            bloco = []
            j = i - 1
            while j >= 0 and not linhas[j].strip().startswith("<packagedElement"):
                j -= 1
            while j < len(linhas):
                bloco.append(linhas[j])
                if linhas[j].strip() == "</packagedElement>":
                    break
                j += 1
            bloco_texto = "\n".join(bloco)

            id_cenario_match = re.search(r"xmi:id=['\"](.*?)['\"]", bloco[0])
            nome_cenario_match = re.search(r"name=['\"](.*?)['\"]", bloco[0])
            componentes = re.findall(r"instance=['\"](.*?)['\"]", bloco_texto)
            id_classifier_match = re.search(r"xmi:idref=['\"](.*?)['\"]", bloco_texto)

            # 3. Filtrar apenas componentes CS
            componentes_filtrados = []
            for comp_id in componentes:
                if comp_id in instancias:
                    comp_info = instancias[comp_id]
                    if comp_info.get("Classifier") == "_2024x_1_6530219_1748484618023_160817_3568":  # CS
                        # 4. Filtrar segmentos do CS
                        slots_filtrados = []
                        for slot_id, slot_values in comp_info.get("Slots", {}).items():
                            for slot_value in (slot_values if isinstance(slot_values, list) else [slot_values]):
                                if slot_value in instancias:
                                    slot_info = instancias[slot_value]
                                    if slot_info.get("Classifier") in classifiers_slots_interesse:
                                        # 5. Recursos do segmento
                                        recursos = []
                                        for recurso_slot_id, recurso_slot_values in slot_info.get("Slots", {}).items():
                                            for recurso_slot_value in (recurso_slot_values if isinstance(recurso_slot_values, list) else [recurso_slot_values]):
                                                if recurso_slot_value in instancias:
                                                    recurso_info = instancias[recurso_slot_value]
                                                    # === AJUSTE: Preservar todos os slots como estão, sem filtrar por tipo ===
                                                    recurso_slots_completos = {}
                                                    for s_id, s_value in recurso_info.get("Slots", {}).items():
                                                        nome_slot = referencias.get(s_id, s_id)
                                                        recurso_slots_completos[nome_slot] = s_value
                                                    recursos.append({
                                                        recurso_slot_value: {
                                                            "Name": recurso_info.get("Name"),
                                                            "Classifier": recurso_info.get("Classifier"),
                                                            "Slots": recurso_slots_completos
                                                        }
                                                    })
                                        slots_filtrados.append({
                                            "id": slot_value,
                                            "nome": slot_info.get("Name"),
                                            "classifier": slot_info.get("Classifier"),
                                            "slots": recursos
                                        })
                        componentes_filtrados.append({
                            "id": comp_id,
                            "nome": comp_info.get("Name"),
                            "classifier": comp_info.get("Classifier"),
                            "slots": slots_filtrados
                        })

            cenarios.append({
                "id": id_cenario_match.group(1) if id_cenario_match else None,
                "classifier": id_classifier_match.group(1) if id_classifier_match else None,
                "nome": nome_cenario_match.group(1) if nome_cenario_match else None,
                "componentes": componentes_filtrados
            })

    # 6. Salvar resultado final
    os.makedirs(pasta_saida, exist_ok=True)
    caminho_saida = os.path.join(pasta_saida, 'cenarios_componentes_hierarquia.json')
    with open(caminho_saida, 'w', encoding='utf-8') as f:
        json.dump(cenarios, f, ensure_ascii=False, indent=2)

    print(f"[INFO] Cenários salvos em {caminho_saida}")




# ==============================
# Função: enriquecer_json (Rev.1)
# Objetivo:
#   - Ler dicionarioInstancias.json e cenarios_componentes_hierarquia.json
#   - Substituir IDs (instâncias, slots, classifiers) por nomes humanizados
#   - Salvar como cenarios_componentes_hierarquia_enriquecido.json
# ==============================

def enriquecer_json(pasta_saida, arquivo_zip):
    print("[INFO] Iniciando enriquecimento do JSON com nomes humanizados (Rev.2).")

    # Carregar dicionário e cenários
    caminho_dicionario = os.path.join(pasta_saida, "dicionarioInstancias.json")
    caminho_cenarios = os.path.join(pasta_saida, "cenarios_componentes_hierarquia.json")

    with open(caminho_dicionario, 'r', encoding='utf-8') as f:
        dicionario_instancias = json.load(f)
    referencias = dicionario_instancias.get("Referencias", {})

    with open(caminho_cenarios, 'r', encoding='utf-8') as f:
        cenarios = json.load(f)

    ids_nao_encontrados = set()

    # Função recursiva para enriquecer + registrar ids não encontrados
    def enriquecer_elemento(elemento):
        if isinstance(elemento, dict):
            novo_elemento = {}
            for k, v in elemento.items():
                novo_k = referencias.get(k, k)
                if novo_k == k and k.startswith("_2024x_"):  # ID não encontrado
                    ids_nao_encontrados.add(k)

                if k in ["id", "classifier"]:
                    novo_v = referencias.get(v, v)
                    if novo_v == v and v.startswith("_2024x_"):
                        ids_nao_encontrados.add(v)
                else:
                    novo_v = enriquecer_elemento(v)
                novo_elemento[novo_k] = novo_v
            return novo_elemento
        elif isinstance(elemento, list):
            return [enriquecer_elemento(e) for e in elemento]
        else:
            return elemento

    cenarios_enriquecidos = enriquecer_elemento(cenarios)

    # === Buscar IDs faltantes no XML ===
    if ids_nao_encontrados:
        #print(f"[INFO] {len(ids_nao_encontrados)} IDs não encontrados. Buscando no XML...")
        with zipfile.ZipFile(arquivo_zip, 'r') as zip_ref:
            for nome_arquivo in zip_ref.namelist():
                if nome_arquivo.endswith('com.nomagic.magicdraw.uml_model.model'):
                    conteudo_xml = zip_ref.read(nome_arquivo).decode('utf-8')
                    break

        for id_busca in ids_nao_encontrados:
            padrao = rf"xmi:id=['\"]{re.escape(id_busca)}['\"][^>]*name=['\"](.*?)['\"]"
            match = re.search(padrao, conteudo_xml)
            if match:
                nome_encontrado = match.group(1)
                referencias[id_busca] = nome_encontrado
                #print(f"[INFO] ID {id_busca} → '{nome_encontrado}' encontrado no XML.")

    # === Reaplicar enriquecimento com os novos nomes ===
    def enriquecer_novamente(elemento):
        if isinstance(elemento, dict):
            novo_elemento = {}
            for k, v in elemento.items():
                novo_k = referencias.get(k, k)
                if k in ["id", "classifier"]:
                    novo_v = referencias.get(v, v)
                else:
                    novo_v = enriquecer_novamente(v)
                novo_elemento[novo_k] = novo_v
            return novo_elemento
        elif isinstance(elemento, list):
            return [enriquecer_novamente(e) for e in elemento]
        else:
            return elemento

    cenarios_enriquecidos = enriquecer_novamente(cenarios)

    # Salvar JSON enriquecido
    caminho_saida = os.path.join(pasta_saida, "cenarios_componentes_hierarquia_enriquecido.json")
    with open(caminho_saida, 'w', encoding='utf-8') as f:
        json.dump(cenarios_enriquecidos, f, ensure_ascii=False, indent=2)

    print(f"[INFO] JSON enriquecido salvo em {caminho_saida}")


# ==============================
# Função: gerar_scripts_gmat (Rev.2)
# Objetivo:
#   - Ler cenarios_componentes_hierarquia_enriquecido.json
#   - Gerar scripts GMAT completos para cada cenário:
#       * Spacecrafts (com parâmetros orbitais e físicos)
#       * GroundStations (Segmento Solo e Usuário)
#       * ForceModel, Propagator, ContactLocators e MissionSequence
#   - Salvar os scripts em scripts_gmat_completos/Cenario_X/
# ==============================

def sanitize_name(name):
    """Remove espaços, acentos e caracteres inválidos para nomes GMAT."""
    if not name:
        return "Unnamed"
    name = unicodedata.normalize('NFKD', name).encode('ASCII', 'ignore').decode()
    name = re.sub(r'\W+', '_', name)
    return name

def safe_get(slot_dict, key, default="0"):
    """Retorna o primeiro valor de um slot ou um valor padrão."""
    val = slot_dict.get(key, [default])
    if isinstance(val, list) and val:
        return val[0]
    elif isinstance(val, list) and not val:
        return default
    return val

def gerar_scripts_gmat(pasta_saida, dias=7):
    """
    Gera scripts GMAT completos para cada cenário.
    Estrutura:
      1. Leitura do JSON
      2. Geração dos blocos (Spacecrafts, GroundStations, ContactLocators, Propagator, MissionSequence)
      3. Gravação dos scripts por cenário
    """
    # 1 - Leitura do JSON
    caminho_cenarios = os.path.join(pasta_saida, "cenarios_componentes_hierarquia_enriquecido.json")
    with open(caminho_cenarios, 'r', encoding='utf-8') as f:
        cenarios = json.load(f)

    # Criar pasta de saída para scripts
    pasta_scripts_base = os.path.join(pasta_saida, "scripts_gmat_completos")
    os.makedirs(pasta_scripts_base, exist_ok=True)

    # 2 - Geração dos blocos por cenário
    for cenario in cenarios:
        nome_cenario = sanitize_name(cenario.get("nome", "Cenario"))
        pasta_cenario = os.path.join(pasta_scripts_base, nome_cenario)
        os.makedirs(pasta_cenario, exist_ok=True)
        caminho_script = os.path.join(pasta_cenario, f"{nome_cenario}.script")
        
        linhas = []
        # Cabeçalho
        linhas.append("%----------------------------------------")
        linhas.append(f"% Script GMAT - {nome_cenario}")
        linhas.append(f"% Gerado automaticamente em {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        linhas.append("%----------------------------------------\n")

        spacecrafts = []
        groundstations_solo = []
        groundstations_usuario = []

        # === Spacecrafts ===
        linhas.append("%========== SPACECRAFTS ==========\n")
        for componente in cenario.get("componentes", []):
            nome_cs = sanitize_name(componente.get("Name", "Constituinte"))
            for segmento in componente.get("slots", []):
                seg_class = segmento.get("classifier")
                for recurso in segmento.get("slots", []):
                    for recurso_id, recurso_info in recurso.items():
                        nome_recurso = sanitize_name(recurso_info.get("Name", recurso_id))
                        slots = recurso_info.get("Slots", {})

                        if seg_class == "Segmento Espacial":
                            spacecrafts.append(nome_recurso)
                            linhas.append(f"%--- Spacecraft {nome_recurso} (CS: {nome_cs}) ---")
                            linhas.append(f"Create Spacecraft {nome_recurso};")
                            linhas.append(f"{nome_recurso}.DateFormat = TAIModJulian;")
                            linhas.append(f"{nome_recurso}.Epoch = {safe_get(slots, 'PO_Epoca', '21545')};")
                            linhas.append(f"{nome_recurso}.CoordinateSystem = EarthMJ2000Eq;")
                            linhas.append(f"{nome_recurso}.DisplayStateType = Keplerian;")
                            linhas.append(f"{nome_recurso}.SMA = {safe_get(slots, 'PO_SemiEixoMaior', '7000')};")
                            linhas.append(f"{nome_recurso}.ECC = {safe_get(slots, 'PO_Excentricidade', '0')};")
                            linhas.append(f"{nome_recurso}.INC = {safe_get(slots, 'PO_Inclinacao', '0')};")
                            linhas.append(f"{nome_recurso}.RAAN = {safe_get(slots, 'PO_AnguloNodoAscendente', '0')};")
                            linhas.append(f"{nome_recurso}.AOP = {safe_get(slots, 'PO_ArgumentoPerigeu', '0')};")
                            linhas.append(f"{nome_recurso}.TA = {safe_get(slots, 'PO_AnomaliaVerdadeira', '0')};")
                            linhas.append(f"{nome_recurso}.DryMass = {safe_get(slots, 'DryMass', '500')};")
                            linhas.append(f"{nome_recurso}.Cd = {safe_get(slots, 'Cd', '2.2')};")
                            linhas.append(f"{nome_recurso}.Cr = {safe_get(slots, 'Cr', '1.8')};")
                            linhas.append(f"{nome_recurso}.DragArea = {safe_get(slots, 'DragArea', '15')};")
                            linhas.append(f"{nome_recurso}.SRPArea = {safe_get(slots, 'SRPArea', '1.5')};")
                            linhas.append(f"{nome_recurso}.Attitude = CoordinateSystemFixed;")
                            linhas.append(f"{nome_recurso}.AtmosDensityScaleFactor = 1;")
                            linhas.append(f"{nome_recurso}.AtmosDensityScaleFactorSigma = 1e+70")
                            linhas.append(f"{nome_recurso}.AttitudeCoordinateSystem = EarthMJ2000Eq")
                            #linhas.append(f"{nome_recurso}.AttitudeDisplayStateType = 'Quaternion")
                            #linhas.append(f"{nome_recurso}.AttitudeRateDisplayStateType = 'AngularVelocity")
                            linhas.append(f"{nome_recurso}.CdSigma = 1e+70;")
                            linhas.append(f"{nome_recurso}.CrSigma = 1e+70;")
                            linhas.append(f"{nome_recurso}.EulerAngleSequence = '321';")
                            #linhas.append(f"{nome_recurso}.ExtendedMassPropertiesModel = 'None")
                            linhas.append(f"{nome_recurso}.Id = {nome_recurso};")
                            linhas.append(f"{nome_recurso}.ModelFile = 'aura.3ds';")
                            linhas.append(f"{nome_recurso}.ModelOffsetX = 0;")
                            linhas.append(f"{nome_recurso}.ModelOffsetY = 0;")
                            linhas.append(f"{nome_recurso}.ModelOffsetZ = 0;")
                            linhas.append(f"{nome_recurso}.ModelRotationX = 0;")
                            linhas.append(f"{nome_recurso}.ModelRotationY = 0;")
                            linhas.append(f"{nome_recurso}.ModelRotationZ = 0;")
                            linhas.append(f"{nome_recurso}.ModelScale = 1;")
                            linhas.append(f"{nome_recurso}.NAIFId = -10024001;")
                            linhas.append(f"{nome_recurso}.NAIFIdReferenceFrame = -9024001;")
                            linhas.append(f"{nome_recurso}.OrbitColor = Pink;")
                            linhas.append(f"{nome_recurso}.OrbitErrorCovariance = [ 1e+70 0 0 0 0 0 ; 0 1e+70 0 0 0 0 ; 0 0 1e+70 0 0 0 ; 0 0 0 1e+70 0 0 ; 0 0 0 0 1e+70 0 ; 0 0 0 0 0 1e+70 ];")
                            linhas.append(f"{nome_recurso}.SPADDragInterpolationMethod = Bilinear")
                            linhas.append(f"{nome_recurso}.SPADDragScaleFactor = 1;")
                            linhas.append(f"{nome_recurso}.SPADDragScaleFactorSigma = 1e+70;")
                            linhas.append(f"{nome_recurso}.SPADSRPInterpolationMethod = Bilinear")
                            linhas.append(f"{nome_recurso}.SPADSRPScaleFactor = 1;")
                            linhas.append(f"{nome_recurso}.SPADSRPScaleFactorSigma = 1e+70;")
                            linhas.append(f"{nome_recurso}.TargetColor = Teal;\n\n")

                        # GroundStations
                        elif seg_class == "Segmento Solo":
                            groundstations_solo.append(nome_recurso)
                            linhas.append(f"%--- GroundStation Segmento Solo {nome_recurso} (CS: {nome_cs}) ---")
                            linhas.append(f"Create GroundStation {nome_recurso};")
                            linhas.append(f"{nome_recurso}.CentralBody = Earth;")
                            linhas.append(f"{nome_recurso}.StateType = Spherical;")
                            linhas.append(f"{nome_recurso}.Location1 = {safe_get(slots, 'Latitude')};")
                            linhas.append(f"{nome_recurso}.Location2 = {safe_get(slots, 'Longitude')};")
                            linhas.append(f"{nome_recurso}.Location3 = {safe_get(slots, 'Altitude')};")
                            #linhas.append(f"{nome_recurso}.ID = '{nome_recurso}';\n")
                            linhas.append(f"{nome_recurso}.IonosphereModel =  'None';")
                            linhas.append(f"{nome_recurso}.TroposphereModel =  'None';")
                            linhas.append(f"{nome_recurso}.DataSource =  'Constant';")
                            linhas.append(f"{nome_recurso}.Temperature =  295.1;")
                            linhas.append(f"{nome_recurso}.Pressure =  1013.5;")
                            linhas.append(f"{nome_recurso}.Humidity =  55;")
                            linhas.append(f"{nome_recurso}.MinimumElevationAngle = {safe_get(slots, 'Elevacao Mínima')};\n\n")

                        elif seg_class == "Segmento Usuario":
                            groundstations_usuario.append(nome_recurso)
                            linhas.append(f"%--- GroundStation Segmento Usuario {nome_recurso} (CS: {nome_cs}) ---")
                            linhas.append(f"Create GroundStation {nome_recurso};")
                            linhas.append(f"{nome_recurso}.CentralBody = Earth;")
                            linhas.append(f"{nome_recurso}.StateType = Spherical;")
                            linhas.append(f"{nome_recurso}.Location1 = {safe_get(slots, 'Latitude')};")
                            linhas.append(f"{nome_recurso}.Location2 = {safe_get(slots, 'Longitude')};")
                            linhas.append(f"{nome_recurso}.Location3 = {safe_get(slots, 'Altitude')};")
                            #linhas.append(f"{nome_recurso}.ID = '{nome_recurso}';\n")
                            linhas.append(f"{nome_recurso}.IonosphereModel =  'None';")
                            linhas.append(f"{nome_recurso}.TroposphereModel =  'None';")
                            linhas.append(f"{nome_recurso}.DataSource =  'Constant';")
                            linhas.append(f"{nome_recurso}.Temperature =  295.1;")
                            linhas.append(f"{nome_recurso}.Pressure =  1013.5;")
                            linhas.append(f"{nome_recurso}.Humidity =  55;")
                            linhas.append(f"{nome_recurso}.MinimumElevationAngle = {safe_get(slots, 'Elevacao Visivel')};\n\n")
        
        # === Force Model ===
        linhas.append("%----------------------------------------\n")
        linhas.append("%---------- ForceModels\n")
        linhas.append("%----------------------------------------\n\n")
        linhas.append("Create ForceModel DefaultProp_ForceModel;")
        linhas.append("DefaultProp_ForceModel.CentralBody = Earth;")
        linhas.append("DefaultProp_ForceModel.PrimaryBodies = {Earth};")
        linhas.append("DefaultProp_ForceModel.Drag = None;")
        linhas.append("DefaultProp_ForceModel.SRP = Off;")
        linhas.append("DefaultProp_ForceModel.RelativisticCorrection = Off;")
        linhas.append("DefaultProp_ForceModel.ErrorControl = RSSStep;")
        linhas.append("DefaultProp_ForceModel.GravityField.Earth.Degree = 4;")
        linhas.append("DefaultProp_ForceModel.GravityField.Earth.Order = 4;")
        linhas.append("DefaultProp_ForceModel.GravityField.Earth.StmLimit = 100;")
        linhas.append("DefaultProp_ForceModel.GravityField.Earth.PotentialFile = 'JGM2.cof';")
        linhas.append("DefaultProp_ForceModel.GravityField.Earth.TideModel = 'None';\n\n")

        # === Propagator ===
        linhas.append("%========== PROPAGATOR ==========\n")
        linhas.append("%--- Propagator padrao ---")
        linhas.append("Create Propagator DefaultProp;")
        linhas.append("DefaultProp.Type = RungeKutta89;")
        linhas.append("DefaultProp.FM = DefaultProp_ForceModel;")
        linhas.append("DefaultProp.Accuracy = 9.999999999999999e-12;")
        linhas.append("DefaultProp.InitialStepSize = 60;")
        linhas.append("DefaultProp.Accuracy = 1e-12;")
        linhas.append("DefaultProp.MinStep = 0.001;")
        linhas.append("DefaultProp.MaxStep = 2700;")
        linhas.append("DefaultProp.MaxStepAttempts = 50;")
        linhas.append("DefaultProp.StopIfAccuracyIsViolated = false;\n")

        # === ContactLocators ===
        linhas.append("%========== CONTACT LOCATORS ==========\n")
        for sc in spacecrafts:
            # Epoch baseado no satélite
            epoch = float(safe_get(slots, 'PO_Epoca', '21545'))
            final_epoch = epoch + dias  # dias já vem como parâmetro da função
            base_dir = os.getcwd()
            
            #ContactLocator para recursos do segmento usuario
            gs_ID = f"{sc}_Usuario"
            linhas.append(f"%--- ContactLocator {gs_ID} ---")
            linhas.append(f"Create ContactLocator {gs_ID};")
            linhas.append(f"{gs_ID}.Target = {sc};")
            linhas.append(f"{gs_ID}.Observers = {{{', '.join(groundstations_usuario)}}};")
            # Caminho absoluto: diretório atual + pasta do cenário + nome do arquivo
            filename_path = os.path.join(base_dir, pasta_cenario, f"{gs_ID}.txt")
            linhas.append(f"{gs_ID}.Filename = '{filename_path}';")
            linhas.append(f"{gs_ID}.InitialEpoch = '{epoch:.6f}';")
            linhas.append(f"{gs_ID}.FinalEpoch = '{final_epoch:.6f}';")
            linhas.append(f"{gs_ID}.InputEpochFormat = 'TAIModJulian';")
            linhas.append(f"{gs_ID}.IntervalStepSize = 0;")
            linhas.append(f"{gs_ID}.LeftJustified = false;")
            linhas.append(f"{gs_ID}.LightTimeDirection = Transmit;")
            linhas.append(f"{gs_ID}.ReportFormat = 'Legacy';")
            linhas.append(f"{gs_ID}.ReportPrecision = 6;")
            linhas.append(f"{gs_ID}.ReportTimeFormat = 'UTCGregorian';")
            linhas.append(f"{gs_ID}.RunMode = Automatic;")
            linhas.append(f"{gs_ID}.StepSize = 10;")
            linhas.append(f"{gs_ID}.UseEntireInterval = true;")
            linhas.append(f"{gs_ID}.UseLightTimeDelay = true;")
            linhas.append(f"{gs_ID}.UseStellarAberration = true;")
            linhas.append(f"{gs_ID}.WriteReport = true;\n\n")

            #ContactLocator para recursos do segmento usuario
            gs_ID = f"{sc}_Solo"
            linhas.append(f"%--- ContactLocator {gs_ID} ---")
            linhas.append(f"Create ContactLocator {gs_ID};")
            linhas.append(f"{gs_ID}.Target = {sc};")
            linhas.append(f"{gs_ID}.Observers = {{{', '.join(groundstations_solo)}}};")
            # Caminho absoluto: diretório atual + pasta do cenário + nome do arquivo
            filename_path = os.path.join(base_dir, pasta_cenario, f"{gs_ID}.txt")
            linhas.append(f"{gs_ID}.Filename = '{filename_path}';")
            linhas.append(f"{gs_ID}.InitialEpoch = '{epoch:.6f}';")
            linhas.append(f"{gs_ID}.FinalEpoch = '{final_epoch:.6f}';")
            linhas.append(f"{gs_ID}.InputEpochFormat = 'TAIModJulian';")
            linhas.append(f"{gs_ID}.IntervalStepSize = 0;")
            linhas.append(f"{gs_ID}.LeftJustified = false;")
            linhas.append(f"{gs_ID}.LightTimeDirection = Transmit;")
            linhas.append(f"{gs_ID}.ReportFormat = 'Legacy';")
            linhas.append(f"{gs_ID}.ReportPrecision = 6;")
            linhas.append(f"{gs_ID}.ReportTimeFormat = 'UTCGregorian';")
            linhas.append(f"{gs_ID}.RunMode = Automatic;")
            linhas.append(f"{gs_ID}.StepSize = 10;")
            linhas.append(f"{gs_ID}.UseEntireInterval = true;")
            linhas.append(f"{gs_ID}.UseLightTimeDelay = true;")
            linhas.append(f"{gs_ID}.UseStellarAberration = true;")
            linhas.append(f"{gs_ID}.WriteReport = true;\n\n")
            

        # === Mission Sequence ===
        linhas.append("%========== MISSION SEQUENCE ==========\n")
        linhas.append("BeginMissionSequence;")

        if spacecrafts:
            propagators = " ".join([f"DefaultProp({sc})" for sc in spacecrafts])
            ultimo_sc = spacecrafts[-1]
            linhas.append(f"Propagate {propagators} {{{ultimo_sc}.ElapsedDays = {dias}}};\n")

        # 3 - Gravação do script
        with open(caminho_script, 'w', encoding='utf-8') as f:
            f.write("\n".join(linhas))

    return pasta_scripts_base


# ==============================
# Função: gerar_csv_sinais_segmento_usuario (Rev.1)
# Objetivo:
#   - Ler cenarios_componentes_hierarquia_enriquecido.json
#   - Para cada cenário, gerar um CSV com os sinais emitidos pelos recursos do Segmento Usuário
#   - Formato do sinal: <NomeRecurso>_<Sequencial>_<Volume>
#   - Configurar:
#       * Passo (intervalo de tempo entre registros)
#       * Duração (em dias)
#       * Tempo inicial = Epoch do cenário
#   - Salvar como scripts_gmat_completos/Cenario_X/sinais_usuario.csv
# ==============================

def gerar_csv_sinais_segmento_usuario(pasta_saida, passo=5, dias=7):
    """
    Gera um CSV por cenário com os sinais emitidos por cada recurso do Segmento Usuário.
    - pasta_saida: caminho base (onde está scripts_gmat_completos e o JSON)
    - passo: incremento de tempo entre linhas (em segundos)
    - dias: duração do período (em dias)
    """
    caminho_cenarios = os.path.join(pasta_saida, "cenarios_componentes_hierarquia_enriquecido.json")
    with open(caminho_cenarios, 'r', encoding='utf-8') as f:
        cenarios = json.load(f)

    for cenario in cenarios:
        nome_cenario = sanitize_name(cenario.get("nome", "Cenario"))
        pasta_cenario = os.path.join(pasta_saida, "scripts_gmat_completos", nome_cenario)
        os.makedirs(pasta_cenario, exist_ok=True)

        # --- Obter recursos do Segmento Usuário ---
        recursos_usuario = []
        for componente in cenario.get("componentes", []):
            for segmento in componente.get("slots", []):
                if segmento.get("classifier") == "Segmento Usuario":
                    for recurso in segmento.get("slots", []):
                        for recurso_id, recurso_info in recurso.items():
                            nome = sanitize_name(recurso_info.get("Name", recurso_id))
                            slots = recurso_info.get("Slots", {})
                            volume = float(safe_get(slots, "Volume Dado", "0"))
                            renovacao = float(safe_get(slots, "Tempo Renovacao", "1"))
                            recursos_usuario.append({
                                "nome": nome,
                                "volume": volume,
                                "renovacao": renovacao,
                                "contador": 1
                            })

        # --- Determinar Epoch inicial ---
        epoch = None
        for componente in cenario.get("componentes", []):
            for segmento in componente.get("slots", []):
                if segmento.get("classifier") == "Segmento Espacial":
                    for recurso in segmento.get("slots", []):
                        for recurso_id, recurso_info in recurso.items():
                            slots = recurso_info.get("Slots", {})
                            epoch = float(safe_get(slots, "PO_Epoca", "21545"))
                            break
                    if epoch is not None:
                        break
            if epoch is not None:
                break
        if epoch is None:
            epoch = 0

        # --- Conversão do passo para dias ---
        passo_dias = passo / 86400  # segundos → dias
        tempo_final = epoch + 30000 + dias + passo_dias  # final em dias julianos

        # --- Montar linhas ---
        tempos = []
        t = epoch + 30000.0-1.0
        while t < tempo_final:
            tempos.append(t)
            t += passo_dias

        linhas = []
        cabecalho = ["Tempo"] + [r["nome"] for r in recursos_usuario]
        linhas.append(cabecalho)

        for t in tempos:
            linha = [t]
            for r in recursos_usuario:
                # Atualizar contador se múltiplo de renovação
                tempo_decorrido = (t - epoch) * 86400  # diferença em segundos
                if (tempo_decorrido % r["renovacao"]) == 0 and t != epoch:
                    r["contador"] += 1
                linha.append(f"{r['nome']}_{r['contador']:05d}_{int(r['volume'])}")
            linhas.append(linha)

        # --- Gravar CSV ---
        caminho_csv = os.path.join(pasta_cenario, "sinais_usuario.csv")
        with open(caminho_csv, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerows(linhas)
        print(f"[INFO] CSV de sinais criado: {caminho_csv}")


# ==============================
# Função: executar_gmat_script_para_cenario (Rev.7)
# Objetivo:
#   - Executar um script GMAT (.script) via console (GmatConsole.exe)
#   - Salvar todos os outputs na mesma pasta do script
#   - Criar subpastas auxiliares necessárias (ex.: GMAT_SAT)
#   - Medir e registrar o tempo total de execução
#   - Gerar logs detalhados e verificar se outputs foram criados
# ==============================
def executar_gmat_script_para_cenario(gmat_exe, script_path, startup_file):
    script_name = os.path.basename(script_path).replace(".script", "")
    script_output_dir = os.path.dirname(os.path.abspath(script_path))  # agora na mesma pasta do script
    os.makedirs(script_output_dir, exist_ok=True)

    # Cria subpasta auxiliar para SPICE Kernel Error
    #spice_error_dir = os.path.join(script_output_dir, "GMAT_SAT")
    #os.makedirs(spice_error_dir, exist_ok=True)
    #print(f"[INFO] Pasta de saída: {script_output_dir}")

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Garante caminhos absolutos
    script_path = os.path.abspath(script_path)
    startup_file = os.path.abspath(startup_file)

     
    try:
        # Monta comando
        command = [gmat_exe, script_path]
        #print(f"[INFO] {timestamp}] Iniciando {script_name}.script")
        #print(f"[DEBUG] Comando: {' '.join(command)}")

        # Marca início
        start_time = time.time()

        # Executa GMAT
        process = subprocess.run(
            command,
            cwd=os.path.dirname(gmat_exe),
            capture_output=True,
            text=True,
            encoding='utf-8'
        )

        # Marca fim
        end_time = time.time()
        elapsed = end_time - start_time
        elapsed_msg = f"Tempo de execução: {elapsed:.2f} segundos"

        # Grava log completo
        # with open(log_file, 'w', encoding='utf-8') as log:
            # log.write(f"[{timestamp}] Script: {script_name}\n")
            # log.write(f"Comando: {' '.join(command)}\n\n")
            # log.write("=== SAÍDA GMAT ===\n")
            # log.write(process.stdout + "\n")
            # log.write("=== ERROS GMAT ===\n")
            # log.write(process.stderr + "\n")
            # log.write(f"Código de retorno: {process.returncode}\n")
            # log.write(elapsed_msg + "\n")

        # Verifica se houve sucesso
        if process.returncode == 0 and "does not exist" not in process.stdout.lower():
            # Checa se algum arquivo novo foi gerado
            arquivos_gerados = [f for f in os.listdir(script_output_dir) if f != os.path.basename(script_path)]
            return (script_name, True)
        else:
            print(f"[ERRO] [{timestamp}] Falha ao executar {script_name}. Consulte o log. {elapsed_msg}")
            return (script_name, False)

    except FileNotFoundError:
        print(f"[ERRO] [{timestamp}] GMAT não encontrado no caminho especificado: {gmat_exe}")
        return (script_name, False)
    except Exception as e:
        print(f"[ERRO] [{timestamp}] Exceção durante execução de {script_name}: {str(e)}")
        return (script_name, False)

# ==============================
# Função: executar_todos_os_cenarios (Rev.1)
# Objetivo:
#   - Percorrer todas as subpastas em scripts_gmat_completos/
#   - Identificar os scripts GMAT gerados para cada cenário
#   - Preparar arquivos temporários de inicialização (startup_file)
#   - Executar os scripts de forma sequencial
#   - Gerar logs individuais para cada cenário
# ==============================

# =====================================================================================================================

#Pos processamento

# =====================================================================================================================

# ==============================
# Função: utc_to_mjd
# Objetivo:
#   - Converter uma string de data/hora UTC no formato "DD Mon YYYY HH:MM:SS.sss"
#     para a escala de tempo Modified Julian Date (MJD).
#   - (Aqui não é usado pois a coluna Tempo já está em MJD).
# ==============================
def utc_to_mjd(utc_str):
    try:
        dt = datetime.strptime(utc_str, '%d %b %Y %H:%M:%S.%f')
        jd = dt.toordinal() + 1721424.5 + (dt.hour + dt.minute/60 + dt.second/3600 + dt.microsecond/1e6/3600)/24
        return jd - 2400000.5
    except Exception:
        return None

# ==============================
# Função: log_etapa
# Objetivo:
#   - Registrar no console o início e o fim de cada etapa do processamento,
#     incluindo timestamp legível e duração (quando aplicável).
# ==============================
def log_etapa(msg, start_time=None):
    agora = time.perf_counter()
    horario = datetime.now().strftime('%Y-%m-%d %H:%M:%S')  # formato legível
    if start_time is None:
        #print(f"[INFO] [{horario}] {msg}")
        return agora
    else:
        duracao = agora - start_time
        #print(f"[INFO] [{horario}] {msg} (duração: {duracao:.3f}s)")
        return agora

# ==============================
# Função: correlacionar_janelas_e_sinais
# Objetivo:
#   - Correlacionar janelas de visibilidade entre (RecursoSegmentoUsuario-Satélite)
#     e (Satélite-RecursoSegmentoSolo), identificando sinais recebidos nas interseções.
# Entradas:
#   - vis_data: dicionário de visibilidade já processado.
#   - df_sinais: DataFrame com os sinais (formato longo).
#   - start_mjd, end_mjd: limites da simulação (float).
#   - pasta_cenario: caminho da pasta do cenário (para salvar JSON).
# Saída:
#   - Lista de dicionários com interseções e sinais recebidos.
#   - Salva em JSON (correlacao_sinais.json) na pasta do cenário.
# ==============================
def correlacionar_janelas_e_sinais(vis_data, df_sinais, start_mjd, end_mjd, pasta_cenario):
    """
    Correlaciona janelas de visibilidade com sinais transmitidos (respeitando tabela verdade).
    - RecursoSegmentoUsuario (do CSV e janelas "usuario")
    - RecursoSegmentoSolo (das janelas "solo")
    - RecursoSegmentoEspacial (satélites)
    """
    intersecoes = []
    df_sinais = df_sinais.sort_values(by="MJD").reset_index(drop=True)

    # Satélites que possuem janelas em ambos os segmentos
    satelites = set(vis_data.get("usuario", {}).keys()) & set(vis_data.get("solo", {}).keys())
    for sat in satelites:
        usuario_obs = vis_data["usuario"].get(sat, [])
        solo_obs = vis_data["solo"].get(sat, [])

        for recurso_usuario in set(ev["Observer"] for ev in usuario_obs):
            # Janelas do segmento usuário para este recurso
            janelas_usuario = [(ev["Start MJD"], ev["Stop MJD"]) for ev in usuario_obs if ev["Observer"] == recurso_usuario]

            for recurso_solo in set(ev["Observer"] for ev in solo_obs):
                # Janelas do segmento solo para este recurso
                janelas_solo = [(ev["Start MJD"], ev["Stop MJD"]) for ev in solo_obs if ev["Observer"] == recurso_solo]

                # Intersecções entre janelas de usuário e solo
                for ju in janelas_usuario:
                    for js in janelas_solo:
                        inter_start = max(ju[0], js[0])
                        inter_end = min(ju[1], js[1])
                        if inter_start < inter_end:  # janela válida
                            sinais_recebidos = []

                            # Filtrar sinais pelo recurso do SEGMENTO USUÁRIO
                            df_recurso = df_sinais[df_sinais["RecursoSegmentoUsuario"] == recurso_usuario].reset_index(drop=True)

                            # Iterar sinais e verificar tabela verdade
                            for i, row in df_recurso.iterrows():
                                t0 = row["MJD"]
                                t1 = df_recurso.iloc[i+1]["MJD"] if i+1 < len(df_recurso) else end_mjd

                                # Implementação direta da tabela verdade (árvore de decisão)
                                sinal_aceito = False
                                if t0 > inter_start:  # T0 > J0
                                    if t0 > inter_end:  # T0 > J1
                                        if t1 > inter_start:  # T1 > J0
                                            if t1 > inter_end:  # T1 > J1
                                                sinal_aceito = False
                                            else:
                                                sinal_aceito = False
                                        else:
                                            if t1 > inter_end:
                                                sinal_aceito = False
                                            else:
                                                sinal_aceito = False
                                    else:
                                        if t1 > inter_start:
                                            if t1 > inter_end:
                                                sinal_aceito = True
                                            else:
                                                sinal_aceito = True
                                        else:
                                            if t1 > inter_end:
                                                sinal_aceito = False
                                            else:
                                                sinal_aceito = False
                                else:
                                    if t0 > inter_end:
                                        if t1 > inter_start:
                                            if t1 > inter_end:
                                                sinal_aceito = False
                                            else:
                                                sinal_aceito = False
                                        else:
                                            if t1 > inter_end:
                                                sinal_aceito = False
                                            else:
                                                sinal_aceito = False
                                    else:
                                        if t1 > inter_start:
                                            if t1 > inter_end:
                                                sinal_aceito = True
                                            else:
                                                sinal_aceito = True
                                        else:
                                            if t1 > inter_end:
                                                sinal_aceito = False
                                            else:
                                                sinal_aceito = False

                                                             

                                if sinal_aceito:
                                    parts = row["Packet_Number"].split("_")
                                    recurso_id, numero, volume = parts
                                    sinais_recebidos.append({
                                        "HorarioRecepcao": float(t0),
                                        "Sinal": row['Packet_Number'],
                                        "NumeroSerie": numero,
                                        "VolumeDados": int(volume)
                                    })

                            intersecoes.append({
                                "RecursoSegmentoEspacial": sat,
                                "RecursoSegmentoUsuario": recurso_usuario,
                                "RecursoSegmentoSolo": recurso_solo,
                                "Janela": [float(inter_start), float(inter_end)],
                                "SinaisRecebidos": sinais_recebidos
                            })

    # Salvar JSON
    json_path = os.path.join(pasta_cenario, "correlacao_sinais.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(intersecoes, f, indent=2, ensure_ascii=False)
    #print(f"[INFO] Correlação salva em {json_path}")

    return intersecoes


# ==============================
# Função: processar_cenario
# Objetivo:
#   - Processar arquivos de um cenário: TXT de visibilidade e sinais_usuario.csv.
#   - Gera relatório básico e arquivo JSON com correlação de sinais.
# ==============================
def processar_cenario(pasta_cenario, time_step=0.25):
    print("="*60)
    print(f"[INFO] Iniciando processamento do cenário: {pasta_cenario}")
    inicio_cenario = time.perf_counter()

    # === Verificação de arquivos ===
    etapa_inicio = log_etapa("Verificação de arquivos necessários")
    sinais_path = os.path.join(pasta_cenario, "sinais_usuario.csv")
    if not os.path.exists(sinais_path):
        print(f"[ERRO] Arquivo sinais_usuario.csv não encontrado em {pasta_cenario}")
        return
    txt_files = glob(os.path.join(pasta_cenario, "*.txt"))
    if not txt_files:
        print(f"[ERRO] Nenhum arquivo TXT de visibilidade encontrado em {pasta_cenario}")
        return
    log_etapa("Arquivos verificados", etapa_inicio)

    # === Leitura de sinais_usuario.csv (transformar em formato longo) ===
    etapa_inicio = log_etapa("Início da leitura de sinais_usuario.csv")
    try:
        df_sinais_raw = pd.read_csv(sinais_path)
        df_sinais = df_sinais_raw.melt(id_vars=["Tempo"], var_name="RecursoSegmentoUsuario", value_name="Packet_Number")
        df_sinais.rename(columns={"Tempo": "MJD"}, inplace=True)
        #print(f"[INFO] sinais_usuario.csv carregado e transformado: {len(df_sinais)} registros.")
    except Exception as e:
        print(f"[ERRO] Falha ao ler sinais_usuario.csv: {e}")
        return
    log_etapa("Fim da leitura de sinais_usuario.csv", etapa_inicio)

    # === Processamento de visibilidade ===
    etapa_inicio = log_etapa("Início do processamento dos arquivos TXT de visibilidade")
    all_mjd = []
    vis_data = {}
    for file_path in txt_files:
        filename = os.path.basename(file_path)
        sat_match = re.match(r'^(.*?)[-_]', filename)
        if not sat_match:
            print(f"[WARN] Não foi possível extrair satélite de {filename}. Pulando.")
            continue
        satellite_name = sat_match.group(1)
        segment_type = "usuario" if "Usuario" in filename else "solo"
        vis_data.setdefault(segment_type, {}).setdefault(satellite_name, [])

        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
        except Exception as e:
            print(f"[ERRO] Falha ao ler {filename}: {e}")
            continue

        parsing_table = False
        current_observer = None
        for line in lines:
            line = line.strip()
            if line.startswith("Observer:"):
                current_observer = line.split(":")[1].strip()
            elif line.startswith("Start Time (UTC)"):
                parsing_table = True
                continue
            elif line.startswith("Number of events"):
                parsing_table = False
                continue
            elif parsing_table and not line.startswith('-'):
                parts = re.split(r'\s{2,}', line)
                if len(parts) == 3:
                    start_utc, stop_utc, dur = parts
                    start_mjd = utc_to_mjd(start_utc)
                    stop_mjd = utc_to_mjd(stop_utc)
                    if start_mjd is not None and stop_mjd is not None:
                        vis_data[segment_type][satellite_name].append({
                            "Observer": current_observer,
                            "Start MJD": start_mjd,
                            "Stop MJD": stop_mjd,
                            "Duration (s)": float(dur)
                        })
                        all_mjd.extend([start_mjd, stop_mjd])
    log_etapa("Fim do processamento dos arquivos TXT de visibilidade", etapa_inicio)

    # === Intervalo MJD global ===
    if not all_mjd:
        print(f"[WARN] Nenhum evento válido encontrado. Usando intervalo padrão.")
        start_mjd, end_mjd = 60764, 60770
    else:
        start_mjd = np.floor(min(all_mjd))
        end_mjd = np.ceil(max(all_mjd)) + 1
    print(f"[INFO] Intervalo MJD determinado: {start_mjd} a {end_mjd}")

    #=== Relatório simples ===
    # etapa_inicio = log_etapa("Início da geração do relatório")
    # report_path = os.path.join(pasta_cenario, "analysis_report.txt")
    # try:
        # with open(report_path, 'w', encoding='utf-8') as f:
            # f.write(f"--- Relatório do Cenário ---\n")
            # f.write(f"Pasta: {pasta_cenario}\n")
            # f.write(f"Gerado em: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            # f.write(f"Intervalo MJD: {start_mjd} a {end_mjd} (Passo: {time_step} dias)\n")
            # f.write(f"Sinais carregados: {len(df_sinais)}\n")
            # f.write(f"Satélites identificados:\n")
            # for seg_type, sats in vis_data.items():
                # f.write(f"  - {seg_type.upper()}: {', '.join(sats.keys())}\n")
        # print(f"[INFO] Relatório salvo em {report_path}")
    # except Exception as e:
        # print(f"[ERRO] Falha ao salvar relatório: {e}")
    # log_etapa("Fim da geração do relatório", etapa_inicio)

    # === Correlação ===
    etapa_inicio = log_etapa("Início da correlação de janelas e sinais")
    intersecoes = correlacionar_janelas_e_sinais(vis_data, df_sinais, start_mjd, end_mjd, pasta_cenario)
    log_etapa("Fim da correlação de janelas e sinais", etapa_inicio)

    # === Sumarização de sinais ===
    etapa_inicio = log_etapa("Início da sumarização de sinais")
    json_correlacao = os.path.join(pasta_cenario, "correlacao_sinais.json")
    try:
        sumarizar_sinais(json_correlacao, pasta_cenario)
    except Exception as e:
        print(f"[ERRO] Falha na sumarização de sinais: {e}")
    log_etapa("Fim da sumarização de sinais", etapa_inicio)

    # === Geração do banco unificado ===
    etapa_inicio = log_etapa("Início da geração do banco unificado")
    json_correlacao = os.path.join(pasta_cenario, "correlacao_sinais.json")

    try:
        banco_dados = gerar_banco_unico(json_correlacao, pasta_cenario)
    except Exception as e:
        print(f"[ERRO] Falha ao gerar banco unificado: {e}")

    log_etapa("Fim da geração do banco unificado", etapa_inicio)

    # === Geração do relatório ===
    try:
        gerar_relatorio_txt(banco_dados, pasta_cenario)
    except Exception as e:
        print(f"[ERRO] Falha ao gerar relatório: {e}")

    log_etapa("Relatório do cenário concluído.", etapa_inicio)

# ==============================
# Função: gerar_banco_unico
# Objetivo:
#     - Consolidar todas as informações de sinais recebidos em um único banco de dados estruturado em JSON.
#     - O banco unificado reúne:
#         1. sinais_agrupados:
#             - Lista de sinais únicos por caminho (composição de SinalID, Satélite e Ground Station).
#             - Inclui contagem total de recebimentos e volume acumulado de dados.
#         2. consolidado_por_estacao:
#             - Dicionário com todas as estações do segmento solo.
#             - Para cada estação, lista de todos os sinais recebidos (com origem, satélite e horário).
#         3. sumario_global:
#             - Lista de sinais únicos no cenário, considerando apenas a origem (SinalID).
#             - Inclui métricas de redundância:
#                 • RedundanciaCenario: número total de caminhos únicos percorridos pelo sinal.
#                 • RedundanciaGroundStation: número de caminhos distintos por estação solo.
#
# Entradas:
#     - json_path: Caminho para o arquivo correlacao_sinais.json, gerado anteriormente.
#     - pasta_cenario: Diretório onde o banco unificado será salvo.
#
# Saída:
#     - Um arquivo chamado banco_completo.json salvo na pasta do cenário.
#     - Retorna o dicionário completo em memória para uso adicional.
# ==============================
def gerar_banco_unico(json_path, pasta_cenario):
    """
    Gera um único banco consolidando:
        - sinais_agrupados: sinais únicos por caminho.
        - consolidado_por_estacao: todos os sinais recebidos por cada estação.
        - sumario_global: sinais únicos no cenário com métricas de redundância.
        - metricas: métricas agregadas (estações, cenário e spacecrafts).
    Salva em um único arquivo JSON: banco_completo.json
    """
    import json
    from collections import defaultdict
    import os

    with open(json_path, 'r', encoding='utf-8') as f:
        intersecoes = json.load(f)
    
    # === Estruturas intermediárias ===
    sinais_agrupados = defaultdict(lambda: {"Contagem": 0, "VolumeTotal": 0})
    consolidado_por_estacao = defaultdict(list)
    caminhos_por_sinal = defaultdict(set)
    caminhos_por_sinal_gs = defaultdict(lambda: defaultdict(set))

    # === Processamento dos dados ===
    for inter in intersecoes:
        sat = inter["RecursoSegmentoEspacial"]
        usuario = inter["RecursoSegmentoUsuario"]
        solo = inter["RecursoSegmentoSolo"]

        for sinal in inter["SinaisRecebidos"]:
            sinal_id = f"{usuario}_{sinal['NumeroSerie']}"
            chave = (sinal_id, usuario, sat, solo)
            sinais_agrupados[chave]["Contagem"] += 1
            sinais_agrupados[chave]["VolumeTotal"] += sinal["VolumeDados"]

            caminho = f"{sinal_id}-{sat}-{solo}"
            caminhos_por_sinal[sinal_id].add(caminho)
            caminhos_por_sinal_gs[sinal_id][solo].add(caminho)

            consolidado_por_estacao[solo].append({
                "RecursoSegmentoEspacial": sat,
                "RecursoSegmentoUsuario": usuario,
                "NumeroSerie": sinal["NumeroSerie"],
                "SinalID": sinal_id,
                "VolumeDados": sinal.get("VolumeDados", 0),
                "HorarioRecepcao": sinal["HorarioRecepcao"]
            })

    # === Preparar blocos do banco ===
    sinais_agrupados_list = [
        {
            "SinalID": k[0],
            "RecursoSegmentoUsuario": k[1],
            "RecursoSegmentoEspacial": k[2],
            "RecursoSegmentoSolo": k[3],
            "Contagem": v["Contagem"],
            "VolumeTotal_B": v["VolumeTotal"]
        }
        for k, v in sinais_agrupados.items()
    ]
    consolidado_por_estacao = dict(consolidado_por_estacao)
    sumario_global = [
        {
            "SinalID": sinal_id,
            "RedundanciaCenario": len(caminhos),
            "RedundanciaGroundStation": {gs: len(caminhos_por_sinal_gs[sinal_id][gs]) for gs in caminhos_por_sinal_gs[sinal_id]}
        }
        for sinal_id, caminhos in caminhos_por_sinal.items()
    ]

    # === Calcular métricas ===
    sinais_csv_path = os.path.join(pasta_cenario, "sinais_usuario.csv")
    metricas_completas = calcular_metricas(consolidado_por_estacao, intersecoes, sinais_csv_path)

    # === Banco completo ===
    banco_dados = {
        "sinais_agrupados": sinais_agrupados_list,
        "consolidado_por_estacao": consolidado_por_estacao,
        "sumario_global": sumario_global,
        "metricas": {
            "por_estacao": metricas_completas["por_estacao"],
            "por_spacecraft": metricas_completas["por_spacecraft"],
            "por_cenario": metricas_completas["por_cenario"]
        }
    }

    # === Salvar ===
    nome_cenario = os.path.basename(pasta_cenario.rstrip("/\\"))
    path_banco = os.path.join(pasta_cenario, f"{nome_cenario}_DadosCompletos.json")
    with open(path_banco, "w", encoding="utf-8") as f:
        json.dump(banco_dados, f, indent=2, ensure_ascii=False)

    print(f"[INFO] Banco completo salvo em: {path_banco}")
    print(f"[INFO] {len(sinais_agrupados_list)} sinais únicos (por caminho) | {len(sumario_global)} sinais únicos no cenário | {len(consolidado_por_estacao)} estações processadas.")

    return banco_dados



from collections import defaultdict
import pandas as pd

# ==========================================================
# Função auxiliar: unir intervalos (para evitar sobreposição)
# ==========================================================
def unir_intervalos(janelas):
    """
    Une intervalos sobrepostos de uma lista de tuplas (inicio, fim).
    Retorna o tempo total combinado.
    """
    if not janelas:
        return 0
    janelas = sorted(janelas, key=lambda x: x[0])
    total = 0
    inicio, fim = janelas[0]
    for s, e in janelas[1:]:
        if s <= fim:
            fim = max(fim, e)
        else:
            total += fim - inicio
            inicio, fim = s, e
    total += fim - inicio
    return total

# ==========================================================
# 1. Revisitas, Volumes e Diversidade
# ==========================================================
def calcular_revisitas_volumes(consolidado_por_estacao):
    """
    Calcula:
      - Revisitas médias e máximas por estação e cenário
      - Volume total e duplicado
      - Diversidade de satélites e usuários
    """
    revisitas_estacao = defaultdict(lambda: defaultdict(list))
    revisitas_cenario = defaultdict(list)
    volume_estacao = defaultdict(list)
    volume_cenario = []
    duplicados_estacao = defaultdict(int)
    sat_diversidade_estacao = defaultdict(set)
    usuario_diversidade_estacao = defaultdict(set)
    sat_diversidade_cenario = set()
    usuario_diversidade_cenario = set()
    sinais_por_estacao_usuario = defaultdict(lambda: defaultdict(set))

    for estacao, sinais in consolidado_por_estacao.items():
        por_usuario = defaultdict(list)
        for s in sinais:
            por_usuario[s["RecursoSegmentoUsuario"]].append(s)
            volume_estacao[estacao].append(s["VolumeDados"])
            volume_cenario.append(s["VolumeDados"])
            sat_diversidade_estacao[estacao].add(s["RecursoSegmentoEspacial"])
            usuario_diversidade_estacao[estacao].add(s["RecursoSegmentoUsuario"])
            sat_diversidade_cenario.add(s["RecursoSegmentoEspacial"])
            usuario_diversidade_cenario.add(s["RecursoSegmentoUsuario"])
            sinais_por_estacao_usuario[estacao][s["SinalID"]].add(s["RecursoSegmentoEspacial"])
        for usuario, lista in por_usuario.items():
            lista_ordenada = sorted(lista, key=lambda x: x["HorarioRecepcao"])
            ultimo_tempo, ultimo_sat, ultimo_janela = None, None, None
            for s in lista_ordenada:
                t = s["HorarioRecepcao"]
                sat = s["RecursoSegmentoEspacial"]
                janela = (s.get("JanelaStart", t), s.get("JanelaEnd", t))
                if ultimo_tempo is not None:
                    if sat == ultimo_sat and janela == ultimo_janela:
                        continue
                    intervalo = t - ultimo_tempo
                    revisitas_estacao[estacao][usuario].append(intervalo)
                    revisitas_cenario[usuario].append(intervalo)
                ultimo_tempo, ultimo_sat, ultimo_janela = t, sat, janela

    # Volume duplicado: mesmo sinal por mais de um satélite
    for estacao, por_usuario in sinais_por_estacao_usuario.items():
        for _, sats in por_usuario.items():
            if len(sats) > 1:
                duplicados_estacao[estacao] += (len(sats) - 1) * 32

    return (revisitas_estacao, revisitas_cenario, volume_estacao, volume_cenario,
            duplicados_estacao, sat_diversidade_estacao, usuario_diversidade_estacao,
            sat_diversidade_cenario, usuario_diversidade_cenario)

# ==========================================================
# 2. Cobertura e Eficiência
# ==========================================================
def calcular_cobertura_eficiencia(consolidado_por_estacao,
                                  usuario_diversidade_estacao,
                                  usuario_diversidade_cenario,
                                  df_sinais_csv):
    # 1) Universo de usuários e volume transmitido (como estava)
    usuarios_disponiveis = set(df_sinais_csv.columns[1:])
    volume_transmitido = df_sinais_csv.iloc[:, 1:].applymap(
        lambda x: int(x.split("_")[-1]) if isinstance(x, str) else 0
    ).sum().sum()

    # 2) Cobertura (como estava)
    cobertura_por_estacao = {
        est: (len(usuario_diversidade_estacao[est]) / len(usuarios_disponiveis) * 100)
        if usuarios_disponiveis else 0.0
        for est in usuario_diversidade_estacao
    }
    cobertura_cenario = (len(usuario_diversidade_cenario) / len(usuarios_disponiveis) * 100) if usuarios_disponiveis else 0.0

    # 3) Eficiência deduplicada por SinalID
    #    - por estação: conta cada SinalID no máximo 1x naquela estação
    eficiencia_por_estacao = {}
    for est, sinais in consolidado_por_estacao.items():
        vistos = set()
        total_unico = 0
        for s in sinais:
            sid = s.get("SinalID")
            if sid in vistos:
                continue
            vistos.add(sid)
            total_unico += int(s.get("VolumeDados", 0))
        eficiencia_por_estacao[est] = (total_unico / volume_transmitido * 100.0) if volume_transmitido > 0 else 0.0

    #    - no cenário: conta cada SinalID apenas 1x (independente da estação/satélite)
    vistos_cenario = set()
    total_unico_cenario = 0
    for sinais in consolidado_por_estacao.values():
        for s in sinais:
            sid = s.get("SinalID")
            if sid in vistos_cenario:
                continue
            vistos_cenario.add(sid)
            total_unico_cenario += int(s.get("VolumeDados", 0))
    eficiencia_cenario = (total_unico_cenario / volume_transmitido * 100.0) if volume_transmitido > 0 else 0.0

    return cobertura_por_estacao, cobertura_cenario, eficiencia_por_estacao, eficiencia_cenario, usuarios_disponiveis


# ==========================================================
# 3. Interseções
# ==========================================================
def calcular_tempo_intersecoes(intersecoes):
    """
    Calcula:
      - Tempo total de interseções por estação
      - Tempo total de interseções no cenário
      - Tempo de interseções entre estações (quando o mesmo satélite aparece em mais de uma estação)
    """
    tempo_intersecao_estacao = defaultdict(float)
    tempo_intersecao_total_cenario = 0.0
    tempo_intersecao_entre_estacoes = 0.0
    sat_janelas_por_estacao = defaultdict(list)

    for inter in intersecoes:
        estacao = inter["RecursoSegmentoSolo"]
        sat = inter["RecursoSegmentoEspacial"]
        start, end = inter["Janela"]
        duracao = end - start
        tempo_intersecao_estacao[estacao] += duracao
        tempo_intersecao_total_cenario += duracao
        sat_janelas_por_estacao[sat].append((estacao, start, end))

    for sat, janelas in sat_janelas_por_estacao.items():
        for i in range(len(janelas)):
            for j in range(i + 1, len(janelas)):
                est1, s1, e1 = janelas[i]
                est2, s2, e2 = janelas[j]
                if est1 != est2:
                    inter_start = max(s1, s2)
                    inter_end = min(e1, e2)
                    if inter_start < inter_end:
                        tempo_intersecao_entre_estacoes += inter_end - inter_start

    return tempo_intersecao_estacao, tempo_intersecao_total_cenario, tempo_intersecao_entre_estacoes

# ==========================================================
# 4. Ociosidade e Saturação
# ==========================================================
def calcular_ociosidade_saturacao(intersecoes, consolidado_por_estacao, tempo_total):
    """
    Calcula:
      - Tempo ocioso por estação e no cenário
      - Saturação de enlaces (tempo com múltiplos satélites visíveis simultaneamente)
    """
    from collections import defaultdict

    def unir_intervalos(intervalos):
        """Une intervalos sobrepostos e retorna o tempo total."""
        if not intervalos:
            return 0.0
        intervalos.sort()
        unificados = [intervalos[0]]
        for inicio, fim in intervalos[1:]:
            ultimo_inicio, ultimo_fim = unificados[-1]
            if inicio <= ultimo_fim:
                unificados[-1] = (ultimo_inicio, max(ultimo_fim, fim))
            else:
                unificados.append((inicio, fim))
        return sum(fim - inicio for inicio, fim in unificados)

    tempo_ocioso_por_estacao = {}
    saturacao_por_estacao = {}

    # Cálculo por estação
    for est in consolidado_por_estacao.keys():
        janelas = [(inter["Janela"][0], inter["Janela"][1])
                   for inter in intersecoes if inter["RecursoSegmentoSolo"] == est]
        tempo_visivel = unir_intervalos(janelas)
        tempo_ocioso = tempo_total - tempo_visivel
        tempo_ocioso_por_estacao[est] = tempo_ocioso
        # Saturação: tempo com múltiplas janelas simultâneas
        timeline = []
        for i in range(len(janelas)):
            for j in range(i + 1, len(janelas)):
                inter_start = max(janelas[i][0], janelas[j][0])
                inter_end = min(janelas[i][1], janelas[j][1])
                if inter_start < inter_end:
                    timeline.append((inter_start, inter_end))
        tempo_saturado = unir_intervalos(timeline)
        saturacao_por_estacao[est] = (tempo_saturado / tempo_total) * 100 if tempo_total else 0

    # Tempo ocupado no cenário: união de todas as janelas de todas as estações
    todas_janelas = [(inter["Janela"][0], inter["Janela"][1]) for inter in intersecoes]
    tempo_ocupado_cenario = unir_intervalos(todas_janelas)
    tempo_ocioso_cenario = tempo_total - tempo_ocupado_cenario

    return tempo_ocioso_por_estacao, tempo_ocioso_cenario, saturacao_por_estacao


# ==========================================================
# 5. Diversidade de Caminhos
# ==========================================================
def calcular_diversidade_caminhos(consolidado_por_estacao):
    """
    Calcula a diversidade de caminhos percorridos por cada sinal:
      - Por estação
      - Média geral no cenário
    """
    div_caminhos_por_estacao = {}
    div_caminhos_cenario = []
    for est, sinais in consolidado_por_estacao.items():
        caminhos_por_sinal = {}
        for s in sinais:
            caminhos_por_sinal.setdefault(s["SinalID"], set()).add((s["RecursoSegmentoEspacial"], est))
        diversidades = [len(v) for v in caminhos_por_sinal.values()]
        div_caminhos_por_estacao[est] = (sum(diversidades) / len(diversidades)) if diversidades else 0
        div_caminhos_cenario.extend(diversidades)
    div_caminhos_cenario_media = (sum(div_caminhos_cenario) / len(div_caminhos_cenario)) if div_caminhos_cenario else 0
    return div_caminhos_por_estacao, div_caminhos_cenario_media

# ==========================================================
# 6. Métricas das Spacecrafts
# ==========================================================
def calcular_metricas_spacecraft(intersecoes, usuarios_disponiveis, estacoes_disponiveis, tempo_total):
    """
    Calcula métricas sob a perspectiva dos satélites (por satélite e agregadas no cenário):
      - Por satélite:
        * Tempo total de comunicação com solo (dias)
        * Tempo de interseção solo-usuário (dias e %)
        * Diversidade de enlaces (abs e %)
        * Taxa de utilização (%, sobre o tempo total)
        * Interseções múltiplas (dias e %)
      - No cenário (agregado de todas as spacecrafts):
        * Mesmas métricas agregadas
    Unidades:
      - "_d": tempo em dias (TAIModJulian)
      - "_pct": percentual (%)
    """
    from collections import defaultdict

    def unir_intervalos(intervalos):
        """Une intervalos [s,e] e retorna o tempo total coberto."""
        if not intervalos:
            return 0.0
        intervalos_ordenados = sorted(intervalos, key=lambda x: x[0])
        total = 0.0
        cs, ce = intervalos_ordenados[0]
        for s, e in intervalos_ordenados[1:]:
            if s <= ce:
                ce = max(ce, e)
            else:
                total += (ce - cs)
                cs, ce = s, e
        total += (ce - cs)
        return float(total)

    satelites = set(i["RecursoSegmentoEspacial"] for i in intersecoes)
    metricas_spacecraft = {}
    janelas_por_sat = defaultdict(list)           # sat -> [(s,e,est)]
    janelas_usuario_por_sat = defaultdict(list)   # sat -> [(s,e,est,usr)]

    # Organizar janelas por satélite
    for inter in intersecoes:
        sat = inter["RecursoSegmentoEspacial"]
        est = inter["RecursoSegmentoSolo"]
        usr = inter.get("RecursoSegmentoUsuario")
        start, end = inter["Janela"]
        janelas_por_sat[sat].append((start, end, est))
        if usr is not None:
            janelas_usuario_por_sat[sat].append((start, end, est, usr))

    # ---------- MÉTRICAS POR SPACECRAFT ----------
    for sat in satelites:
        # Tempo total de comunicação com solo (unindo intervalos)
        tempo_solo_d = unir_intervalos([(s, e) for s, e, _ in janelas_por_sat[sat]])
        tempo_solo_pct = (tempo_solo_d / tempo_total * 100.0) if tempo_total > 0 else 0.0

        # Interseção solo-usuário
        janelas_solo = [(s, e) for s, e, _ in janelas_por_sat[sat]]
        janelas_usuario = [(s, e) for s, e, _, _ in janelas_usuario_por_sat[sat]]
        tempo_intersecao_solo_usuario_d = 0.0
        for s1, e1 in janelas_solo:
            for s2, e2 in janelas_usuario:
                inter_start = max(s1, s2)
                inter_end = min(e1, e2)
                if inter_start < inter_end:
                    tempo_intersecao_solo_usuario_d += (inter_end - inter_start)
        tempo_intersecao_solo_usuario_pct = (tempo_intersecao_solo_usuario_d / tempo_total * 100.0) if tempo_total > 0 else 0.0

        # Diversidade de enlaces: possíveis vs realizados
        enlaces_possiveis = set()
        for est in estacoes_disponiveis:
            enlaces_possiveis.add((sat, est))  # sat-solo
            for usr in usuarios_disponiveis:
                enlaces_possiveis.add((usr, sat, est))  # usr-sat-solo (caminho completo)

        enlaces_realizados = set()
        for _, _, est in janelas_por_sat[sat]:
            enlaces_realizados.add((sat, est))
        for _, _, est, usr in janelas_usuario_por_sat[sat]:
            enlaces_realizados.add((usr, sat, est))

        diversidade_abs = len(enlaces_realizados)
        diversidade_pct = (diversidade_abs / len(enlaces_possiveis) * 100.0) if enlaces_possiveis else 0.0

        # Taxa de utilização: tempo conectado / tempo total
        tempo_util_d = unir_intervalos(
            [(s, e) for s, e, _ in janelas_por_sat[sat]] +
            [(s, e) for s, e, _, _ in janelas_usuario_por_sat[sat]]
        )
        taxa_utilizacao_pct = (tempo_util_d / tempo_total * 100.0) if tempo_total > 0 else 0.0

        # Interseções múltiplas (sobreposições entre estações e entre usuários)
        tempo_multiplas_d = 0.0
        js = janelas_por_sat[sat]
        for i in range(len(js)):
            for j in range(i + 1, len(js)):
                s1, e1, est1 = js[i]
                s2, e2, est2 = js[j]
                if est1 != est2:
                    inter_start = max(s1, s2)
                    inter_end = min(e1, e2)
                    if inter_start < inter_end:
                        tempo_multiplas_d += (inter_end - inter_start)

        ju = janelas_usuario_por_sat[sat]
        for i in range(len(ju)):
            for j in range(i + 1, len(ju)):
                s1, e1, _, usr1 = ju[i]
                s2, e2, _, usr2 = ju[j]
                if usr1 != usr2:
                    inter_start = max(s1, s2)
                    inter_end = min(e1, e2)
                    if inter_start < inter_end:
                        tempo_multiplas_d += (inter_end - inter_start)

        tempo_multiplas_pct = (tempo_multiplas_d / tempo_total * 100.0) if tempo_total > 0 else 0.0

        metricas_spacecraft[sat] = {
            "TempoComunicacaoSolo_d": float(tempo_solo_d),
            "TempoComunicacaoSolo_pct": float(tempo_solo_pct),
            "TempoIntersecaoSoloUsuario_d": float(tempo_intersecao_solo_usuario_d),
            "TempoIntersecaoSoloUsuario_pct": float(tempo_intersecao_solo_usuario_pct),
            "DiversidadeEnlacesAbs": int(diversidade_abs),
            "DiversidadeEnlaces_pct": float(diversidade_pct),
            "TaxaUtilizacao_pct": float(taxa_utilizacao_pct),
            "IntersecoesMultiplas_d": float(tempo_multiplas_d),
            "IntersecoesMultiplas_pct": float(tempo_multiplas_pct),
        }

    # ---------- MÉTRICAS AGREGADAS DO CENÁRIO ----------
    todas_janelas_solo = [(s, e) for sat in janelas_por_sat for s, e, _ in janelas_por_sat[sat]]
    todas_janelas_usuario = [(s, e) for sat in janelas_usuario_por_sat for s, e, _, _ in janelas_usuario_por_sat[sat]]

    tempo_total_solo_d = unir_intervalos(todas_janelas_solo)
    tempo_total_util_d = unir_intervalos(todas_janelas_solo + todas_janelas_usuario)

    # Interseção total solo-usuário no cenário
    tempo_intersecao_solo_usuario_total_d = 0.0
    for s1, e1 in todas_janelas_solo:
        for s2, e2 in todas_janelas_usuario:
            inter_start = max(s1, s2)
            inter_end = min(e1, e2)
            if inter_start < inter_end:
                tempo_intersecao_solo_usuario_total_d += (inter_end - inter_start)

    # Diversidade de enlaces no cenário
    enlaces_possiveis_cenario = set()
    for sat in satelites:
        for est in estacoes_disponiveis:
            enlaces_possiveis_cenario.add((sat, est))
            for usr in usuarios_disponiveis:
                enlaces_possiveis_cenario.add((usr, sat, est))

    enlaces_realizados_cenario = set()
    for sat in janelas_por_sat:
        for _, _, est in janelas_por_sat[sat]:
            enlaces_realizados_cenario.add((sat, est))
    for sat in janelas_usuario_por_sat:
        for _, _, est, usr in janelas_usuario_por_sat[sat]:
            enlaces_realizados_cenario.add((usr, sat, est))

    diversidade_abs_cenario = len(enlaces_realizados_cenario)
    diversidade_pct_cenario = (diversidade_abs_cenario / len(enlaces_possiveis_cenario) * 100.0) if enlaces_possiveis_cenario else 0.0
    taxa_utilizacao_total_pct = (tempo_total_util_d / tempo_total * 100.0) if tempo_total > 0 else 0.0

    # Interseções múltiplas no cenário (entre janelas de solo)
    tempo_multiplas_total_d = 0.0
    js = todas_janelas_solo
    for i in range(len(js)):
        for j in range(i + 1, len(js)):
            s1, e1 = js[i]
            s2, e2 = js[j]
            inter_start = max(s1, s2)
            inter_end = min(e1, e2)
            if inter_start < inter_end:
                tempo_multiplas_total_d += (inter_end - inter_start)
    tempo_multiplas_total_pct = (tempo_multiplas_total_d / tempo_total * 100.0) if tempo_total > 0 else 0.0

    metricas_spacecraft_cenario = {
        "TempoComunicacaoSoloTotal_d": float(tempo_total_solo_d),
        "TempoIntersecaoSoloUsuarioTotal_d": float(tempo_intersecao_solo_usuario_total_d),
        "DiversidadeEnlacesAbs": int(diversidade_abs_cenario),
        "DiversidadeEnlaces_pct": float(diversidade_pct_cenario),
        "TaxaUtilizacaoTotal_pct": float(taxa_utilizacao_total_pct),
        "IntersecoesMultiplasTotal_d": float(tempo_multiplas_total_d),
        "IntersecoesMultiplasTotal_pct": float(tempo_multiplas_total_pct),
    }

    # Retorno pronto para ser encaixado sob "metricas"
    return {
        "por_spacecraft": metricas_spacecraft,
        "por_cenario": metricas_spacecraft_cenario,
    }



# ==========================================================
# Função final: Orquestra as métricas
# ==========================================================
def calcular_metricas(consolidado_por_estacao, intersecoes, sinais_csv_path):
    """
    Orquestra o cálculo de todas as métricas:
      - Revisitas (média e máximo) por estação e cenário
      - Volumes (total, médio, duplicados)
      - Cobertura e eficiência
      - Interseções (solo-solo, entre estações)
      - Ociosidade e saturação
      - Diversidade de caminhos
      - Métricas sob perspectiva das Spacecrafts
    """
    df_sinais_csv = pd.read_csv(sinais_csv_path)

    # === 1. Revisitas, Volumes e Diversidade ===
    (revisitas_estacao, revisitas_cenario, volume_estacao, volume_cenario,
     duplicados_estacao, sat_diversidade_estacao, usuario_diversidade_estacao,
     sat_diversidade_cenario, usuario_diversidade_cenario) = calcular_revisitas_volumes(consolidado_por_estacao)

    # === 2. Cobertura e Eficiência ===
    (cobertura_por_estacao, cobertura_cenario,
    eficiencia_por_estacao, eficiencia_cenario,
    usuarios_disponiveis) = calcular_cobertura_eficiencia(
        consolidado_por_estacao,
        usuario_diversidade_estacao, usuario_diversidade_cenario,
        df_sinais_csv
    )

    # === 3. Tempo total de simulação ===
    all_times = [s["HorarioRecepcao"] for sinais in consolidado_por_estacao.values() for s in sinais]
    tempo_total = (max(all_times) - min(all_times)) if len(all_times) > 1 else 1

    # === 4. Interseções ===
    tempo_intersecao_estacao, tempo_intersecao_total_cenario, tempo_intersecao_entre_estacoes = calcular_tempo_intersecoes(intersecoes)

    # === 5. Ociosidade e Saturação ===
    tempo_ocioso_por_estacao, tempo_ocioso_cenario, saturacao_por_estacao = calcular_ociosidade_saturacao(
        intersecoes, consolidado_por_estacao, tempo_total
    )

    # === 6. Diversidade de caminhos ===
    div_caminhos_por_estacao, div_caminhos_cenario_media = calcular_diversidade_caminhos(consolidado_por_estacao)

    # === 7. Métricas das Spacecrafts (retorna por_spacecraft e por_cenario) ===
    metricas_sc = calcular_metricas_spacecraft(
        intersecoes=intersecoes,
        usuarios_disponiveis=usuarios_disponiveis,
        estacoes_disponiveis=consolidado_por_estacao.keys(),
        tempo_total=tempo_total
    )
    por_spacecraft_sc = metricas_sc["por_spacecraft"]
    por_cenario_sc = metricas_sc["por_cenario"]

    # === 8. Consolidação das métricas por estação ===
    metricas_por_estacao = {}
    for estacao, usuarios in revisitas_estacao.items():
        metricas_por_estacao[estacao] = {
            "Revisita": {
                u: {
                    "media_d": (sum(v) / len(v)) if v else None,
                    "max_d": max(v) if v else None
                } for u, v in usuarios.items()
            },
            "VolumeTotal_B": sum(volume_estacao[estacao]),
            "VolumeMedio_B/d": (sum(volume_estacao[estacao]) / tempo_total) if tempo_total > 0 else 0.0,
            "VolumeDuplicado_B": duplicados_estacao[estacao],
            "DiversidadeSatelites": len(sat_diversidade_estacao[estacao]),
            "DiversidadeUsuarios": len(usuario_diversidade_estacao[estacao]),
            "TempoIntersecaoSatelites_d": tempo_intersecao_estacao[estacao],
            "CoberturaUsuarios_pct": cobertura_por_estacao.get(estacao, 0.0),
            "EficienciaRecepcao_pct": eficiencia_por_estacao.get(estacao, 0.0),
            "TempoOcioso_d": tempo_ocioso_por_estacao.get(estacao, 0.0),
            "PercentualOcioso_pct": ((tempo_ocioso_por_estacao.get(estacao, 0.0) / tempo_total) * 100.0) if tempo_total > 0 else 0.0,
            "SaturacaoEnlaces_pct": saturacao_por_estacao.get(estacao, 0.0),
            "DiversidadeCaminhosMedia": div_caminhos_por_estacao.get(estacao, 0.0),
        }

    # === 9. Consolidação das métricas do cenário ===
    metricas_por_cenario = {
        "Revisita": {
            u: {
                "media": (sum(v) / len(v)) if v else None,
                "max": max(v) if v else None
            } for u, v in revisitas_cenario.items()
        },
        "VolumeTotal_B": sum(volume_cenario),
        "VolumeMedio_B/d": (sum(volume_cenario) / tempo_total) if tempo_total > 0 else 0.0,
        "DiversidadeSatelites": len(sat_diversidade_cenario),
        "DiversidadeUsuarios": len(usuario_diversidade_cenario),
        "TempoIntersecaoTotal_d": tempo_intersecao_total_cenario,
        "TempoIntersecaoEntreEstacoes_d": tempo_intersecao_entre_estacoes,
        "CoberturaUsuarios_pct": cobertura_cenario,
        "EficienciaRecepcao_pct": eficiencia_cenario,
        "TempoOcioso_d": tempo_ocioso_cenario,
        "PercentualOcioso_pct": ((tempo_ocioso_cenario / tempo_total) * 100.0) if tempo_total > 0 else 0.0,
        "DiversidadeCaminhosMedia": div_caminhos_cenario_media,

        # --- Integra os agregados das spacecrafts no nível de cenário ---
        "TempoComunicacaoSoloTotal_d": por_cenario_sc.get("TempoComunicacaoSoloTotal_d", 0.0),
        "TempoIntersecaoSoloUsuarioTotal_d": por_cenario_sc.get("TempoIntersecaoSoloUsuarioTotal_d", 0.0),
        "DiversidadeEnlacesAbs": por_cenario_sc.get("DiversidadeEnlacesAbs", 0),
        "DiversidadeEnlaces_pct": por_cenario_sc.get("DiversidadeEnlaces_pct", 0.0),
        "TaxaUtilizacaoTotal_pct": por_cenario_sc.get("TaxaUtilizacaoTotal_pct", 0.0),
        "IntersecoesMultiplasTotal_d": por_cenario_sc.get("IntersecoesMultiplasTotal_d", 0.0),
        "IntersecoesMultiplasTotal_pct": por_cenario_sc.get("IntersecoesMultiplasTotal_pct", 0.0),
    }

    return {
        "por_estacao": metricas_por_estacao,
        "por_cenario": metricas_por_cenario,
        "por_spacecraft": por_spacecraft_sc,
    }




# ==============================
# Função: sumarizar_sinais
# Objetivo:
#     - Ler o arquivo correlacao_sinais.json (resultado da correlação de janelas e sinais).
#     - Agrupar sinais repetidos considerando a composição:
#         RecursoSegmentoUsuario + NumeroSerie + RecursoSegmentoEspacial + RecursoSegmentoSolo.
#     - Consolidar, por estação do Segmento Solo, todos os sinais recebidos
#       (independentemente do satélite ou recurso do Segmento Usuário).
#     - Salvar os resultados em dois arquivos JSON:
#         - sinais_agrupados.json: lista de sinais únicos com contagem e volume total.
#         - consolidado_por_estacao.json: todos os sinais recebidos por cada estação.
# Entradas:
#     - json_path: caminho do arquivo correlacao_sinais.json.
#     - pasta_cenario: diretório onde os arquivos consolidados serão salvos.
# Saídas:
#     - sinais_agrupados: lista de dicionários com os sinais únicos e suas métricas.
#     - consolidado_por_estacao: dicionário com todos os sinais recebidos por estação solo.
# ==============================

def sumarizar_sinais(json_path, pasta_cenario):
    """
    Lê o JSON de interseções e:
    - Agrupa sinais repetidos considerando fonte + numero (RecursoSegmentoUsuario_NumeroSerie) + Satélite + Estação.
    - Consolida listas de sinais por estação do segmento solo.
    Salva dois arquivos: sinais_agrupados.json e consolidado_por_estacao.json
    """
    with open(json_path, 'r', encoding='utf-8') as f:
        intersecoes = json.load(f)
    
    # Agrupar sinais repetidos
    sinais_agrupados = defaultdict(lambda: {"Contagem": 0, "VolumeTotal": 0})
    consolidado_por_estacao = defaultdict(list)

    for inter in intersecoes:
        sat = inter["RecursoSegmentoEspacial"]
        usuario = inter["RecursoSegmentoUsuario"]
        solo = inter["RecursoSegmentoSolo"]

        for sinal in inter["SinaisRecebidos"]:
            sinal_id = f"{usuario}_{sinal['NumeroSerie']}"  # Fonte + Número
            chave = (sinal_id, usuario, sat, solo)
            sinais_agrupados[chave]["Contagem"] += 1
            sinais_agrupados[chave]["VolumeTotal"] += sinal["VolumeDados"]

            # Consolidar por estação solo
            consolidado_por_estacao[solo].append({
                "RecursoSegmentoEspacial": sat,
                "RecursoSegmentoUsuario": usuario,
                "NumeroSerie": sinal["NumeroSerie"],
                "SinalID": sinal_id,
                "VolumeDados": sinal["VolumeDados"],
                "HorarioRecepcao": sinal["HorarioRecepcao"]
            })
    
    # Converter defaultdicts para listas normais
    sinais_agrupados = [
        {
            "SinalID": k[0],
            "RecursoSegmentoUsuario": k[1],
            "RecursoSegmentoEspacial": k[2],
            "RecursoSegmentoSolo": k[3],
            "Contagem": v["Contagem"],
            "VolumeTotal": v["VolumeTotal"]
        }
        for k, v in sinais_agrupados.items()
    ]
    consolidado_por_estacao = dict(consolidado_por_estacao)

    # Salvar arquivos
    path_sinais = os.path.join(pasta_cenario, "sinais_agrupados.json")
    path_estacoes = os.path.join(pasta_cenario, "consolidado_por_estacao.json")
    with open(path_sinais, "w", encoding="utf-8") as f:
        json.dump(sinais_agrupados, f, indent=2, ensure_ascii=False)
    with open(path_estacoes, "w", encoding="utf-8") as f:
        json.dump(consolidado_por_estacao, f, indent=2, ensure_ascii=False)

    print(f"[INFO] Sinais únicos agrupados salvos em: {path_sinais}")
    print(f"[INFO] Consolidação por estação salva em: {path_estacoes}")
    print(f"[INFO] {len(sinais_agrupados)} sinais únicos encontrados em {len(consolidado_por_estacao)} estações.")

    return sinais_agrupados, consolidado_por_estacao

"""
Gera um relatório em formato de texto (.txt) com as principais métricas do cenário analisado.

Este relatório tem como objetivo apresentar, de forma tabulada e interpretável, os resultados extraídos
do banco unificado de métricas calculadas previamente. São incluídas informações por estação (revisitas,
volume de dados recebidos, tempos de interseção) e por spacecraft (tempo de comunicação, diversidade
de enlaces, taxa de utilização, etc.).

Para cada métrica, é fornecida uma explicação sucinta sobre seu significado, além de seus valores absolutos
e percentuais quando aplicável.

O relatório é salvo automaticamente na pasta do cenário como `relatorio_metricas.txt`.

Parâmetros:
- banco_metricas (dict): Dicionário contendo todas as métricas calculadas pelo sistema.
- pasta_cenario (str): Caminho da pasta onde o relatório deve ser salvo.
"""
def gerar_relatorio_txt(metricas_completas, pasta_saida):
    '''
    Gera um relatório em formato TXT com as principais métricas calculadas.
    Espera um dicionário no formato do arquivo *_DadosCompletos.json (banco_dados),
    com as chaves: "consolidado_por_estacao" e "metricas" -> ("por_estacao", "por_cenario", "por_spacecraft").
    '''
    nome_cenario = os.path.basename(os.path.normpath(pasta_saida))
    nome_arquivo = f"Relatorio_{nome_cenario}.txt"
    caminho_relatorio = os.path.join(pasta_saida, nome_arquivo)

    # Helpers de formatação
    def f2(x):
        try:
            return f"{float(x):.2f}"
        except Exception:
            return "0.00"

    def i0(x):
        try:
            return int(x)
        except Exception:
            return 0

    with open(caminho_relatorio, "w", encoding="utf-8") as f:
        f.write("RELATÓRIO DE MÉTRICAS DO CENÁRIO\n")
        f.write("=" * 120 + "\n")
        f.write(f"Data da análise: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

        # === Dados do período da simulação ===
        consolidado = metricas_completas.get("consolidado_por_estacao", {})
        todos_mjd = [s.get("HorarioRecepcao") for sinais in consolidado.values() for s in sinais if s.get("HorarioRecepcao") is not None]
        if todos_mjd:
            f.write(f"Início da simulação (TAIModJulian): {min(todos_mjd)}\n")
            f.write(f"Fim da simulação    (TAIModJulian): {max(todos_mjd)}\n")
        else:
            f.write("Dados de simulação indisponíveis.\n")

        # === Listas de recursos ===
        spacecrafts = sorted({s.get("RecursoSegmentoEspacial") for sinais in consolidado.values() for s in sinais if s.get("RecursoSegmentoEspacial")})
        gs_recursos = sorted(consolidado.keys())
        usuarios = sorted({s.get("RecursoSegmentoUsuario") for sinais in consolidado.values() for s in sinais if s.get("RecursoSegmentoUsuario")})

        f.write("\nRecursos do Segmento Espacial (Spacecrafts):\n")
        f.write(", ".join(spacecrafts) + "\n")

        f.write("\nRecursos do Segmento Solo:\n")
        f.write(", ".join(gs_recursos) + "\n")

        f.write("\nRecursos do Segmento Usuário:\n")
        f.write(", ".join(usuarios) + "\n")

        f.write("\n" + "=" * 120 + "\n\n")

        # ========================
        # MÉTRICAS DO CENÁRIO
        # ========================
        cenario = metricas_completas.get("metricas", {}).get("por_cenario", {})

        f.write("MÉTRICAS GERAIS DO CENÁRIO\n")
        f.write(f"Tempo de interseção total entre recursos do segmento solo e usuário: {f2(cenario.get('TempoIntersecaoTotal_d', 0))} dias\n")
        f.write(f"Tempo de interseção entre recursos do segmento solo: {f2(cenario.get('TempoIntersecaoEntreEstacoes_d', 0))} dias\n\n")

        f.write("Cobertura e Eficiência:\n")
        f.write(f"- Cobertura média dos recursos do segmento usuário neste cenário: {f2(cenario.get('CoberturaUsuarios_pct', 0))}%\n")
        f.write(f"- Eficiência média de captura dos sinais enviados pelos recursos do segmento usuário neste cenário: {f2(cenario.get('EficienciaRecepcao_pct', 0))}%\n\n")

        f.write("Ociosidade e Saturação:\n")
        f.write(f"- Tempo ocioso total: {f2(cenario.get('TempoOcioso_d', 0))} dias\n")
        f.write(f"- Percentual de tempo ocioso: {f2(cenario.get('PercentualOcioso_pct', 0))}%\n\n")

        f.write("Diversidade:\n")
        f.write(f"- Diversidade de recursos do segmento usuário contactados: {i0(cenario.get('DiversidadeUsuarios'))}\n")
        f.write(f"- Diversidade de recursos do segmento espacial contactados: {i0(cenario.get('DiversidadeSatelites'))}\n")

        # --- Agregados das spacecrafts no nível do cenário ---
        f.write("\nAgregados das Spacecrafts (cenário):\n")
        f.write(f"- Tempo total de comunicação solo: {f2(cenario.get('TempoComunicacaoSoloTotal_d', 0))} dias\n")
        f.write(f"- Tempo total de interseção solo-usuário: {f2(cenario.get('TempoIntersecaoSoloUsuarioTotal_d', 0))} dias\n")
        f.write(f"- Diversidade de enlaces (absoluta): {i0(cenario.get('DiversidadeEnlacesAbs'))}\n")
        f.write(f"- Diversidade de enlaces (relativa): {f2(cenario.get('DiversidadeEnlaces_pct', 0))}%\n")
        f.write(f"- Taxa de utilização total: {f2(cenario.get('TaxaUtilizacaoTotal_pct', 0))}%\n")
        f.write(f"- Interseções múltiplas (total): {f2(cenario.get('IntersecoesMultiplasTotal_d', 0))} dias | {f2(cenario.get('IntersecoesMultiplasTotal_pct', 0))}%\n")

        # ========================
        # MÉTRICAS POR RECURSO DO SEGMENTO SOLO
        # ========================
        f.write("\n" + "=" * 120 + "\n")
        f.write("MÉTRICAS POR RECURSO DO SEGMENTO SOLO\n")
        for est, dados in metricas_completas.get("metricas", {}).get("por_estacao", {}).items():
            f.write(f"\nRecurso do Segmento Solo: {est}\n")
            f.write(f"- Volume total de dados: {i0(dados.get('VolumeTotal_B'))} Bytes\n")
            f.write(f"- Volume médio diário: {f2(dados.get('VolumeMedio_B/d', 0))} B/d\n")
            f.write(f"- Volume duplicado: {i0(dados.get('VolumeDuplicado_B'))} Bytes\n")
            f.write(f"- Diversidade de Recurso do Segmento Usuário Contactados: {i0(dados.get('DiversidadeUsuarios'))}\n")
            f.write(f"- Diversidade de Recurso do Segmento Espacial Contactados: {i0(dados.get('DiversidadeSatelites'))}\n")
            f.write(f"- Tempo de interseção com Recurso do Segmento Espacial: {f2(dados.get('TempoIntersecaoSatelites_d', 0))} dias\n")
            f.write(f"- Cobertura de Recurso do Segmento Usuário: {f2(dados.get('CoberturaUsuarios_pct', 0))}%\n")
            f.write(f"- Eficiência de recepção: {f2(dados.get('EficienciaRecepcao_pct', 0))}%\n")
            f.write(f"- Tempo ocioso: {f2(dados.get('TempoOcioso_d', 0))} dias\n")
            f.write(f"- Percentual ocioso: {f2(dados.get('PercentualOcioso_pct', 0))}%\n")
            f.write(f"- Saturação do enlace: {f2(dados.get('SaturacaoEnlaces_pct', 0))}%\n")
            f.write(f"- Diversidade de caminhos média: {f2(dados.get('DiversidadeCaminhosMedia', 0))}\n")

            # Revisita por usuário
            f.write("  Revisitas por usuário:\n")
            revisita = dados.get("Revisita") or {}
            for u in sorted(revisita):
                rev = revisita[u] or {}
                f.write(f"    - {u}: média = {f2(rev.get('media_d', 0))} d | máx = {f2(rev.get('max_d', 0))} d\n")

        # ========================
        # MÉTRICAS POR RECURSO DO SEGMENTO ESPACIAL
        # ========================
        f.write("\n" + "=" * 120 + "\n")
        f.write("MÉTRICAS POR RECURSO DO SEGMENTO ESPACIAL\n")

        metricas_spacecraft = metricas_completas.get("metricas", {}).get("por_spacecraft", {})
        for sat in sorted(metricas_spacecraft):
            v = metricas_spacecraft[sat]
            f.write(f"\nRecurso do Segmento Espacial: {sat}\n")
            f.write(f"- Tempo de comunicação com solo: {f2(v.get('TempoComunicacaoSolo_d', 0))} dias | {f2(v.get('TempoComunicacaoSolo_pct', 0))}%\n")
            f.write(f"- Tempo de interseção solo-usuário: {f2(v.get('TempoIntersecaoSoloUsuario_d', 0))} dias | {f2(v.get('TempoIntersecaoSoloUsuario_pct', 0))}%\n")
            f.write(f"- Diversidade de enlaces (absoluta): {i0(v.get('DiversidadeEnlacesAbs'))}\n")
            f.write(f"- Diversidade de enlaces (relativa): {f2(v.get('DiversidadeEnlaces_pct', 0))}%\n")
            f.write(f"- Taxa de utilização: {f2(v.get('TaxaUtilizacao_pct', 0))}%\n")
            f.write(f"- Interseções múltiplas: {f2(v.get('IntersecoesMultiplas_d', 0))} dias | {f2(v.get('IntersecoesMultiplas_pct', 0))}%\n")

    print(f"[INFO] Relatório salvo em: {caminho_relatorio}")



def executar_todos_os_cenarios(time_step):
    print("[INFO] Iniciando execução dos scripts GMAT sequencialmente.")
    base_scripts = os.path.join(pasta_saida, "scripts_gmat_completos")
    
    for nome_cenario in os.listdir(base_scripts):
        pasta_cenario = os.path.join(base_scripts, nome_cenario)
        script_path = os.path.join(pasta_cenario, f"{nome_cenario}.script")
        if not os.path.isfile(script_path):
            continue

        startup_temp = os.path.join(pasta_cenario, f"gmat_startup_temp_{nome_cenario}.txt")

        print(f"[INFO] Executando cenário: {nome_cenario}")
        executar_gmat_script_para_cenario(GMAT_EXE, script_path, startup_temp)
        print(f"[INFO] Cenário {nome_cenario} concluído.\n")

        # === Pós-processamento ===
        processar_cenario(pasta_cenario, time_step)


# Directory for input and output
PASTA_BASE_SCRIPTS = os.path.join("output_json", "scripts_gmat_completos")

def _is_number(x: Any) -> bool:
    """Check if x is a number (int or float, not bool)."""
    return isinstance(x, (int, float)) and not isinstance(x, bool)

def _round2(x: Optional[float]) -> Optional[float]:
    """Round a number to 2 decimal places or return None if x is None."""
    return round(float(x), 2) if x is not None else None

def _calc_dif_min_pct(value: Optional[float], minimum: Optional[float]) -> Optional[float]:
    """
    Calculate ((value - minimum) / minimum) * 100.
    Returns None if value or minimum is None, or if minimum is 0.
    """
    if value is None or minimum is None or minimum == 0:
        return None
    return _round2(((value - minimum) / minimum) * 100.0)

def _flatten_dict(d: Dict, prefix: str = "", top_section: str = "") -> Dict[str, float]:
    """
    Flatten a dictionary into key paths for numeric values with section prefix.
    E.g., {"CoberturaUsuarios_pct": 0.5} -> {"por_cenario/CoberturaUsuarios_pct": 0.5}
          {"Revisita": {"PI": {"max": 0.1}}} -> {"por_cenario/Revisita/PI/max": 0.1}
    """
    result = {}
    for key, value in d.items():
        # Build the path
        new_key = f"{prefix}/{key}" if prefix else key
        # Apply top_section prefix only at the top level
        full_key = f"{top_section}/{new_key}" if top_section else new_key
        if _is_number(value):
            result[full_key] = value  # Store as-is (int or float)
        elif isinstance(value, dict):
            # Recursive call preserving top_section to keep the 'por_*' prefix at leaves
            result.update(_flatten_dict(value, new_key, top_section))
        else:
            print(f"[DEBUG] Skipping non-numeric, non-dict value at {full_key}: type={type(value)}, value={value}")
    return result

def _collect_scenarios(base_dir: str) -> List[Tuple[str, str]]:
    """
    Collect scenario names and their JSON file paths.
    Expected: output_json/scripts_gmat_completos/Cenario_X/Cenario_X_DadosCompletos.json
    """
    scenarios = []
    if not os.path.isdir(base_dir):
        raise FileNotFoundError(f"Base directory not found: {base_dir}")
    for name in sorted(os.listdir(base_dir)):
        folder = os.path.join(base_dir, name)
        if not os.path.isdir(folder):
            continue
        json_path = os.path.join(folder, f"{name}_DadosCompletos.json")
        if os.path.isfile(json_path):
            scenarios.append((name, json_path))
        else:
            print(f"[DEBUG] JSON file not found for scenario {name}: {json_path}")
    return scenarios

def _nest_flat_structure(flat_metricas: Dict[str, Dict[str, Optional[float]]], section: str) -> Dict[str, Any]:
    """
    Converte métricas achatadas em estrutura aninhada.
    Ex.: {"Revisita/PI/max": {...}} -> {"Revisita": {"PI": {"max": {...}}}}
    """
    nested: Dict[str, Any] = {}
    for path, values in flat_metricas.items():
        components = path.split('/')
        current = nested
        for comp in components[:-1]:
            current = current.setdefault(comp, {})
        current[components[-1]] = values
    return nested

def comparar_metricas(base_dir: str) -> Dict[str, Any]:
    """
    Compare metricas across scenarios and produce a JSON output with nested structure.
    Structure:
    {
        "por_cenario": {
            "Revisita": {
                "PI": {
                    "max": {"Cenario_X": {"valor": num|null, "difMinimo_pct": num|null}, ...},
                    ...
                },
                ...
            },
            "CoberturaUsuarios_pct": {...},
            ...
        },
        "por_estacao": {
            "EMMN": {
                "Revisita": {
                    "MG": {
                        "media_d": {...},
                        ...
                    },
                    ...
                },
                ...
            },
            ...
        },
        "por_spacecraft": {...}
    }
    """
    # Collect scenarios
    scenarios = _collect_scenarios(base_dir)
    # Metadados para o relatório
    cenarios_ordenados = [name for name, _ in scenarios]
    min_mjd_global: Optional[float] = None
    max_mjd_global: Optional[float] = None
    
    if not scenarios:
        raise RuntimeError(f"No scenarios found in {base_dir} with pattern [name]_DadosCompletos.json")

    # Load and flatten metricas for each scenario
    metricas_by_scenario: Dict[str, Dict[str, float]] = {}
    for name, path in scenarios:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"[ERROR] Failed to load {path}: {e}")
            continue

        metricas = data.get("metricas", {})
        metricas_by_scenario[name] = {}
        
        # ==== Cálculo de Revisita Média e Máxima sem Revisita por cenário ====
        por_estacao = metricas.get("por_estacao", {})
        revisitas_media = []
        revisitas_max = []

        for estacao, dados_estacao in por_estacao.items():
            revisita_info = dados_estacao.get("Revisita", {})
            for uf, valores in revisita_info.items():
                if isinstance(valores, dict):
                    media_d = valores.get("media_d")
                    max_d = valores.get("max_d")
                    if isinstance(media_d, (int, float)):
                        revisitas_media.append(media_d)
                    if isinstance(max_d, (int, float)):
                        revisitas_max.append(max_d)

        if revisitas_media:
            metricas.setdefault("por_cenario", {})["RevisitaMedia_d"] = sum(revisitas_media) / len(revisitas_media)
        else:
            metricas.setdefault("por_cenario", {})["RevisitaMedia_d"] = None

        if revisitas_max:
            metricas.setdefault("por_cenario", {})["RevisitaMaxSemRevisita_d"] = max(revisitas_max)
        else:
            metricas.setdefault("por_cenario", {})["RevisitaMaxSemRevisita_d"] = None
        # ======================================================================
        
        # === [ADD] Confiabilidade_pct (por_cenario) ===
        # === [FIX] Confiabilidade_pct (por_cenario) sensível à duração ===
        pc = metricas.setdefault("por_cenario", {})

        cov = pc.get("CoberturaUsuarios_pct")
        rev = pc.get("RevisitaMaxSemRevisita_d")  # em dias

        # Captura início/fim MJD a partir do consolidado do próprio arquivo do cenário
        consolidado = data.get("consolidado_por_estacao", {})
        mjds = [s["HorarioRecepcao"] for sinais in consolidado.values() for s in sinais if "HorarioRecepcao" in s]
        duracao_scn = (max(mjds) - min(mjds)) if len(mjds) >= 2 else None

        if cov is not None and isinstance(cov, (int, float)) and \
           rev is not None and isinstance(rev, (int, float)) and rev >= 0 and \
           duracao_scn is not None and duracao_scn > 0:
            # fator em [0,1]: 1 quando não há lacuna; 0 quando a maior lacuna = duração toda
            fator = max(0.0, 1.0 - (float(rev) / float(duracao_scn)))
            confiab = float(cov) * fator
        else:
            # sem informações suficientes, melhor não inflar: use 0.0 (ou None se preferir ausente)
            confiab = 0.0

        pc["Confiabilidade_pct"] = confiab

        # (Opcional) Atualização dos limites globais de MJD para o relatório
        if mjds:
            mn = min(mjds); mx = max(mjds)
            min_mjd_global = mn if (min_mjd_global is None or mn < min_mjd_global) else min_mjd_global
            max_mjd_global = mx if (max_mjd_global is None or mx > max_mjd_global) else max_mjd_global

        
        # Captura início/fim MJD a partir do consolidado do próprio arquivo do cenário
        consolidado = data.get("consolidado_por_estacao", {})
        try:
            mjds = [s["HorarioRecepcao"] for sinais in consolidado.values() for s in sinais if "HorarioRecepcao" in s]
            if mjds:
                mn = min(mjds); mx = max(mjds)
                min_mjd_global = mn if (min_mjd_global is None or mn < min_mjd_global) else min_mjd_global
                max_mjd_global = mx if (max_mjd_global is None or mx > max_mjd_global) else max_mjd_global
        except Exception as _e:
            # tolerante a formatos inesperados
            pass
        
        # Flatten por_cenario
        por_cenario = metricas.get("por_cenario", {})
        metricas_by_scenario[name].update(_flatten_dict(por_cenario, top_section="por_cenario"))
        
        # Flatten por_estacao
        por_estacao = metricas.get("por_estacao", {})
        metricas_by_scenario[name].update(_flatten_dict(por_estacao, top_section="por_estacao"))
        
        # Flatten por_spacecraft
        por_spacecraft = metricas.get("por_spacecraft", {})
        metricas_by_scenario[name].update(_flatten_dict(por_spacecraft, top_section="por_spacecraft"))

    # Collect all unique metric paths
    all_paths = set()
    for metricas in metricas_by_scenario.values():
        all_paths.update(metricas.keys())
    all_paths = sorted(all_paths)

    # Build flat result structure first
    flat_result: Dict[str, Dict[str, Dict[str, Dict[str, Optional[float]]]]] = {
        "por_cenario": {},
        "por_estacao": {},
        "por_spacecraft": {}
    }

    for path in all_paths:
        # Determine section for output
        if path.startswith("por_cenario/"):
            section = "por_cenario"
            metric_key = path[len("por_cenario/"):]
        elif path.startswith("por_estacao/"):
            section = "por_estacao"
            metric_key = path[len("por_estacao/"):]
        elif path.startswith("por_spacecraft/"):
            section = "por_spacecraft"
            metric_key = path[len("por_spacecraft/"):]
        else:
            print(f"[DEBUG] Skipping invalid path: {path}")
            continue

        # Collect values across scenarios
        values = []
        for name in metricas_by_scenario:
            value = metricas_by_scenario[name].get(path)
            if _is_number(value):
                values.append(value)
        
        # Calculate minimum
        minimum = min(values) if values else None

        # Build result for this metric
        flat_result[section][metric_key] = {}
        for name in sorted(metricas_by_scenario.keys()):
            value = metricas_by_scenario[name].get(path)
            value_num = value if _is_number(value) else None  # Preserve original precision
            diff = _calc_dif_min_pct(value_num, minimum)
            flat_result[section][metric_key][name] = {
                "valor": value_num,  # No rounding for valor
                "difMinimo_pct": diff  # Round to 2 decimals
            }

    # Save flat result for debugging (opcional)
    if SAVE_FLAT:
        debug_path = os.path.join(base_dir, "comparativo_cenarios_flat.json")
        with open(debug_path, "w", encoding="utf-8") as f:
            json.dump(flat_result, f, indent=2, ensure_ascii=False)
        print(f"[DEBUG] Flat result saved for debugging: {debug_path}")

    # Convert flat structure to nested structure
    result: Dict[str, Any] = {
        "meta": {
            "cenarios": cenarios_ordenados,
            "inicio_mjd": min_mjd_global,
            "fim_mjd": max_mjd_global,
        },
        "por_cenario": _nest_flat_structure(flat_result["por_cenario"], "por_cenario"),
        "por_estacao": _nest_flat_structure(flat_result["por_estacao"], "por_estacao"),
        "por_spacecraft": _nest_flat_structure(flat_result["por_spacecraft"], "por_spacecraft"),
    }

    # Save output
    out_path = os.path.join(base_dir, "comparativo_cenarios.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(f"[INFO] Comparativo salvo em: {out_path}")

    return result

def _fmt_val_dif(val: Optional[float], dif: Optional[float], is_pct: bool = False) -> str:
    if val is None:
        return "NA"
    if dif is None:
        return f"{val:.2f}%" if is_pct else f"{val:.2f}"
    # dif já vem como percentual (ex.: 20.02)
    sinal = "+" if dif >= 0 else ""
    return f"{val:.2f} ({sinal}{dif:.2f}%)" if not is_pct else f"{val:.2f}% ({sinal}{dif:.2f}%)"

def _presenca_por_chaves(comparativo_sec: Dict[str, Any], cenarios: List[str]) -> Dict[str, Dict[str, bool]]:
    """
    Determina presença por cenário com base na existência de qualquer valor 'valor' não-None
    em qualquer métrica daquele componente.
    - Para por_spacecraft: chaves de 1º nível são os componentes (naves).
    - Para por_estacao: idem (estações).
    """
    presenca: Dict[str, Dict[str, bool]] = {}
    for comp, metricas in comparativo_sec.items():
        presenca[comp] = {c: False for c in cenarios}
        # metricas é: {campo: {Cen: {valor, dif...}, ...}} ou, p/ Revisita, {UF: {subcampo: {...}}}
        # Vamos percorrer profundamente procurando '.get(c)["valor"]' numérico.
        def marca_se_achou(bloco: Any, c: str) -> bool:
            if isinstance(bloco, dict):
                # nó folha esperado: {c: {"valor": ..., "difMinimo_pct": ...}, ...}
                if c in bloco and isinstance(bloco[c], dict) and "valor" in bloco[c]:
                    v = bloco[c]["valor"]
                    return v is not None
                # recursão
                return any(marca_se_achou(v, c) for v in bloco.values())
            return False
        for c in cenarios:
            if marca_se_achou(metricas, c):
                presenca[comp][c] = True
    return presenca

def gerar_relatorio_comparativo_txt(
    comparativo: Dict[str, Any],
    pasta_saida: str,
    nome_arquivo: str = "Relatorio_Comparativo_Cenarios.txt",
) -> None:
    """
    Gera um relatório TXT usando SOMENTE o resultado de comparar_metricas (comparativo_cenarios.json),
    com cabeçalhos de cenários em cada bloco, layout compacto e separadores.
    """
    import os
    from datetime import datetime

    cenarios = comparativo.get("meta", {}).get("cenarios", [])
    inicio_mjd = comparativo.get("meta", {}).get("inicio_mjd")
    fim_mjd = comparativo.get("meta", {}).get("fim_mjd")

    # ===== Layout / Helpers =====
    COL_W = 23             # largura de cada coluna de valores
    LABEL_W_GERAIS = 50    # largura da coluna "Métrica" nas métricas gerais
    LABEL_W_ITEM = 50      # largura da coluna "Campo" nos blocos por estação / por spacecraft
    LABEL_W_SUB = 50       # largura da coluna "Indicador" no bloco Revisita

    def _cols_header(label_title: str, cols: list[str], label_w: int) -> str:
        return label_title.ljust(label_w) + "".join(c.ljust(COL_W) for c in cols) + "\n"

    def _rule(total_cols: int, label_w: int) -> str:
        return "-" * (label_w + COL_W * max(total_cols, 0)) + "\n"

    def _fmt_val_dif(val: Optional[float], dif: Optional[float], is_pct: bool = False) -> str:
        if val is None:
            return "NA"
        if dif is None:
            return f"{val:.2f}%" if is_pct else f"{val:.2f}"
        # mostra sempre o sinal e valor absoluto do delta
        sinal = "+" if dif >= 0 else "-"
        dif_abs = abs(dif)
        return f"{val:.2f}% ({sinal}{dif_abs:.2f}%)" if is_pct else f"{val:.2f} ({sinal}{dif_abs:.2f}%)"

    def _presenca_por_chaves(comparativo_sec: Dict[str, Any], cenarios_list: List[str]) -> Dict[str, Dict[str, bool]]:
        """
        Determina presença por cenário com base na existência de qualquer valor 'valor' não-None
        em qualquer métrica daquele componente.
        - Para por_spacecraft: chaves do 1º nível são os componentes (naves).
        - Para por_estacao: idem (estações).
        """
        presenca: Dict[str, Dict[str, bool]] = {}
        for comp, metricas in comparativo_sec.items():
            presenca[comp] = {c: False for c in cenarios_list}

            def _tem_valor_para_c(bloco: Any, c: str) -> bool:
                if isinstance(bloco, dict):
                    if c in bloco and isinstance(bloco[c], dict) and "valor" in bloco[c]:
                        return bloco[c]["valor"] is not None
                    return any(_tem_valor_para_c(v, c) for v in bloco.values())
                return False

            for c in cenarios_list:
                if _tem_valor_para_c(metricas, c):
                    presenca[comp][c] = True
        return presenca

    # ===== Arquivo de saída =====
    caminho_relatorio = os.path.join(pasta_saida, nome_arquivo)
    os.makedirs(pasta_saida, exist_ok=True)

    with open(caminho_relatorio, "w", encoding="utf-8") as f:
        # Cabeçalho
        f.write("RELATÓRIO COMPARATIVO DE CENÁRIOS\n")
        f.write("=" * 120 + "\n")
        f.write(f"Data da análise: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        if inicio_mjd is not None and fim_mjd is not None:
            f.write(f"Início da simulação (TAIModJulian): {inicio_mjd}\n")
            f.write(f"Fim da simulação    (TAIModJulian): {fim_mjd}\n")
        else:
            f.write("Período da simulação: N/D\n")
        f.write("\n")

        # ===== Presença/Ausência: Spacecrafts =====
        f.write("Recursos do Segmento Espacial (Spacecrafts):\n")
        if cenarios:
            f.write(_cols_header("Componente", cenarios, 52))
            f.write(_rule(len(cenarios), 52))
            pres_sc = _presenca_por_chaves(comparativo.get("por_spacecraft", {}), cenarios)
            for sc in sorted(pres_sc.keys()):
                linha = sc.ljust(52)
                for c in cenarios:
                    linha += ("Presente" if pres_sc[sc][c] else "Ausente").ljust(COL_W)
                f.write(linha + "\n")
        else:
            f.write("  [Sem cenários na seção meta]\n")
        f.write("\n")

        # ===== Presença/Ausência: Estações (GS) =====
        f.write("Recursos do Segmento Solo:\n")
        if cenarios:
            f.write(_cols_header("Componente", cenarios, 52))
            f.write(_rule(len(cenarios), 52))
            pres_gs = _presenca_por_chaves(comparativo.get("por_estacao", {}), cenarios)
            for gs in sorted(pres_gs.keys()):
                linha = gs.ljust(52)
                for c in cenarios:
                    linha += ("Presente" if pres_gs[gs][c] else "Ausente").ljust(COL_W)
                f.write(linha + "\n")
        else:
            f.write("  [Sem cenários na seção meta]\n")

        # ===== Métricas Gerais do Cenário (compacto) =====
        f.write("\nMÉTRICAS GERAIS DO CENÁRIO\n")
        if cenarios:
            f.write(_cols_header("Métrica", cenarios, LABEL_W_GERAIS))
            f.write(_rule(len(cenarios), LABEL_W_GERAIS))
        gerais = comparativo.get("por_cenario", {})
        for metrica, bloco in gerais.items():
            if metrica == "Revisita":
                continue
            if not isinstance(bloco, dict):
                continue
            linha = metrica.ljust(LABEL_W_GERAIS)
            for c in cenarios:
                val = bloco.get(c, {}).get("valor")
                dif = bloco.get(c, {}).get("difMinimo_pct")
                is_pct = metrica.endswith("_pct")
                cel = _fmt_val_dif(val, dif, is_pct=is_pct)
                # prefixa um espaço e usa largura maior para que as colunas não colem
                linha += (" " + cel).ljust(COL_W)
            f.write(linha + "\n")

        # ===== Revisita (por_cenario) =====
        if "Revisita" in gerais and isinstance(gerais["Revisita"], dict):
            f.write("\nREVISITA (CENÁRIO)\n")
            if cenarios:
                f.write(_cols_header("Indicador", cenarios, LABEL_W_SUB))
                f.write(_rule(len(cenarios), LABEL_W_SUB))
            for uf, estat in sorted(gerais["Revisita"].items()):
                f.write(f"- {uf}:\n")
                for sub, bloco in sorted(estat.items()):
                    linha = f"  {sub}".ljust(LABEL_W_SUB)
                    for c in cenarios:
                        val = bloco.get(c, {}).get("valor")
                        dif = bloco.get(c, {}).get("difMinimo_pct")
                        linha += _fmt_val_dif(val, dif).ljust(COL_W)
                    f.write(linha + "\n")

        # ===== Métricas por Estação (resumo) =====
        f.write("\nMÉTRICAS POR RECURSO DO SEGMENTO SOLO (RESUMO)\n")
        if cenarios:
            f.write(_cols_header("Campo", cenarios, LABEL_W_ITEM))
            f.write(_rule(len(cenarios), LABEL_W_ITEM))
        por_est = comparativo.get("por_estacao", {})
        for estacao in sorted(por_est.keys()):
            f.write(_rule(len(cenarios), LABEL_W_ITEM))
            f.write(f"Recurso do Segmento Solo: {estacao}\n")
            for campo, bloco in sorted(por_est[estacao].items()):
                if campo == "Revisita" or not isinstance(bloco, dict):
                    continue
                linha = f"- {campo}".ljust(LABEL_W_ITEM)
                for c in cenarios:
                    val = bloco.get(c, {}).get("valor")
                    dif = bloco.get(c, {}).get("difMinimo_pct")
                    is_pct = campo.endswith("_pct")
                    linha += _fmt_val_dif(val, dif, is_pct=is_pct).ljust(COL_W)
                f.write(linha + "\n")

        # ===== Métricas por Spacecraft (resumo) =====
        f.write("\nMÉTRICAS POR RECURSO DO SEGMENTO ESPACIAL (RESUMO)\n")
        if cenarios:
            f.write(_cols_header("Campo", cenarios, LABEL_W_ITEM))
            f.write(_rule(len(cenarios), LABEL_W_ITEM))
        por_sc = comparativo.get("por_spacecraft", {})
        for sc in sorted(por_sc.keys()):
            f.write(_rule(len(cenarios), LABEL_W_ITEM))
            f.write(f"Recurso do Segmento Espacial: {sc}\n")
            for campo, bloco in sorted(por_sc[sc].items()):
                if not isinstance(bloco, dict):
                    continue
                linha = f"- {campo}".ljust(LABEL_W_ITEM)
                for c in cenarios:
                    val = bloco.get(c, {}).get("valor")
                    dif = bloco.get(c, {}).get("difMinimo_pct")
                    is_pct = campo.endswith("_pct")
                    linha += _fmt_val_dif(val, dif, is_pct=is_pct).ljust(COL_W)
                f.write(linha + "\n")

    print(f"[INFO] Relatório comparativo salvo em: {caminho_relatorio}")




# ==============================
# Programa principal
# ==============================
if __name__ == '__main__':
    # Variaveis dos tempos de interesse
    tempoInteresse = 7
    tempoIntervalo = 1000
    SAVE_FLAT = False  # defina True se quiser gravar o comparativo _flat.json para depuração
 
    
    # Execocao das funcoes
    print("\n\n=== SysMLModel2GMAT - v3.3 ===\n")
    arquivo_zip = 'GOLDS_V3_Short.xml.zip'
    pasta_saida = 'output_json'

    gerar_dicionario_instancias(arquivo_zip, pasta_saida)
    #print("[INFO] Dicionario gerado.")
    extrair_cenarios_componentes(arquivo_zip, pasta_saida)
    print("[INFO] Cenário construidos.")
    
    enriquecer_json(pasta_saida, arquivo_zip)
    #print("[INFO] JSON enriquecido.")
    
    gerar_scripts_gmat(pasta_saida, tempoInteresse)
    print("[INFO] SCRIPT Criado.")
    
    gerar_csv_sinais_segmento_usuario(pasta_saida, tempoIntervalo, tempoInteresse)
    #print("[INFO] CSV criado.")
    
    #print("[INFO] Processo concluído. Arquivos JSON e Scripts gerados.")
    
    # ==============================
    # Configurações do GMAT
    # ==============================
    gmat_dir = r"C:\Users\lucas\OneDrive\Desktop\GMAT_Scripts\GMAT_R2025a"
    GMAT_EXE = os.path.join(gmat_dir, "bin", "GmatConsole.exe")
    PASTA_BASE_SCRIPTS = PASTA_BASE_SCRIPTS = os.path.join("output_json", "scripts_gmat_completos")
    #GMAT_STARTUP_TEMPLATE = os.path.join(gmat_dir, "bin", "gmat_startup_file.txt")
    #GMAT_OUTPUT_BASE = os.path.join(pasta_saida, "gmat_outputs")  # Saída consolidada
    #os.makedirs(GMAT_OUTPUT_BASE, exist_ok=True)   
    
    executar_todos_os_cenarios(tempoIntervalo/2)
    
    comparativo = comparar_metricas(PASTA_BASE_SCRIPTS)

    gerar_relatorio_comparativo_txt(comparativo, PASTA_BASE_SCRIPTS)

    print("[INFO] Relatório comparativo gerado com sucesso.")
    
    