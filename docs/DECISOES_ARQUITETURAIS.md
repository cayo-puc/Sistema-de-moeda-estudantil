# Decisões arquiteturais — Lab 5, Release 3

## Escopo

Selecionadas duas funcionalidades: **A — gerenciamento centralizado de configurações** e **C — ciclo de vida dos resgates**. A divergência de quantidade no enunciado é resolvida a favor de duas opções porque o texto introdutório e a seção Lab05S01 descritos na solicitação pedem duas (embora outra passagem diga três). A descrição menciona GoF, mas a entrega Lab05S01 pede GRASP explicitamente; a documentação prioriza GRASP.

## Por que A e C

O repositório já tinha resgate, cupom, saldo, extrato e crédito semestral, mas sem ciclo de vida: resgates eram gravados como `CONFIRMADO` e cupom não tinha validade. O fluxo é central ao domínio, testável e permite demonstrar comportamento de estado com integridade financeira. Configurações são necessárias para tornar o crédito semestral e validade realmente parametrizáveis e têm múltiplos consumidores no fluxo de mérito/resgate.

Alternativas: políticas de benefício não tinham cálculo/desconto tipado existente; composição dinâmica não tinha componente base de benefício; documentos de cupom já eram emitidos de forma simples e seriam menos relevantes que o lifecycle; reversão isolada exigiria regra financeira nova e escopo de autorização, mas o cancelamento do resgate exige uma movimentação compensatória delimitada e testável. Por isso, reversão aparece apenas como consequência do cancelamento, não como terceira funcionalidade autônoma.

## Funcionalidade A — configurações centralizadas

- **Necessidade:** editar quantidade de moedas por semestre, validade do cupom, percentual máximo de benefício e limite em moedas de um resgate; ler parâmetros comuns sem valores espalhados.
- **Componentes:** novo `ConfiguracaoService`, tabela `configuracoes_sistema`, endpoints `/api/configuracoes` e formulário na interface; `MeritoController` lê `moedas_por_semestre`; `ResgateDAO` lê `validade_cupom_dias` e `limite_moedas_por_resgate`.
- **GRASP:** Information Expert (`ConfiguracaoService` conhece e valida parâmetros); Pure Fabrication (serviço criado para acesso/política sem sobrecarregar entidade de domínio); Indirection (controllers/DAO consomem uma API central); Protected Variations (chaves e limites encapsulados, consumidores não precisam conhecer SQL). High Cohesion/Low Coupling decorrem da concentração estrita da responsabilidade de configuração.
- **Permissões:** consulta exige autenticação; escrita apenas `PROFESSOR`, usando identidade autenticada no token. Chaves desconhecidas, valor não inteiro e fora do limite são recusados.
- **Consequências:** crédito padrão continua em 1.000, validade padrão 30 dias; valores podem ser alterados centralmente e persistem no SQLite. Não há papel administrador no sistema atual, então a escolha de professor como gestor é uma decisão provisória para ser confirmada pelo grupo.

## Funcionalidade C — ciclo de vida do resgate

- **Necessidade:** distinguir resgate pendente de benefício utilizado, impedir reabertura de estado final, cancelar com compensação financeira e expirar cupons vencidos.
- **Estados:** `SOLICITADO`, `AGUARDANDO_UTILIZACAO`, `CONFIRMADO`, `CANCELADO`, `EXPIRADO`. O fluxo inicia em solicitado dentro da transação e avança para aguardando utilização após persistir débito e cupom; falha reverte toda a operação e nenhum estado parcial fica visível.
- **Componentes:** `StatusResgate` define transições; `ResgateDAO` aplica transição na transação; empresa autenticada atualiza apenas resgates de sua própria empresa; aluno/empresa consultam seus resgates; validade fica no cupom; listagem marca vencidos.
- **GRASP:** Information Expert (`ResgateDAO` tem acesso ao estado persistido, cupom e contas e executa a transação); Controller (`VantagemController` recebe ação e converte erros em respostas); Low Coupling (controller não implementa SQL/transições); High Cohesion (transição, validade e compensação ficam no DAO do fluxo); Protected Variations (enum limita destinos/transições válidas).
- **Cancelamento:** permitido enquanto aguardando utilização. Preserva o débito original, adiciona `ESTORNO_RESGATE` em `estornos_resgate` com chave para o resgate original, registra crédito no extrato e retorna saldo. Confirmado/cancelado/expirado são estados finais; não há cancelamento após confirmação.
- **Expiração:** guarda exige `instante_validade <= agora`; a reconciliação ocorre quando lista resgates, não em processo em background.

## Persistência e compatibilidade

Bootstrap migra restrição de estados, prazo dos cupons, tipo de estorno, e restrição do crédito para qualquer inteiro positivo. Linhas anteriores ficam com status confirmado e validade de cupom recebem 30 dias da geração. SQLite mantém atomicidade nas alterações de saldo/resgate. Testes cobrem bootstrap novo; executar migração em cópia do banco de produção antes do deploy.

## Diagramas

`docs/diagramas/estado_configuracao.puml`, `visao_geral_configuracao.puml`, `estado_resgate.puml` e `visao_geral_resgate.puml`. Os diagramas refletem as transições/guardas no serviço/DAO e os caminhos HTTP e persistência implementados.
