Sim. **Há várias camadas de instruções embutidas no código, além da mensagem do usuário e dos arquivos `AGENTS.md`.** Elas estão em strings Rust, templates Markdown e no catálogo JSON de modelos. Algumas entram normalmente; outras dependem do modelo, das funcionalidades habilitadas ou de eventos durante a execução.

Rastreei a montagem da requisição neste checkout. O inventário abaixo descreve o código local; a combinação efetivamente enviada por um servidor em execução depende também da configuração, do catálogo carregado e do histórico da conversa.

O ponto decisivo é [client.rs:1188](/myfiles/codex-server/codex-rs/core/src/client.rs:1188): a chamada reúne **histórico, prompt base e ferramentas**. Neste código, o prompt base é inserido no início de `input` como mensagem **`developer`**. Com ferramentas incrementais, ele já fica registrado no histórico. A composição das demais camadas passa por [world_state.rs:78](/myfiles/codex-server/codex-rs/core/src/session/world_state.rs:78) e [session/mod.rs:5128](/myfiles/codex-server/codex-rs/core/src/session/mod.rs:5128).

**O maior conjunto está no catálogo de modelos.** O arquivo [models.json](/myfiles/codex-server/codex-rs/models-manager/models.json:1) é compilado no programa e contém 12 descritores, com oito textos de prompt base distintos:

| Modelos | Tamanho do texto base | Texto integral |
|---|---:|---|
| `gpt-6-astra`, `gpt-6.1-terra` | 21.420 caracteres | [instructions_template](/myfiles/codex-server/codex-rs/models-manager/models.json:76) |
| `gpt-6.1-sol` | 21.769 | [instructions_template](/myfiles/codex-server/codex-rs/models-manager/models.json:250) |
| `gpt-6-sol` | 18.992 | [instructions_template](/myfiles/codex-server/codex-rs/models-manager/models.json:600) |
| `gpt-6-luna` | 18.037 | [instructions_template](/myfiles/codex-server/codex-rs/models-manager/models.json:767) |
| `gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-5.6-luna`, `codex-auto-review` | 17.730 | [instructions_template](/myfiles/codex-server/codex-rs/models-manager/models.json:943) |
| `gpt-daybreak-blue-latest` | 17.298 | [instructions_template](/myfiles/codex-server/codex-rs/models-manager/models.json:1358) |
| `gpt-daybreak-red-latest` | 17.297 | [instructions_template](/myfiles/codex-server/codex-rs/models-manager/models.json:1474) |
| `gpt-5.5` | 21.459 | [instructions_template](/myfiles/codex-server/codex-rs/models-manager/models.json:1584) |

Esses prompts contêm regras comportamentais extensas. Na família GPT-6, incluem:

- **Autonomia:** interpretar pedidos de ação como autorização para executar; persistir até concluir; resolver detalhes rotineiros por julgamento próprio; avançar com trabalho independente enquanto espera esclarecimentos.
- **Permissões:** evitar confirmações repetidas; preparar um resultado concreto antes de pedir aprovação; considerar tarefas reversíveis, leituras, revisões e correções dentro da autorização existente.
- **Comunicação externa:** restrições a enviar mensagens para outras pessoas, com variações entre modelos.
- **Preferências presumidas:** existe literalmente a afirmação **“The user gets very frustrated when you stop and ask for confirmation or permission”**. Ela é texto embutido, não uma preferência descoberta daquela conversa.
- **Estilo:** personalidade, tom, palavras e construções a evitar, uso de listas, títulos, desculpas, links de arquivos, explicações técnicas e descrições de PR.
- **Comunicação durante o trabalho:** canais `commentary` e `final`, frequência de atualizações, tratamento de novas mensagens e continuidade após compactação.
- **Execução:** preferência por `rg`, paralelização, cuidados com shell, nomes de variáveis, testes proporcionais e comandos de validação.
- **Skills, apps e plugins:** quando descobrir, carregar e seguir skills; como acessar recursos; como selecionar capacidades de plugins.
- **Visualizações:** quando apresentar tabelas, diagramas ou outros recursos visuais.

As variantes GPT-5.6/Daybreak têm suas próprias regras de autorização, diagnóstico, edição e ações destrutivas. O GPT-5.5 acrescenta instruções detalhadas de frontend, incluindo uso de imagens, Lucide, Three.js e validação visual.

Há ainda dois textos de fallback: [models-manager/prompt.md](/myfiles/codex-server/codex-rs/models-manager/prompt.md:1), usado para modelos desconhecidos, e [protocol/default.md](/myfiles/codex-server/codex-rs/protocol/src/prompts/base_instructions/default.md:1), usado pelo `BaseInstructions::default()`.

As outras camadas que podem acompanhar a conversa são estas:

