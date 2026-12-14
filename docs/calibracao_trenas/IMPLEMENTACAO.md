# Implementação do módulo de trenas

## Estado atual (01/12/2026)

- O ambiente local possui as migrações 0055–0059 aplicadas em `axion_db`; foi criado backup recuperável antes da 0059 em `backups_trena/axion_local_antes_0059_20261201_104901.dump`.
- O teste integrado HTTP havia parecido lento porque o runner precisava criar o banco PostgreSQL completo; com banco aleatório e isolado, `calibracao.test_trena_admin_http` concluiu 10 testes em 8,468 s. A execução de fluxo/cálculo concluiu 10 testes em 2,277 s.
- Implementado o fluxo interno de revisão: rascunho → em revisão → aprovada (teste) ou rejeitada, com usuário, data, justificativa e `TrenaEvento` auditável. A aprovação é bloqueada enquanto houver pendências preliminares.
- Implementada geração e armazenamento de PDF interno de teste após aprovação; o arquivo identifica cliente, instrumento, faixa, pontos e resultados e declara expressamente que não é certificado público nem declaração de conformidade. Download autenticado pelo admin.
- A numeração é reservada somente na aprovação de teste. Não há publicação, assinatura A1, criação de `CertificadoCalibracao`, ativação de etiqueta ou QR público neste fluxo; esses passos continuam bloqueados até integração metrológica e documental formal.
- `manage.py check`, `makemigrations --check --dry-run` e `git diff --check` passaram. A validação visual autenticada no navegador e a regressão completa de todas as modalidades ainda não foram concluídas.
- O admin agora oferece rejeição com justificativa, registro do evento e download autenticado do PDF interno. O formulário congela os campos técnicos durante revisão/aprovação para evitar alteração silenciosa dos dados que serão auditados.
- A família foi integrada ao índice oficial de Calibrações e deixou de depender da variável `AXION_TRENA_EXPERIMENTAL`; a proteção permanece no fluxo de emissão, não na ocultação da tela.
- Migração 0060 adicionou origem do certificado e seleção de etiqueta física QR. A etiqueta escolhida é reservada com o mecanismo oficial de numeração sob bloqueio transacional; permanece sem certificado público até a publicação autorizada.
- O registro oficial `CertificadoCalibracao` agora é criado em estado `RASCUNHO`, com `DocumentoArquivo` imutável e padrões copiados do snapshot. Não há publicação nem QR durante a aprovação de teste.
- Suíte HTTP + fluxo após a integração: 13 testes passaram. Uma primeira execução detectou obrigatoriedade indevida do novo campo de origem; o formulário foi corrigido com retrocompatibilidade e a repetição passou.
- O fluxo de assinatura A1 reutiliza `registrar_assinatura_pdf_a1`/PAdES do AXION. A rota de publicação verifica assinatura válida e integridade, atualiza o `CertificadoCalibracao` oficial e vincula a etiqueta reservada; sem assinatura, a publicação é recusada. Teste de bloqueio sem assinatura aprovado.
- Migração 0061 (alteração de rótulos Meta) aplicada no banco local; backup válido anterior em `backups_trena/axion_local_antes_0061_20261202.dump`.
- A publicação também exige o novo sinalizador `validacao_metrologica_aprovada`, mantido somente como leitura no admin. Portanto, aprovação de teste, assinatura A1 ou acesso de administrador não liberam publicação sem aprovação formal do método, orçamento e regra de decisão. Migração 0062 aplicada; backup: `backups_trena/axion_local_antes_0062_20261202.dump`.

Atualização: desenvolvimento em andamento; não utilizar para emissão metrológica.

