# Decisões técnicas
- Reutilizar Cliente (também fornecedor), Colaborador, ProdutoServico, Padrao, Instrumento, Proposta, CRMRegistro, PlanejamentoServico e contas existentes.
- App separado custos; não alterar valores reais nem preços comerciais automaticamente.
- Todo valor persistido usa Decimal, BRL e arredondamento ROUND_HALF_UP em centavos; tarifas usam seis decimais.
- Separar competência de caixa. Contas vinculadas geram diferenças de saldo, com origem única por conta.
- Aprovação no admin aguarda save_related para incluir os itens finais da proposta.
- Histórico confirmado, orçamentos, eventos e simulações protegidos por triggers PostgreSQL contra UPDATE e DELETE.
- Bloqueios select_for_update e transações seguem a documentação oficial Django 6: https://docs.djangoproject.com/en/6.0/ref/models/querysets/#select-for-update .
- Tarifas contêm parâmetros financeiros restritos; técnicos receberão uma interface separada sem valores.
- Não presumir alíquotas ou enquadramento fiscal. Valores de aceitação somente no banco de testes.
- Estoque e qualificação não possuem app específico instalado: não simular integração inexistente.

