# Guia operacional — calibração de trenas

## Escopo

O módulo registra calibrações de trenas analógicas, trenas digitais e medidores a laser. Ele conserva as leituras brutas, os padrões selecionados, o modelo de cálculo e o histórico de revisão para permitir rastreabilidade.

## Fluxo de preenchimento

1. Abra **Calibrações de trenas** e crie o registro.
2. Informe instrumento, data, tipo, unidade, capacidade, faixa e resolução.
3. Selecione o método/procedimento controlado e os padrões utilizados na própria planilha. O padrão deve estar identificado e com certificado válido na data da calibração; o sistema registra um snapshot da identificação e do certificado.
4. Registre condições ambientais, inspeção e observações.
5. Cadastre os pontos na planilha principal. Em cada linha informe nominal, referência, fator `k` e as leituras repetidas no campo **Leituras repetidas**, separadas por espaço, vírgula ou ponto e vírgula. O campo vazio preserva leituras já salvas; não informe somente o resultado final. A prévia e o PDF exibem a quantidade efetivamente registrada em cada ponto; quantidades diferentes entre pontos não são convertidas automaticamente para três leituras.
6. Cadastre as fontes de incerteza e correlações justificadas no orçamento.
7. Defina a regra de decisão e os limites somente quando houver critério documentado e aprovado.
8. Envie para revisão. Após a análise crítica, o responsável pode aprovar em ambiente de teste ou rejeitar com motivo.
9. Gere a prévia/PDF interno para conferência. Assinatura A1, publicação e QR público permanecem condicionados à validação metrológica e às permissões do ambiente. O local de execução é o campo próprio da calibração; não é substituído pelo endereço cadastral ou de faturamento do cliente.

## Convenção dos cálculos

- Erro de indicação: `E = Ī − Lref`.
- Correção: `C = −E`.
- Referência corrigida: `Lref = Lnominal + Cpadrão`.
- Se a referência já estiver corrigida, marque essa condição; a correção do padrão não será somada novamente.
- Para fitas, compensações térmica e de tração só entram quando os coeficientes e condições forem informados pelo procedimento.
- Para medidor a laser, não são aplicadas automaticamente compensações de fita.
- A incerteza combinada requer contribuições padronizadas e matriz de correlação explícita; a incerteza expandida usa o fator `k` registrado no orçamento.

### Exemplo de aceitação

Para `Lnominal = 5.000,00 mm`, `Cpadrão = +0,30 mm` e indicação média `5.001,00 mm`:

`Lref = 5.000,00 + 0,30 = 5.000,30 mm`  
`E = 5.001,00 − 5.000,30 = +0,70 mm`  
`C = −0,70 mm`

Informar `5.000,30 mm` como já corrigida deve produzir o mesmo resultado, sem adicionar `+0,30 mm` novamente.

## Situação de conformidade

O fluxo e as fórmulas estão disponíveis para homologação local. A implementação não substitui a validação pelo responsável técnico: ainda devem ser aprovados o método, os coeficientes, o orçamento de incerteza, a regra de decisão, os critérios de aceitação, as referências normativas e o modelo do certificado antes da emissão para cliente.

## Métodos e limites da homologação

Os tipos disponíveis são **fita analógica**, **fita digital** e **medidor a laser**. O modelo de cálculo deve ser compatível com o procedimento controlado selecionado; o sistema não presume que um método de trena materializada seja aplicável ao laser e não aplica automaticamente compensações de tração ou dilatação ao laser.

O procedimento **MDS-0013 Rev.01** deve ser tratado como proposta até aprovação formal. A aplicabilidade e a revisão vigente do procedimento **MDS-0014** para medidores a laser não foram confirmadas nesta cópia; portanto, a emissão permanece bloqueada quando essa evidência não estiver registrada.

A declaração de leituras, fator de abrangência, graus de liberdade efetivos e probabilidade é construída a partir dos dados e do orçamento de cada ponto. Não se presume `n = 3`, `k = 2` ou 95% quando esses parâmetros não foram registrados e validados.

## Configuração versionada do padrão

Usuários autorizados podem cadastrar uma **Configuração aprovada de padrão de trena** no menu de calibração. A configuração registra tipo, unidade, faixa, padrão, certificado, correções, incertezas por faixa, regra de cálculo e probabilidade documentada. Após a aprovação, os campos ficam somente para leitura.

Ao salvar uma nova calibração, o AXION vincula automaticamente uma única configuração aprovada que seja compatível com o tipo, unidade, faixa e data de execução, e registra o padrão utilizado. Se houver zero ou mais de uma configuração aplicável, o rascunho permanece disponível e a emissão fica bloqueada para análise técnica.

Quando o padrão for recalibrado, use a ação **Criar nova versão sem sobrescrever a anterior**. A versão anterior continua preservada e novas calibrações somente usarão a versão aprovada e válida na data. Rascunhos e certificados antigos não são atualizados automaticamente.

Na tela **Emissão oficial**, o resumo por ponto apresenta referência, resultado, incerteza, tolerância e estado de conformidade. O orçamento detalhado continua acessível pelo link de cada ponto. As pendências são agrupadas por causa e a análise técnica é preenchida a partir dos registros, mas a aprovação continua exigindo confirmação do responsável e não declara conformidade sem regra aprovada.