- VALIDADO: cálculos básicos de conversão, média, erro de indicação, correção, desvio padrão, combinação de incertezas com matriz explícita e sugestões de pontos: seis testes unitários.
- IMPLEMENTADO: modelos isolados de rascunho, padrões, pontos e leituras; migração aditiva 0055 gerada, ainda não aplicada.
- PENDENTE: histórico completo e imutável de dados do padrão, validação de faixas por método, orçamento de incerteza e correlações persistidos, conformidade, auditoria e usuários.
- PENDENTE: admin, planilha, repetições, interação, campos condicionais, rascunhos automáticos e acessibilidade.
- PENDENTE: certificado, revisão, assinatura, emissão controlada, integração com QR, permissões e menu.
- PENDENTE: testes de integração, migração, interface, regressão e fluxo completo; análise de certificados de referência e validação metrológica dos modelos.

Arquivos novos: calibracao/services/trena_calculation.py, calibracao/test_trena_calculation.py, calibracao/trena_models.py e migração 0055. Alterado models.py somente para importar os modelos. Os arquivos previamente modificados do admin e JS pertencem ao trabalho anterior e devem ser preservados.

Recuperação prévia: C:\Users\User\.codex\visualizations\2026\09\02\01a063a3-6e12-7cb1-8b88-423b6e1df66c\recuperacao_trenas_20261201, contém diff e arquivo não rastreado anterior; não inclui banco de dados.

Próximo passo: validar modelos e migração em banco de teste isolado; implementar persistência de orçamento, snapshots e regras de validação antes de expor o módulo. Não publicar em produção. Executar `venv\Scripts\python.exe manage.py test calibracao.test_trena_calculation` e `manage.py makemigrations --check --dry-run`.

## Atualização: teste de persistência

- VALIDADO em banco PostgreSQL temporário com nome aleatório: aplicação das migrações e três testes de persistência, unicidade, ponto fora da faixa e padrão vencido. Teste: `calibracao.test_trena_persistencia`; o banco temporário foi removido pelo runner após o teste.
- INCIDENTE: uma tentativa inicial com `--noinput` detectou um banco de testes pré-existente `test_axion_db` e iniciou sua destruição. O processo foi interrompido; o nome do banco existe após a interrupção, mas isso não confirma a preservação do conteúdo anterior. Não repetir com o nome padrão; verificar eventuais backups se esse banco contiver dados necessários.
- PENDENTE: 0055 não foi aplicada ao banco local principal; todos os demais requisitos anteriores permanecem pendentes. Próximo passo: completar modelos de orçamento, validações e trilha de auditoria antes de registrar admin ou emissão.

## Atualização: orçamento por ponto

- IMPLEMENTADO: fontes de incerteza com tipo, distribuição, divisor, sensibilidade, unidade, graus de liberdade e justificativa; correlações explícitas por par com justificativa. Migração 0056 criada.
- VALIDADO: 11 testes de cálculo e persistência em banco temporário PostgreSQL, incluindo migrações 0055 e 0056, valores inválidos, correlações obrigatórias e caso conhecido 3-4-5.
- PENDENTE: análise da consistência das unidades, regra de decisão, orçamento aprovado e persistência de resultados e fator. As validações Django não tornam o orçamento metrologicamente aprovado. As migrações não foram aplicadas no banco principal.
- Próximo passo: histórico imutável e verificações de padrões, controle de revisão, interface de rascunho e validação funcional segura antes da integração com certificados.

## Atualização: registro de padrão

- IMPLEMENTADO: serviço transacional de rascunho que associa um padrão, verifica vencimento e suspensão na data e recusa certificado atual posterior à calibração. Preserva uma cópia dos dados disponíveis no cadastro e indica validação técnica pendente.
- VALIDADO: 13 testes em PostgreSQL temporário, incluindo preservação dos dados após alteração do cadastro e rejeição de certificado posterior.
- PENDENTE: snapshots não são imutáveis por controle de aprovação; comprovação de rastreabilidade, análise de unidade/faixa e certificados históricos continuam exigindo revisão. O serviço ainda não está integrado a uma interface nem ao certificado.
- Próximo passo: implementar revisão/imutabilidade e interface de execução com salvamento de medições; emissão permanece indisponível.