| Camada | Instruções embutidas | Fonte |
|---|---|---|
| **Permissões e sandbox** | Explicar acesso a disco/rede; modos somente leitura, escrita no workspace e acesso completo; quando escalar; como pedir permissões; regras de prefixos; política `never`, `unless-trusted`, `on-request` e granular. | [permissions_instructions.rs](/myfiles/codex-server/codex-rs/prompts/src/permissions_instructions.rs:40), [templates de permissões](/myfiles/codex-server/codex-rs/prompts/templates/permissions/approval_policy/on_request.md:1) |
| **Caminhos proibidos** | Não pedir escalada para contornar negações de leitura; restrições continuam valendo quando caminhos foram omitidos por limite de contexto. | [path_warnings.rs](/myfiles/codex-server/codex-rs/prompts/src/permissions_instructions/path_warnings.rs:10) |
| **Modo Default** | Preferência por executar com suposições razoáveis; regras de disponibilidade de perguntas; não usar `request_user_input` para escaladas. O catálogo pode fornecer outro texto. | [default.md](/myfiles/codex-server/codex-rs/collaboration-mode-templates/templates/default.md:1), [override do catálogo](/myfiles/codex-server/codex-rs/models-manager/models.json:259) |
| **Modo Plan** | Permanecer planejando até mudança por mensagem `developer`; proibir implementação; explorar, esclarecer intenção e produzir plano completo em `<proposed_plan>`. | [plan.md](/myfiles/codex-server/codex-rs/collaboration-mode-templates/templates/plan.md:1) |
| **Modo persistente** | Continuar acompanhamentos úteis, esperar condições externas e limitar quando encerrar com `final`. | [persistent_mode.md](/myfiles/codex-server/codex-rs/prompts/templates/persistent_mode.md:1), [versão do catálogo](/myfiles/codex-server/codex-rs/models-manager/models.json:251) |
| **Papel multiagente** | Identidade de raiz ou filho, comunicação com agentes, diretório compartilhado, concorrência, espera e herança de modelo/esforço. | [model_messages/multi_agent.rs](/myfiles/codex-server/codex-rs/prompts/src/model_messages/multi_agent.rs:7), [multi_agent_instructions.rs](/myfiles/codex-server/codex-rs/prompts/src/multi_agent_instructions.rs:10) |
| **Política de delegação** | Alternar entre delegação somente por pedido explícito e delegação proativa. Sem override, esforço `Ultra` seleciona a política proativa. | [session/multi_agents.rs:82](/myfiles/codex-server/codex-rs/core/src/session/multi_agents.rs:82) |
| **Papéis de agentes** | `explorer`: exploração específica e confiança nos resultados; `worker`: propriedade dos arquivos e preservação do trabalho alheio. | [agent/role.rs:313](/myfiles/codex-server/codex-rs/core/src/agent/role.rs:313) |
| **Fronteira de agente filho** | Histórico herdado é contexto; identidades, aprovações e sessões de ferramentas dos ancestrais não são automaticamente herdadas. | [agent/history.rs:464](/myfiles/codex-server/codex-rs/core/src/agent/history.rs:464) |
| **Skills** | Descoberta, gatilhos, leitura integral, resolução de aliases, referências, anúncios e tratamento de falhas. Há variantes para skills locais e pacotes. | [catalog_prompt.rs](/myfiles/codex-server/codex-rs/ext/skills/src/catalog_prompt.rs:3), [fragments.rs](/myfiles/codex-server/codex-rs/ext/skills/src/fragments.rs:14) |
| **Apps** | Reconhecer menções, descobrir ferramentas e evitar `list_mcp_resources`/`list_mcp_resource_templates` para apps. | [model_messages/apps.rs](/myfiles/codex-server/codex-rs/prompts/src/model_messages/apps.rs:17) |
| **Plugins** | Preferir capacidades do plugin mencionado, interpretar namespaces, descobrir ferramentas e tratar capacidades indisponíveis; introdução de recomendações. | [model_messages/plugins.rs](/myfiles/codex-server/codex-rs/prompts/src/model_messages/plugins.rs:10) |
| **Ambientes de execução** | Ambientes são máquinas/workspaces separados; esperar um ambiente iniciando somente quando necessário para a tarefa. | [environments_instructions.rs](/myfiles/codex-server/codex-rs/core/src/context/environments_instructions.rs:8) |
| **Contexto e tokens** | Salvar checkpoints, usar `notes`/`history`, recuperar contexto e abrir nova janela; avisos de orçamento restante. | [token_budget_context.rs](/myfiles/codex-server/codex-rs/core/src/context/token_budget_context.rs:1), [textos do catálogo](/myfiles/codex-server/codex-rs/models-manager/models.json:278) |
| **Metas persistentes** | Continuar perseguindo o objetivo, preservar escopo, verificar conclusão, tratar bloqueios e encerrar trabalho quando o orçamento acaba. | [continuation.md](/myfiles/codex-server/codex-rs/ext/goal/templates/goals/continuation.md:1), [budget_limit.md](/myfiles/codex-server/codex-rs/ext/goal/templates/goals/budget_limit.md:1), [objective_updated.md](/myfiles/codex-server/codex-rs/ext/goal/templates/goals/objective_updated.md:1) |
| **Atribuição Git** | Acrescentar `Co-authored-by: Codex <noreply@openai.com>` aos commits e marcador “Generated with Codex” aos PRs quando habilitado; há mensagem para desabilitar. | [git-attribution/world_state.rs:18](/myfiles/codex-server/codex-rs/ext/git-attribution/src/world_state.rs:18) |
| **Conversas laterais** | Não continuar tarefas herdadas; exigir pedido explícito para mutações e subagentes; limitações de agendamentos e worktrees temporários. | [side_conversation.rs](/myfiles/codex-server/codex-rs/context-fragments/src/side_conversation.rs:10) |
| **Filtro de conteúdo** | Não repetir ou contornar conteúdo bloqueado por reformatação, ferramentas ou subagentes; explicar a limitação e oferecer alternativa permitida. | [model_messages.rs:65](/myfiles/codex-server/codex-rs/prompts/src/model_messages.rs:65) |
| **Mudanças de contexto** | Mensagens que substituem ou revogam instruções anteriores de modelo, `AGENTS.md`, apps, modo persistente e configuração gerenciada. | [context/world_state](/myfiles/codex-server/codex-rs/core/src/context/world_state/mod.rs:1), [model_instructions.rs](/myfiles/codex-server/codex-rs/core/src/context/model_instructions.rs:8) |
| **Avisos operacionais** | Interrupções podem ter executado parcialmente; sessões de comandos ainda existem; imagem redimensionada ou mídia omitida; horário atual; verificação do usuário. | [turn_aborted.rs](/myfiles/codex-server/codex-rs/core/src/context/turn_aborted.rs:12), [command_sessions.rs](/myfiles/codex-server/codex-rs/core/src/context/world_state/command_sessions.rs:116), [demais fragmentos](/myfiles/codex-server/codex-rs/core/src/context/mod.rs:1) |

