"""Testes da configuração centralizada e do ciclo de vida de resgates (Lab05)."""

import os
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from io import BytesIO

from src.config.database import DatabaseManager
from src.controllers.vantagem_controller import VantagemController
from src.dao.resgate_dao import ResgateDAO
from src.models.entities import StatusResgate
from src.services.configuracao_service import ConfiguracaoService
from app import MoedaEstudantilWSGIApp


class TestLab05Release3(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.temp.name, "lab05.db"))
        self.db.init_database()
        self.config = ConfiguracaoService(self.db)
        self.resgates = ResgateDAO(self.db, self.config)

    def _request(self, app, method, path, body=None, token=None):
        raw = json.dumps(body or {}).encode()
        env = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "", "CONTENT_LENGTH": str(len(raw)), "wsgi.input": BytesIO(raw)}
        if token:
            env["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        captured = {}
        def start_response(status, headers): captured["status"] = int(status.split()[0])
        data = json.loads(b"".join(app(env, start_response)).decode())
        return captured["status"], data

    def _login(self, app, email, senha):
        status, data = self._request(app, "POST", "/api/auth/login", {"email": email, "senha": senha})
        self.assertEqual(status, 200)
        return data["dados"]["token"]

    def tearDown(self):
        self.temp.cleanup()

    def test_configuracoes_validacao_e_uso(self):
        self.assertEqual(self.config.obter_inteiro("moedas_por_semestre"), 1000)
        atualizadas = self.config.atualizar({"moedas_por_semestre": "1500", "validade_cupom_dias": 7})
        self.assertEqual(self.config.obter_inteiro("moedas_por_semestre"), 1500)
        self.assertEqual(self.config.obter_inteiro("validade_cupom_dias"), 7)
        self.assertEqual(len(atualizadas), 4)
        with self.assertRaises(ValueError):
            self.config.atualizar({"moedas_por_semestre": 0})
        with self.assertRaises(ValueError):
            self.config.atualizar({"chave_arbitraria": 10})
        self.config.atualizar({"percentual_beneficio_maximo": 10})
        controller = VantagemController(self.db, configuracao_service=self.config)
        status, response = controller.criar("empresa-demo-01", {"titulo": "Desconto", "descricao": "Oferta", "fotografiaUri": "https://example.test/item.png", "custoMoedas": 50, "dadosOferta": "Desconto de 25%"})
        self.assertEqual(status, 400)
        self.assertIn("10%", " ".join(response["detalhes"]))

    def test_grafo_de_transicoes_e_estados_finais(self):
        self.assertTrue(StatusResgate.pode_transicionar("AGUARDANDO_UTILIZACAO", "CONFIRMADO"))
        self.assertTrue(StatusResgate.pode_transicionar("AGUARDANDO_UTILIZACAO", "CANCELADO"))
        self.assertFalse(StatusResgate.pode_transicionar("CONFIRMADO", "SOLICITADO"))
        self.assertFalse(StatusResgate.pode_transicionar("CANCELADO", "AGUARDANDO_UTILIZACAO"))
        self.assertFalse(StatusResgate.pode_transicionar("EXPIRADO", "CONFIRMADO"))

    def test_resgate_cupom_estado_cancelamento_e_estorno(self):
        resultado = self.resgates.resgatar_vantagem("aluno-demo-01", "vant-cafe-02")
        resgate = resultado["resgate"]
        self.assertEqual(resgate["status"], "AGUARDANDO_UTILIZACAO")
        self.assertTrue(resgate["instanteValidade"])
        self.assertEqual(self.resgates.transicionar_estado(resgate["id"], "CANCELADO", "empresa-demo-01"), "CANCELADO")
        saldo = self.db.get_connection()
        try:
            self.assertEqual(saldo.execute("SELECT saldo_atual FROM contas_moedas WHERE usuario_id='aluno-demo-01'").fetchone()[0], 250)
            self.assertEqual(saldo.execute("SELECT COUNT(*) FROM movimentacoes WHERE id=?", (resgate["debitoMovimentacaoId"],)).fetchone()[0], 1)
            self.assertEqual(saldo.execute("SELECT COUNT(*) FROM movimentacoes WHERE tipo='ESTORNO_RESGATE'").fetchone()[0], 1)
            self.assertEqual(saldo.execute("SELECT resgate_id FROM estornos_resgate").fetchone()[0], resgate["id"])
        finally:
            saldo.close()
        with self.assertRaises(ValueError):
            self.resgates.transicionar_estado(resgate["id"], "CONFIRMADO", "empresa-demo-01")

    def test_confirmacao_e_expiracao_por_prazo(self):
        confirmado = self.resgates.resgatar_vantagem("aluno-demo-01", "vant-cafe-02")["resgate"]
        self.resgates.transicionar_estado(confirmado["id"], "CONFIRMADO", "empresa-demo-01")
        with self.assertRaises(ValueError):
            self.resgates.transicionar_estado(confirmado["id"], "CANCELADO", "empresa-demo-01")

        pendente = self.resgates.resgatar_vantagem("aluno-demo-01", "vant-cafe-02")["resgate"]
        antigo = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
        with self.db.transaction() as conn:
            conn.execute("UPDATE configuracoes_sistema SET valor='1' WHERE chave='validade_cupom_dias'")
            conn.execute("UPDATE cupons SET instante_validade=? WHERE resgate_id=?", (antigo, pendente["id"]))
        with self.assertRaises(ValueError):
            self.resgates.transicionar_estado(pendente["id"], "CONFIRMADO", "empresa-demo-01")
        self.assertEqual(self.resgates.expirar_vencidos(), 1)
        self.assertFalse(StatusResgate.pode_transicionar("EXPIRADO", "CONFIRMADO"))

    def test_autorizacao_da_empresa_na_transicao(self):
        resgate = self.resgates.resgatar_vantagem("aluno-demo-01", "vant-cafe-02")["resgate"]
        with self.assertRaises(LookupError):
            self.resgates.transicionar_estado(resgate["id"], "CONFIRMADO", "empresa-desconhecida")

    def test_rotas_configuracao_e_status_por_perfil(self):
        app = MoedaEstudantilWSGIApp(os.path.join(self.temp.name, "http.db"))
        sem_token, _ = self._request(app, "GET", "/api/configuracoes")
        self.assertEqual(sem_token, 401)
        token_aluno = self._login(app, "pedro.queiroz@sga.pucminas.br", "Aluno@2026")
        negado, _ = self._request(app, "PUT", "/api/configuracoes", {"moedas_por_semestre": 2000}, token_aluno)
        self.assertEqual(negado, 403)
        token_prof = self._login(app, "milena.adao@pucminas.br", "Prof@2026")
        salvo, dados = self._request(app, "PUT", "/api/configuracoes", {"moedas_por_semestre": 2000}, token_prof)
        self.assertEqual(salvo, 200)
        self.assertTrue(dados["sucesso"])

        token_empresa = self._login(app, "contato@livrariauniversitaria.com.br", "Parceiro@2026")
        resgate_status, resgate = self._request(app, "POST", "/api/vantagens/vant-cafe-02/resgatar", token=token_aluno)
        self.assertEqual(resgate_status, 201)
        resgate_id = resgate["dados"]["resgate"]["id"]
        confirmado, _ = self._request(app, "PUT", f"/api/resgates/{resgate_id}/status", {"status": "CONFIRMADO"}, token_empresa)
        self.assertEqual(confirmado, 200)
        reversao, _ = self._request(app, "PUT", f"/api/resgates/{resgate_id}/status", {"status": "CANCELADO"}, token_empresa)
        self.assertEqual(reversao, 409)


if __name__ == "__main__":
    unittest.main()