## Atualização: avaliação de resultados

- IMPLEMENTADO no serviço isolado: avaliação com limite simétrico para regras de erro, intervalo de incerteza e banda de guarda explícita; sem regra aprovada ou com dados insuficientes, retorna não avaliado. Não há aprovação ou vínculo automático com emissão.
- VALIDADO: sete testes unitários do serviço, incluindo fronteiras, sinais, resultado inconclusivo e regra não aprovada.
- PENDENTE: persistência de critério, origem, revisão, aceite do cliente e responsável; validação técnica das regras e integração ao fluxo, tela e certificado. Continuam pendentes migrações no banco local, interface, emissão e QR.

## Atualização: operações de rascunho

- IMPLEMENTADO: serviço transacional para adicionar pontos sugeridos sem duplicar os nominais existentes e adicionar leituras sem aceitar campo vazio como zero. Serviço de cálculo de ponto para métodos com convenção indicação menos referência.
- VALIDADO: 15 testes de cálculo e persistência em PostgreSQL temporário, incluindo idempotência e duas leituras.
- PENDENTE: tela de rascunho ainda não foi criada; serviços não estão integrados ao admin. Confirmar convenção do método antes de usar o cálculo, e implementar edição/ordenação e validação de pontos em todas as rotas. Continuam pendentes orçamento aprovado, certificado e QR.

## Atualização: protótipo de admin de rascunhos

- IMPLEMENTADO: classes experimentais de admin para identificação de trena, pontos e leituras; formulário de pontos verifica faixa e duplicidade; exclusão desativada no admin experimental.
- VALIDADO: 17 testes em banco temporário, incluindo formulário de pontos e bloqueio de exclusão. Não houve verificação visual ou teste ponta a ponta do admin.
- PENDENTE: as classes não foram registradas no admin e não aparecem no menu; migrações 0055 e 0056 não foram aplicadas ao banco principal. Integração com padrões, uso de serviços, incerteza, permissões, fluxo de aprovação, certificados e QR permanecem pendentes. Próximo passo: integrar os serviços ao admin e testar navegação e segurança em ambiente isolado antes de expô-lo.

## Atualização: ação de pontos no admin experimental

- IMPLEMENTADO: ação para adicionar pontos sugeridos em rascunhos, com exigência de permissão para alterar a calibração e incluir pontos. A ação reutiliza o serviço idempotente e informa que os pontos exigem revisão técnica.
- VALIDADO: 18 testes em PostgreSQL temporário, incluindo ausência de permissão e repetição da ação; Django check passou com os admins experimentais registrados apenas no processo de verificação.
- PENDENTE: teste visual e de requisições autenticadas, cadastro de padrões na tela, fluxo integral e todas as pendências anteriores. O admin segue não registrado no sistema local; migrações seguem não aplicadas no banco principal.

## Atualização: requisições autenticadas ao admin experimental

- VALIDADO em banco temporário e rotas de teste: usuário administrador acessou o formulário de inclusão e salvou rascunho com ponto; usuário ativo da equipe sem permissão recebeu HTTP 403. O responsável pela criação foi registrado.
- Os testes usam `calibracao.trena_test_urls` para registrar os admins apenas no processo de teste; não há registro no admin normal.
- PENDENTE: inspeção visual em navegador, outros cenários de permissões, edição e exclusão, padrões, leituras no fluxo, incerteza, certificado e QR. As migrações seguem não aplicadas no banco principal.

## Atualização: padrão no admin experimental