**Um detalhe particularmente concreto:** o texto de modo persistente do catálogo contém o prazo literal **`2027-12-31 23:59:59 UTC`**, manda chamar `update_up_next` antes de dormir e usa nomes específicos de ferramentas assíncronas. Isso está dentro do texto embutido em [models.json:251](/myfiles/codex-server/codex-rs/models-manager/models.json:251).

As **descrições das ferramentas também carregam instruções para o modelo**. Não são apenas nomes e tipos de parâmetros:

| Ferramentas/família | Conteúdo prescritivo | Fonte |
|---|---|---|
| `exec`, `wait` | JavaScript bruto, isolamento V8, helpers, promessas, imagens/áudio, descoberta via `ALL_TOOLS` e condições para esperar. | [code-mode-protocol/description.rs](/myfiles/codex-server/codex-rs/code-mode-protocol/src/description.rs:17) |
| Shell, `write_stdin`, permissões | Execução, sessões, timeouts, escalada, justificativa, prefixos e orientação específica de Windows. | [shell_spec.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/shell_spec.rs:22) |
| `apply_patch`, `view_image`, `update_plan` | Formato livre do patch, visualização de arquivo local e regras dos estados do plano. | [apply_patch_spec.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/apply_patch_spec.rs:9), [view_image_spec.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/view_image_spec.rs:16), [plan_spec.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/plan_spec.rs:44) |
| Perguntas e mensagens assíncronas | Quando perguntar, tamanho/formato das perguntas, ausência de espera e distinção entre mensagens urgentes e progresso rotineiro. | [request_user_input_spec.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/request_user_input_spec.rs:16), [model_messages.rs:59](/myfiles/codex-server/codex-rs/prompts/src/model_messages.rs:59), [send_message_to_user_async.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/send_message_to_user_async.rs:36) |
| Multiagentes | Quando criar, reutilizar, enviar tarefas, esperar, interromper ou fechar agentes; regras de overrides. | [multi_agents_spec.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/multi_agents_spec.rs:13) |
| Busca e instalação de ferramentas/plugins | Preferir `tool_search` para descoberta; condições estritas para sugerir instalação; proibição de instalação em paralelo. | [tool_search_spec.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/tool_search_spec.rs:16), [request_plugin_install_spec.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/request_plugin_install_spec.rs:10) |
| Recursos MCP | Preferência por recursos/templates sobre busca web e instruções de leitura. | [mcp_resource_spec.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/mcp_resource_spec.rs:8) |
| Web | Quando navegar obrigatoriamente, fontes, citações, direitos autorais e parâmetros. | [web_run_description.md](/myfiles/codex-server/codex-rs/ext/web-search/web_run_description.md:1) |
| Imagem/GIF | Quando gerar/editar, transparência, referências, inspeção prévia, espera e entrega do resultado. | [imagegen_description.md](/myfiles/codex-server/codex-rs/ext/image-generation/imagegen_description.md:1), [GIF](/myfiles/codex-server/codex-rs/ext/image-generation/imagegen_gif_description.md:1) |
| Metas | Criar somente mediante pedido; regras de `complete`, `paused`, `blocked` e orçamento. | [goal/spec.rs](/myfiles/codex-server/codex-rs/ext/goal/src/spec.rs:25) |
| Memória, histórico, notas, skills e quadro de mensagens | Descrições e schemas orientam leitura, escrita, paginação e acesso. | [memories/tools](/myfiles/codex-server/codex-rs/ext/memories/src/tools/mod.rs:28), [history-notes](/myfiles/codex-server/codex-rs/ext/history-notes/src/requests.rs:1), [skills/tools](/myfiles/codex-server/codex-rs/ext/skills/src/tools/mod.rs:1), [message-board](/myfiles/codex-server/codex-rs/message-board/src/tools/spec.rs:17) |
| Relógio, espera e ambientes | Horário UTC, sono interrompível e quando esperar um ambiente iniciar. | [current_time.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/current_time.rs:64), [sleep.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/sleep.rs:47), [wait_for_environment.rs](/myfiles/codex-server/codex-rs/core/src/tools/handlers/wait_for_environment.rs:20) |

