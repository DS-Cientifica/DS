from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone
from .models import Validado, referencia, monetario, CATEGORIAS


class CategoriaCusto(Validado):
    nome = models.CharField(max_length=120)
    codigo = models.CharField(max_length=50, unique=True)
    grupo = models.CharField(max_length=20, choices=CATEGORIAS)
    superior = referencia("self", "Categoria superior")
    ativo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Categoria de custo"
        verbose_name_plural = "Categorias e subcategorias"
        ordering = ("codigo",)

    def clean(self):
        atual, vistos = self.superior, {self.pk} if self.pk else set()
        while atual:
            if atual.pk in vistos:
                raise ValidationError("Hierarquia de categorias cíclica.")
            vistos.add(atual.pk)
            atual = atual.superior

    def __str__(self):
        return self.nome


class EquipeCusto(Validado):
    nome = models.CharField(max_length=150, unique=True)
    colaboradores = models.ManyToManyField("gestao.Colaborador")
    ativo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Equipe operacional"
        verbose_name_plural = "Equipes operacionais"

    def __str__(self):
        return self.nome


class PerfilApontamento(Validado):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    colaborador = models.OneToOneField("gestao.Colaborador", on_delete=models.PROTECT)

    class Meta:
        verbose_name = "Acesso de apontamento"
        verbose_name_plural = "Acessos de apontamento"


class ComponenteTarifa(Validado):
    tarifa = models.ForeignKey("custos.TarifaRecurso", on_delete=models.PROTECT, related_name="componentes")
    descricao = models.CharField("Componente (salário, férias, seguro, manutenção etc.)", max_length=150)
    valor = monetario("Valor no período (R$)")
    salarial = models.BooleanField("Informação salarial", default=False)
    evento_economico = referencia("custos.EventoEconomico", "Origem (evita apropriação em duplicidade)")

    class Meta:
        verbose_name = "Componente da tarifa"
        verbose_name_plural = "Componentes da tarifa"

    def clean(self):
        if self.evento_economico_id and self.evento_economico.metodo != "tarifa":
            raise ValidationError("Origem não configurada para apropriação em tarifa.")


class EventoEconomico(Validado):
    chave = models.CharField("Identificador único da origem", max_length=150, unique=True)
    descricao = models.CharField(max_length=250)
    metodo = models.CharField("Método único de apropriação", max_length=15, choices=[
        ("direto", "Lançamento direto"), ("consumo", "Consumo de material"), ("tarifa", "Em tarifa de recurso"),
        ("rateio", "Rateio"), ("financeiro", "Conta financeira")])
    conta_pagar = models.OneToOneField("financeiro.ContaPagar", on_delete=models.PROTECT, null=True, blank=True)
    documento_compra = referencia("financeiro.PedidoCompra", "Pedido de compra")
    nota_fiscal = referencia("financeiro.NotaFiscal", "Nota fiscal")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Evento econômico"
        verbose_name_plural = "Origens econômicas e conciliação"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            old = type(self).objects.get(pk=self.pk)
            if old.metodo != self.metodo or old.chave != self.chave or old.conta_pagar_id != self.conta_pagar_id:
                raise ValidationError("Origem e método econômico são imutáveis; registre um ajuste.")
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.chave} — {self.descricao}"


class Atividade(Validado):
    operacao = models.ForeignKey("custos.OperacaoEconomica", on_delete=models.PROTECT, related_name="atividades")
    descricao = models.CharField(max_length=250)
    tipo = models.CharField(max_length=20, choices=[
        ("comercial", "Comercial"), ("tecnica", "Técnica"), ("documentacao", "Documentação"),
        ("deslocamento", "Deslocamento"), ("administrativa", "Administrativa"),
        ("improdutiva", "Improdutiva"), ("garantia", "Garantia")], default="tecnica")
    ordem_servico = referencia("calibracao.OrdemServico", "Ordem de serviço")
    equipamento = referencia("calibracao.Instrumento", "Equipamento")
    visita = referencia("planejamento.PlanejamentoServico", "Visita")
    estado = models.CharField(max_length=15, default="nova", editable=False, choices=[
        ("nova", "Nova"), ("andamento", "Em andamento"), ("pausada", "Pausada"), ("finalizada", "Finalizada")])
    observacoes = models.TextField(blank=True)
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, editable=False)
    criado_em = models.DateTimeField(auto_now_add=True)
    finalizado_em = models.DateTimeField(null=True, editable=False)
    segundos = models.PositiveBigIntegerField(default=0, editable=False)

    class Meta:
        verbose_name = "Atividade / cronômetro"
        verbose_name_plural = "Atividades e cronômetros"
        permissions = [("registrar_atividade", "Apontar atividades sem visualizar custos")]

    def clean(self):
        if self.operacao_id:
            for f in ("ordem_servico", "equipamento", "visita"):
                obj = getattr(self, f, None)
                if obj and obj.cliente_id != self.operacao.cliente_id:
                    raise ValidationError("Vínculo de outro cliente.")

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk, estado="finalizada").exists():
            raise ValidationError("Atividade finalizada; correções exigem ajuste justificado.")
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.descricao