- IMPLEMENTADO: associação de padrão por tela administrativa experimental usando o serviço de snapshot; formulário valida vencimento/suspensão e data do certificado. Exige permissões de inclusão do vínculo, alteração da calibração e visualização de padrões. Alteração e exclusão do vínculo pela tela estão desabilitadas.
- VALIDADO: quatro testes HTTP em PostgreSQL temporário, incluindo salvamento da associação com snapshot e recusa de padrão vencido, além do cadastro de rascunho e bloqueio de usuário sem permissão.
- PENDENTE: revisão metrológica de compatibilidade, integridade e imutabilidade fora do admin; acesso, concorrência e permissões granulares adicionais. Interface normal, migrações locais, certificados e QR continuam não disponibilizados.

## Atualização: campos de incerteza no admin experimental

- IMPLEMENTADO: campos para fontes e pares de correlação no editor experimental de pontos; a lista de fontes para correlação é restrita ao ponto editado. Exclusão pela tela permanece desabilitada.
- VALIDADO: cinco testes HTTP no admin experimental em banco temporário, incluindo gravação de uma fonte de incerteza.
- PENDENTE: testar salvamento e restrições de correlação pela tela, permissões específicas, cálculo e apresentação do orçamento, consistência de unidades, aprovação e análise visual. O editor segue indisponível no admin normal e não autoriza emissão.

## Atualização: correlações e prévia de incerteza

- VALIDADO: teste HTTP gravou correlação válida e rejeitou fonte pertencente a outro ponto.
- IMPLEMENTADO: fator de abrangência opcional por ponto, migração 0057 e prévia de incerteza no admin experimental; o texto exige conferência de unidades e adequação técnica.
- VALIDADO: 25 testes de cálculo, persistência e HTTP passaram em banco temporário com as migrações.
- PENDENTE: verificação de unidades e coeficientes, graus de liberdade efetivos, persistência/versionamento dos resultados e validação metrológica; emissão e QR. Migrações 0055–0057 não foram aplicadas no banco principal; interface não registrada no admin normal.

## Atualização: visualização local experimental

- IMPLEMENTADO: registro condicional do admin de trenas em DEBUG com AXION_TRENA_EXPERIMENTAL=1, configurado apenas no .env local. Família de trenas adicionada à navegação para modelos registrados.
- APLICADO no banco local axion_db: migrações aditivas 0055, 0056 e 0057. Backup anterior criado em C:\Users\User\.codex\visualizations\2026\09\02\01a063a3-6e12-7cb1-8b88-423b6e1df66c\backups_trena\axion_local_antes_trena_20261201_022952.dump; a estrutura foi verificada por pg_restore --list, sem teste de restauração.
- VALIDADO: manage.py check; registro no admin e resolução do endereço; requisição ao servidor local retornou redirecionamento de login. Visualização autenticada no navegador ainda não foi confirmada.
- PENDENTE: este é um protótipo de rascunho, sem emissão, certificado, publicação, QR e validação metrológica. Não usar para calibração de cliente. Continuam pendentes integração completa de telas, padrões, leituras, orçamento, decisão, segurança, auditoria, testes visuais e regressão.

## Atualização: proteção de rascunhos com dados lançados

- IMPLEMENTADO: validação do modelo/admin impede trocar unidade ou tipo após pontos, instrumento após pontos ou padrões, data após padrões, e faixa que exclua pontos existentes.
- VALIDADO: 26 testes de cálculo, persistência e HTTP em banco temporário passaram; foram incluídos casos de troca de unidade e redução de faixa.
- LIMITAÇÃO: validação acontece em `full_clean`/formulário e não protege operações diretas `update` no banco; concorrência e imutabilidade de registros emitidos ainda exigem implementação. A modalidade continua experimental e sem emissão.

## Atualização: integridade dos pontos

- IMPLEMENTADO: validação impede transferir ponto ou alterar nominal após registrar leituras/fontes; uma referência já informada também fica protegida nessa condição. Referência inicialmente vazia ainda pode ser preenchida.
- VALIDADO: 27 testes de cálculo, banco e admin passaram em PostgreSQL temporário; teste cobre mudança simultânea de nominal e referência.
- LIMITAÇÃO: proteções dependem de validação do formulário/full_clean e não garantem imutabilidade contra update direto ou concorrência. Fluxo de revisão e histórico de alterações continua pendente; módulo permanece experimental.