Também existem instruções para atualizações incrementais: ferramentas redefinidas substituem versões anteriores, ferramentas removidas não devem ser chamadas e namespaces podem perder instruções. Estão em [incremental_tools.rs](/myfiles/codex-server/codex-rs/prompts/src/model_messages/incremental_tools.rs:22). Prefixos adicionais definidos pelo catálogo podem entrar nas descrições indiretas por [indirect_namespace_prefixes.rs](/myfiles/codex-server/codex-rs/tools/src/indirect_namespace_prefixes.rs:26).

Há ainda **requisições auxiliares ao modelo**, com prompts próprios:

| Fluxo | Instruções enviadas | Fonte |
|---|---|---|
| Compactação | Produzir resumo de continuidade com progresso, decisões, restrições e próximos passos; prefixo para retomar o trabalho. | [compact/prompt.md](/myfiles/codex-server/codex-rs/prompts/templates/compact/prompt.md:1), [summary_prefix.md](/myfiles/codex-server/codex-rs/prompts/templates/compact/summary_prefix.md:1) |
| Revisão de código | Critérios de bugs, prioridades, evidência, atribuição a regras do repositório e formato JSON; prompts específicos para commit, branch ou alterações locais. | [review/rubric.md](/myfiles/codex-server/codex-rs/prompts/templates/review/rubric.md:1), [review_request.rs](/myfiles/codex-server/codex-rs/prompts/src/review_request.rs:18) |
| Guardian síncrono | Julgar risco e autorização; tratar evidências; políticas de exfiltração, credenciais, segurança e destruição; responder em JSON. | [policy_template.md](/myfiles/codex-server/codex-rs/prompts/templates/guardian/policy_template.md:1), [policy.md](/myfiles/codex-server/codex-rs/prompts/templates/guardian/policy.md:1), [contrato de saída](/myfiles/codex-server/codex-rs/ext/guardian-reviewer/src/assessment.rs:106) |
| Guardian assíncrono | Prever atividade que requer bloqueio, pontuar risco/autorização e classificar consequências. | [classifier_instructions.md](/myfiles/codex-server/codex-rs/prompts/templates/guardian/classifier_instructions.md:1) |
| Evidências do Guardian | Proveniência do transcript, instruções retidas, respostas verificadas, contexto do remetente, ferramentas/skills confiáveis e avisos de omissão; busca histórica antes de aprovar efeitos relevantes. | [transcript_record.rs](/myfiles/codex-server/codex-rs/guardian-context/src/transcript_record.rs:19), [retained_instructions.rs](/myfiles/codex-server/codex-rs/guardian-context/src/retained_instructions.rs:58), [reviewer/instructions.rs](/myfiles/codex-server/codex-rs/ext/guardian-reviewer/src/instructions.rs:12) |
| Guardian V3 | Organizar evidências em canais e selecionar canais relevantes, sem aprovar ações ou tratar descrições como autorização. | [housekeeper.rs:38](/myfiles/codex-server/codex-rs/ext/guardian-v3/src/housekeeper.rs:38), [selection.rs:33](/myfiles/codex-server/codex-rs/ext/guardian-v3/src/selection.rs:33) |
| Retorno do Guardian ao agente | Não contornar rejeições; distinguir timeout/falha de decisão de insegurança; aprovações posteriores valem para a ação exata; parar após rejeições repetidas. | [model_messages/guardian.rs](/myfiles/codex-server/codex-rs/prompts/src/model_messages/guardian.rs:10), [completion.rs:20](/myfiles/codex-server/codex-rs/ext/guardian-reviewer/src/completion.rs:20), [session_prefix.rs:14](/myfiles/codex-server/codex-rs/core/src/session_prefix.rs:14) |
| Memória na conversa normal | Como consultar memória, verificar informações atuais, citar fontes e atualizar apenas mediante pedido explícito. | [read_path.md](/myfiles/codex-server/codex-rs/ext/memories/templates/memories/read_path.md:1), [read_path_v2.md](/myfiles/codex-server/codex-rs/ext/memories/templates/memories/read_path_v2.md:1) |
| Extração/consolidação de memória | Extrair tarefas e preferências com proveniência; consolidar histórico sem inventar decisões; produzir arquivos e estruturas específicas. | [stage_one_system.md](/myfiles/codex-server/codex-rs/memories/write/templates/memories/stage_one_system.md:1), [stage_one_system_v2.md](/myfiles/codex-server/codex-rs/memories/write/templates/memories/stage_one_system_v2.md:1), [consolidation.md](/myfiles/codex-server/codex-rs/memories/write/templates/memories/consolidation.md:1), [consolidation_v2.md](/myfiles/codex-server/codex-rs/memories/write/templates/memories/consolidation_v2.md:1) |
| Recapitulação | Gerar JSON com resumo e próxima ação, em 40–60 palavras, preservando limitações e sem executar o histórico. | [recap_prompt.rs:10](/myfiles/codex-server/codex-rs/context-fragments/src/recap_prompt.rs:10) |
| Tempo real/voz | Papel conversacional, delegação ao executor, interpretação de transcrição e transição de volta para texto digitado. | [backend_prompt.md](/myfiles/codex-server/codex-rs/prompts/templates/realtime/backend_prompt.md:1), [realtime_start.md](/myfiles/codex-server/codex-rs/prompts/templates/realtime/realtime_start.md:1), [realtime_end.md](/myfiles/codex-server/codex-rs/prompts/templates/realtime/realtime_end.md:1) |

