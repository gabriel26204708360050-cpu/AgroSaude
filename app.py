from flask import Flask, render_template, request, redirect, url_for, session
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError
from werkzeug.security import generate_password_hash, check_password_hash
import os
from functools import wraps
from bson import ObjectId
from datetime import date

app = Flask(__name__)
app.secret_key = os.urandom(32)

cliente = MongoClient("mongodb://127.0.0.1:27017")

db = cliente["agrosaude"]
usuarios = db["usuarios"]
exposicoes = db["exposicoes"]
sintomas = db["sintomas"]
trabalhadores = db["trabalhadores"]

usuarios.create_index("email", unique=True)

def acesso_restrito(*perfis):
    def decorator(funcao):
        @wraps(funcao)
        def verificar(*args, **kwargs):
            usuario_id = session.get("usuario_id")

            if not usuario_id or not ObjectId.is_valid(usuario_id):
                return redirect(url_for("login"))

            usuario = usuarios.find_one({
                "_id": ObjectId(usuario_id),
                "ativo": True
            })

            if not usuario:
                session.clear()
                return redirect(url_for("login"))

            if usuario["perfil"] not in perfis:
                return "Acesso não autorizado.", 403

            return funcao(*args, **kwargs)

        return verificar
    return decorator
@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        senha = request.form.get("senha", "")

        usuario = usuarios.find_one({"email": email})

        if not usuario or not usuario["ativo"]:
            return render_template("login.html", erro="E-mail ou senha inválidos.")

        if not check_password_hash(usuario["senha_hash"], senha):
            return render_template("login.html", erro="E-mail ou senha inválidos.")

        session.clear()
        session["usuario_id"] = str(usuario["_id"])
        session["nome"] = usuario["nome"]
        session["perfil"] = usuario["perfil"]

        if usuario["perfil"] == "administrador":
            return redirect(url_for("painel_administrador"))

        if usuario["perfil"] == "profissional":
            return redirect(url_for("painel_profissional"))

        return redirect(url_for("painel_trabalhador"))

    return render_template("login.html")

@app.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        email = request.form.get("email", "").strip().lower()
        senha = request.form.get("senha", "")
        confirmar = request.form.get("confirmar", "")

        if not nome or not email or not senha:
            return render_template("cadastro.html", erro="Preencha todos os campos.")

        if senha != confirmar:
            return render_template("cadastro.html", erro="As senhas não coincidem.")

        if len(senha) < 8:
            return render_template("cadastro.html", erro="A senha deve possuir pelo menos 8 caracteres.")

        novo_usuario = {
            "nome": nome,
            "email": email,
            "senha_hash": generate_password_hash(senha),
            "perfil": "trabalhador",
            "ativo": True
        }

        try:
            usuarios.insert_one(novo_usuario)
        except DuplicateKeyError:
            return render_template("cadastro.html", erro="Este e-mail já está cadastrado.")

        return redirect(url_for("login"))

    return render_template("cadastro.html")

@app.route("/registrar-exposicao", methods=["GET", "POST"])
@acesso_restrito("trabalhador")
def registrar_exposicao():
    if request.method == "POST":
        data = request.form.get("data", "")
        atividade = request.form.get("atividade", "").strip()
        epi = request.form.get("epi", "")
        relato = request.form.get("relato", "").strip()

        if not data or not atividade or not epi:
            return render_template(
                "registrar_exposicao.html",
                erro="Preencha os campos obrigatórios."
            )

        usuario_id = ObjectId(session["usuario_id"])
        trabalhador = trabalhadores.find_one({"id_usuario": usuario_id})

        if not trabalhador:
            return render_template(
                "registrar_exposicao.html",
                erro="Seu cadastro ocupacional ainda não está vinculado."
            )

        resultado = exposicoes.insert_one({
            "id_trabalhador": trabalhador["_id"],
            "id_usuario_registro": usuario_id,
            "data_exposicao": data,
            "atividade_realizada": atividade,
            "uso_de_EPI": epi,
            "relato_da_exposicao": relato
        })

        db["sinalizacoes"].insert_one({
            "id_exposicao": resultado.inserted_id,
            "data_sinalizacao": date.today().strftime("%d/%m/%Y"),
            "motivo": "Registro de possível exposição ocupacional",
            "status": "Pendente"
        })

        return render_template(
            "registrar_exposicao.html",
            sucesso="Exposição registrada com sucesso!"
        )

    return render_template("registrar_exposicao.html")
