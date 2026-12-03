from django.core.management.base import BaseCommand
from django.contrib.auth.models import Group, Permission
from django.db import transaction
from custos.models import CentroCusto, CategoriaCusto, CATEGORIAS

SUBCATEGORIAS = {
    "comercial": ["Prospecção", "Atendimento", "Elaboração de proposta", "Revisão de proposta", "Negociação", "Consulta a fornecedores", "Visita comercial"],
    "mao_obra": ["Hora técnica", "Auxiliar", "Preparação de instrumentos", "Preparação de padrões", "Calibração", "Manutenção", "Qualificação", "Comissionamento", "Instalação", "Diagnóstico", "Treinamento", "Emissão de certificados", "Revisão técnica"],
    "logistica": ["Combustível", "Pedágio", "Estacionamento", "Alimentação", "Hospedagem", "Transporte", "Frete", "Desgaste", "Tempo de deslocamento"],
    "material": ["Peças", "Componentes eletrônicos", "Componentes mecânicos", "Soluções químicas", "Materiais de referência", "Reagentes", "Etiquetas", "Embalagens", "Consumíveis"],
    "padrao": ["Depreciação", "Calibração periódica", "Manutenção", "Seguro", "Utilização", "Aluguel"],
    "financeiro": ["Taxas bancárias", "Antecipação de recebíveis", "Juros", "Custo de capital", "Perdas efetivas"],
    "indireto": ["Aluguel", "Energia", "Água", "Internet", "Telefonia", "Contabilidade", "Sistemas", "Marketing", "Administração", "Gestão da qualidade", "Acreditação", "Seguros"],
    "retrabalho": ["Retorno técnico", "Desperdício", "Falhas internas", "Erros operacionais", "Correção documental", "Perdas de produtos"],
}
CENTROS = ["Comercial", "Administração", "Financeiro", "Calibração", "Manutenção", "Qualificação",
           "Venda de equipamentos", "Logística", "Estoque", "Gestão da qualidade", "Infraestrutura", "Tecnologia", "Pós-venda"]


class Command(BaseCommand):
    help = "Cria classificações e grupos sem valores financeiros nem atribuir usuários."

    @transaction.atomic
    def handle(self, *args, **options):
        for i, nome in enumerate(CENTROS, 1):
            CentroCusto.objects.get_or_create(codigo=f"CC-{i:02d}", defaults={"nome": nome})
        for codigo, nome in CATEGORIAS:
            cat, _ = CategoriaCusto.objects.get_or_create(codigo=codigo, defaults={"nome": nome, "grupo": codigo})
            for i, sub in enumerate(SUBCATEGORIAS.get(codigo, []), 1):
                CategoriaCusto.objects.get_or_create(codigo=f"{codigo}-{i:02d}",
                    defaults={"nome": sub, "grupo": codigo, "superior": cat})
        consulta, _ = Group.objects.get_or_create(name="Custos — Consulta gerencial")
        consulta.permissions.add(*Permission.objects.filter(content_type__app_label="custos",
            codename__in=["view_operacaoeconomica", "view_lancamento", "view_orcamentoaprovado",
                          "view_fechamentoeconomico", "view_eventocusto", "view_simulacaopreco"]))
        tecnico, _ = Group.objects.get_or_create(name="Custos — Apontamento técnico")
        tecnico.permissions.add(*Permission.objects.filter(content_type__app_label="custos",
            codename__in=["registrar_atividade", "view_atividade", "add_atividade", "change_atividade",
                          "add_participanteatividade", "change_participanteatividade", "view_participanteatividade"]))
        gestor, _ = Group.objects.get_or_create(name="Custos — Controladoria")
        gestor.permissions.add(*Permission.objects.filter(content_type__app_label="custos").exclude(codename__startswith="delete_"))
        referencias = {
            "clientes": ["cliente"], "comercial": ["proposta", "produtoservico", "crmregistro", "prospeccaocomercial"],
            "calibracao": ["instrumento", "padrao", "ordemservico"],
            "gestao": ["colaborador", "cargofuncao"], "planejamento": ["planejamentoservico"],
            "financeiro": ["contapagar", "contareceber", "pedidocompra", "notafiscal"],
            "manutencao": ["manutencao"],
        }
        for app, modelos in referencias.items():
            gestor.permissions.add(*Permission.objects.filter(content_type__app_label=app,
                codename__in=[f"view_{model}" for model in modelos]))
        self.stdout.write(self.style.SUCCESS("Classificações e 3 grupos preparados. Nenhum usuário ou valor financeiro alterado."))

