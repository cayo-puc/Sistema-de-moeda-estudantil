"""Fonte única das configurações globais do domínio."""

from datetime import datetime, timezone

from src.config.database import DatabaseManager


class ConfiguracaoService:
    PADROES = {
        "moedas_por_semestre": ("1000", "Quantidade de moedas creditadas ao professor por semestre."),
        "validade_cupom_dias": ("30", "Prazo de validade de cupons, contado a partir do resgate."),
        "percentual_beneficio_maximo": ("50", "Percentual máximo permitido para ofertas de vantagens."),
        "limite_moedas_por_resgate": ("10000", "Limite de moedas permitido em um único resgate."),
    }

    def __init__(self, db: DatabaseManager):
        self.db = db
        with self.db.transaction() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO configuracoes_sistema (chave, valor) VALUES (?, ?)",
                [(key, value[0]) for key, value in self.PADROES.items()],
            )

    def listar(self):
        with self.db.connection() as conn:
            rows = conn.execute("SELECT chave, valor, atualizado_em FROM configuracoes_sistema ORDER BY chave").fetchall()
        return [{"chave": row["chave"], "valor": int(row["valor"]), "descricao": self.PADROES.get(row["chave"], ("", "Configuração de sistema."))[1], "atualizadoEm": row["atualizado_em"]} for row in rows]

    def obter_inteiro(self, chave: str) -> int:
        with self.db.connection() as conn:
            row = conn.execute("SELECT valor FROM configuracoes_sistema WHERE chave = ?", (chave,)).fetchone()
        if row is None:
            raise KeyError(f"Configuração não encontrada: {chave}")
        return int(row["valor"])

    def atualizar(self, valores: dict):
        desconhecidas = set(valores) - set(self.PADROES)
        if desconhecidas:
            raise ValueError(f"Configurações não permitidas: {', '.join(sorted(desconhecidas))}")
        normalizados = {}
        for chave, valor in valores.items():
            try:
                numero = int(valor)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{chave} deve ser um número inteiro.") from exc
            limite = 100 if chave == "percentual_beneficio_maximo" else 100000
            if numero <= 0 or numero > limite:
                raise ValueError(f"{chave} deve estar entre 1 e 100000.")
            normalizados[chave] = str(numero)
        agora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        with self.db.transaction() as conn:
            conn.executemany("UPDATE configuracoes_sistema SET valor = ?, atualizado_em = ? WHERE chave = ?", [(v, agora, k) for k, v in normalizados.items()])
        return self.listar()