class ParticipanteAtividade(Validado):
    atividade = models.ForeignKey(Atividade, on_delete=models.PROTECT, related_name="participantes")
    colaborador = models.ForeignKey("gestao.Colaborador", on_delete=models.PROTECT)
    ativo = models.BooleanField(default=False, editable=False)
    custo_hora_snapshot = models.DecimalField(max_digits=16, decimal_places=6, null=True, editable=False)
    tarifa_snapshot = models.JSONField(default=dict, blank=True, editable=False)

    def clean(self):
        if self.atividade_id:
            if self._state.adding and self.atividade.estado != "nova":
                raise ValidationError("Inclua participantes antes de iniciar a atividade.")
            if self.atividade.estado == "finalizada":
                raise ValidationError("Participantes de atividade finalizada são imutáveis.")

    class Meta:
        verbose_name = "Participante"
        verbose_name_plural = "Participantes"
        constraints = [
            models.UniqueConstraint(fields=["atividade", "colaborador"], name="custos_participante_unico"),
            models.UniqueConstraint(fields=["colaborador"], condition=Q(ativo=True), name="custos_timer_unico_colaborador"),
        ]


class IntervaloAtividade(Validado):
    atividade = models.ForeignKey(Atividade, on_delete=models.PROTECT, related_name="intervalos")
    inicio = models.DateTimeField()
    fim = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["atividade"], condition=Q(fim__isnull=True), name="custos_intervalo_aberto_unico"),
            models.CheckConstraint(condition=Q(fim__isnull=True) | Q(fim__gt=models.F("inicio")), name="custos_duracao_positiva"),
        ]