## Atualização: modelo de cálculo explícito

- IMPLEMENTADO: seleção explícita da convenção indicação média menos referência; sem seleção, prévia de erro não é calculada. Mudança de modelo após criar pontos é bloqueada pelo formulário/full_clean. Prévia no admin identifica a necessidade de conferir método e unidade.
- APLICADO: migração 0058 no banco local. Backup anterior: C:\Users\User\.codex\visualizations\2026\09\02\01a063a3-6e12-7cb1-8b88-423b6e1df66c\backups_trena\axion_local_antes_0058_20261201_024002.dump, estrutura conferida com pg_restore --list, sem restauração de teste.
- VALIDADO: 27 testes em banco temporário; cálculo sem modelo foi rejeitado. É uma prévia, não é validação metrológica.
- PENDENTE: modelos para medidas materializadas e outros métodos, histórico auditável, interface completa, validação de unidades, certificado e QR. Atualizações diretas de banco continuam fora da proteção de full_clean.

## Atualização: condições ambientais

- IMPLEMENTADO: formulário experimental de ambiente com temperaturas, umidades, força, apoio, alinhamento e condições de alvo; valores são salvos no campo existente preservando chaves não editadas.
- VALIDADO: 28 testes de cálculo, banco e HTTP em PostgreSQL temporário; salvamento ambiental, preservação de chave anterior e recusa de umidade acima de 100%.
- PENDENTE: apresentação condicional por tipo, temperatura média, checklist estruturado, validação metrológica e proteção da informação fora do formulário; não há emissão/QR.

## Atualização: checklist de inspeção

- IMPLEMENTADO: onze campos de inspeção no admin experimental com opções não avaliado, adequado, inadequado e não aplicável; preserva demais chaves do registro anterior.
- VALIDADO: 29 testes em PostgreSQL temporário, incluindo salvamento, recuperação e rejeição de opção inválida.
- PENDENTE: lógica condicional de visualização por tipo, revisão metrológica, vínculo de inspeção a decisão de emissão, validação visual e controle de alterações. Não há emissão/QR.

## Atualização: campos conforme o tipo

- IMPLEMENTADO: apresentação condicional de campos de fita, digital e laser no admin experimental; mudar o tipo oculta itens que não se aplicam sem limpar os valores já digitados.
- VALIDADO: sintaxe JavaScript, teste isolado de mudanças de tipo e preservação dos valores, e `manage.py check`.
- PENDENTE: verificação visual no navegador e análise de acessibilidade; emissão, certificados e QR. As condições apresentadas não substituem a validação técnica do método.

## Atualização: pendências preliminares

- IMPLEMENTADO: painel de verificação no admin para modelo, procedimento, padrões, pontos, leituras e dados básicos de incerteza. A verificação é apenas preliminar e não aprova a calibração ou libera emissão.
- VALIDADO: 30 testes em PostgreSQL temporário; testes identificam ausências e a apresentação do admin é exercitada pelos testes HTTP existentes.
- PENDENTE: análise de rastreabilidade e unidades, regras de decisão aprovadas, responsáveis, autorização e histórico, visualização em navegador, certificado, QR e integração integral. Ausência de pendências preliminares não demonstra conformidade metrológica.

## Atualização: prévia interna

- IMPLEMENTADO: botão de prévia no rascunho de trena, com consulta autenticada sujeita à permissão de visualização/alteração; apresentação com identidade DS, dados disponíveis e aviso explícito de que não é certificado.
- VALIDADO: 31 testes em banco temporário, incluindo acesso negado a usuário sem permissão e abertura da prévia por administrador.
- PENDENTE: inspeção visual/impressão, dados ambientais e rastreabilidade completos na apresentação, orçamento e unidades, certificados definitivos/PDF, aprovação, revisão e QR. A prévia não emite nem publica documento.

