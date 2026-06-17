import json
import base64
import random
from flask import Flask, render_template, session, redirect, url_for, request
from datetime import date
import hashlib
from collections import defaultdict
from flask import jsonify
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func
import os
import calendar
from datetime import date, timedelta
from flask import url_for

DATA_BASE = date(2026, 4, 4)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Inicializa o Flask
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-fallback-key-change-in-prod')

# --- Configuração do Banco de Dados ---
db_url = os.environ.get('DATABASE_URL', f'sqlite:///{os.path.join(BASE_DIR, "resultados.db")}')
if db_url.startswith('postgres://'):
    db_url = db_url.replace('postgres://', 'postgresql://', 1)
app.config['SQLALCHEMY_DATABASE_URI'] = db_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# --- Modelo de Dados ---
class Resultado(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    desafio_id = db.Column(db.Integer, nullable=False)
    # Palavras usadas para resolver o desafio (ex: 1, 2, 3...)
    palavras_usadas = db.Column(db.Integer, nullable=False)
    data_registro = db.Column(db.Date, nullable=False)

    def __repr__(self):
        return f'<Resultado {self.desafio_id} - {self.palavras_usadas} palavras>'

# Bloco para criar o banco de dados na primeira execução
with app.app_context():
    db.create_all()

# --- Variáveis de Configuração e Dicionário ---

# Dicionário do Jogo
DICIONARIO = set()
try:
    # A localização de 'palavras.txt' pode ser diferente no ambiente de execução.
    # Assumindo que o arquivo está no mesmo diretório.
    with open(os.path.join(BASE_DIR, 'palavras.txt'), 'r', encoding='utf-8') as f:
        # Carrega todas as palavras e as converte para maiúsculas e remove espaços/linhas
        DICIONARIO = {palavra.strip().upper() for palavra in f if len(palavra.strip()) >= 3}
except FileNotFoundError:
    print("ERRO: O arquivo 'palavras.txt' não foi encontrado. O dicionário está vazio.")

# O conjunto total de letras para seleção
# REMOVENDO K, W, X, Y para melhor adaptação ao Português
LETRAS_DISPONIVEIS = list("ABCDEFGHIJLMNOPQRSTUVZ")

# --- Regras de qualidade do tabuleiro ---
VOGAIS = set("AEIOU")
LETRAS_RARAS = set("QZJ")
LETRAS_DIFICEIS = set("QZJHV")

def lado_ruim_demais(tabuleiro):
    for lado in ["Top", "Left", "Right", "Bottom"]:
        letras = tabuleiro[lado]
        num_vogais = sum(1 for l in letras if l in VOGAIS)
        num_dificeis = sum(1 for l in letras if l in LETRAS_DIFICEIS)

        # Evita lado sem vogal e com 2 ou mais letras difíceis
        if num_vogais == 0 and num_dificeis >= 2:
            return True

    return False

def tabuleiro_passou_nas_regras(tabuleiro):
    letras = []
    for lado in ["Top", "Bottom", "Left", "Right"]:
        letras.extend(tabuleiro[lado])

    num_vogais = sum(1 for l in letras if l in VOGAIS)
    num_raras = sum(1 for l in letras if l in LETRAS_RARAS)
    num_dificeis = sum(1 for l in letras if l in LETRAS_DIFICEIS)
    letras_set = set(letras)

    # mínimo 4 vogais
    if num_vogais < 4:
        return False

    # máximo 1 letra rara
    if num_raras > 1:
        return False

    # evita tabuleiro pesado demais
    if num_dificeis > 3:
        return False

    # evita H e Z juntos
    if "H" in letras_set and "Z" in letras_set:
        return False

    # evita lados ruins
    if lado_ruim_demais(tabuleiro):
        return False

    return True

# --- Funções de Geração Diária ---

from datetime import timedelta

def gerar_tabuleiro_para_data(letras_disponiveis, data_referencia):
    """
    Gera um tabuleiro de 12 letras único e determinístico para uma data específica,
    aplicando regras de balanceamento.
    """

    hoje_date = data_referencia
    hoje = hoje_date.strftime("%Y%m%d")
    seed_value = int(hashlib.sha256(hoje.encode('utf-8')).hexdigest(), 16) % (10**8)

    delta = hoje_date - DATA_BASE
    id_desafio_sequencial = delta.days + 1

    LADOS = ['Top', 'Bottom', 'Left', 'Right']
    MAX_TENTATIVAS = 100
    tentativa = 0

    tabuleiro = {'Top': [], 'Bottom': [], 'Left': [], 'Right': []}
    tabuleiro_json_b64 = ""

    while tentativa < MAX_TENTATIVAS:
        random.seed(seed_value + tentativa)

        opostos_map = {'Top': 'Bottom', 'Bottom': 'Top', 'Left': 'Right', 'Right': 'Left'}

        tabuleiro = {'Top': [], 'Bottom': [], 'Left': [], 'Right': []}
        letras_selecionadas = set()

        disponiveis_list = list(letras_disponiveis)
        random.shuffle(disponiveis_list)

        letras_a_distribuir = []

        # 2A) Garantir 4 vogais em lados variados
        vogais_disponiveis_na_lista = [l for l in disponiveis_list if l in VOGAIS]
        vogais_para_colocar = random.sample(
            vogais_disponiveis_na_lista,
            min(4, len(vogais_disponiveis_na_lista))
        )

        lados_para_vogais = random.sample(LADOS, min(4, len(LADOS)))

        for i in range(len(vogais_para_colocar)):
            vogal = vogais_para_colocar[i]
            lado = lados_para_vogais[i]
            tabuleiro[lado].append(vogal)
            letras_selecionadas.add(vogal)

        disponiveis = [l for l in disponiveis_list if l not in letras_selecionadas]

        def get_lado_de(letra, tabuleiro):
            for lado, letras in tabuleiro.items():
                if letra in letras:
                    return lado
            return None

        colocacao_forcada = []
        lados_usados_forcadamente = set()

        # --- Lógica Q/U ---
        u_lado = get_lado_de('U', tabuleiro)
        q_disponivel = 'Q' in disponiveis

        if 'Q' in disponiveis:
            if random.random() < 0.2:
                if u_lado and q_disponivel:
                    lado_oposto = opostos_map[u_lado]

                    if 3 - len(tabuleiro[lado_oposto]) >= 1:
                        colocacao_forcada.append(('Q', lado_oposto))
                        disponiveis.remove('Q')
                        letras_selecionadas.add('Q')
                        lados_usados_forcadamente.add(lado_oposto)
                        lados_usados_forcadamente.add(u_lado)
                    else:
                        tentativa += 1
                        continue

                elif q_disponivel and 'U' in disponiveis:
                    pares_opostos_vagos = []
                    for side1, side2 in [('Top', 'Bottom'), ('Left', 'Right')]:
                        if (3 - len(tabuleiro[side1]) >= 1) and (3 - len(tabuleiro[side2]) >= 1):
                            pares_opostos_vagos.append((side1, side2))

                    if pares_opostos_vagos:
                        lado1, lado2 = pares_opostos_vagos.pop(random.randrange(len(pares_opostos_vagos)))

                        if random.random() < 0.5:
                            q_side, u_side = lado1, lado2
                        else:
                            q_side, u_side = lado2, lado1

                        colocacao_forcada.append(('Q', q_side))
                        colocacao_forcada.append(('U', u_side))

                        disponiveis.remove('Q')
                        disponiveis.remove('U')
                        letras_selecionadas.add('Q')
                        letras_selecionadas.add('U')
                        lados_usados_forcadamente.add(q_side)
                        lados_usados_forcadamente.add(u_side)
                    else:
                        tentativa += 1
                        continue
                else:
                    if 'Q' in disponiveis:
                        disponiveis.remove('Q')
            else:
                if 'Q' in disponiveis:
                    disponiveis.remove('Q')

        # --- Lógica H/Parceiro ---
        h_disponivel = 'H' in disponiveis
        opcoes_pareamento = [l for l in ['C', 'L', 'N'] if l in disponiveis]

        if h_disponivel and opcoes_pareamento:
            par_h = random.choice(opcoes_pareamento)

            pares_opostos_vagos_h = []
            for side1, side2 in [('Top', 'Bottom'), ('Left', 'Right')]:
                if (
                    (3 - len(tabuleiro[side1]) >= 1) and
                    (3 - len(tabuleiro[side2]) >= 1) and
                    side1 not in lados_usados_forcadamente and
                    side2 not in lados_usados_forcadamente
                ):
                    pares_opostos_vagos_h.append((side1, side2))

            if pares_opostos_vagos_h:
                lado1, lado2 = pares_opostos_vagos_h.pop(random.randrange(len(pares_opostos_vagos_h)))

                if random.random() < 0.5:
                    h_side, par_side = lado1, lado2
                else:
                    h_side, par_side = lado2, lado1

                colocacao_forcada.append(('H', h_side))
                colocacao_forcada.append((par_h, par_side))

                disponiveis.remove('H')
                disponiveis.remove(par_h)
                letras_selecionadas.add('H')
                letras_selecionadas.add(par_h)
                lados_usados_forcadamente.add(h_side)
                lados_usados_forcadamente.add(par_side)

        for letra, lado_destino in colocacao_forcada:
            tabuleiro[lado_destino].append(letra)

        letras_aleatorias_necessarias = 12 - len(letras_selecionadas)
        letras_a_distribuir = []

        if letras_aleatorias_necessarias > 0:
            if len(disponiveis) < letras_aleatorias_necessarias:
                tentativa += 1
                continue

            letras_finais = random.sample(disponiveis, letras_aleatorias_necessarias)
            letras_a_distribuir.extend(letras_finais)
            letras_selecionadas.update(letras_finais)

        if len(letras_selecionadas) != 12:
            tentativa += 1
            continue

        random.shuffle(letras_a_distribuir)

        lados_vagas = []
        for lado in LADOS:
            vagas = 3 - len(tabuleiro[lado])
            lados_vagas.extend([lado] * vagas)

        if len(letras_a_distribuir) != len(lados_vagas):
            tentativa += 1
            continue

        random.shuffle(lados_vagas)

        for i, letra in enumerate(letras_a_distribuir):
            lado_destino = lados_vagas[i]
            tabuleiro[lado_destino].append(letra)

        for lado in LADOS:
            random.shuffle(tabuleiro[lado])

        if not tabuleiro_passou_nas_regras(tabuleiro):
            tentativa += 1
            continue

        tabuleiro_json = json.dumps(tabuleiro)
        tabuleiro_json_b64 = base64.b64encode(tabuleiro_json.encode('utf-8')).decode('utf-8')

        return tabuleiro, tabuleiro_json_b64, str(id_desafio_sequencial)

    print("ERRO CRÍTICO: Falha ao gerar um tabuleiro válido após várias tentativas.")
    return tabuleiro, tabuleiro_json_b64, str(id_desafio_sequencial)


def gerar_tabuleiro_diario(letras_disponiveis):
    """
    Gera o tabuleiro do dia atual.
    """
    return gerar_tabuleiro_para_data(letras_disponiveis, date.today())


def gerar_tabuleiro_por_id(id_desafio, letras_disponiveis):
    """
    Reconstrói o tabuleiro real de um desafio antigo com base no id sequencial.
    """
    data_referencia = DATA_BASE + timedelta(days=id_desafio - 1)
    return gerar_tabuleiro_para_data(letras_disponiveis, data_referencia)


# --- Funções de Lógica do Jogo ---

def get_letras_cobertas(palavras_jogadas):
    """Retorna um conjunto de todas as letras usadas nas palavras."""
    letras_cobertas = set()
    for palavra in palavras_jogadas:
        letras_cobertas.update(palavra)
    return letras_cobertas

def validar_palavra(palavra, tabuleiro, ultima_letra):
    """
    Valida a palavra de acordo com as regras do Palavra Quadrada.
    1. Deve ter pelo menos 3 letras.
    2. Deve estar no DICIONARIO.
    3. Todas as letras da palavra devem estar no tabuleiro.
    4. Letras consecutivas não podem vir do mesmo lado do tabuleiro.
    5. A primeira letra deve ser a mesma que a última letra da palavra anterior (se houver).
    """

    # 1. Comprimento Mínimo
    if len(palavra) < 3:
        return False, "❌ A palavra deve ter pelo menos 3 letras."

    # 2. Dicionário
    if palavra not in DICIONARIO:
        return False, "❌ Palavra não encontrada no dicionário."

    # Mapeamento reverso: letra -> lado
    letra_para_lado = {}
    for lado, letras in tabuleiro.items():
        for letra in letras:
            letra_para_lado[letra] = lado

    # 3. Todas as letras devem estar no tabuleiro
    for letra in palavra:
        if letra not in letra_para_lado:
            return False, f"❌ A letra '{letra}' não está no tabuleiro."

    # 5. Validação da primeira letra (continuidade)
    if ultima_letra and palavra[0] != ultima_letra:
        return False, f"❌ A palavra deve começar com a última letra da jogada anterior: '{ultima_letra}'."

    # 4. Validação da regra do Lado (Letras consecutivas em lados diferentes)
    lado_anterior = None
    for letra in palavra:
        lado_atual = letra_para_lado.get(letra)

        if lado_anterior is None:
            lado_anterior = lado_atual
            continue

        if lado_atual == lado_anterior:
            return False, f"❌ Erro! As letras '{palavra[palavra.index(letra)-1]}' e '{letra}' estão no mesmo lado ({lado_atual})."

        lado_anterior = lado_atual

    return True, "Palavra válida."

# --- Rotas do Flask ---

@app.route('/')
def index():
    """Rota principal do jogo Palavra Quadrada."""

    # 1. Inicialização do Desafio Diário
    tabuleiro_do_dia, _, id_desafio_do_dia = gerar_tabuleiro_diario(LETRAS_DISPONIVEIS)

    # Verifica se a sessão está no desafio atual. Se não estiver, reseta a sessão.
    if session.get('id_desafio') != id_desafio_do_dia:
        session.clear()
        session['id_desafio'] = id_desafio_do_dia
        session['tabuleiro'] = tabuleiro_do_dia
        session['ultima_letra_str'] = None
        session['h3_class'] = 'mensagem'
        session['cobertas_completo'] = False
        session.modified = True

    session.setdefault('estado_jogo', {
        'palavras_jogadas': [],
        'mensagem': 'Novo Desafio Diário!',
        'pontos': 0
    })

    palavras_jogadas = session['estado_jogo']['palavras_jogadas']
    letras_cobertas = get_letras_cobertas(palavras_jogadas)

    ultima_letra_para_template = session.get('ultima_letra_str')
    if not palavras_jogadas:
        ultima_letra_para_template = 'QUALQUER LETRA'

    tabuleiro_sessao = session['tabuleiro']

    if isinstance(tabuleiro_sessao, list):
        tabuleiro_sessao = tabuleiro_do_dia
        session['tabuleiro'] = tabuleiro_sessao
        session.modified = True

    todas_letras = set(l for lado in tabuleiro_sessao.values() for l in lado)
    todas_cobertas = len(letras_cobertas) == len(todas_letras)

    if todas_cobertas and not session.get('cobertas_completo', False):
        session['estado_jogo']['mensagem'] = "🎉 Parabéns! Você cobriu todas as 12 letras!"
        session['h3_class'] = 'sucesso'
        session['cobertas_completo'] = True
        session.modified = True

    tabuleiro_json = json.dumps(session['tabuleiro'])
    tabuleiro_b64 = base64.b64encode(tabuleiro_json.encode('utf-8')).decode('utf-8')

    return render_template(
        'home.html',
        palavras_jogadas=palavras_jogadas,
        letras_cobertas_set=letras_cobertas,
        tabuleiro_b64=tabuleiro_b64,
        tabuleiro=session['tabuleiro'],
        estado_jogo=session['estado_jogo'],
        ultima_letra_str=ultima_letra_para_template,
        mensagem=session['estado_jogo']['mensagem'],
        h3_class=session['h3_class'],
        todas_letras_cobertas=todas_cobertas,
        id_desafio=session['id_desafio']
    )

@app.route('/submeter_palavra', methods=['POST'])
def submeter_palavra():
    """Rota para submeter e validar uma nova palavra."""
    palavra = request.form.get('palavra', '').strip().upper()

    ultima_letra = session.get('ultima_letra_str')

    tabuleiro = session.get('tabuleiro')

    if isinstance(tabuleiro, list):
        tabuleiro, _, _ = gerar_tabuleiro_diario(LETRAS_DISPONIVEIS)
        session['tabuleiro'] = tabuleiro

    valido, mensagem = validar_palavra(palavra, tabuleiro, ultima_letra)

    session.setdefault('estado_jogo', {'palavras_jogadas': [], 'mensagem': 'Erro de Estado', 'pontos': 0})

    palavras_atuais = session['estado_jogo']['palavras_jogadas']
    letras_ja_cobertas = get_letras_cobertas(palavras_atuais)

    letras_da_palavra = set(palavra)
    letras_novas_set = letras_da_palavra - letras_ja_cobertas

    if valido:
        if letras_novas_set:
            letras_novas_str = ", ".join(sorted(list(letras_novas_set)))
            mensagem_final = f"✅ Palavra válida: {palavra}! Você cobriu {len(letras_novas_set)} letra(s) nova(s): {letras_novas_str}."
        else:
            mensagem_final = f"✅ Palavra válida: {palavra}! Nenhuma letra nova foi coberta."

        session['estado_jogo']['palavras_jogadas'].append(palavra)
        session['ultima_letra_str'] = palavra[-1]
        session['estado_jogo']['mensagem'] = mensagem_final
        session['h3_class'] = 'sucesso'

        palavras_jogadas_atualizadas = session['estado_jogo']['palavras_jogadas']
        todas_as_letras_cobertas = get_letras_cobertas(palavras_jogadas_atualizadas)
        pontos_atuais = len(todas_as_letras_cobertas)

        session['estado_jogo']['pontos'] = pontos_atuais

        if pontos_atuais == 12:
            session['estado_jogo']['mensagem'] = "🎉 Você cobriu todas as letras em {} palavras! Compartilhe!".format(
                len(palavras_jogadas_atualizadas))
            session['cobertas_completo'] = True

            if session.get('ja_registrado') != session.get('id_desafio'):
                num_palavras = len(palavras_jogadas_atualizadas)

                novo_resultado = Resultado(
                    desafio_id=session['id_desafio'],
                    palavras_usadas=num_palavras,
                    data_registro=date.today()
                )

                db.session.add(novo_resultado)
                db.session.commit()

                session['ja_registrado'] = session['id_desafio']
        else:
            session['cobertas_completo'] = False

        session.modified = True
    else:
        session['estado_jogo']['mensagem'] = mensagem
        session['h3_class'] = 'erro'
        session.modified = True

    return redirect(url_for('index'))

@app.route('/robots.txt')
def robots_txt():
    conteudo = """User-agent: *
Allow: /

Sitemap: https://www.palavraquadrada.com.br/sitemap.xml
"""
    return conteudo, 200, {'Content-Type': 'text/plain; charset=utf-8'}

@app.route('/desafio/<int:dia>')
def desafio(dia):
    tabuleiro_do_dia, tabuleiro_b64, _ = gerar_tabuleiro_por_id(dia, LETRAS_DISPONIVEIS)

    estado_jogo = {
        'palavras_jogadas': [],
        'mensagem': f'Desafio do Dia #{dia}',
        'pontos': 0
    }

    return render_template(
        'home.html',
        tabuleiro=tabuleiro_do_dia,
        tabuleiro_b64=tabuleiro_b64,
        estado_jogo=estado_jogo,
        letras_cobertas_set=set(),
        ultima_letra_str='QUALQUER LETRA',
        h3_class='mensagem',
        todas_letras_cobertas=False,
        id_desafio=dia,
        modo='desafio'
    )

@app.route('/sitemap.xml')
def sitemap_xml():
    urls = ""

    for i in range(1, 400):  # últimos dias
        urls += f"""
        <url>
            <loc>https://www.palavraquadrada.com.br/desafio/{i}</loc>
            <changefreq>daily</changefreq>
            <priority>0.8</priority>
        </url>
        """

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url>
        <loc>https://www.palavraquadrada.com.br/</loc>
        <priority>1.0</priority>
    </url>
    {urls}
</urlset>
"""
    return xml, 200, {'Content-Type': 'application/xml'}

def data_para_id_desafio(data_alvo):
    return (data_alvo - DATA_BASE).days + 1


def id_desafio_para_data(id_desafio):
    return DATA_BASE + timedelta(days=id_desafio - 1)


@app.route('/arquivo')
@app.route('/arquivo/<int:ano>/<int:mes>')
def arquivo(ano=None, mes=None):
    hoje = date.today()

    if ano is None or mes is None:
        ano = hoje.year
        mes = hoje.month

    cal = calendar.Calendar(firstweekday=6)  # domingo
    semanas_raw = cal.monthdatescalendar(ano, mes)

    semanas = []
    for semana in semanas_raw:
        linha = []
        for dia in semana:
            dentro_do_mes = (dia.month == mes)
            disponivel = (dia >= DATA_BASE and dia <= hoje)

            id_desafio = None
            link = None

            if dentro_do_mes and disponivel:
                id_desafio = data_para_id_desafio(dia)
                link = url_for('desafio', dia=id_desafio)

            linha.append({
                'data': dia,
                'numero': dia.day,
                'dentro_do_mes': dentro_do_mes,
                'disponivel': disponivel,
                'id_desafio': id_desafio,
                'link': link,
                'eh_hoje': (dia == hoje),
            })
        semanas.append(linha)

    if mes == 1:
        prev_ano, prev_mes = ano - 1, 12
    else:
        prev_ano, prev_mes = ano, mes - 1

    if mes == 12:
        next_ano, next_mes = ano + 1, 1
    else:
        next_ano, next_mes = ano, mes + 1

    nomes_meses = {
        1: 'Janeiro',
        2: 'Fevereiro',
        3: 'Março',
        4: 'Abril',
        5: 'Maio',
        6: 'Junho',
        7: 'Julho',
        8: 'Agosto',
        9: 'Setembro',
        10: 'Outubro',
        11: 'Novembro',
        12: 'Dezembro',
    }

    return render_template(
        'arquivo.html',
        ano=ano,
        mes=mes,
        nome_mes=nomes_meses[mes],
        semanas=semanas,
        prev_ano=prev_ano,
        prev_mes=prev_mes,
        next_ano=next_ano,
        next_mes=next_mes,
        hoje=hoje,
    )

@app.route('/reset_jogo', methods=['POST'])
def reset_jogo():
    """
    Rota para limpar o progresso, mas manter o desafio do dia.
    """
    id_do_dia = session.get('id_desafio')
    if id_do_dia:
        session['estado_jogo'] = {'palavras_jogadas': [], 'mensagem': 'Progresso redefinido!', 'pontos': 0}
        session['ultima_letra_str'] = None
        session['h3_class'] = 'mensagem'
        session['cobertas_completo'] = False
        session.modified = True

    return redirect(url_for('index'))

@app.route('/api/estatisticas/<int:desafio_id>', methods=['GET'])
def get_estatisticas(desafio_id):
    """
    Calcula e retorna a distribuição de soluções para um dado desafio_id.
    """

    resultados = db.session.query(Resultado.palavras_usadas, func.count(Resultado.id)).\
        filter(Resultado.desafio_id == desafio_id).\
        group_by(Resultado.palavras_usadas).\
        order_by(Resultado.palavras_usadas).\
        all()

    distribuicao = {
        '1-2': 0,
        '3': 0,
        '4': 0,
        '5': 0,
        '6': 0,
        '7': 0,
        '8': 0,
        '9': 0,
        '10+': 0
    }
    total_solucoes = 0

    for palavras_usadas, contagem in resultados:
        total_solucoes += contagem
        if palavras_usadas <= 2:
            distribuicao['1-2'] += contagem
        elif palavras_usadas <= 9:
            distribuicao[str(palavras_usadas)] += contagem
        else:
            distribuicao['10+'] += contagem

    labels_finais = ['1-2', '3', '4', '5', '6', '7', '8', '9', '10+']
    dados_grafico = {
        'labels': labels_finais,
        'data': [distribuicao[label] for label in labels_finais],
        'total': total_solucoes
    }

    return jsonify(dados_grafico)

# Rota de Verificação do Google Search Console
@app.route('/google3555c8b350f138f9.html', methods=['GET'])
def google_site_verification():
    verification_content = 'google-site-verification: google3555c8b350f138f9.html'
    return verification_content, 200, {'Content-Type': 'text/html'}