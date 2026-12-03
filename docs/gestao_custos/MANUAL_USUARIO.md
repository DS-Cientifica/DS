# AXION — passo a passo da Gestão de Custos

Versão do guia: 03/12/2026. Base: telas, campos e ações implementados no checkout local.
A conferência visual no navegador está pendente; os nomes abaixo foram conferidos no código e nos testes HTTP.
Exemplos financeiros deste guia são hipotéticos e não representam valores reais da DS Científica.

## 1. Como acessar e em que ordem trabalhar

Entre no AXION com seu usuário e abra **Gestão de Custos**.
O índice de cadastros fica em **/admin/custos/**; o dashboard fica em **/custos/**.

Ordem recomendada:
1. Conferir acessos e cadastros existentes.
2. Configurar centros, categorias, recursos e políticas de preço.
3. Criar a operação econômica.
4. Registrar custos comerciais e orçamento previsto.
5. Simular preço e aprovar o orçamento.
6. Apontar atividades, viagens e materiais.
7. Integrar contas financeiras.
8. Conferir relatórios, conciliação e pendências.
9. Encerrar a operação; reabrir justificadamente quando houver garantia.

Não é necessário preencher todas as telas para cada serviço. Veículos, materiais, rateios e equipes são utilizados conforme a operação.

## 2. Regra principal: uma operação reúne o trabalho inteiro

A **Operação econômica** reúne os valores de um mesmo atendimento, da prospecção à garantia.
Exemplo de título: “Cliente Alfa — calibração de manômetros — dezembro/2026”.

Não crie uma operação nova a cada visita, pagamento ou etapa do mesmo atendimento.
Vincule os lançamentos, visitas, OS e equipamentos à operação correspondente.

O orçamento aprovado é uma fotografia do planejamento naquele momento. Ele não deve ser confundido com o custo já realizado.

## 3. Acessos de apontamento e equipes

**Quem preenche:** administrador.

Em **Acessos de apontamento**, selecione:
- Usuário: a pessoa que entra no AXION.
- Colaborador: o cadastro correspondente em RH.

Esse vínculo permite ao técnico apontar a própria atividade sem consultar valores financeiros.
O grupo **Custos — Apontamento técnico** foi preparado para essa finalidade. Um administrador precisa atribuir o grupo ao usuário; a criação do grupo não concedeu acesso automaticamente.

Os grupos **Custos — Consulta gerencial** e **Custos — Controladoria** atendem, respectivamente, consulta financeira e gestão do módulo.
A visualização de salários e a exportação possuem permissões próprias.

Em **Equipes operacionais**, informe nome, participantes e situação ativa. O cadastro organiza uma equipe e permite vinculá-la a uma tarifa. O cronômetro apropria cada participante individualmente, com sua tarifa individual ou de função.

## 4. Centros de custos

**Para que serve:** identificar a área responsável pelo custo.

Abra **Centros de custos → Adicionar**:
1. Informe um código único, como “CC-LAB”.
2. Informe o nome, como “Laboratório de calibração”.
3. Use “Centro superior” somente quando existir hierarquia.
4. Informe responsável e vigência quando aplicáveis.
5. Mantenha ativo enquanto estiver em utilização.
6. Salve.

Já foram preparados centros iniciais, como Comercial, Calibração, Manutenção, Administração e Logística. Confira antes de criar outro.

Um centro identifica a área; a categoria identifica a natureza da despesa. “Logística” pode ser o centro e “Pedágio” a subcategoria.

## 5. Categorias e subcategorias

Abra **Categorias e subcategorias → Adicionar**:
1. Informe nome e código único.
2. Escolha o grupo de custo.
3. Para uma subcategoria, selecione a categoria superior.
4. Salve.

Exemplo: grupo “Logística”, categoria superior correspondente e subcategoria “Pedágio”.

Use as classificações iniciais existentes sempre que adequadas. Ao lançar um valor, a subcategoria deve pertencer à categoria selecionada. Inative classificações sem uso em vez de apagar referências históricas.

## 6. Custos de colaboradores, veículos, padrões e materiais

**Para que serve:** definir uma tarifa de utilização, como R$/hora ou R$/km.

Abra **Custos de colaboradores, veículos, padrões e materiais → Adicionar**:
1. Dê um nome à tarifa, incluindo a vigência: “Técnico A — hora — dezembro/2026”.
2. Selecione exatamente um recurso: colaborador, função, equipe, veículo, padrão ou produto/serviço.
3. Escolha a unidade: hora, km, unidade, diária ou ciclo.
4. Informe o custo total do período.
5. Informe a capacidade produtiva correspondente ao mesmo período e unidade.
6. Informe início e, quando conhecido, fim da vigência.
7. Escreva a memória do custo e suas fontes.
8. Escolha apropriação direta ou exclusivamente indireta.
9. Salve e confira o valor unitário calculado.

Fórmula:

**Tarifa = custo do período ÷ capacidade produtiva**

Exemplo hipotético: R$ 8.000,00 ÷ 160 horas = R$ 50,00/h.

Nos componentes da tarifa, podem ser discriminados salário, encargos, benefícios, férias, décimo terceiro, seguro, manutenção e outros itens. Depois de salvar os componentes, volte à lista, selecione a tarifa e execute **Atualizar custo do período a partir dos componentes**.

Essa ação consolida os componentes informados. Campos de aquisição, vida útil e periodicidade documentam premissas; não lançam automaticamente depreciação, manutenção ou calibração. Inclua o valor proporcional no custo do período ou nos componentes, com memória.

Para alterar a tarifa:
1. Defina o fim de vigência da tarifa anterior.
2. Crie outra tarifa com o novo início.
3. Evite vigências sobrepostas para o mesmo colaborador.

Lançamentos confirmados preservam seu valor histórico. No cronômetro, a tarifa é capturada ao iniciar a atividade.

**Evite duplicidade:** salários e encargos incluídos na tarifa não devem ser apropriados novamente integralmente por um rateio indireto.

## 7. Veículos

Em **Veículos → Adicionar**, informe:
1. Placa ou identificação única.
2. Descrição.
3. Situação ativa.

O cadastro identifica o veículo. Os parâmetros usados no cálculo da viagem são preenchidos em **Deslocamentos e viagens compartilhadas**.

## 8. Operações econômicas

Abra **Operações econômicas → Adicionar**:
1. Informe o título do atendimento.
2. Selecione o cliente, quando já cadastrado.
3. Vincule prospecção, oportunidade e proposta existentes quando aplicáveis.
4. Escolha modalidade, local de execução e etapa atual.
5. Informe centro de custos, responsável e observações.
6. Configure margem mínima e limite de desvio conforme decisão da administração.
7. Marque “Aquisição de novo cliente” apenas quando for o caso.
8. Salve.

Uma operação pode começar antes da proposta. Quando o cliente/proposta passar a existir, atualize os vínculos da mesma operação.

Cliente e proposta precisam ser coerentes com os registros relacionados. Após existir histórico, não substitua o cliente ou a proposta já vinculados por outros.

Use **Custos e rentabilidade →** para abrir o painel da operação.

Em **Ordens de serviço da operação**, vincule as OS atendidas. Esse vínculo permite consolidação econômica de mais de uma OS; a restrição comercial legada de uma OS diretamente ligada à proposta permanece preservada.

## 9. Origens econômicas e conciliação

**Para que serve:** identificar de onde veio uma despesa e escolher uma forma de apropriação.

Em **Origens econômicas e conciliação → Adicionar**:
1. Informe uma chave única identificável, por exemplo “COMPRA-PECA-2026-001”.
2. Descreva o fato econômico.
3. Selecione o método: lançamento direto, consumo de material, tarifa, rateio ou conta financeira.
4. Vincule conta a pagar, pedido de compra e nota fiscal quando disponíveis.
5. Salve.

Para uma peça comprada e consumida depois, use o método **Consumo de material**.
Para custo já embutido em hora técnica, use **Em tarifa de recurso**.
O identificador deve representar a mesma origem ao atravessar os módulos.

Não crie outra origem apenas para contornar uma mensagem de duplicidade.

## 10. Lançamentos, atividades e deslocamentos

Esta é a lista financeira central. Existem telas específicas para cronômetros, viagens e materiais; elas geram seus lançamentos.

Para lançar uma despesa manualmente:
1. Clique em **Adicionar**.
2. Selecione operação e descreva o gasto.
3. Informe a competência: data de realização/reconhecimento do custo; para caixa, data do movimento.
4. Escolha etapa e natureza.
5. Escolha cenário.
6. Classifique categoria, subcategoria, comportamento, área e apropriação.
7. Informe tarifa, quando aplicável, e quantidade; ou informe valor unitário manual.
8. Acrescente despesas adicionais somente se ainda não estiverem incluídas.
9. Registre memória, documento de origem e vínculos de OS, visita, equipamento ou serviço.
10. Salve.
11. Na lista, marque o registro e execute **Confirmar lançamentos selecionados**, com usuário autorizado.

Naturezas:
- **Custo por competência:** recurso consumido ou despesa incorrida.
- **Receita por competência:** receita reconhecida segundo o critério gerencial adotado.
- **Recebimento em caixa:** entrada efetiva de dinheiro.
- **Pagamento em caixa:** saída efetiva de dinheiro.

Cenários:
- **Previsto:** estimativa de custo ainda a incorrer.
- **Comprometido:** compromisso assumido, ainda não realizado.
- **Provisionado:** estimativa/provisão identificada.
- **Realizado:** custo efetivamente incorrido.

O cenário não substitui a aprovação: um lançamento pode estar “Realizado” e ainda ser um “Rascunho”. Rascunhos não entram nos indicadores.

Cálculo manual:

**Total = quantidade × valor unitário + adicionais**

Exemplo hipotético: 2,5 h × R$ 50,00/h + R$ 10,00 = R$ 135,00.

Para realizar uma previsão/compromisso já confirmado, selecione o registro, preencha a justificativa e execute **Realizar custo previsto/comprometido**. A ação reverte a previsão e cria o realizado, preservando o histórico.

Não deixe a mesma parcela simultaneamente como custo restante e custo realizado.

## 11. Atividades e cronômetros

**Quem usa:** técnico ou responsável autorizado.

Abra **Atividades e cronômetros → Adicionar**:
1. Selecione a operação.
2. Descreva a atividade e escolha o tipo.
3. Vincule OS, equipamento e visita quando aplicáveis.
4. Inclua os participantes.
5. Salve.
6. Abra **Abrir apontamento / cronômetro**.
7. Use **Iniciar**, **Pausar**, **Retomar** e **Finalizar**.

O estado fica salvo no servidor. Fechar a página não encerra a atividade.
As pausas não entram na duração. Não inicie outro cronômetro incompatível para o mesmo colaborador.

Para registrar um trabalho já realizado, crie a atividade e, antes de iniciar o cronômetro, abra **Registrar período manualmente**. Informe início, fim e justificativa.

Ao finalizar, o sistema gera um rascunho financeiro para cada participante. A controladoria revisa e confirma esses rascunhos. Não crie outro custo manual para as mesmas horas.

Se não havia tarifa no início, o apontamento fica pendente. O gestor deve informar o valor/hora documentado no rascunho e executar **Autorizar valor/hora informado para atividade sem tarifa**, com justificativa, antes de confirmar.

O técnico consulta sua atividade sem ver salário, tarifa ou margem. Alterações financeiras exigem permissões próprias.

## 12. Deslocamentos e viagens compartilhadas

Abra **Deslocamentos e viagens compartilhadas → Adicionar**:
1. Informe descrição, veículo, motorista e passageiros.
2. Informe origem, destino, data e centro.
3. Informe distância realizada e estimada, se disponível.
4. Se usar odômetros, preencha ambos e confira: distância = km final − km inicial.
5. Escolha uma modalidade de cálculo.
6. Informe despesas adicionais e referências dos comprovantes.
7. Inclua as operações atendidas em “Destinos”, com os pesos de distribuição.
8. Salve.
9. Na lista, selecione a viagem e execute **Apropriar uma única viagem e distribuir entre destinos**.

**Modalidade simplificada:** distância × custo consolidado/km.
Deixe zerados os componentes detalhados e não preencha consumo de combustível.

**Modalidade detalhada:** informe consumo em km/L, preço do combustível e custos proporcionais por km. Mantenha custo consolidado/km igual a zero.

**Combustível = distância ÷ consumo × preço por litro**

**Viagem = custo do veículo + despesas adicionais + mão de obra de deslocamento**

Se as horas de deslocamento já foram apontadas em atividades, mantenha a mão de obra da viagem em zero.

Para três clientes com divisão igual, inclua três operações e peso 1 em cada destino. O sistema gera uma viagem original e suas parcelas. Não lance o custo integral em cada cliente.

A apropriação da viagem já gera lançamentos confirmados; não repita a despesa manualmente.

## 13. Materiais, peças, consumo e perdas

Antes do consumo, confira o cadastro de produto e a origem econômica da compra.

Abra **Materiais, peças, consumo e perdas → Adicionar**:
1. Selecione operação e evento econômico com método “Consumo de material”.
2. Selecione produto e vincule equipamento/OS.
3. Informe fornecedor, lote e data de aquisição quando conhecidos.
4. Informe data de utilização, unidade, quantidade e custo unitário.
5. Escolha aquisição específica ou custo informado autorizado.
6. Indique consumo, perda, garantia ou material do cliente.
7. Registre a evidência do custo.
8. Salve.
9. Na lista, execute **Apropriar materiais selecionados**.

**Custo do consumo = quantidade consumida × custo unitário histórico**

Material fornecido pelo cliente deve ter custo de aquisição zero para a DS Científica.

O módulo registra consumo econômico. Não há baixa física automática, FIFO ou custo médio de um sistema de estoque integrado, pois esse módulo não existe na arquitetura auditada.

Se a compra será apropriada no consumo, a conta a pagar deve integrar somente o caixa. Não aproprie a compra inteira como custo e novamente o consumo.

Para devolução/correção, estorne o lançamento do consumo com justificativa. Isso corrige a apuração econômica; não movimenta um estoque físico externo.

## 14. Custos fixos, indiretos e critérios de rateio

Abra essa opção e clique em **Adicionar**:
1. Descreva a despesa e o período.
2. Selecione centro e competência.
3. Informe o valor total original.
4. Escolha partes iguais, pesos informados, receita contratada ou horas confirmadas.
5. Documente a origem e a justificativa do critério.
6. Informe capacidade planejada quando houver controle de ociosidade.
7. Inclua as operações de destino, seus pesos e os vínculos específicos quando necessários.
8. Salve.
9. Na lista, execute **Aplicar rateios selecionados**.

Para distribuir por quantidade, km, área ou complexidade, utilize “Pesos informados” e registre na memória o significado e a unidade dos pesos.

Exemplo: pesos 2 e 3 distribuem R$ 100,00 em R$ 40,00 e R$ 60,00.

Se a capacidade planejada superar a base utilizada, parte do valor fica não apropriada.
Exemplo: R$ 1.000,00, capacidade planejada 100 e utilização 50 → R$ 500,00 apropriados e R$ 500,00 não apropriados.

Confira a conciliação:

**Original = apropriado + não apropriado**

Não some o valor original novamente às parcelas.
Rateios aplicados ficam preservados. Para corrigir, use **Estornar todas as parcelas do rateio**, com justificativa, e prepare a nova distribuição com rastreabilidade da revisão.

## 15. Proposta, orçamento e revisões

Antes da aprovação:
1. Registre os custos comerciais já realizados na operação.
2. Registre estimativas dos custos ainda a incorrer como “Previsto”.
3. Confirme os lançamentos que deverão compor a apuração.
4. Confira o preço da proposta.

A aprovação comercial cria/vincula a operação e preserva o orçamento inicial. Não duplica os custos registrados.

No painel da operação, abra **Aprovar orçamento / registrar nova revisão**:
1. Informe justificativa.
2. Para operação sem proposta, informe receita contratada.
3. Para aprovação econômica parcial, informe o valor parcial, que não pode superar a proposta.
4. Clique em **Preservar revisão aprovada**.

A revisão guarda os custos registrados nos cenários e o valor contratado daquele momento.
Antes de revisar, retire previsões já realizadas pela ação apropriada; previsão e realização da mesma parcela não devem coexistir no saldo.

A aprovação econômica parcial não altera automaticamente itens, status comercial ou contas da proposta. Esses registros devem refletir o escopo efetivamente contratado nos seus módulos de origem.

O bloco **Custos e Rentabilidade** também aparece nos cadastros relacionados para usuários autorizados.

## 16. Configurações de precificação

Abra **Configurações de precificação → Adicionar**:
1. Informe o nome/versão da política.
2. Informe tributos, comissões e taxas aplicáveis.
3. Escolha se comissão e taxas incidem sobre receita bruta ou após tributos.
4. Informe margem desejada e margem mínima.
5. Documente as premissas e a validação administrativa/contábil.
6. Salve.

Não use alíquotas dos exemplos como se fossem o enquadramento tributário da empresa.
A política de preço não gera automaticamente impostos ou comissões realizados.

## 17. Formação de preços

Abra **Formação de preços → Adicionar**:
1. Vincule operação e/ou produto quando aplicável.
2. Escolha a política de preço.
3. Descreva a simulação.
4. Informe o custo integral utilizado como base.
5. Informe desconto comercial previsto, se houver.
6. Salve e consulte a memória de cálculo.

O custo-base deve ser informado e revisado. Não é carregado automaticamente dos valores do dashboard.
Se tributos/comissões/taxas forem calculados como percentuais sobre venda na política, não os inclua novamente no custo-base.

Para percentuais incidentes sobre venda bruta:

**Preço recomendado = custo ÷ [1 − (tributos + comissão + taxas + margem desejada)/100]**

**Preço de equilíbrio = custo ÷ [1 − (tributos + comissão + taxas)/100]**

**Preço mínimo = custo ÷ [1 − (tributos + comissão + taxas + margem mínima)/100]**

**Preço de lista = preço recomendado ÷ (1 − desconto previsto/100)**

Exemplo hipotético: custo R$ 100,00; tributos 10%; comissão 5%; taxas 5%; margem 30%.
Preço recomendado = 100 ÷ (1 − 0,50) = R$ 200,00.
Margem após esses percentuais = 30%; markup sobre custo = 100%.

A simulação não altera preços do catálogo nem propostas enviadas/aprovadas.
Para comparar outra condição, crie outra simulação; a anterior permanece preservada.

## 18. Integração de contas a pagar e receber

Abra **Integração de contas a pagar e receber → Adicionar**:
1. Selecione a operação.
2. Escolha exatamente uma conta: a pagar ou a receber.
3. Informe a competência, categoria e comportamento.
4. Vincule a origem econômica, quando aplicável.
5. Decida se o vínculo deve apropriar custo/receita por competência.
6. Informe liquidação parcial acumulada e data, se houver.
7. Escreva a justificativa/evidência.
8. Salve.
9. Na lista, execute **Sincronizar saldos das contas selecionadas**.

Marque **Apropriar custo/receita por competência** somente quando aquele custo/receita ainda não foi registrado por outra forma.
Desmarque se já foi apropriado por consumo, tarifa, atividade, rateio ou lançamento equivalente. Nesse caso, a integração considera apenas caixa.

Recebimento parcial é **acumulado**:
- Recebeu R$ 400,00: informe 400,00.
- Depois recebeu mais R$ 300,00: atualize para 700,00, e não para 300,00.
- Ao quitar integralmente, atualize a conta original e sua data de recebimento; sincronize novamente.

A sincronização ajusta diferenças, preservando o histórico.
A data parcial acumulada não constitui um livro detalhado de cada parcela bancária; mantenha os comprovantes de cada recebimento no controle financeiro.

Para corrigir um lançamento importado, corrija a origem e sincronize. Não estorne isoladamente a linha financeira importada.

## 19. Dashboard, relatórios, base histórica e conciliação

**Dashboard:** visão consolidada de custos, receitas, resultado, caixa, propostas perdidas, operações e evolução mensal.

**Relatórios:** escolha cliente, oportunidade, proposta, OS, equipamento, visita, produto/serviço, centro, categoria, colaborador, modalidade, etapa ou situação. Defina período e consulte. Exporte CSV, XLSX ou PDF quando seu perfil permitir.

**Base histórica:** consulte média, mediana, mínimo, máximo, dispersão e quantidade de operações. Verifique amostra pequena, operações atípicas e limite informado na tela. Histórico é referência de estimativa, não custo automaticamente realizado em novo serviço.

**Conciliação:** identifique diferenças entre as contas financeiras e a apuração econômica. Confira também custos indiretos apropriados e não apropriados.

“Sem atribuição” significa que o lançamento não recebeu aquele vínculo. Para margem por equipamento, vincule tanto os custos quanto a receita atribuível. Receita da operação não é distribuída automaticamente por equipamento.

Principais fórmulas:
- Receita líquida gerencial = receita reconhecida − tributos − deduções registradas.
- Resultado econômico gerencial = receita reconhecida − todos os custos/deduções considerados.
- Margem sobre receita bruta = resultado ÷ receita reconhecida × 100.
- Margem sobre receita líquida = resultado ÷ receita líquida × 100.
- Caixa = recebimentos − pagamentos.
- Projeção de custo = realizado + comprometido + previsto restante + provisionado.

Descontos já abatidos na receita registrada não devem ser novamente lançados como dedução.
Margem gerencial não equivale a lucro líquido contábil oficial.

## 20. Encerrar, reabrir e tratar garantia

No painel da operação:
1. Confira atividades finalizadas, rascunhos e compromissos.
2. Revise orçamento, receitas e custos.
3. Confira os rateios e sincronize contas financeiras.
4. Abra **Encerrar, reabrir ou marcar proposta não aprovada**.
5. Escolha a situação e informe justificativa.
6. Se houver exceção permitida, marque a opção correspondente; ela exige permissão específica.
7. Confirme.

Encerramento operacional possui registro próprio e não significa quitação financeira.
O fechamento econômico preserva os indicadores daquele momento.

Para garantia posterior:
1. Reabra justificadamente.
2. Registre novos custos como garantia/retrabalho.
3. Confira novamente a conciliação.
4. Registre novo encerramento.

Os fechamentos anteriores permanecem disponíveis em **Fechamentos econômicos preservados**.
**Orçamentos aprovados e revisões** e **Histórico de auditoria** são telas de consulta; não se preenchem manualmente.

## 21. Exemplo completo de conferência

Use exclusivamente em ambiente de teste. Não grave estes valores como uma operação real.

| Registro | Categoria sugerida | Valor |
|---|---|---:|
| Atendimento comercial | Comercial | R$ 35,00 |
| Elaboração de proposta | Comercial | R$ 35,00 |
| Levantamento técnico | Comercial | R$ 75,00 |
| Deslocamento | Logística | R$ 285,00 |
| Execução técnica | Mão de obra | R$ 520,00 |
| Materiais | Materiais | R$ 110,00 |
| Certificados e pós-venda | Administrativo | R$ 150,00 |
| Indiretos | Fixos e indiretos | R$ 190,00 |
| Tributo hipotético de 6% | Tributos | R$ 150,00 |
| Receita reconhecida | Natureza Receita por competência | R$ 2.500,00 |

Resultados:
- Custos comerciais/operacionais, sem tributo: R$ 1.400,00.
- Tributo: 2.500 × 6% = R$ 150,00.
- Custo total incluindo tributo: R$ 1.550,00.
- Receita líquida: 2.500 − 150 = R$ 2.350,00.
- Resultado: 2.500 − 1.550 = R$ 950,00.
- Margem bruta: 950 ÷ 2.500 × 100 = 38%.
- Margem líquida gerencial: 950 ÷ 2.350 × 100 = 40,43%.

Se o resultado não coincidir, confira rascunhos, sinais de estorno, cenários previstos e possíveis duplicações.
Se a receita foi integrada por conta a receber, não registre outra receita manual de R$ 2.500,00.

## 22. Dúvidas e bloqueios comuns

| Situação | O que fazer |
|---|---|
| Botão de confirmação não aparece | Conferir permissão de controladoria. |
| Técnico não encontra participante | Configurar Acesso de apontamento usuário ↔ colaborador. |
| Cronômetro acusa outro em andamento | Pausar ou finalizar a outra atividade. |
| Tarifa sobreposta | Encerrar a vigência anterior e conferir datas. |
| Apontamento sem tarifa | Gestor informa valor histórico documentado e autoriza com justificativa. |
| Lançamento não aparece no resultado | Conferir se está confirmado e no cenário realizado. |
| Cliente ou proposta incompatível | Corrigir o vínculo; não selecionar um cliente apenas para liberar o salvamento. |
| Deslocamento rejeita parâmetros | Escolher custo/km consolidado ou modo detalhado, sem combinar ambos. |
| Conta já apropriada por consumo | Integrar somente caixa; não duplicar competência. |
| Registro confirmado não permite edição | Estornar ou revisar pelo fluxo autorizado. |
| Margem sem percentual | Verificar receita zero/ausente e critérios de reconhecimento. |
| Operação encerrada bloqueia novo custo | Reabrir com justificativa antes de lançar garantia. |

Para iniciar a implantação operacional, faça primeiro uma conferência assistida de um atendimento real com documentos completos. Parametrize os custos reais antes de interpretar as margens como definitivas.