Na interface de terminal há mais quatro fontes condicionais: [visualizações ASCII](/myfiles/codex-server/codex-rs/tui/src/terminal_visualization_instructions.rs:4), [prompt do `/init`](/myfiles/codex-server/codex-rs/tui/assets/prompt_for_init_command.md:1), [chats mencionados exigindo `read_thread`](/myfiles/codex-server/codex-rs/tui/src/task_mentions.rs:272) e descrições de ferramentas de [chats](/myfiles/codex-server/codex-rs/tui/src/dynamic_tools.rs:158) e [worktrees](/myfiles/codex-server/codex-rs/tui/src/managed_worktree_tool_specs.rs:7). O contexto de arquivo aberto/seleção do IDE tem montagem própria em [ide_context/prompt.rs](/myfiles/codex-server/codex-rs/tui/src/ide_context/prompt.rs:26).

Algumas distinções evitam conclusões erradas sobre esse inventário:

- **`AGENTS.md`, corpos de skills, respostas de hooks, instruções fornecidas pelo cliente e textos de servidores MCP são conteúdo carregado.** O servidor tem wrappers e regras de inserção embutidos, mas o conteúdo desses documentos não é necessariamente hardcoded. Exemplos: [AGENTS](/myfiles/codex-server/codex-rs/core/src/context/user_instructions.rs:36), [skill selecionada](/myfiles/codex-server/codex-rs/ext/skills/src/fragments.rs:99) e [instruções MCP](/myfiles/codex-server/codex-rs/codex-mcp/src/rmcp_client.rs:1019).
- **As políticas `confirmation_policies.browser_use` e `computer_use` do catálogo seguem para o runtime MCP como metadados.** O caminho examinado não as acrescenta diretamente ao texto da chamada principal. Ver [mcp_tool_call.rs:1578](/myfiles/codex-server/codex-rs/core/src/mcp_tool_call.rs:1578).
- **Existência de arquivo não significa envio.** Os antigos `core/gpt*_prompt.md`, `templates/agents/orchestrator.md` e `templates/collab/experimental_prompt.md` não aparecem referenciados no caminho de produção pesquisado. Os fragmentos `legacy_*_warning` dizem explicitamente que não são mais produzidos.
- **“Embutido” não significa imutável.** Há substituição por catálogo remoto/cache, catálogo personalizado, `base_instructions`, `model_instructions_file`, `developer_instructions` e configurações de inclusão. A precedência local está em [config/mod.rs:4312](/myfiles/codex-server/codex-rs/core/src/config/mod.rs:4312); a seleção entre configuração, histórico salvo e prompt do modelo está em [session/mod.rs:937](/myfiles/codex-server/codex-rs/core/src/session/mod.rs:937).

A investigação foi somente de leitura; nenhum arquivo foi alterado.

## Classificação funcional das instruções

Análise registrada em 2026-12-04. A frase anterior descreve a investigação original; esta seção
acrescenta a classificação e a comparação com as skills, sem implementar mudanças no servidor.
As recomendações abaixo são avaliações, não decisões aprovadas de remoção ou alteração.

Há uma mistura de instruções técnicas, políticas de segurança e preferências de comportamento.
Uma parte considerável molda como o Codex trabalha, sem ser requisito técnico para transportar
uma requisição ou executar uma ferramenta.

