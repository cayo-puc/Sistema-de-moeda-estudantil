# Relatório de auditoria — estado inicial

## Escopo e evidências

Auditoria do checkout antes da implementação Lab 5; arquivos de referência: `README.md`, `requirements.txt`, código em `app.py` e `src/`, schema e testes existentes. O PDF do laboratório foi renderizado e conferido nas quatro páginas. A página 1 pede duas opções na introdução e três na seção 2; a página 4, seção 3.1 Lab05S01, determina duas e solicita GRASP, diagramas de estados e diagramas de visão geral.

## Arquitetura e tecnologias

- Python 3.10+ e biblioteca padrão (`sqlite3`, `wsgiref`), sem framework web. `requirements.txt` inclui Gunicorn para implantação e SQLAlchemy como dependência opcional, mas o runtime atual não usa ORM.
- MVC simplificado: `src/views` (HTML/CSS/JS), `src/controllers`, `src/services`, `src/dao`, `src/models`; `app.py` roteia WSGI e inicializa os componentes.
- SQLite em `database/moeda_estudantil.db`, criação/seed em `src/config/database.py`, DDL em `database/schema.sql`; DAOs usam SQL parametrizado e `DatabaseManager.transaction()` como Unit of Work.
- Autenticação por token assinado e autorização por tipo de usuário em `app.py`/`AuthService`; notificações persistidas em caixa de saída e envio SMTP opcional.
- Deploy descrito por Render (Gunicorn) e Vercel (proxy). Não há configuração de CI ou verificação estática declarada.

## Funcionalidades preexistentes

CRUD de alunos e empresas; catálogo acadêmico; autenticação; contas e extrato; crédito semestral de 1.000 moedas; transferência professor-aluno; catálogo de vantagens; débito transacional em resgate; cupom único; notificações por e-mail; consultas de resgate por aluno/empresa. O resgate/cupom já existe, mas seu estado era sempre `CONFIRMADO`, sem validade ou transição.

## Problemas comprovados no estado inicial

- **Comprovado:** os seis testes existentes falhavam com `PermissionError` ao apagar os bancos temporários no Windows. O uso de `with sqlite3.Connection` não fecha a conexão; conexões permaneciam abertas após consultas.
- **Comprovado:** o schema só aceitava `CONFIRMADO` para resgates; não existia validade em `cupons`.
- **Comprovado:** o crédito semestral era fixo no DAO e reforçado por `CHECK(quantidade_creditada = 1000)`, impedindo configuração central.
- **Comprovado:** esquema de movimentações não tinha tipo compensatório de estorno.
- **Comprovado:** embora estivesse incluído, SQLAlchemy não estava instalado no ambiente e a aplicação funcional usa `sqlite3` diretamente.
- **Comprovado:** falha nos testes impedia validar regressões até corrigir o fechamento das conexões.

## Suspeitas / pontos a confirmar externamente

- A divergência de quantidade está confirmada no próprio PDF: introdução (página 1) diz duas, seção 2 (página 1) diz três e Lab05S01 (página 4) diz duas; este trabalho segue duas.
- `render.yaml`/`vercel.json` foram inspecionados como configuração declarativa; não houve deploy para confirmar compatibilidade atual dos serviços externos.
- A aplicação original não define papéis de administrador; por isso, edição global foi autorizada a professores existentes, por decisão de integração que deve ser validada pelo grupo/docente.

## Débitos técnicos e riscos

- Um `app.py` WSGI concentra o roteamento; não há framework/roteador dedicado.
- Controllers e DAOs estão acoplados às consultas SQL e ao formato de resposta da API.
- Administração global por professor pode ser mais ampla do que a política institucional desejada.
- Expiração automática acontece na consulta de resgates, sem job agendado; um cupom só muda para expirado quando ocorre consulta.
- Email SMTP é opcional e as notificações são armazenadas localmente mesmo sem SMTP.
- Migração SQLite foi adicionada no bootstrap; precisa ser exercitada em cópia de dados de produção antes de implantação.

## Componentes reutilizados e refatorados

Reutilizados: `DatabaseManager`, autenticação WSGI, `MeritoController`, `VantagemController`, `ResgateDAO`, `MovimentacaoDAO`, entidade `Resgate` e caixa de notificações. Refatorados: fechamento de conexões de leitura em DAOs/services; `StatusResgate`; schema e migrações; parâmetros de crédito semestral e validade do cupom. Novos: `ConfiguracaoService` e rotas/tela de configuração.