## Atualização: prévia ambiental e rastreabilidade

- IMPLEMENTADO: prévia experimental exibe temperaturas, umidades e orçamento preliminar com aviso de não validação. Pendências incluem revisão de rastreabilidade e ausência do número de certificado do padrão.
- VALIDADO: `manage.py check` e sete testes de cálculo passaram.
- EM TESTE: execução combinada de integração em banco PostgreSQL temporário demorou mais de dois minutos e foi interrompida; não há resultado de aprovação dessa execução. Um banco temporário de teste pode ter permanecido após a interrupção. Investigar sua causa e completar os testes antes de considerar a alteração validada.
- PENDENTE: visualização, controle de acesso e orçamento na prévia precisam de testes integrados, emissão e QR continuam indisponíveis.
## Atualização: modelos metrológicos versionados (02/12/2026)

- Implementados os modelos explícitos para fita analógica, fita digital e medidor a laser no serviço `trena_calculation.py`.
- A referência do padrão segue `Lref = Lnominal + Cpadrão`, com opção explícita para valor já corrigido, evitando dupla aplicação de correção.
- Implementadas compensações parametrizadas de temperatura (`ΔL = α·L·ΔT`) e força (`ΔL = ((F-F0)·L)/(A·Em)`). Nenhuma compensação é aplicada quando faltam parâmetros; o modelo laser não recebe automaticamente correções de fita.
- Implementados graus de liberdade efetivos por Welch–Satterthwaite, fator de abrangência tabelado para 95%/99% e limites assimétricos com regras de erro, intervalo e banda de guarda.
- Adicionados campos persistidos para versão/snapshot do modelo, critérios de decisão, limites e estado de validação das fontes de incerteza. O snapshot é congelado na aprovação interna de teste.
- Migração `0063_calibracaotrena_banda_guarda_and_more.py` aplicada somente no banco local após backup recuperável em `backups_trena/axion_local_antes_0063_20261202_024133.dump`.
- Validação executada: `manage.py check`, `makemigrations --check --dry-run`, `git diff --check` e 14 testes de cálculo/fluxo passaram.

### Limitações e pendências metrológicas

Os cálculos são infraestrutura parametrizada e não constituem validação metrológica automática. Antes de emitir certificados reais, o responsável técnico ainda deve aprovar os mensurandos, convenções de sinal, unidades, coeficientes dos materiais, fontes de incerteza, critérios de aceitação, referências normativas e exemplos independentes. A publicação continua bloqueada pelo fluxo de validação metrológica, assinatura e controle documental.

## Atualização: caso de aceitação e guia operacional (07/12/2026)

- IMPLEMENTADO: teste regressivo com `Lnominal = 5.000,00 mm`, `Cpadrão = +0,30 mm` e indicação `5.001,00 mm`, confirmando `Lref = 5.000,30 mm`, erro `+0,70 mm` e correção `-0,70 mm`.
- IMPLEMENTADO: o mesmo resultado é confirmado quando `5.000,30 mm` é informado como referência já corrigida, sem dupla aplicação da correção do padrão.
- DOCUMENTADO: `docs/calibracao_trenas/GUIA_USO.md` descreve preenchimento, rastreabilidade, fórmulas, exemplo, fluxo de revisão e limites de uso.
- VALIDADO: 11 testes unitários de cálculo, `manage.py check`, `makemigrations --check --dry-run` e `git diff --check`.
- STATUS: funcional para homologação local; ainda não validado pelo responsável técnico, não publicado para clientes e não enviado ao Render.

## Atualização: planilha de pontos e leituras (08/12/2026)

