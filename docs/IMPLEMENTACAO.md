# Implementação Lab 5 — Release 3

## Configurações

`src/services/configuracao_service.py` centraliza defaults, consulta, validação e atualização transacional em `configuracoes_sistema`. A API autenticada oferece `GET /api/configuracoes` e `PUT /api/configuracoes`; somente professores podem gravar. O formulário correspondente está em `src/views/index.html`/`app.js`. O crédito semestral consome `moedas_por_semestre`; resgate consome `validade_cupom_dias` e `limite_moedas_por_resgate`; percentuais declarados em `dadosOferta` são limitados por `percentual_beneficio_maximo`.

## Ciclo de vida do resgate

`StatusResgate` em `src/models/entities.py` declara cinco estados e transições possíveis. `ResgateDAO` cria o estado `SOLICITADO` dentro da transação e avança para `AGUARDANDO_UTILIZACAO` ao registrar débito e cupom; a transação garante que nenhum estado parcial fique persistido. O cupom recebe data de validade. `PUT /api/resgates/{id}/status` aceita confirmação/cancelamento apenas da empresa proprietária e bloqueia confirmação após a validade. Cancelamento credita o saldo com lançamento compensatório ligado ao resgate original em `estornos_resgate`, sem remover o débito. Cupons vencidos mudam para expirado quando são consultados. A interface exibe status/prazo e ações da empresa.

## Migração e estabilidade

`DatabaseManager` executa migrações SQLite idempotentes no bootstrap. Leituras de DAO/service migraram para `DatabaseManager.connection()`, que sempre fecha a conexão, resolvendo bloqueio de arquivos na plataforma Windows. O esquema de crédito semestral deixou de fixar a quantidade em 1.000, mantendo esse default.

## Arquivos principais

- Novos: `src/services/configuracao_service.py`, `tests/test_lab05_release3.py`, quatro diagramas PlantUML e documentação Lab 5 em `docs/`.
- Modificados: `app.py`, controllers de mérito/vantagem, DAOs de resgate/movimentação e DAOs/services que abriam conexão de leitura, `src/models/entities.py`, `src/config/database.py`, `database/schema.sql`, `src/views/index.html`, `src/views/app.js`.

## Limitações conscientes

- A expiração não usa agendador: ocorre em consulta à lista de resgates.
- O sistema não possui perfil administrador; professor foi usado na edição global, e o grupo deve confirmar essa regra.
- `SOLICITADO` é transitório dentro da transação atômica de resgate; não fica visível em consultas entre requisições.
