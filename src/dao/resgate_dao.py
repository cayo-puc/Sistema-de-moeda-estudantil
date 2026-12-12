"""
DAO de Resgates e Cupons (`ResgateDAO`) — Lab04S01.
Implementa o resgate atômico de vantagens pelo aluno (HU-10) e a geração
do cupom com código de conferência único (HU-11).
"""

import secrets
from typing import Any, Dict, List

from src.config.database import DatabaseManager
from src.dao.movimentacao_dao import SaldoInsuficienteError
from src.models.entities import Resgate, StatusResgate, TipoMovimentacao, gerar_uuid, instante_atual_iso


class VantagemIndisponivelError(ValueError):
    """Lançada quando a vantagem não existe ou está inativa."""


class ResgateDAO:
    def __init__(self, db_manager: DatabaseManager, configuracao_service=None):
        self.db = db_manager
        self.configuracao_service = configuracao_service

    def resgatar_vantagem(self, aluno_id: str, vantagem_id: str) -> Dict[str, Any]:
        """Executa o resgate em transação atômica: débito, movimentação, resgate e cupom."""
        agora = instante_atual_iso()
        mov_id = gerar_uuid()
        resgate_id = gerar_uuid()
        cupom_id = gerar_uuid()
        codigo_conferencia = f"CUPOM-{secrets.token_hex(4).upper()}"
        validade_dias = self.configuracao_service.obter_inteiro("validade_cupom_dias") if self.configuracao_service else 30
        limite = self.configuracao_service.obter_inteiro("limite_moedas_por_resgate") if self.configuracao_service else 10000

        with self.db.transaction() as conn:
            cur = conn.cursor()

            cur.execute(
                """
                SELECT v.id, v.titulo, v.custo_moedas, v.ativa, v.fotografia_uri,
                       v.empresa_id, u_emp.nome AS empresa_nome, u_emp.email AS empresa_email
                FROM vantagens v
                INNER JOIN usuarios u_emp ON u_emp.id = v.empresa_id
                WHERE v.id = ?
                """,
                (vantagem_id,),
            )
            vantagem = cur.fetchone()
            if not vantagem or not bool(vantagem["ativa"]):
                raise VantagemIndisponivelError("Vantagem não encontrada ou indisponível para resgate.")

            cur.execute(
                """
                SELECT cm.id AS conta_id, cm.saldo_atual, u.nome AS aluno_nome, u.email AS aluno_email
                FROM contas_moedas cm
                INNER JOIN alunos a ON a.usuario_id = cm.usuario_id
                INNER JOIN usuarios u ON u.id = cm.usuario_id
                WHERE cm.usuario_id = ?
                """,
                (aluno_id,),
            )
            conta_aluno = cur.fetchone()
            if not conta_aluno:
                raise LookupError("Conta de moedas do aluno não encontrada.")

            custo = int(vantagem["custo_moedas"])
            if custo > limite:
                raise VantagemIndisponivelError(f"O custo excede o limite vigente de {limite} moedas por resgate.")
            cur.execute(
                """
                UPDATE contas_moedas
                SET saldo_atual = saldo_atual - ?, atualizado_em = ?
                WHERE id = ? AND saldo_atual >= ?
                """,
                (custo, agora, conta_aluno["conta_id"], custo),
            )
            if cur.rowcount == 0:
                raise SaldoInsuficienteError(
                    f"Saldo insuficiente para resgate. Necessário: {custo} moedas; disponível: {conta_aluno['saldo_atual']}."
                )

            cur.execute(
                """
                INSERT INTO movimentacoes (id, tipo, quantidade, instante)
                VALUES (?, ?, ?, ?)
                """,
                (mov_id, TipoMovimentacao.DEBITO_RESGATE.value, custo, agora),
            )
            cur.execute(
                """
                INSERT INTO debitos_resgate (movimentacao_id, conta_origem_id)
                VALUES (?, ?)
                """,
                (mov_id, conta_aluno["conta_id"]),
            )
            cur.execute(
                """
                INSERT INTO resgates (id, aluno_id, vantagem_id, debito_movimentacao_id, instante, custo_aplicado, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (resgate_id, aluno_id, vantagem_id, mov_id, agora, custo, StatusResgate.SOLICITADO.value),
            )
            cur.execute(
                """
                INSERT INTO cupons (id, resgate_id, codigo_conferencia, instante_geracao, instante_validade)
                VALUES (?, ?, ?, ?, datetime(?, ?))
                """,
                (cupom_id, resgate_id, codigo_conferencia, agora, agora, f"+{validade_dias} days"),
            )
            validade = cur.execute("SELECT instante_validade FROM cupons WHERE id = ?", (cupom_id,)).fetchone()["instante_validade"]
            # A solicitação e a emissão são atômicas: estado solicitado existe apenas dentro desta transação.
            cur.execute("UPDATE resgates SET status = ? WHERE id = ? AND status = ?", (StatusResgate.AGUARDANDO_UTILIZACAO.value, resgate_id, StatusResgate.SOLICITADO.value))

            return {
                "resgate": Resgate(
                    id=resgate_id,
                    aluno_id=aluno_id,
                    vantagem_id=vantagem_id,
                    debito_movimentacao_id=mov_id,
                    instante=agora,
                    custo_aplicado=custo,
                    status=StatusResgate.AGUARDANDO_UTILIZACAO.value,
                    codigo_conferencia=codigo_conferencia,
                    instante_validade=validade,
                    vantagem_titulo=vantagem["titulo"],
                    vantagem_fotografia_uri=vantagem["fotografia_uri"],
                    empresa_id=vantagem["empresa_id"],
                    empresa_nome=vantagem["empresa_nome"],
                    aluno_nome=conta_aluno["aluno_nome"],
                    aluno_email=conta_aluno["aluno_email"],
                ).to_dict(),
                "empresaEmail": vantagem["empresa_email"],
                "saldoAlunoAtual": int(conta_aluno["saldo_atual"]) - custo,
            }

    def listar_por_aluno(self, aluno_id: str) -> List[Resgate]:
        return self._listar_com_filtro("r.aluno_id = ?", (aluno_id,))

    def listar_por_empresa(self, empresa_id: str) -> List[Resgate]:
        return self._listar_com_filtro("v.empresa_id = ?", (empresa_id,))

    def transicionar_estado(self, resgate_id: str, status_destino: str, empresa_id: str | None = None) -> str:
        """Aplica uma transição permitida e sua consequência na transação financeira."""
        with self.db.transaction() as conn:
            query = "SELECT r.*, v.empresa_id FROM resgates r JOIN vantagens v ON v.id = r.vantagem_id WHERE r.id = ?"
            params = [resgate_id]
            if empresa_id:
                query += " AND v.empresa_id = ?"
                params.append(empresa_id)
            row = conn.execute(query, params).fetchone()
            if not row:
                raise LookupError("Resgate não encontrado ou não pertence à empresa autenticada.")
            status_atual = row["status"]
            if status_destino in (StatusResgate.EXPIRADO.value, StatusResgate.CONFIRMADO.value):
                cupom = conn.execute("SELECT instante_validade FROM cupons WHERE resgate_id = ?", (resgate_id,)).fetchone()
                vencido = not cupom or not cupom["instante_validade"] or cupom["instante_validade"] <= instante_atual_iso()
                if status_destino == StatusResgate.EXPIRADO.value and not vencido:
                    raise ValueError("O cupom ainda não expirou.")
                if status_destino == StatusResgate.CONFIRMADO.value and vencido:
                    raise ValueError("O cupom expirou e não pode ser confirmado.")
            if not StatusResgate.pode_transicionar(status_atual, status_destino):
                raise ValueError(f"Transição de {status_atual} para {status_destino} não permitida.")
            if status_destino == StatusResgate.CANCELADO.value:
                conta = conn.execute("SELECT id FROM contas_moedas WHERE usuario_id = ?", (row["aluno_id"],)).fetchone()
                agora = instante_atual_iso()
                mov_id = gerar_uuid()
                conn.execute("INSERT INTO movimentacoes (id, tipo, quantidade, instante) VALUES (?, ?, ?, ?)", (mov_id, "ESTORNO_RESGATE", row["custo_aplicado"], agora))
                conn.execute("INSERT INTO estornos_resgate (movimentacao_id, resgate_id, conta_destino_id) VALUES (?, ?, ?)", (mov_id, resgate_id, conta["id"]))
                conn.execute("UPDATE contas_moedas SET saldo_atual = saldo_atual + ?, atualizado_em = ? WHERE id = ?", (row["custo_aplicado"], agora, conta["id"]))
            conn.execute("UPDATE resgates SET status = ? WHERE id = ?", (status_destino, resgate_id))
            return status_destino

    def expirar_vencidos(self) -> int:
        """Fecha automaticamente cupons vencidos ainda aguardando utilização."""
        with self.db.transaction() as conn:
            if not conn.execute("PRAGMA table_info(cupons)").fetchall():
                return 0
            if "instante_validade" not in {row["name"] for row in conn.execute("PRAGMA table_info(cupons)").fetchall()}:
                return 0
            cur = conn.execute("""
                UPDATE resgates SET status = 'EXPIRADO'
                WHERE status IN ('SOLICITADO', 'AGUARDANDO_UTILIZACAO')
                  AND id IN (SELECT resgate_id FROM cupons WHERE instante_validade <= CURRENT_TIMESTAMP)
            """)
            return cur.rowcount

    def _listar_com_filtro(self, where_sql: str, params: tuple) -> List[Resgate]:
        with self.db.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                f"""
                SELECT
                    r.id,
                    r.aluno_id,
                    r.vantagem_id,
                    r.debito_movimentacao_id,
                    r.instante,
                    r.custo_aplicado,
                    r.status,
                    c.codigo_conferencia,
                    c.instante_validade,
                    v.titulo AS vantagem_titulo,
                    v.fotografia_uri AS vantagem_fotografia_uri,
                    v.empresa_id,
                    u_emp.nome AS empresa_nome,
                    u_alu.nome AS aluno_nome,
                    u_alu.email AS aluno_email
                FROM resgates r
                INNER JOIN vantagens v ON v.id = r.vantagem_id
                INNER JOIN usuarios u_emp ON u_emp.id = v.empresa_id
                INNER JOIN usuarios u_alu ON u_alu.id = r.aluno_id
                LEFT JOIN cupons c ON c.resgate_id = r.id
                WHERE {where_sql}
                ORDER BY r.instante DESC
                """,
                params,
            )
            return [
                Resgate(
                    id=row["id"],
                    aluno_id=row["aluno_id"],
                    vantagem_id=row["vantagem_id"],
                    debito_movimentacao_id=row["debito_movimentacao_id"],
                    instante=row["instante"],
                    custo_aplicado=row["custo_aplicado"],
                    status=row["status"],
                    codigo_conferencia=row["codigo_conferencia"],
                    instante_validade=row["instante_validade"],
                    vantagem_titulo=row["vantagem_titulo"],
                    vantagem_fotografia_uri=row["vantagem_fotografia_uri"],
                    empresa_id=row["empresa_id"],
                    empresa_nome=row["empresa_nome"],
                    aluno_nome=row["aluno_nome"],
                    aluno_email=row["aluno_email"],
                )
                for row in cur.fetchall()
            ]