- IMPLEMENTADO: a tabela de pontos da calibração passou a exibir nominal, referência, fator de abrangência e leituras repetidas na mesma tela.
- IMPLEMENTADO: leituras podem ser informadas separadas por espaço, vírgula ou ponto e vírgula; valores brutos são persistidos em `TrenaLeitura` por ordem.
- PROTEÇÃO: salvar a linha sem preencher leituras não remove valores já registrados.
- VALIDADO: 22 testes de cálculo e HTTP, `manage.py check`, `makemigrations --check --dry-run` e `git diff --check`.
- STATUS: funcional em homologação local; a adequação do número de repetições, unidades, critérios e orçamento ainda requer revisão do responsável técnico.
- IMPLEMENTADO: padrões utilizados também podem ser selecionados na tela principal, com validação da data de utilização e snapshot de rastreabilidade.

## Atualização: homologação das três famílias e coerência da prévia (13/12/2026)

- IMPLEMENTADO: a prévia HTML passou a separar o local real de execução do local de instalação/endereço cadastral e sinaliza “Não informado” quando o local de execução não foi preenchido.
- IMPLEMENTADO: a tabela da prévia usa as leituras brutas preservadas em `TrenaLeitura` e cria as colunas conforme a quantidade registrada por ponto; a narrativa não fixa três leituras.
- IMPLEMENTADO: a declaração de incerteza da prévia deixou de fixar `k = 2`, `νeff = infinito` e 95%; ela informa orçamento incompleto ou os parâmetros efetivamente registrados.
- IMPLEMENTADO: o PDF oficial usa a mesma fonte das leituras brutas e também dimensiona a série conforme os pontos. Método sem descrição não recebe texto técnico inventado.
- TESTADO: caso fictício de fita digital com duas leituras, local de execução diferente do endereço cadastral e acesso autenticado à prévia; suíte HTTP de trenas e emissão oficial passou.
- LIMITAÇÃO: a interface ainda oferece três campos de leitura rápida no inline; séries maiores devem ser lançadas pelo fluxo de leituras repetidas/registro do ponto. A quantidade mínima exigida continua dependente das regras do procedimento vigente e deve ser validada pelo responsável técnico.
- LIMITAÇÃO: MDS-0013 Rev.01 permanece proposta e a aplicabilidade/revisão do MDS-0014 para laser não foi confirmada nesta cópia. Nenhum método foi marcado como aprovado automaticamente.
- LIMITAÇÃO: esta entrega é para homologação local. Não houve push, deploy, publicação ou emissão real; QR público e consulta pública continuam protegidos pelo fluxo oficial.

## Atualização: aprovação simplificada e configuração versionada do padrão (14/12/2026)

- IMPLEMENTADO: a tela de emissão oficial exibe resumo por ponto com referência, resultado, incerteza, tolerância, conformidade e link para o orçamento detalhado.
- IMPLEMENTADO: pendências repetidas são agrupadas por causa e apontam para os pontos correspondentes; a análise técnica é pré-preenchida a partir dos dados registrados.
- IMPLEMENTADO: novo modelo `TrenaConfiguracaoPadrao` com aprovação, validade por data/faixa, regra de cálculo, certificado, correções, incertezas e versionamento sem sobrescrever versões anteriores.
- IMPLEMENTADO: novas calibrações podem vincular automaticamente uma única configuração aprovada e válida, preservando o vínculo no registro; ambiguidade ou ausência mantém a emissão bloqueada.
- PROTEÇÃO: configurações aprovadas ficam somente para leitura; a criação de nova versão copia a regra vigente e exige nova revisão. Colorímetro e fórmulas existentes não foram alterados.
- MIGRAÇÃO: `0075_trenaconfiguracaopadrao_and_more.py` aplicada no banco local.
- VALIDADO: `manage.py check`, `makemigrations --check --dry-run`, `git diff --check`, 45 testes de trena/emissão e configuração/versionamento.
- LIMITAÇÃO: calibrações com orçamento ou rastreabilidade pendentes permanecem bloqueadas. Probabilidade sem fonte documentada não é inventada; a configuração deve fornecê-la antes da aprovação.
