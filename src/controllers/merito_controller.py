"""
Controlador MVC de Mérito e Extrato (`MeritoController`) — Lab04S01.
Implementa:
- HU-02: Consulta de professores pré-cadastrados
- HU-06: Crédito semestral acumulado (1.000 moedas por período)
- HU-07: Distribuição de moedas do professor para o aluno (com motivo obrigatório)
- HU-08: Disparo de notificação por e-mail ao aluno após transferência efetivada
- HU-09: Consulta de extrato de moedas para Professor e Aluno
"""

from typing import Any, Dict, Tuple

from src.config.database import DatabaseManager
from src.dao.movimentacao_dao import (
    CreditoDuplicadoError,
    MovimentacaoDAO,
    SaldoInsuficienteError,
)
from src.dao.professor_dao import ProfessorDAO
from src.models.entities import Professor, gerar_uuid
from src.config.database import gerar_hash_senha
from src.services.notificacao_service import NotificacaoService
from src.services.configuracao_service import ConfiguracaoService


class MeritoController:
    def __init__(self, db_manager: DatabaseManager, notificacao_service: NotificacaoService | None = None, configuracao_service: ConfiguracaoService | None = None):
        self.professor_dao = ProfessorDAO(db_manager)
        self.movimentacao_dao = MovimentacaoDAO(db_manager)
        self.notificacao_service = notificacao_service or NotificacaoService(db_manager)
        self.configuracao_service = configuracao_service

    def listar_professores(self) -> Tuple[int, Dict[str, Any]]:
        professores = self.professor_dao.listar_todos()
        return 200, {
            "sucesso": True,
            "total": len(professores),
            "dados": [p.to_dict() for p in professores],
        }

    def criar_professor(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        nome = str(payload.get("nome") or "").strip()
        email = str(payload.get("email") or "").strip().lower()
        cpf = str(payload.get("cpf") or "").strip()
        instituicao_id = str(payload.get("instituicaoId") or "").strip()
        departamento_id = str(payload.get("departamentoId") or "").strip()
        senha = str(payload.get("senha") or "")
        erros = []
        if not nome: erros.append("Informe seu nome.")
        if "@" not in email: erros.append("Informe um e-mail válido.")
        if len("".join(ch for ch in cpf if ch.isdigit())) != 11: erros.append("O CPF deve conter 11 dígitos.")
        if len(senha) < 6: erros.append("A senha deve ter pelo menos 6 caracteres.")
        if not instituicao_id or not departamento_id: erros.append("Selecione a instituição e o departamento.")
        if erros:
            return 400, {"sucesso": False, "erro": "Confira os dados do cadastro.", "detalhes": erros}

        from src.dao.catalogo_dao import CatalogoDAO
        catalogo = CatalogoDAO(self.movimentacao_dao.db)
        instituicao = catalogo.buscar_instituicao_por_id(instituicao_id)
        departamento = catalogo.buscar_departamento_por_id(departamento_id)
        if not instituicao or not departamento or departamento["instituicao_id"] != instituicao_id:
            return 400, {"sucesso": False, "erro": "Selecione um departamento da instituição escolhida."}
        if catalogo.email_ja_cadastrado(email):
            return 409, {"sucesso": False, "erro": "Já existe uma conta com este e-mail."}
        if self.professor_dao.buscar_por_cpf(cpf):
            return 409, {"sucesso": False, "erro": "Já existe uma conta com este CPF."}
        professor = Professor(
            id=gerar_uuid(), nome=nome, email=email, hash_senha=gerar_hash_senha(senha),
            cpf=cpf, instituicao_id=instituicao_id, departamento_id=departamento_id,
        )
        criado = self.professor_dao.criar(professor)
        return 201, {"sucesso": True, "mensagem": "Conta de professor criada. Entre com seu e-mail e senha.", "dados": criado.to_dict()}

    def transferir_moedas(self, professor_id: str, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        aluno_id = str(payload.get("alunoId") or "").strip()
        motivo = str(payload.get("motivo") or "").strip()
        try:
            quantidade = int(payload.get("quantidade") or 0)
        except (TypeError, ValueError):
            quantidade = 0

        erros = []
        if not aluno_id:
            erros.append("Selecione o aluno destinatário.")
        if quantidade <= 0:
            erros.append("A quantidade de moedas deve ser um número inteiro positivo.")
        if not motivo:
            erros.append("O motivo do reconhecimento é obrigatório.")
        if erros:
            return 400, {"sucesso": False, "erro": "Dados inválidos na transferência de moedas.", "detalhes": erros}

        try:
            resultado = self.movimentacao_dao.transferir_moedas(
                professor_id=professor_id,
                aluno_id=aluno_id,
                quantidade=quantidade,
                motivo=motivo,
            )
        except LookupError as exc:
            return 404, {"sucesso": False, "erro": str(exc)}
        except SaldoInsuficienteError as exc:
            return 400, {"sucesso": False, "erro": str(exc)}

        notificacao = self.notificacao_service.notificar_recebimento_moedas(
            aluno_email=resultado["alunoEmail"],
            aluno_nome=resultado["alunoNome"],
            professor_nome=resultado["professorNome"],
            quantidade=quantidade,
            motivo=motivo,
            referencia_id=resultado["movimentacaoId"],
        )
        resultado["notificacaoId"] = notificacao.id

        return 201, {
            "sucesso": True,
            "mensagem": f"{quantidade} moedas enviadas para {resultado['alunoNome']}.",
            "dados": resultado,
        }

    def conceder_credito_semestral(self, professor_id: str, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        periodo = str(payload.get("periodo") or "").strip()
        if not periodo:
            return 400, {"sucesso": False, "erro": "Informe o período letivo (ex.: 2026.2)."}

        try:
            quantidade = self.configuracao_service.obter_inteiro("moedas_por_semestre") if self.configuracao_service else 1000
            resultado = self.movimentacao_dao.conceder_credito_semestral(professor_id, periodo, quantidade)
        except LookupError as exc:
            return 404, {"sucesso": False, "erro": str(exc)}
        except CreditoDuplicadoError as exc:
            return 409, {"sucesso": False, "erro": str(exc)}

        return 201, {
            "sucesso": True,
            "mensagem": f"Crédito de {str(resultado['quantidadeCreditada']).replace(',', '.')} moedas ({periodo}) adicionado ao seu saldo.",
            "dados": resultado,
        }

    def consultar_extrato(self, usuario_id: str, tipo_usuario: str) -> Tuple[int, Dict[str, Any]]:
        if tipo_usuario not in ("ALUNO", "PROFESSOR"):
            return 403, {"sucesso": False, "erro": "Extrato de moedas disponível apenas para Alunos e Professores."}

        try:
            extrato = self.movimentacao_dao.consultar_extrato(usuario_id, tipo_usuario)
        except LookupError as exc:
            return 404, {"sucesso": False, "erro": str(exc)}

        return 200, {"sucesso": True, "dados": extrato}