@app.route("/registrar-sintomas", methods=["GET", "POST"])
@acesso_restrito("trabalhador")
def registrar_sintomas():
    if request.method == "POST":
        data = request.form.get("data", "")
        sintomas_relato = request.form.get("sintomas", "").strip()
        observacoes = request.form.get("observacoes", "").strip()

        if not data or not sintomas_relato:
            return render_template(
                "registrar_sintomas.html",
                erro="Preencha os campos obrigatórios."
            )

        usuario_id = ObjectId(session["usuario_id"])

        trabalhador = trabalhadores.find_one({
            "id_usuario": usuario_id
        })

        if not trabalhador:
            return render_template(
                "registrar_sintomas.html",
                erro="Seu cadastro ocupacional ainda não está vinculado."
            )

        sintomas.insert_one({
            "id_trabalhador": trabalhador["_id"],
            "id_usuario_registro": usuario_id,
            "data_ocorrencia": data,
            "sintomas_relatados": sintomas_relato,
            "observacoes": observacoes
        })

        return render_template(
            "registrar_sintomas.html",
            sucesso="Sintomas registrados com sucesso!"
        )

    return render_template("registrar_sintomas.html")

@app.route("/historico")
@acesso_restrito("trabalhador")
def historico():
    usuario_id = ObjectId(session["usuario_id"])

    trabalhador = trabalhadores.find_one({
        "id_usuario": usuario_id
    })

    registros = []
    total_exposicoes = 0
    total_sintomas = 0

    if trabalhador:
        lista_exposicoes = list(exposicoes.find({
            "id_trabalhador": trabalhador["_id"]
        }))

        lista_sintomas = list(sintomas.find({
            "id_trabalhador": trabalhador["_id"]
        }))

        total_exposicoes = len(lista_exposicoes)
        total_sintomas = len(lista_sintomas)

        for item in lista_exposicoes:
            registros.append({
                "data": item["data_exposicao"],
                "tipo": "Exposição",
                "descricao": item["atividade_realizada"]
            })

        for item in lista_sintomas:
            registros.append({
                "data": item["data_ocorrencia"],
                "tipo": "Sintomas",
                "descricao": item["sintomas_relatados"]
            })

        registros.sort(key=lambda item: item["data"], reverse=True)

    return render_template(
        "historico.html",
        registros=registros,
        total_exposicoes=total_exposicoes,
        total_sintomas=total_sintomas
    )

@app.route("/orientacoes")
@acesso_restrito("trabalhador", "profissional")
def orientacoes():
    return render_template("orientacoes.html")

@app.route("/painel-profissional")
@acesso_restrito("profissional")
def painel_profissional():
    totais = {
        "trabalhadores": trabalhadores.count_documents({}),
        "exposicoes": exposicoes.count_documents({}),
        "sintomas": sintomas.count_documents({}),
        "pendentes": db["sinalizacoes"].count_documents({"status": "Pendente"}),
    }

    return render_template("painel_profissional.html", totais=totais)

@app.route("/cadastrar-trabalhador", methods=["GET", "POST"])
@acesso_restrito("profissional")
def cadastrar_trabalhador():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        comunidade = request.form.get("comunidade", "").strip()
        municipio = request.form.get("municipio", "").strip()
        atividade = request.form.get("atividade", "").strip()

        if not nome or not municipio or not atividade:
            return render_template(
                "cadastrar_trabalhador.html",
                erro="Preencha os campos obrigatórios."
            )

        trabalhadores.insert_one({
            "id_usuario": None,
            "nome": nome,
            "comunidade": comunidade,
            "municipio": municipio,
            "atividade_ocupacional": atividade
        })

        return render_template(
            "cadastrar_trabalhador.html",
            sucesso="Trabalhador cadastrado com sucesso!"
        )

    return render_template("cadastrar_trabalhador.html")

@app.route("/gerenciar-trabalhadores")
@acesso_restrito("profissional")
def gerenciar_trabalhadores():
    lista = list(trabalhadores.find().sort("nome", 1))

    return render_template(
        "gerenciar_trabalhadores.html",
        trabalhadores=lista
    )

