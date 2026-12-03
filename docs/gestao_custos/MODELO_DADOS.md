# Modelo de dados
Aplicação Django custos, banco PostgreSQL e permissões Django Admin.
- OperacaoEconomica: referência única opcional à Proposta, com cliente, oportunidade, prospecção e estado econômico.
- Lancamento: natureza (competência/caixa), cenário econômico, estado de aprovação, valor Decimal, sentido e origem. Referências operacionais não multiplicam o valor.
- OrcamentoAprovado: revisões e memória imutáveis.
- EventoCusto e FechamentoEconomico: histórico de ações e indicadores no encerramento.
- CentroCusto e CategoriaCusto: classificações hierárquicas.
- TarifaRecurso, ComponenteTarifa, EquipeCusto e Veiculo: parâmetros e composição de utilização, com referência aos cadastros existentes.
- Atividade, ParticipanteAtividade, IntervaloAtividade e PerfilApontamento: cronômetro persistente, participantes, intervalos e identidade operacional.
- Deslocamento e DestinoDeslocamento: custo original da viagem e destinos que originam rateio.
- EventoEconomico: chave de origem e método de apropriação; vínculo de compra/conta/documento.
- ConsumoMaterial: aquisição específica/custo autorizado e seu lançamento econômico.
- Rateio e DestinoRateio: distribuição, memória das bases e parcela não apropriada.
- VinculoFinanceiro: conta original e regras de integração por diferença.
- PoliticaPreco e SimulacaoPreco: percentuais, bases de incidência e resultado preservado.
- VinculoOrdemServico: múltiplas OS na operação econômica, sem alterar a restrição comercial legada.
Cadastros existentes reutilizados: clientes/fornecedores, colaboradores, funções, produtos/serviços, padrões, instrumentos, propostas, CRM, planejamento e financeiro.