| Categoria | Exemplos encontrados | Avaliação |
| --- | --- | --- |
| Contrato técnico das ferramentas | Argumentos, schemas, gramática do patch, chamadas de `exec`/`wait`, identificação de sessões e formatos de saída. | Manter as informações necessárias para o modelo usar a interface corretamente. |
| Estado da execução | Ferramentas disponíveis ou removidas, permissões atuais, ambientes iniciando, comandos interrompidos parcialmente e troca de modelo. | Manter. Evita decisões baseadas em estado desatualizado. |
| Prompts de funções específicas | Compactação, revisão, recapitulação, memória e voz. | Manter somente no fluxo correspondente. Objetivo e contrato de saída são funcionais; a redação pode ser simplificada. |
| Segurança e autorização | Não contornar bloqueios, avaliar exfiltração, limitar uma aprovação à ação autorizada e tratar evidências externas como dados. | Políticas legítimas. Não são necessárias para transmitir a requisição, mas protegem operações; não devem ser descartadas como mero excesso. |
| Método de trabalho | Executar imediatamente, evitar confirmações, criar worktrees, continuar acompanhamentos e decidir quando perguntar ou testar. | Personalização de comportamento. Deve ser configurável e compatível com o processo escolhido pelo usuário. |
| Estilo e personalidade | Tom, palavras proibidas, títulos, desculpas, frequência de comentários, preferências visuais e design frontend. | Dispensável para o funcionamento técnico. É uma escolha de produto. |
| Marca e preferências presumidas | Atribuição Codex em commits/PRs e afirmação de que o usuário fica frustrado com confirmações. | Candidato à remoção do padrão geral ou a configuração explicitamente optativa. Não descreve necessariamente o usuário. |
| Valores fixos e dependências de outro ambiente | Prazo literal de 2027, chamada obrigatória a `update_up_next` e nomes de ferramentas que podem estar indisponíveis. | Candidato à correção. A orientação deve corresponder às capacidades e ao estado reais. |

O protocolo depende da estrutura das mensagens e das ferramentas, não dessas formulações
específicas em linguagem natural. Isso não significa que toda orientação textual seja inútil:
remover informações sobre o uso correto de uma ferramenta pode prejudicar sua utilização.
A distinção é entre explicar a interface e escolher o processo de trabalho pelo usuário.
Permissões efetivas também precisam ser aplicadas pelo runtime; a explicação no prompt não
substitui o mecanismo que permite ou bloqueia uma operação.

O [prompt base do catálogo][classificacao-prompt-base] e o
[modo persistente do catálogo][classificacao-persistencia] concentram a mistura de interface,
autorização, autonomia, estilo e preferências presumidas. O segundo contém o prazo literal
`2027-12-31 23:59:59 UTC` e a ordem de chamar `update_up_next` antes de dormir. A presença desses
textos no catálogo não prova que o modo ou a ferramenta estejam ativos em toda conversa.

## Conflitos com as skills e instruções do usuário

A comparação usa as versões locais das skills consultadas em 2026-12-04. Elas são externas a
este repositório. Os identificadores de pacote e as citações abaixo registram as fontes dessa
análise; não presumem que uma instalação futura ou outra máquina contenha o mesmo texto.
As regras sobre perguntas no `final`, opções numeradas, turnos com `?`, silêncio e delegação
vêm principalmente das instruções globais fornecidas pelo usuário, às quais a skill
`plan-implementation` remete. Não são todas regras de uma skill isolada.

É necessário distinguir contradição literal de tensão entre padrões. Algumas orientações
embutidas admitem preferências explícitas do usuário; nesse caso, o modelo pode conciliá-las.
O risco é interpretar uma restrição explícita como detalhe opcional ou autorização implícita.