@app.route("/sinalizacoes")
@acesso_restrito("profissional")
def sinalizacoes():
    registros = list(db["sinalizacoes"].aggregate([
        {"$sort": {"_id": -1}},
        {"$lookup": {
            "from": "exposicoes",
            "localField": "id_exposicao",
            "foreignField": "_id",
            "as": "exposicao",
        }},
        {"$lookup": {
            "from": "trabalhadores",
            "localField": "exposicao.id_trabalhador",
            "foreignField": "_id",
            "as": "trabalhador",
        }},
        {"$set": {
            "trabalhador": {"$arrayElemAt": ["$trabalhador", 0]},
        }},
    ]))

    contagens = {
        "total": len(registros),
        "pendentes": 0,
        "em_avaliacao": 0,
        "avaliadas": 0,
    }

    for registro in registros:
        status = registro.get("status")
        if status == "Pendente":
            contagens["pendentes"] += 1
        elif status == "Em avaliação":
            contagens["em_avaliacao"] += 1
        elif status == "Avaliada":
            contagens["avaliadas"] += 1

    return render_template(
        "sinalizacoes.html",
        registros=registros,
        contagens=contagens,
    )

@app.route("/sinalizacoes/<id>/avancar", methods=["POST"])
@acesso_restrito("profissional")
def avancar_sinalizacao(id):
    if not ObjectId.is_valid(id):
        return "Sinalização inválida.", 400

    status_atual = request.form.get("status_atual", "")
    proximos = {
        "Pendente": "Em avaliação",
        "Em avaliação": "Avaliada"
    }

    if status_atual not in proximos:
        return "Situação inválida.", 400

    db["sinalizacoes"].update_one(
        {"_id": ObjectId(id), "status": status_atual},
        {"$set": {"status": proximos[status_atual]}}
    )

    return redirect(url_for("sinalizacoes"))

@app.route("/indicadores")
@acesso_restrito("profissional")
def indicadores():
    totais = {
        "trabalhadores": trabalhadores.count_documents({}),
        "exposicoes": exposicoes.count_documents({}),
        "sintomas": sintomas.count_documents({}),
        "pendentes": db["sinalizacoes"].count_documents({"status": "Pendente"}),
        "em_avaliacao": db["sinalizacoes"].count_documents({"status": "Em avaliação"}),
        "avaliadas": db["sinalizacoes"].count_documents({"status": "Avaliada"}),
    }

    opcoes_epi = ["Sim", "Não", "Parcialmente", "Não sei informar"]
    totais["uso_epi"] = [
        exposicoes.count_documents({"uso_de_EPI": opcao})
        for opcao in opcoes_epi
    ]

    hoje = date.today()
    nomes_meses = [
        "Jan", "Fev", "Mar", "Abr", "Mai", "Jun",
        "Jul", "Ago", "Set", "Out", "Nov", "Dez",
    ]
    meses = []
    quantidades = []

    for meses_atras in (3, 2, 1, 0):
        ano, mes_indice = divmod(hoje.year * 12 + hoje.month - 1 - meses_atras, 12)
        prefixo = f"{ano:04d}-{mes_indice + 1:02d}-"
        meses.append(f"{nomes_meses[mes_indice]}/{ano}")
        quantidades.append(
            exposicoes.count_documents({"data_exposicao": {"$regex": f"^{prefixo}"}})
        )

    return render_template(
        "indicadores.html",
        totais=totais,
        meses=meses,
        quantidades=quantidades,
    )

@app.route("/relatorios")
@acesso_restrito("profissional")
def relatorios():
    tipos = {
        "geral": "Relatório geral",
        "exposicoes": "Exposições ocupacionais",
        "sintomas": "Sintomas registrados",
        "sinalizacoes": "Sinalizações",
    }

    tipo = request.args.get("tipo", "geral")
    inicio = request.args.get("inicio", "").strip()
    fim = request.args.get("fim", "").strip()
    erro = ""
    linhas = []

    if tipo not in tipos:
        tipo = "geral"
        erro = "Selecione um tipo de relatório válido."

    try:
        if inicio:
            inicio = date.fromisoformat(inicio).isoformat()
        if fim:
            fim = date.fromisoformat(fim).isoformat()
        if inicio and fim and inicio > fim:
            erro = "A data inicial deve ser anterior ou igual à data final."
    except ValueError:
        erro = "Informe uma data válida."

    if not erro:
        intervalo = {}
        if inicio:
            intervalo["$gte"] = inicio
        if fim:
            intervalo["$lte"] = fim

        if tipo == "geral":
            linhas.append((
                "Trabalhadores cadastrados (total atual)",
                trabalhadores.count_documents({})
            ))

        if tipo in ("geral", "exposicoes"):
            filtro = {"data_exposicao": intervalo} if intervalo else {}
            linhas.append(("Exposições registradas", exposicoes.count_documents(filtro)))

        if tipo in ("geral", "sintomas"):
            filtro = {"data_ocorrencia": intervalo} if intervalo else {}
            linhas.append(("Registros de sintomas", sintomas.count_documents(filtro)))

        if tipo in ("geral", "sinalizacoes"):
            filtro = {"status": "Pendente"}
            if intervalo:
                # As sinalizações foram salvas no formato dia/mês/ano.
                data_sinal = {
                    "$dateFromString": {
                        "dateString": "$data_sinalizacao",
                        "format": "%d/%m/%Y",
                        "onError": None,
                        "onNull": None,
                    }
                }
                data_iso = {
                    "$dateToString": {
                        "date": data_sinal,
                        "format": "%Y-%m-%d",
                        "onNull": None,
                    }
                }
                condicoes = [{"$ne": [data_iso, None]}]
                if inicio:
                    condicoes.append({"$gte": [data_iso, inicio]})
                if fim:
                    condicoes.append({"$lte": [data_iso, fim]})
                filtro["$expr"] = {"$and": condicoes}

            linhas.append((
                "Sinalizações pendentes",
                db["sinalizacoes"].count_documents(filtro)
            ))

    return render_template(
        "relatorios.html",
        tipos=tipos,
        tipo=tipo,
        inicio=inicio,
        fim=fim,
        linhas=linhas,
        erro=erro,
    )