class Deslocamento(Validado):
    descricao = models.CharField(max_length=200)
    veiculo = models.ForeignKey("custos.Veiculo", on_delete=models.PROTECT)
    motorista = referencia("gestao.Colaborador", "Motorista")
    passageiros = models.ManyToManyField("gestao.Colaborador", blank=True, related_name="+")
    origem = models.CharField(max_length=250)
    destino = models.CharField(max_length=250)
    data = models.DateField(default=timezone.localdate)
    km_inicial = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    km_final = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    km_estimado = models.DecimalField(max_digits=12, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    distancia = models.DecimalField("Distância realizada (km)", max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    modalidade = models.CharField(max_length=15, choices=[("simplificada", "Custo consolidado/km"), ("detalhada", "Combustível e componentes")])
    custo_km = models.DecimalField(max_digits=16, decimal_places=6, default=0, validators=[MinValueValidator(0)])
    consumo_km_l = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True, validators=[MinValueValidator(Decimal("0.0001"))])
    preco_combustivel = models.DecimalField(max_digits=10, decimal_places=4, default=0, validators=[MinValueValidator(0)])
    tipo_combustivel = models.CharField(max_length=40, blank=True)
    depreciacao_km = models.DecimalField(max_digits=12, decimal_places=6, default=0, validators=[MinValueValidator(0)])
    manutencao_km = models.DecimalField(max_digits=12, decimal_places=6, default=0, validators=[MinValueValidator(0)])
    pneus_km = models.DecimalField(max_digits=12, decimal_places=6, default=0, validators=[MinValueValidator(0)])
    seguro_tributos_km = models.DecimalField("Seguro, IPVA e licenciamento por km", max_digits=12, decimal_places=6, default=0, validators=[MinValueValidator(0)])
    pedagio = monetario("Pedágio")
    estacionamento = monetario("Estacionamento")
    alimentacao = monetario("Alimentação")
    hospedagem = monetario("Hospedagem")
    mao_obra = monetario("Mão de obra no deslocamento",
        help_text="Não inclua horas já apontadas no cronômetro; nesse caso mantenha zero.")
    referencia_comprovantes = models.TextField("Referências dos comprovantes", blank=True)
    centro = models.ForeignKey("custos.CentroCusto", on_delete=models.PROTECT)
    aplicado_em = models.DateTimeField(null=True, editable=False)
    snapshot = models.JSONField(default=dict, blank=True, editable=False)
    rateio = models.OneToOneField("custos.Rateio", null=True, on_delete=models.PROTECT, editable=False)

    class Meta:
        verbose_name = "Deslocamento"
        verbose_name_plural = "Deslocamentos e viagens compartilhadas"

    def clean(self):
        if (self.km_inicial is None) != (self.km_final is None):
            raise ValidationError("Informe ambos os odômetros ou apenas a distância.")
        if self.km_inicial is not None:
            if self.km_final < self.km_inicial or self.distancia != self.km_final - self.km_inicial:
                raise ValidationError("Distância inconsistente com os odômetros.")
        detalhados = [self.preco_combustivel, self.depreciacao_km, self.manutencao_km, self.pneus_km, self.seguro_tributos_km]
        if self.modalidade == "simplificada" and (any(detalhados) or self.consumo_km_l):
            raise ValidationError("Custo consolidado/km não pode acumular componentes detalhados.")
        if self.modalidade == "detalhada" and (self.custo_km or not self.consumo_km_l):
            raise ValidationError("Modo detalhado exige consumo e custo consolidado/km zero.")
        if self.pk and type(self).objects.filter(pk=self.pk, aplicado_em__isnull=False).exists():
            raise ValidationError("Viagem apropriada é imutável. Estorne o rateio para corrigir.")

    def __str__(self):
        return self.descricao


class DestinoDeslocamento(Validado):
    deslocamento = models.ForeignKey(Deslocamento, on_delete=models.PROTECT, related_name="destinos")
    operacao = models.ForeignKey("custos.OperacaoEconomica", on_delete=models.PROTECT)
    ordem_servico = referencia("calibracao.OrdemServico", "OS")
    visita = referencia("planejamento.PlanejamentoServico", "Visita")
    peso = models.DecimalField(max_digits=14, decimal_places=4, default=1, validators=[MinValueValidator(Decimal("0.0001"))])

    def clean(self):
        if self.deslocamento_id and self.deslocamento.aplicado_em:
            raise ValidationError("Viagem já apropriada.")

    def save(self, *args, **kwargs):
        with transaction.atomic():
            self.deslocamento = Deslocamento.objects.select_for_update().get(pk=self.deslocamento_id)
            return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        with transaction.atomic():
            self.deslocamento = Deslocamento.objects.select_for_update().get(pk=self.deslocamento_id)
            self.clean()
            return super().delete(*args, **kwargs)


class ConsumoMaterial(Validado):
    operacao = models.ForeignKey("custos.OperacaoEconomica", on_delete=models.PROTECT)
    evento_economico = models.ForeignKey(EventoEconomico, on_delete=models.PROTECT)
    produto = models.ForeignKey("comercial.ProdutoServico", on_delete=models.PROTECT)
    ordem_servico = referencia("calibracao.OrdemServico", "OS")
    equipamento = referencia("calibracao.Instrumento", "Equipamento")
    fornecedor = referencia("clientes.Cliente", "Fornecedor")
    lote = models.CharField(max_length=80, blank=True)
    data_aquisicao = models.DateField(null=True, blank=True)
    data = models.DateField(default=timezone.localdate)
    unidade = models.CharField(max_length=20)
    quantidade = models.DecimalField(max_digits=12, decimal_places=4, validators=[MinValueValidator(Decimal("0.0001"))])
    custo_unitario = models.DecimalField(max_digits=16, decimal_places=6, validators=[MinValueValidator(0)])
    criterio = models.CharField(max_length=15, choices=[("especifico", "Aquisição específica"), ("autorizado", "Custo informado autorizado")])
    finalidade = models.CharField(max_length=15, choices=[("consumo", "Consumo"), ("perda", "Perda/desperdício"),
        ("garantia", "Garantia"), ("cliente", "Material fornecido pelo cliente")], default="consumo")
    justificativa = models.TextField("Evidência do custo / autorização")
    lancamento = models.OneToOneField("custos.Lancamento", on_delete=models.PROTECT, null=True, editable=False)

    class Meta:
        verbose_name = "Consumo de material"
        verbose_name_plural = "Materiais, peças, consumo e perdas"

    def clean(self):
        if self.evento_economico_id and self.evento_economico.metodo != "consumo":
            raise ValidationError("Origem deve usar apropriação por consumo.")
        if self.finalidade == "cliente" and self.custo_unitario:
            raise ValidationError("Material do cliente não gera custo de aquisição para a empresa.")
        if self.pk and type(self).objects.filter(pk=self.pk, lancamento__isnull=False).exists():
            raise ValidationError("Consumo apropriado é imutável; use estorno do lançamento.")


class FechamentoEconomico(Validado):
    operacao = models.ForeignKey("custos.OperacaoEconomica", on_delete=models.PROTECT, related_name="fechamentos")
    criado_em = models.DateTimeField(auto_now_add=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    justificativa = models.TextField()
    snapshot = models.JSONField()
    pendencias = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = "Fechamento econômico"
        verbose_name_plural = "Fechamentos econômicos preservados"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Fechamento histórico é imutável.")
        return super().save(*args, **kwargs)


class VinculoOrdemServico(Validado):
    operacao = models.ForeignKey("custos.OperacaoEconomica", on_delete=models.PROTECT, related_name="ordens_vinculadas")
    ordem_servico = models.OneToOneField("calibracao.OrdemServico", on_delete=models.PROTECT)

    class Meta:
        verbose_name = "Vínculo de ordem de serviço"
        verbose_name_plural = "Ordens de serviço da operação"

    def clean(self):
        if self.operacao_id and self.ordem_servico_id:
            if self.operacao.cliente_id != self.ordem_servico.cliente_id:
                raise ValidationError("OS de outro cliente.")
            if self.ordem_servico.proposta_id and self.ordem_servico.proposta_id != self.operacao.proposta_id:
                raise ValidationError("OS de outra proposta.")