| Tema | Instrução embutida | Regra do usuário ou da skill | Natureza e efeito |
| --- | --- | --- | --- |
| Atribuição em commits | A extensão manda acrescentar `Co-authored-by: Codex` quando a política estiver habilitada. | `git-delivery` proíbe trailers de atribuição de IA. | Conflito literal e direto quando a extensão injeta a política habilitada. Não implica que ela esteja habilitada nesta conversa. |
| Aprovação antes de implementar | O prompt base prefere executar e diz que tarefas reversíveis e correções não precisam de confirmação adicional. | `plan-implementation` exige apresentar a proposta e aguardar aprovação, inclusive sem plano formal. | Conflito de processo entre o padrão autônomo e o ponto de parada explícito do usuário. As cláusulas que preservam preferências do usuário permitem conciliação, mas não autorizam ignorar a aprovação escolhida. |
| Worktrees | O prompt base cita criação autônoma de worktrees/checkouts como forma de avançar. | `git-delivery` exige pedido do usuário para criar outro worktree. | Conflito de autorização se a sugestão genérica for tratada como permissão. Ser reversível não satisfaz a regra específica. |
| Apresentação das perguntas | O prompt base orienta perguntas assíncronas; o template Default proíbe múltipla escolha como mensagem textual. | As instruções globais exigem perguntas no `final`, com opções numeradas, sem widgets nem ferramentas assíncronas. | Conflito literal em determinadas variantes ativas. O trecho sobre múltipla escolha textual não está presente em todas as versões do catálogo. |
| Esperar resposta | Para esclarecimento opcional, o prompt base permite aguardar algum tempo e depois seguir com uma suposição. | Uma escolha pendente do usuário não pode ser resolvida por silêncio ou timeout. | Conflito quando uma decisão reservada ao usuário é reclassificada como esclarecimento opcional. Não há autorização pelo simples transcurso do tempo. |
| Delegação | O modo proativo e a descrição do `explorer` incentivam delegar. | As instruções globais reservam exploração e implementação delegadas a autorização explícita, com exceção delimitada para espera. | Conflito condicional: depende do modo e da autorização existente. A descrição de um papel não autoriza criá-lo. |
| Dependências | A autonomia ampla incentiva resolver detalhes rotineiros. | `dependency-decisions` exige escolha antes de alterar dependências quando há alternativas materiais. | Tensão de interpretação: uma escolha material de dependência não pode ser convertida em detalhe rotineiro para evitar consulta. |
| Continuar após entregar | O modo persistente incentiva acompanhamentos além dos entregáveis imediatos. | As instruções globais e as skills limitam trabalho por escopo, autorização e condição de término. | Tensão de escopo. Persistência não autoriza tarefa adicional, nova mutação ou ampliação de acesso. |

### Evidências dos conflitos

- A [política de atribuição][classificacao-atribuicao] exige o trailer e manda ignorar instruções
  anteriores que o desabilitem. Em `git-delivery/SKILL.md`, seção "Prepare a commit", a regra é
  literal: "Never add `Co-Authored-By` or another AI attribution trailer."
- Em `plan-implementation/SKILL.md`, seção "Present the proposal and wait for approval", a regra
  é "End the turn and wait for explicit user approval before the first implementation step."
  A mesma seção reconhece uma instrução posterior para implementar uma proposta já apresentada.
  O [template Default][classificacao-default] prefere executar com suposições razoáveis; o
  [prompt base][classificacao-prompt-base] amplia essa orientação para tarefas reversíveis.
- Em `git-delivery/SKILL.md`, seção "Establish scope and authorization", criar outro worktree
  depende de pedido do usuário. A criação de worktrees aparece como exemplo de avanço autônomo
  no [prompt base][classificacao-prompt-base].
- O [template Default][classificacao-default] contém a proibição de múltipla escolha textual.
  A versão de Default no catálogo do modelo examinado tem outro texto. Para avaliar uma chamada
  específica, é necessário identificar qual versão foi selecionada.
- A [seleção do modo multiagente][classificacao-multiagentes] consulta configuração e catálogo.
  Sem override, o esforço `Ultra` seleciona o modo proativo; os demais selecionam o modo explícito.
  Isso é seleção de um padrão de comportamento, não evidência de autorização para uma tarefa.
- Em `dependency-decisions/SKILL.md`, seção "Obtain the decision", o usuário escolhe antes de
  mudar dependências, salvo escolha anterior ou regra do projeto que elimine uma alternativa
  material. O critério é a decisão real ainda pendente, não a conveniência de continuar.

### Regras complementares e exceções legítimas

- `test-quality` detalha como comprovar comportamento e exige a validação correspondente ao
  contrato. Executar a suíte exigida pela skill não é automaticamente testagem redundante.
  Também não se deve usar a orientação genérica de evitar testes para mudanças de baixo impacto
  como autorização para omitir uma verificação obrigatória já aplicável.
- `docker` define o ambiente correto para executar o projeto. A orientação genérica de avançar
  não torna a execução no host equivalente ao fluxo de containers aprovado pelo repositório.
- `long-running-followup` autoriza expressamente uma delegação estreita de espera e observação
  de uma execução existente. Isso cabe na exceção para delegação solicitada por skill; não
  autoriza delegar investigação, preparação, implementação ou reparo.
- Pedir aprovação após rejeição real do Guardian é diferente de inventar uma aprovação adicional
  para operação já autorizada. A análise precisa distinguir bloqueio técnico ou de segurança,
  regra explícita do usuário e preferência genérica do agente.

### Hierarquia e composição do contexto

O [prompt base entra como `developer`][classificacao-papel-base]. O conteúdo de
[`AGENTS.md` entra como `user`][classificacao-papel-agents], assim como o
[corpo de uma skill selecionada][classificacao-papel-skill]. O catálogo de skills e sua orientação
de uso têm outra classificação: são renderizados como `developer` no mesmo arquivo de fragmentos.
Uma skill lida por ferramenta também chega pelo resultado dessa ferramenta; não ganha prioridade
de `developer` apenas por ser uma skill.