@app.route("/painel-administrador")
@acesso_restrito("administrador")
def painel_administrador():
    totais = {
        "usuarios": usuarios.count_documents({}),
        "trabalhadores": usuarios.count_documents({"perfil": "trabalhador"}),
        "profissionais": usuarios.count_documents({"perfil": "profissional"}),
        "administradores": usuarios.count_documents({"perfil": "administrador"}),
    }

    return render_template("painel_administrador.html", totais=totais)

@app.route("/gerenciar-usuarios")
@acesso_restrito("administrador")
def gerenciar_usuarios():
    contas = list(usuarios.find(
        {},
        {"nome": 1, "email": 1, "perfil": 1, "ativo": 1}
    ).sort("nome", 1))

    return render_template("gerenciar_usuarios.html", contas=contas)

@app.route("/usuarios/<id>/situacao", methods=["POST"])
@acesso_restrito("administrador")
def alterar_situacao_usuario(id):
    if not ObjectId.is_valid(id):
        return "Usuário inválido.", 400

    acao = request.form.get("acao")
    if acao not in ("ativar", "desativar"):
        return "Ação inválida.", 400

    resultado = usuarios.update_one(
        {
            "_id": ObjectId(id),
            "perfil": {"$in": ["trabalhador", "profissional"]},
        },
        {"$set": {"ativo": acao == "ativar"}}
    )

    if resultado.matched_count == 0:
        return "Conta não encontrada ou protegida.", 404

    return redirect(url_for("gerenciar_usuarios"))

@app.route("/painel-trabalhador")
@acesso_restrito("trabalhador")
def painel_trabalhador():
    return render_template("painel_trabalhador.html")

@app.route("/sair", methods=["POST"])
def sair():
    session.clear()
    return redirect(url_for("login"))

@app.route("/consultar-trabalhador/<id>")
@acesso_restrito("profissional")
def consultar_trabalhador(id):
    if not ObjectId.is_valid(id):
        return "Cadastro inválido.", 404

    trabalhador = trabalhadores.find_one({
        "_id": ObjectId(id)
    })

    if not trabalhador:
        return "Trabalhador não encontrado.", 404

    lista_exposicoes = list(exposicoes.find({
        "id_trabalhador": trabalhador["_id"]
    }).sort("data_exposicao", -1))

    lista_sintomas = list(sintomas.find({
        "id_trabalhador": trabalhador["_id"]
    }).sort("data_ocorrencia", -1))

    return render_template(
        "consultar_trabalhador.html",
        trabalhador=trabalhador,
        exposicoes=lista_exposicoes,
        sintomas=lista_sintomas
    )

@app.route("/editar-trabalhador/<id>", methods=["GET", "POST"])
@acesso_restrito("profissional")
def editar_trabalhador(id):
    if not ObjectId.is_valid(id):
        return "Cadastro inválido.", 404

    trabalhador = trabalhadores.find_one({"_id": ObjectId(id)})

    if not trabalhador:
        return "Trabalhador não encontrado.", 404

    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        comunidade = request.form.get("comunidade", "").strip()
        municipio = request.form.get("municipio", "").strip()
        atividade = request.form.get("atividade", "").strip()

        if not nome or not municipio or not atividade:
            return render_template(
                "editar_trabalhador.html",
                trabalhador=trabalhador,
                erro="Preencha os campos obrigatórios."
            )

        trabalhadores.update_one(
            {"_id": ObjectId(id)},
            {"$set": {
                "nome": nome,
                "comunidade": comunidade,
                "municipio": municipio,
                "atividade_ocupacional": atividade
            }}
        )

        return redirect(url_for("gerenciar_trabalhadores"))

    return render_template(
        "editar_trabalhador.html",
        trabalhador=trabalhador
    )

