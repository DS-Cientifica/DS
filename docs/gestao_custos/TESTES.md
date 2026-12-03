# Evidências de validação
- Banco isolado: test_axion_custos, via --settings=custos.test_settings. Valores hipotéticos somente nos testes.
- Primeira suíte: 24 testes; uma diferença de representação textual Decimal corrigida.
- Suíte ampliada: 41 testes, todos aprovados.
- Primeira regressão geral: 337 testes, 336 aprovados e 1 falha na expectativa exata de módulos da página inicial. Esperado atualizado para o módulo novo.
- Regressão final executada em 03/12/2026: 341 testes, 341 aprovados, 0 falhas. Duração reportada: 70,578 segundos.
- Comando: venv\Scripts\python.exe manage.py test --settings=custos.test_settings --keepdb --noinput --verbosity 1.
- Log final: tmp/gestao_custos_regressao_final.log.
- check: sem problemas. makemigrations --check --dry-run: conferir saída final registrada nesta execução.
- HTTP autenticado: formulários, dashboard, relatórios, cronômetro, bloqueios de acesso e CSRF.
- Exportações: conteúdo XLSX lido com openpyxl, resposta PDF validada pelo formato e CSV protegido contra fórmula em texto externo.
- Concorrência: confirmação simultânea em conexões PostgreSQL separadas produz um lançamento e um evento.
- Cenário de aceitação: receita 2500; receita após tributo 2350; custo total 1550; resultado 950; margens 38% e 40,43%.
- Não executado: validação visual autenticada desktop/mobile; ferramenta interrompeu por não identificar a URL do Chrome com confiança.
- Não executado: produção, Preview ou restauração integral do backup. Backup validado por pg_restore --list.