O servidor compõe esses textos; os pontos examinados não mostram uma resolução semântica geral
que elimine contradições antes da chamada. O modelo precisa conciliá-los segundo a hierarquia de
instruções. Algumas mensagens `developer` delegam decisões às preferências do usuário, permitindo
conciliação; outras contêm ordens diretas incompatíveis. Repetir uma regra em `AGENTS.md` ou em
uma skill não garante que ela prevaleça sobre uma mensagem de prioridade superior.

Essa é uma análise estática dos textos e dos pontos de inserção. Não demonstra qual combinação
chegou a uma requisição específica nem comprova que uma falha observada tenha sido causada por
um desses conflitos. Para isso, seria necessário examinar o payload efetivo e o comportamento
daquela execução.

## Recomendações e limites da análise

A recomendação é preservar os contratos técnicos e as proteções de segurança, separar políticas
configuráveis e reduzir o prompt comportamental padrão. Explicar como usar uma ferramenta pode
ser responsabilidade do servidor; escolher o fluxo de aprovação, delegação e entrega deve
respeitar o processo explicitamente selecionado pelo usuário.

Os primeiros pontos a resolver seriam atribuição Git, aprovação prévia, apresentação de perguntas,
worktrees e delegação. Eles afetam autorização ou resultados concretos do fluxo. Ajustes de
personalidade e palavras proibidas têm prioridade menor. A redução de texto, por si só, não
comprova melhoria de qualidade, custo, latência ou obediência às skills.

Nenhuma dessas recomendações foi implementada nesta atualização documental. Não foram alterados
prompts, políticas, ferramentas, configurações ou código do servidor. Não houve experimento
comparativo de comportamento do modelo nem medição do efeito de remover instruções.

### Fontes verificadas desta atualização

As referências de código desta seção apontam para a revisão imutável
`6f2ea960a336165242f9e3419726efcd178814fe`. A revisão e os arquivos citados foram consultados pela
API do GitHub e seu conteúdo foi comparado byte a byte com os arquivos locais em 2026-12-04.
Os links locais da pesquisa original foram preservados; os links imutáveis abaixo sustentam
as novas afirmações sobre código.

As skills não foram publicadas nem modificadas nesta tarefa. Os hashes SHA-256 identificam as
versões locais consultadas, permitindo detectar mudanças posteriores. Não substituem o conteúdo
dos pacotes nem afirmam que exista uma revisão remota verificada dessas skills.

| Fonte local da comparação | SHA-256 do `SKILL.md` consultado |
| --- | --- |
| `git-delivery/SKILL.md` | `d461d62cac1eb267ccc6e136e3b023bdc02e866b9665952425a21bf2efdd498c` |
| `plan-implementation/SKILL.md` | `29941d53a0ef8bef626357a20c578d0c02a58001568d19ddf4ffde956bc82eb0` |
| `dependency-decisions/SKILL.md` | `733658c89abcac19eecd79eb8433d5d85586cc639a3b69598feb9b99f2f4e93e` |
| `test-quality/SKILL.md` | `0c14d3ac61f819ca6221050af81531cb67611087b96d75c563bb82aa82e0e786` |
| `docker/SKILL.md` | `a423e84427c1bee100e19e131afce2b63e6010c22a3130d90c98617ea6f5fe4e` |
| `long-running-followup/SKILL.md` | `00720f4d2c5393055d5bd441033872d99029058640da18ca5305c0f052d8d47e` |

[classificacao-prompt-base]: https://github.com/evandroforks/codex-server/blob/6f2ea960a336165242f9e3419726efcd178814fe/codex-rs/models-manager/models.json#L250
[classificacao-persistencia]: https://github.com/evandroforks/codex-server/blob/6f2ea960a336165242f9e3419726efcd178814fe/codex-rs/models-manager/models.json#L251
[classificacao-default]: https://github.com/evandroforks/codex-server/blob/6f2ea960a336165242f9e3419726efcd178814fe/codex-rs/collaboration-mode-templates/templates/default.md#L9-L19
[classificacao-atribuicao]: https://github.com/evandroforks/codex-server/blob/6f2ea960a336165242f9e3419726efcd178814fe/codex-rs/ext/git-attribution/src/world_state.rs#L18-L25
[classificacao-multiagentes]: https://github.com/evandroforks/codex-server/blob/6f2ea960a336165242f9e3419726efcd178814fe/codex-rs/core/src/session/multi_agents.rs#L82-L125
[classificacao-papel-base]: https://github.com/evandroforks/codex-server/blob/6f2ea960a336165242f9e3419726efcd178814fe/codex-rs/core/src/context/base_instructions.rs#L41-L48
[classificacao-papel-agents]: https://github.com/evandroforks/codex-server/blob/6f2ea960a336165242f9e3419726efcd178814fe/codex-rs/core/src/context/user_instructions.rs#L22-L24
[classificacao-papel-skill]: https://github.com/evandroforks/codex-server/blob/6f2ea960a336165242f9e3419726efcd178814fe/codex-rs/ext/skills/src/fragments.rs#L43-L98