@app.route("/vincular-trabalhador/<id>", methods=["POST"])
@acesso_restrito("profissional")
def vincular_trabalhador(id):
    if not ObjectId.is_valid(id):
        return "Cadastro inválido.", 404

    trabalhador = trabalhadores.find_one({"_id": ObjectId(id)})

    if not trabalhador:
        return "Trabalhador não encontrado.", 404

    if trabalhador.get("id_usuario"):
        return "Este trabalhador já possui uma conta vinculada.", 400

    email = request.form.get("email", "").strip().lower()

    usuario = usuarios.find_one({
        "email": email,
        "perfil": "trabalhador",
        "ativo": True
    })

    if not usuario:
        return "Conta de trabalhador não encontrada.", 404

    if trabalhadores.find_one({"id_usuario": usuario["_id"]}):
        return "Esta conta já está vinculada a outro cadastro.", 400

    trabalhadores.update_one(
        {"_id": ObjectId(id), "id_usuario": None},
        {"$set": {"id_usuario": usuario["_id"]}}
    )

    return redirect(url_for("consultar_trabalhador", id=id))

@app.route("/usuarios/<id>/editar", methods=["GET", "POST"])
@acesso_restrito("administrador")
def editar_usuario(id):
    if not ObjectId.is_valid(id):
        return "Usuário inválido.", 400

    filtro = {"_id": ObjectId(id)}
    conta = usuarios.find_one(filtro, {"nome": 1, "email": 1})
    if conta is None:
        return "Usuário não encontrado.", 404

    erro = ""
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        email = request.form.get("email", "").strip().lower()
        conta.update({"nome": nome, "email": email})

        if not nome or not email:
            erro = "Preencha o nome e o e-mail."
        elif email.count("@") != 1 or email.startswith("@") or email.endswith("@"):
            erro = "Informe um e-mail válido."
        else:
            try:
                resultado = usuarios.update_one(
                    filtro,
                    {"$set": {"nome": nome, "email": email}}
                )
            except DuplicateKeyError:
                erro = "Este e-mail já pertence a outra conta."
            else:
                if resultado.matched_count == 0:
                    return "Usuário não encontrado.", 404
                if session.get("usuario_id") == id:
                    session["nome"] = nome
                return redirect(url_for("gerenciar_usuarios"))

    return render_template("editar_usuario.html", conta=conta, erro=erro)

@app.route("/usuarios/cadastrar", methods=["GET", "POST"])
@acesso_restrito("administrador")
def cadastrar_usuario():
    perfis = {
        "trabalhador": "Trabalhador rural",
        "profissional": "Profissional de saúde",
        "administrador": "Administrador",
    }

    nome = ""
    email = ""
    perfil = "trabalhador"
    erro = ""

    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        email = request.form.get("email", "").strip().lower()
        perfil = request.form.get("perfil", "")
        senha = request.form.get("senha", "")
        confirmar = request.form.get("confirmar", "")

        if not nome or not email:
            erro = "Preencha o nome e o e-mail."
        elif email.count("@") != 1 or email.startswith("@") or email.endswith("@"):
            erro = "Informe um e-mail válido."
        elif perfil not in perfis:
            erro = "Selecione um perfil válido."
        elif len(senha) < 8:
            erro = "Use uma senha com pelo menos 8 caracteres."
        elif senha != confirmar:
            erro = "As senhas precisam ser iguais."
        else:
            try:
                usuarios.insert_one({
                    "nome": nome,
                    "email": email,
                    "perfil": perfil,
                    "senha_hash": generate_password_hash(senha),
                    "ativo": True,
                })
            except DuplicateKeyError:
                erro = "Já existe uma conta com esse e-mail."
            else:
                return redirect(url_for("gerenciar_usuarios"))

    return render_template(
        "cadastrar_usuario.html",
        perfis=perfis,
        nome=nome,
        email=email,
        perfil=perfil,
        erro=erro,
    )

if __name__ == "__main__":
    app.run(debug=True)