"""Admin experimental de rascunhos. Habilitar somente em ambiente isolado."""
from decimal import Decimal, InvalidOperation
from io import BytesIO
from django.contrib import admin, messages
from django import forms
from django.core.exceptions import ValidationError, PermissionDenied
from django.shortcuts import get_object_or_404, render, redirect
from django.http import FileResponse, Http404
from django.urls import path, reverse
from django.forms.models import BaseInlineFormSet
from django.utils.html import format_html, format_html_join
from .trena_models import CalibracaoTrena, TrenaPonto, TrenaLeitura, TrenaPadrao, TrenaIncertezaFonte, TrenaCorrelacao, TrenaConfiguracaoPadrao
from .models import _formatar_decimal_por_resolucao, OrdemServico, Instrumento, ResponsavelCertificado
from .services.trena_rascunho import adicionar_pontos_sugeridos, calcular_ponto_indicacao
from .services.trena_padroes import registrar_padrao, sincronizar_fonte_padrao, selecionar_incerteza_padrao, revisar_rastreabilidade
from .services.trena_pendencias import pendencias_rascunho
from .services.trena_calculation import calcular_orcamento_ponto, graus_liberdade_welch_satterthwaite
from .services.trena_fluxo import solicitar_revisao, rejeitar, assinar_a1, publicar_assinado
from .company import EMPRESA_CERTIFICADO
from .services.trena_emissao import (aprovar_oficial, preparar_emissao_oficial, pendencias_emissao,
    pdf_oficial_integro, resumo_pontos_aprovacao, pendencias_agrupadas,
    analise_tecnica_automatica, justificativa_incerteza_automatica, criar_revisao)
from .services.trena_pdf import gerar_pdf_oficial, gerar_pdf_html
from .services.trena_configuracao import aprovar_configuracao, criar_nova_versao, vincular_configuracao


def _oficial_aprovado(obj):
    if isinstance(obj, TrenaPonto):
        obj = obj.calibracao
    return bool(obj and obj.status == CalibracaoTrena.Status.APROVADA and (obj.modelo_calculo_snapshot or {}).get("emissao") == "oficial")


class InlineEmissaoProtegida:
    def has_add_permission(self, request, obj=None):
        return not _oficial_aprovado(obj) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return not _oficial_aprovado(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not _oficial_aprovado(obj) and super().has_delete_permission(request, obj)


def _formatar_resultado_trena(valor, resolucao):
    """Formata somente a apresentação, respeitando a resolução do instrumento."""
    if valor in (None, ""):
        return "-"
    try:
        decimal_value = valor if isinstance(valor, Decimal) else Decimal(str(valor))
        if decimal_value == 0:
            decimal_value = abs(decimal_value)
    except (InvalidOperation, TypeError, ValueError):
        return str(valor)
    texto = _formatar_decimal_por_resolucao(decimal_value, resolucao, default=3)
    if texto.startswith("-"):
        try:
            if Decimal(texto.replace(",", ".")) == 0:
                return texto[1:]
        except (InvalidOperation, TypeError, ValueError):
            pass
    return texto


def _formatar_numero_trena(valor, casas=3):
    """Formata parâmetros estatísticos sem confundi-los com a resolução do instrumento."""
    if valor in (None, ""):
        return "—"
    try:
        decimal_value = valor if isinstance(valor, Decimal) else Decimal(str(valor))
        return f"{decimal_value:.{casas}f}".replace(".", ",")
    except (InvalidOperation, TypeError, ValueError):
        return str(valor)


def _casas_decimais_origem(valor, padrao=3):
    """Obtém a precisão declarada no valor de origem, sem alterar o cálculo."""
    if valor in (None, ""):
        return padrao
    try:
        decimal_value = valor if isinstance(valor, Decimal) else Decimal(str(valor))
        return max(0, min(12, -decimal_value.as_tuple().exponent))
    except (InvalidOperation, TypeError, ValueError):
        return padrao


def _texto_quantidade_leituras(resultados):
    """Descreve a série realmente registrada, sem assumir três leituras."""
    quantidades = [len(item.get("leituras_formatadas") or []) for item in resultados]
    quantidades = [quantidade for quantidade in quantidades if quantidade]
    if not quantidades:
        return "A série de leituras não foi registrada."
    if len(set(quantidades)) == 1:
        quantidade = quantidades[0]
        substantivo = "leitura" if quantidade == 1 else "leituras"
        return f"A calibração foi realizada mediante {quantidade} {substantivo} em cada ponto de calibração, conforme os dados registrados."
    return "A calibração foi realizada com quantidade variável de leituras por ponto, conforme os dados registrados."


def _texto_incerteza(resultados):
    """Gera uma declaração somente com parâmetros efetivamente calculados."""
    orcamentos = [item.get("orcamento") for item in resultados if item.get("orcamento")]
    if not orcamentos:
        return "A incerteza expandida não foi calculada: orçamento de incerteza incompleto ou pendente de validação técnica."
    fatores = {str(item.get("fator")) for item in orcamentos if item.get("fator") is not None}
    veffs = {str(item.get("veff")) for item in orcamentos if item.get("veff") is not None}
    partes = ["A incerteza expandida foi calculada a partir da incerteza padrão combinada e do fator de abrangência registrado para cada ponto."]
    if len(fatores) == 1:
        partes.append(f"Fator(es) k registrado(s): {next(iter(fatores))}.")
    else:
        partes.append("Os fatores k podem variar entre os pontos e estão apresentados na tabela.")
    if len(veffs) == 1 and veffs:
        partes.append(f"Graus de liberdade efetivos: {next(iter(veffs))}.")
    else:
        partes.append("Os graus de liberdade efetivos, quando calculados, estão apresentados por ponto.")
    return " ".join(partes)


def _veff_preliminar(ponto):
    """Retorna Veff somente quando o orçamento permite uma indicação rastreável."""
    if ponto.graus_liberdade_efetivos not in (None, ""):
        return ponto.graus_liberdade_efetivos
    fontes = list(ponto.fontes_incerteza.order_by("pk"))
    if not fontes:
        return None
    if all(f.graus_liberdade in (None, "") for f in fontes):
        return "∞"
    if any(c.coeficiente not in (None, 0, Decimal("0")) for c in ponto.correlacoes.all()):
        return None
    try:
        return graus_liberdade_welch_satterthwaite(
            [f.contribuicao for f in fontes],
            [f.graus_liberdade for f in fontes],
        )
    except (ValidationError, ValueError, InvalidOperation, TypeError):
        return None


class PontosFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        inicio, fim = self.instance.faixa_inicial, self.instance.faixa_final
        if inicio is None or fim is None:
            return
        vistos = set()
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            valor = form.cleaned_data.get("nominal")
            if valor is None:
                continue
            if not inicio <= valor <= fim:
                form.add_error("nominal", "Ponto fora da faixa calibrada.")
            if valor in vistos:
                form.add_error("nominal", "Ponto nominal duplicado.")
            vistos.add(valor)

    def save(self, commit=True):
        objetos = super().save(commit=commit)
        if not commit:
            return objetos
        for form in self.forms:
            ponto = form.instance
            if not ponto.pk or not form.cleaned_data:
                continue
            leituras = [form.cleaned_data.get(nome) for nome in ("leitura_1", "leitura_2", "leitura_3")]
            # Compatibilidade com formulários antigos que ainda enviam o campo único.
            if not any(valor not in (None, "") for valor in leituras):
                texto = (form.cleaned_data.get("leituras_medidas") or "").strip()
                leituras = _parse_leituras_texto(texto)
            else:
                leituras = [valor for valor in leituras if valor not in (None, "")]
            # Campo vazio não remove leituras já registradas; isso evita perda
            # acidental ao salvar somente a identificação do ponto.
            if not leituras:
                selecao = selecionar_incerteza_padrao(ponto)
                if selecao:
                    ponto.incerteza_padrao_expandida = selecao["incerteza"]
                    ponto.fator_k_padrao = selecao["fator_k"]
                    ponto.criterio_incerteza_padrao = selecao["criterio"]
                    ponto.save(update_fields=("incerteza_padrao_expandida", "fator_k_padrao", "criterio_incerteza_padrao"))
                sincronizar_fonte_padrao(ponto)
                continue
            existentes = list(ponto.leituras.order_by("ordem"))
            for ordem, valor in enumerate(leituras, start=1):
                if ordem <= len(existentes):
                    leitura = existentes[ordem - 1]
                    if leitura.valor != valor:
                        leitura.valor = valor
                        leitura.save(update_fields=("valor",))
                else:
                    TrenaLeitura.objects.create(ponto=ponto, ordem=ordem, valor=valor)
            selecao = selecionar_incerteza_padrao(ponto)
            if selecao:
                ponto.incerteza_padrao_expandida = selecao["incerteza"]
                ponto.fator_k_padrao = selecao["fator_k"]
                ponto.criterio_incerteza_padrao = selecao["criterio"]
                ponto.save(update_fields=("incerteza_padrao_expandida", "fator_k_padrao", "criterio_incerteza_padrao"))
            sincronizar_fonte_padrao(ponto)
        return objetos


def _parse_leituras_texto(texto):
    """Converte o formato legado (valores separados por espaço/;)."""
    valores = []
    for item in (texto or "").replace(",", ".").replace(";", " ").split():
        try:
            valor = Decimal(item)
        except (InvalidOperation, ValueError):
            continue
        if valor.is_finite():
            valores.append(valor)
    return valores


class PontoInlineForm(forms.ModelForm):
    leitura_1 = forms.CharField(label="Leitura 1", required=False, widget=forms.TextInput(attrs={"size": 10, "placeholder": "0,000"}))
    leitura_2 = forms.CharField(label="Leitura 2", required=False, widget=forms.TextInput(attrs={"size": 10, "placeholder": "0,000"}))
    leitura_3 = forms.CharField(label="Leitura 3", required=False, widget=forms.TextInput(attrs={"size": 10, "placeholder": "0,000"}))
    correcao_padrao = forms.CharField(label="Correção do padrão", required=False, widget=forms.TextInput(attrs={"size": 10, "placeholder": "0,000"}))
    incerteza_padrao_expandida = forms.CharField(label="U expandida do padrão", required=False, widget=forms.TextInput(attrs={"size": 10, "placeholder": "0,000"}))
    fator_k_padrao = forms.CharField(label="k do padrão", required=False, widget=forms.TextInput(attrs={"size": 8, "placeholder": "2,000"}))
    leituras_medidas = forms.CharField(
        label="Leituras repetidas (legado)",
        required=False,
        widget=forms.HiddenInput(),
    )

    class Meta:
        model = TrenaPonto
        fields = ("ordem", "nominal", "referencia", "correcao_padrao", "incerteza_padrao_expandida", "fator_k_padrao", "fator_abrangencia", "observacoes")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            valores = list(self.instance.leituras.order_by("ordem").values_list("valor", flat=True))
            for indice, valor in enumerate(valores[:3], start=1):
                self.initial[f"leitura_{indice}"] = format(valor, "f").replace(".", ",")
            self.initial["leituras_medidas"] = " ".join(str(valor) for valor in valores)

    def _clean_leitura(self, nome):
        texto = (self.cleaned_data.get(nome) or "").strip()
        if not texto:
            return ""
        try:
            valor = Decimal(texto.replace(",", "."))
        except (InvalidOperation, ValueError):
            raise forms.ValidationError("Informe um número válido, por exemplo: 0,050.")
        if not valor.is_finite():
            raise forms.ValidationError("A leitura deve ser um número finito.")
        return valor

    def clean_leitura_1(self):
        return self._clean_leitura("leitura_1")

    def _clean_decimal_optional(self, nome, label):
        texto = (self.cleaned_data.get(nome) or "").strip()
        if not texto:
            return None
        try:
            valor = Decimal(texto.replace(",", "."))
        except (InvalidOperation, ValueError):
            raise forms.ValidationError(f"{label}: informe um número válido.")
        if not valor.is_finite():
            raise forms.ValidationError(f"{label}: informe um número finito.")
        return valor

    def clean_correcao_padrao(self):
        return self._clean_decimal_optional("correcao_padrao", "Correção do padrão")

    def clean_incerteza_padrao_expandida(self):
        return self._clean_decimal_optional("incerteza_padrao_expandida", "U expandida do padrão")

    def clean_fator_k_padrao(self):
        valor = self._clean_decimal_optional("fator_k_padrao", "k do padrão")
        if valor is not None and valor <= 0:
            raise forms.ValidationError("k do padrão deve ser positivo.")
        return valor

    def clean_leitura_2(self):
        return self._clean_leitura("leitura_2")

    def clean_leitura_3(self):
        return self._clean_leitura("leitura_3")

    def clean_leituras_medidas(self):
        texto = (self.cleaned_data.get("leituras_medidas") or "").strip()
        if not texto:
            return ""
        for item in texto.replace(",", ".").replace(";", " ").split():
            try:
                valor = Decimal(item)
            except (InvalidOperation, ValueError):
                raise forms.ValidationError("Use somente números separados por espaço, vírgula ou ponto e vírgula.")
            if not valor.is_finite():
                raise forms.ValidationError("As leituras devem ser números finitos.")
        return texto


class PontoInline(InlineEmissaoProtegida, admin.TabularInline):
    model = TrenaPonto
    form = PontoInlineForm
    formset = PontosFormSet
    extra = 1
    can_delete = False
    readonly_fields = ("referencia_corrigida_calculada", "media_calculada", "erro_calculado", "correcao_calculada")
    fields = ("ordem", "nominal", "referencia", "correcao_padrao", "incerteza_padrao_expandida", "fator_k_padrao", "fator_abrangencia", "leitura_1", "leitura_2", "leitura_3", "leituras_medidas", "referencia_corrigida_calculada", "media_calculada", "erro_calculado", "correcao_calculada", "observacoes")

    def _valor_calculado(self, obj, chave):
        if not obj or not obj.pk:
            return "—"
        try:
            resultado = calcular_ponto_indicacao(obj)
        except ValidationError as exc:
            return "; ".join(exc.messages)
        if not resultado:
            return "—"
        calibracao = obj.calibracao
        formatar = lambda valor: _formatar_resultado_trena(valor, calibracao.resolucao)
        return format_html('<span class="trena-calculo-readonly">{}</span>', formatar(resultado[chave]))

    @admin.display(description="Média calculada")
    def media_calculada(self, obj):
        return self._valor_calculado(obj, "media")

    @admin.display(description="Referência corrigida")
    def referencia_corrigida_calculada(self, obj):
        return self._valor_calculado(obj, "referencia_corrigida")

    @admin.display(description="Erro calculado")
    def erro_calculado(self, obj):
        return self._valor_calculado(obj, "erro")

    @admin.display(description="Correção calculada")
    def correcao_calculada(self, obj):
        return self._valor_calculado(obj, "correcao")


class LeituraInline(InlineEmissaoProtegida, admin.TabularInline):
    model = TrenaLeitura
    extra = 1
    can_delete = False
    fields = ("ordem", "valor")


class FonteIncertezaForm(forms.ModelForm):
    class Meta:
        model = TrenaIncertezaFonte
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status_validacao"].required = False

    def clean_status_validacao(self):
        return self.cleaned_data.get("status_validacao") or "pendente"


class FonteIncertezaInline(InlineEmissaoProtegida, admin.StackedInline):
    model = TrenaIncertezaFonte
    form = FonteIncertezaForm
    extra = 0
    can_delete = False
    fields = ("fonte", "tipo", "unidade_entrada", "distribuicao", "valor_entrada", "divisor", "sensibilidade", "graus_liberdade", "justificativa", "fonte_documental", "aplicabilidade", "status_validacao")


class CorrelacaoInline(InlineEmissaoProtegida, admin.TabularInline):
    model = TrenaCorrelacao
    extra = 0
    can_delete = False
    fields = ("fonte_a", "fonte_b", "coeficiente", "justificativa")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        ponto_id = request.resolver_match.kwargs.get("object_id") if request.resolver_match else None
        if db_field.name in ("fonte_a", "fonte_b"):
            kwargs["queryset"] = TrenaIncertezaFonte.objects.filter(ponto_id=ponto_id) if ponto_id and ponto_id.isdigit() else TrenaIncertezaFonte.objects.none()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class TrenaRascunhoForm(forms.ModelForm):
    ordem_servico_selecionada = forms.ModelChoiceField(
        label="Ordem de serviço",
        queryset=OrdemServico.objects.none(),
        required=False,
        help_text="Selecione uma OS do cliente. O número será gravado no certificado e usado para localizar o responsável da proposta.",
    )
    etiqueta_qr_selecionada = forms.ModelChoiceField(
        label="Etiqueta física QR",
        queryset=None,
        required=False,
        help_text="Opcional. A etiqueta fica reservada para a calibração; a vinculação pública ocorre somente após publicação.",
    )
    temperatura_inicial = forms.DecimalField(label="Temperatura inicial (°C)", max_digits=7, decimal_places=2, required=False)
    temperatura_final = forms.DecimalField(label="Temperatura final (°C)", max_digits=7, decimal_places=2, required=False)
    temperatura_referencia = forms.DecimalField(label="Temperatura de referência (°C)", max_digits=7, decimal_places=2, required=False)
    temperatura_instrumento = forms.DecimalField(label="Temperatura do instrumento (°C)", max_digits=7, decimal_places=2, required=False)
    temperatura_padrao = forms.DecimalField(label="Temperatura do padrão (°C)", max_digits=7, decimal_places=2, required=False)
    umidade_inicial = forms.DecimalField(label="Umidade relativa inicial (%)", max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False)
    umidade_final = forms.DecimalField(label="Umidade relativa final (%)", max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False)
    forca_tracao = forms.DecimalField(label="Força de tração aplicada (N)", max_digits=12, decimal_places=3, min_value=0, required=False)
    apoio_fita = forms.CharField(label="Condições de apoio da fita", required=False, widget=forms.Textarea(attrs={"rows": 2}))
    alinhamento = forms.CharField(label="Condições de alinhamento", required=False, widget=forms.Textarea(attrs={"rows": 2}))
    iluminacao_alvo = forms.CharField(label="Iluminação e condições do alvo", required=False, widget=forms.Textarea(attrs={"rows": 2}))
    ajuste_previo = forms.ChoiceField(
        label="Ajuste prévio realizado",
        choices=(("", "Não informado"), ("sim", "Sim"), ("nao", "Não")),
        required=False,
        help_text="Registre a condição real antes da calibração; não marque automaticamente.",
    )
    ajuste_descricao = forms.CharField(label="Descrição do ajuste prévio", required=False, widget=forms.Textarea(attrs={"rows": 2}))
    resultado_ajuste_antes = forms.CharField(label="Resultado antes do ajuste", required=False)
    resultado_ajuste_depois = forms.CharField(label="Resultado depois do ajuste", required=False)

    AMBIENTAIS = ("temperatura_inicial", "temperatura_final", "temperatura_referencia", "temperatura_instrumento", "temperatura_padrao", "umidade_inicial", "umidade_final", "forca_tracao", "apoio_fita", "alinhamento", "iluminacao_alvo")
    AJUSTE = ("ajuste_previo", "ajuste_descricao", "resultado_ajuste_antes", "resultado_ajuste_depois")

    OPCOES_INSPECAO = (("", "Não avaliado"), ("adequado", "Adequado"), ("inadequado", "Inadequado"), ("nao_aplicavel", "Não aplicável"))
    ITENS_INSPECAO = {
        "inspecao_fita": "Integridade da fita",
        "inspecao_escala": "Legibilidade da escala",
        "inspecao_corrosao": "Condição quanto à corrosão",
        "inspecao_deformacoes": "Condição quanto a deformações",
        "inspecao_gancho": "Condições do gancho",
        "inspecao_trava": "Funcionamento da trava",
        "inspecao_recolhimento": "Funcionamento do recolhimento",
        "inspecao_display": "Condições do display",
        "inspecao_bateria": "Condições da bateria",
        "inspecao_emissor_receptor": "Integridade do emissor e receptor",
        "inspecao_funcionamento": "Funcionamento geral",
    }
    for _nome, _rotulo in ITENS_INSPECAO.items():
        locals()[_nome] = forms.ChoiceField(label=_rotulo, choices=OPCOES_INSPECAO, required=False)
    del _nome, _rotulo

    class Meta:
        model = CalibracaoTrena
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        ordens = OrdemServico.objects.exclude(status="cancelada").select_related("cliente", "proposta").order_by("-data_abertura", "-numero")
        instrumento_id = (self.data.get("instrumento") if self.is_bound else None) or getattr(self.instance, "instrumento_id", None)
        cliente_id = Instrumento.objects.filter(pk=instrumento_id).values_list("cliente_id", flat=True).first() if instrumento_id else None
        if cliente_id:
            ordens = ordens.filter(cliente_id=cliente_id)
        if self.instance and self.instance.ordem_servico:
            ordens = (ordens | OrdemServico.objects.filter(numero=self.instance.ordem_servico)).distinct()
            self.initial.setdefault("ordem_servico_selecionada", OrdemServico.objects.filter(numero=self.instance.ordem_servico).values_list("pk", flat=True).first())
        self.fields["ordem_servico_selecionada"].queryset = ordens
        # Campos de modelo tornam-se somente leitura após a aprovação oficial;
        # nesse caso o Django não os inclui no formulário editável.
        if "origem_certificado" in self.fields:
            self.fields["origem_certificado"].required = False
            self.initial.setdefault("origem_certificado", self.instance.origem_certificado or "emitido_ds")
        if "casas_decimais_padrao" in self.fields:
            self.fields["casas_decimais_padrao"].required = False
            self.initial.setdefault("casas_decimais_padrao", self.instance.casas_decimais_padrao or 3)
        if "regra_decisao" in self.fields:
            self.fields["regra_decisao"].required = False
            self.initial.setdefault("regra_decisao", self.instance.regra_decisao or "sem_avaliacao")
        from certificados.models import EtiquetaCalibracaoQR
        disponiveis = EtiquetaCalibracaoQR.objects.filter(status=EtiquetaCalibracaoQR.Status.DISPONIVEL).order_by("codigo")
        if self.instance and self.instance.etiqueta_qr_id:
            disponiveis = (EtiquetaCalibracaoQR.objects.filter(pk=self.instance.etiqueta_qr_id) | disponiveis).distinct()
            self.initial.setdefault("etiqueta_qr_selecionada", self.instance.etiqueta_qr_id)
        self.fields["etiqueta_qr_selecionada"].queryset = disponiveis
        dados = self.instance.condicoes_ambientais if isinstance(self.instance.condicoes_ambientais, dict) else {}
        for nome in self.AMBIENTAIS:
            if nome in dados:
                self.initial.setdefault(nome, dados[nome])
        inspecao = self.instance.inspecao if isinstance(self.instance.inspecao, dict) else {}
        for nome in self.ITENS_INSPECAO:
            if nome in inspecao:
                self.initial.setdefault(nome, inspecao[nome])
        for nome in self.AJUSTE:
            if nome in inspecao:
                self.initial.setdefault(nome, inspecao[nome])
        if (not self.is_bound and self.instance and self.instance.procedimento_id
                and getattr(self.instance.procedimento, "codigo", "") == "MDS-0013"):
            self.initial["metodo_descricao"] = CalibracaoTrena.DESCRICAO_METODO_MDS_0013

    def save(self, commit=True):
        instance = super().save(commit=False)
        ordem = self.cleaned_data.get("ordem_servico_selecionada")
        if ordem:
            instance.ordem_servico = ordem.numero
        instance.origem_certificado = self.cleaned_data.get("origem_certificado") or "emitido_ds"
        instance.etiqueta_qr = self.cleaned_data.get("etiqueta_qr_selecionada")
        dados = dict(instance.condicoes_ambientais) if isinstance(instance.condicoes_ambientais, dict) else {}
        for nome in self.AMBIENTAIS:
            valor = self.cleaned_data.get(nome)
            if valor is None or valor == "":
                dados.pop(nome, None)
            else:
                dados[nome] = str(valor)
        instance.condicoes_ambientais = dados
        inspecao = dict(instance.inspecao) if isinstance(instance.inspecao, dict) else {}
        for nome in self.ITENS_INSPECAO:
            if nome not in self.data:
                continue
            valor = self.cleaned_data.get(nome)
            if valor:
                inspecao[nome] = valor
            else:
                inspecao.pop(nome, None)
        for nome in self.AJUSTE:
            if nome not in self.data:
                continue
            valor = self.cleaned_data.get(nome)
            if valor not in (None, ""):
                inspecao[nome] = str(valor)
            else:
                inspecao.pop(nome, None)
        instance.inspecao = inspecao
        if commit:
            instance.save()
            self.save_m2m()
        return instance

    def clean(self):
        dados = super().clean()
        procedimento = dados.get("procedimento")
        if procedimento and getattr(procedimento, "codigo", "") == "MDS-0013":
            dados["metodo_descricao"] = CalibracaoTrena.DESCRICAO_METODO_MDS_0013
        etiqueta = dados.get("etiqueta_qr_selecionada")
        if self.instance and self.instance.pk and self.instance.etiqueta_qr_id and etiqueta and etiqueta.pk != self.instance.etiqueta_qr_id:
            raise ValidationError("A etiqueta reservada não pode ser alterada nesta calibração.")
        if self.instance and self.instance.pk and self.instance.status in {
            CalibracaoTrena.Status.EM_REVISAO,
            CalibracaoTrena.Status.APROVADA,
        }:
            alterados = []
            for nome in ("instrumento", "data_calibracao", "tipo", "tipo_descricao", "unidade", "capacidade", "faixa_inicial", "faixa_final", "resolucao", "casas_decimais_padrao", "procedimento", "metodo_descricao", "modelo_calculo"):
                if nome in self.changed_data:
                    alterados.append(self.fields[nome].label)
            if alterados:
                raise ValidationError("Calibração em fluxo controlado; não altere dados técnicos após envio para revisão. Rejeite e crie nova revisão. " + ", ".join(alterados))
        return dados


class TrenaRejeicaoForm(forms.Form):
    justificativa = forms.CharField(label="Justificativa da rejeição", widget=forms.Textarea(attrs={"rows": 5}), min_length=5)


class TrenaAssinaturaForm(forms.Form):
    certificado_a1 = forms.FileField(label="Certificado A1 (.pfx ou .p12)")
    senha = forms.CharField(label="Senha do certificado A1", widget=forms.PasswordInput(render_value=False))

    def clean_certificado_a1(self):
        arquivo = self.cleaned_data["certificado_a1"]
        if not arquivo.name.lower().endswith((".pfx", ".p12")):
            raise forms.ValidationError("Envie um certificado A1 no formato .pfx ou .p12.")
        if arquivo.size > 10 * 1024 * 1024:
            raise forms.ValidationError("O certificado A1 deve ter no máximo 10 MB.")
        return arquivo


class TrenaRastreabilidadeForm(forms.Form):
    padrao_utilizado = forms.ModelChoiceField(queryset=TrenaPadrao.objects.none(), label="Padrão a revisar")
    justificativa = forms.CharField(label="Justificativa técnica e evidências", widget=forms.Textarea(attrs={"rows": 4}),
        help_text="Identifique o certificado conferido e justifique a rastreabilidade e a adequação da faixa, incerteza e função do padrão nesta calibração.")
    confirmado = forms.BooleanField(label="Conferi o certificado original, a rastreabilidade, a validade na data de uso e a adequação metrológica do padrão à sua função.")

    def __init__(self, *args, calibracao, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields["padrao_utilizado"]
        campo.queryset = calibracao.padroes_utilizados.select_related("padrao").order_by("pk")
        campo.label_from_instance = lambda uso: f"{uso.padrao.codigo} — {uso.funcao}"


class TrenaPadraoInline(InlineEmissaoProtegida, admin.TabularInline):
    model = TrenaPadrao
    extra = 1
    can_delete = False
    fields = ("padrao", "funcao", "identificacao_historica_formatada")
    readonly_fields = ("identificacao_historica_formatada",)
    autocomplete_fields = ("padrao",)

    HISTORICO_LABELS = {
        "codigo": "Código",
        "descricao": "Descrição",
        "unidade": "Unidade",
        "resolucao": "Resolução",
        "incerteza": "Incerteza",
        "fator_k": "Fator k",
        "vencimento": "Validade",
        "data_calibracao": "Data da calibração",
        "graus_liberdade": "Graus de liberdade",
        "validacao_tecnica": "Validação técnica",
        "numero_certificado": "Nº do certificado",
        "laboratorio_emitente": "Laboratório emitente",
        "certificado_arquivo": "Arquivo do certificado",
        "revisado_por_id": "ID do revisor",
        "revisado_por": "Revisado por",
        "revisado_em": "Data da revisão",
        "justificativa_revisao": "Justificativa da revisão",
    }

    @admin.display(description="Identificação histórica")
    def identificacao_historica_formatada(self, obj):
        historico = obj.identificacao_historica if obj and isinstance(obj.identificacao_historica, dict) else {}
        if not historico:
            return format_html('<span class="trena-historico-vazio">{}</span>', "Não informado")
        itens = []
        for chave, valor in historico.items():
            rotulo = self.HISTORICO_LABELS.get(chave, chave.replace("_", " ").capitalize())
            exibicao = "Não informado" if valor in (None, "") else str(valor)
            itens.append((rotulo, exibicao))
        conteudo = format_html_join(
            "",
            '<div class="trena-historico-item"><span class="trena-historico-label">{}</span><span class="trena-historico-value">{}</span></div>',
            itens,
        )
        return format_html('<div class="trena-historico-card">{}</div>', conteudo)


class TrenaAprovacaoOficialForm(forms.Form):
    justificativa = forms.CharField(label="Análise técnica do método, pontos e resultados", widget=forms.Textarea(attrs={"rows": 4}), min_length=10,
        help_text="Documente a adequação do método executado, modelo e sinal do erro, pontos, rastreabilidade e desvios autorizados, quando existentes.")
    probabilidade = forms.CharField(label="Probabilidade de abrangência", max_length=80, help_text="Informe a probabilidade justificada no orçamento (por exemplo, aproximadamente 95%). Este campo é a probabilidade, não o fator k; registre k separadamente na justificativa do orçamento.")
    justificativa_incerteza = forms.CharField(label="Base do orçamento e do fator k", widget=forms.Textarea(attrs={"rows": 4}), min_length=10,
        help_text="Justifique distribuição, graus de liberdade, fator k e tratamento de resolução, repetitividade, padrão, temperatura, tração, alinhamento e demais influências aplicáveis. Este texto integra o certificado.")
    confirmado = forms.BooleanField(label="Revisei os registros e aprovo tecnicamente o método, resultados, orçamento completo e regra de decisão aplicável para emissão oficial.")


class TrenaNovaRevisaoForm(forms.Form):
    motivo = forms.CharField(label="Motivo da nova revisão", widget=forms.Textarea(attrs={"rows": 5}), min_length=10,
        help_text="Descreva a alteração e o impacto no certificado. O certificado aprovado anterior permanecerá imutável.")


class TrenaAdmin(admin.ModelAdmin):
    form = TrenaRascunhoForm
    change_form_template = "admin/calibracao/calibracaotrena/change_form.html"

    class Media:
        js = ("js/trena_admin_experimental.js", "js/calibracao_trena.js")
        css = {"all": ("css/trena_admin.css",)}
    list_display = ("instrumento", "data_calibracao", "tipo", "capacidade", "unidade", "status", "certificado_numero", "imprimir_certificado")
    list_filter = ("status", "tipo", "unidade")
    autocomplete_fields = ("instrumento", "procedimento", "responsavel_tecnico_ref", "tecnico_executante_ref")
    readonly_fields = ("pendencias", "status", "revisor", "revisado_em", "aprovado_por", "aprovado_em", "motivo_rejeicao", "certificado_numero", "certificado_pdf", "data_emissao", "validacao_metrologica_aprovada", "modelo_calculo_versao", "modelo_calculo_snapshot", "configuracao_padrao", "revisao_de", "criado_por", "criado_em", "atualizado_em")
    inlines = (TrenaPadraoInline, PontoInline)
    actions = ("gerar_pontos_sugeridos", "enviar_para_revisao", "abrir_emissao_oficial")
    fieldsets = (
        ("Identificação", {"classes": ("trena-section", "trena-identificacao"), "fields": ("certificado_numero", "revisao", "data_calibracao", "data_emissao", "ordem_servico_selecionada", "local_calibracao", "procedimento", "instrumento", "tipo", "tipo_descricao", "metodo_descricao", "modelo_calculo", "origem_certificado", "etiqueta_qr_selecionada")}),
        ("Faixa", {"classes": ("trena-section", "trena-faixa"), "fields": ("unidade", "capacidade", "faixa_inicial", "faixa_final", "resolucao", "casas_decimais_padrao")}),
        ("Condições ambientais e de medição", {"classes": ("trena-section", "trena-condicoes"), "fields": TrenaRascunhoForm.AMBIENTAIS}),
        ("Inspeção do instrumento", {"classes": ("trena-section", "trena-inspecao"), "fields": tuple(TrenaRascunhoForm.ITENS_INSPECAO)}),
        ("Verificação e ajuste prévio", {"classes": ("trena-section", "trena-ajuste"), "description": "Registre o que foi efetivamente observado antes e depois do ajuste. O sistema não preenche esta informação automaticamente.", "fields": TrenaRascunhoForm.AJUSTE}),
        ("Critério de aceitação", {"classes": ("trena-section", "trena-criterio"), "fields": ("regra_decisao", "limite_inferior", "limite_superior", "banda_guarda", "criterio_origem", "criterio_revisao", "criterio_aceite_cliente", "regra_decisao_aprovada")}),
        ("Certificado - Responsáveis e Observações", {"classes": ("trena-section", "trena-certificado"), "fields": ("responsavel_tecnico_ref", "tecnico_executante_ref", "funcao_signatario", "resultado_final_status", "resultado_final", "observacoes_certificado")}),
        ("Fluxo e registros", {"classes": ("trena-section", "trena-fluxo"), "fields": ("status", "pendencias", "configuracao_padrao", "revisao_de", "motivo_revisao", "motivo_rejeicao", "modelo_calculo_versao", "modelo_calculo_snapshot", "certificado_pdf", "validacao_metrologica_aprovada", "revisor", "revisado_em", "aprovado_por", "aprovado_em", "observacoes", "criado_por", "criado_em", "atualizado_em")}),
    )

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        responsavel = ResponsavelCertificado.objects.filter(
            nome="Diego Henrique Alves Saldanha", ativo=True
        ).first()
        if responsavel:
            initial.setdefault("responsavel_tecnico_ref", responsavel.pk)
            initial.setdefault("tecnico_executante_ref", responsavel.pk)
            initial.setdefault("funcao_signatario", responsavel.cargo or "RESPONSÁVEL / SIGNATÁRIO AUTORIZADO")
        return initial

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name in ("responsavel_tecnico_ref", "tecnico_executante_ref"):
            kwargs["queryset"] = ResponsavelCertificado.objects.filter(ativo=True).order_by("nome")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_urls(self):
        return [
            path("<path:object_id>/emissao-oficial/", self.admin_site.admin_view(self.emissao_oficial_view), name="calibracao_calibracaotrena_emissao_oficial"),
            path("<path:object_id>/criar-revisao/", self.admin_site.admin_view(self.criar_revisao_view), name="calibracao_calibracaotrena_criar_revisao"),
            path("<path:object_id>/pdf-oficial/", self.admin_site.admin_view(self.pdf_oficial_view), name="calibracao_calibracaotrena_pdf_oficial"),
            path("<path:object_id>/revisar-padroes/", self.admin_site.admin_view(self.revisar_padroes_view), name="calibracao_calibracaotrena_revisar_padroes"),
            path("<path:object_id>/padrao/<int:uso_id>/certificado/", self.admin_site.admin_view(self.certificado_padrao_view), name="calibracao_calibracaotrena_certificado_padrao"),
            path("<path:object_id>/previa/", self.admin_site.admin_view(self.pdf_oficial_view), name="calibracao_calibracaotrena_previa"),
            path("<path:object_id>/memoria/", self.admin_site.admin_view(self.previa_view), name="calibracao_calibracaotrena_memoria"),
            path("<path:object_id>/pdf-interno/", self.admin_site.admin_view(self.pdf_interno_view), name="calibracao_calibracaotrena_pdf"),
            path("<path:object_id>/rejeitar/", self.admin_site.admin_view(self.rejeitar_view), name="calibracao_calibracaotrena_rejeitar"),
            path("<path:object_id>/assinar/", self.admin_site.admin_view(self.assinar_view), name="calibracao_calibracaotrena_assinar"),
            path("<path:object_id>/publicar/", self.admin_site.admin_view(self.publicar_view), name="calibracao_calibracaotrena_publicar"),
        ] + super().get_urls()

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        obj = self.get_object(request, object_id) if object_id else None
        if _oficial_aprovado(obj):
            if request.method == "POST":
                raise PermissionDenied("O conteúdo aprovado para emissão oficial está congelado.")
            extra_context = {**(extra_context or {}), "show_save": False, "show_save_and_continue": False, "show_save_and_add_another": False}
        return super().changeform_view(request, object_id, form_url, extra_context)

    def get_readonly_fields(self, request, obj=None):
        if _oficial_aprovado(obj):
            return tuple(set(self.readonly_fields) | {f.name for f in self.model._meta.fields})
        return super().get_readonly_fields(request, obj)

    def criar_revisao_view(self, request, object_id):
        obj = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_change_permission(request, obj):
            raise PermissionDenied
        if obj.status != CalibracaoTrena.Status.APROVADA:
            self.message_user(request, "A nova revisão só pode ser criada a partir de uma calibração aprovada.", level=messages.ERROR)
            return redirect("admin:calibracao_calibracaotrena_change", obj.pk)
        form = TrenaNovaRevisaoForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            try:
                nova = criar_revisao(obj, usuario=request.user, motivo=form.cleaned_data["motivo"])
            except (ValidationError, PermissionDenied) as exc:
                form.add_error(None, str(exc))
            else:
                self.message_user(request, f"Revisão {nova.revisao} criada como rascunho. O certificado anterior foi preservado.", level=messages.SUCCESS)
                return redirect("admin:calibracao_calibracaotrena_change", nova.pk)
        return render(request, "admin/calibracao/calibracaotrena/criar_revisao.html", {
            **self.admin_site.each_context(request), "opts": self.model._meta,
            "original": obj, "form": form, "title": "Criar nova revisão do certificado",
        })

    def emissao_oficial_view(self, request, object_id):
        from certificados.services import certificado_publico_da_calibracao
        from documentos.services.assinaturas import assinatura_atual_para_pdf
        obj = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        itens_aprovacao = resumo_pontos_aprovacao(obj)
        analise_auto = analise_tecnica_automatica(obj, itens_aprovacao)
        incerteza_auto = justificativa_incerteza_automatica(obj, itens_aprovacao)
        probabilidade_auto = getattr(obj.configuracao_padrao, "probabilidade_abrangencia", "") if obj.configuracao_padrao_id else ""
        form_kwargs = {"initial": {"justificativa": analise_auto, "probabilidade": probabilidade_auto, "justificativa_incerteza": incerteza_auto}}
        form = TrenaAprovacaoOficialForm(request.POST if request.method == "POST" else None, **form_kwargs)
        if request.method == "POST":
            if not self.has_change_permission(request, obj):
                raise PermissionDenied
            acao = request.POST.get("acao")
            try:
                if acao == "preparar":
                    preparar_emissao_oficial(obj, usuario=request.user, justificativa=request.POST.get("justificativa", ""))
                    self.message_user(request, "Registro reaberto para preparação oficial. Número e PDF anteriores preservados.")
                    return redirect("admin:calibracao_calibracaotrena_change", obj.pk)
                if acao == "enviar":
                    solicitar_revisao(obj, usuario=request.user)
                    return redirect("admin:calibracao_calibracaotrena_emissao_oficial", obj.pk)
                if acao == "aprovar" and form.is_valid():
                    aprovar_oficial(obj, usuario=request.user, **form.cleaned_data)
                    self.message_user(request, "Certificado oficial aprovado e PDF gerado. Confira o PDF e assine com A1 antes de publicar.", level=messages.SUCCESS)
                    return redirect("admin:calibracao_calibracaotrena_emissao_oficial", obj.pk)
            except ValidationError as exc:
                form.add_error(None, " ".join(exc.messages))
        assinatura = None
        erro_integridade = ""
        oficial = _oficial_aprovado(obj)
        if oficial:
            try:
                assinatura = assinatura_atual_para_pdf(obj, pdf_oficial_integro(obj))
            except ValidationError as exc:
                erro_integridade = " ".join(exc.messages)
        pendencias_atuais = pendencias_emissao(obj) if not oficial else []
        grupos_pendencias = pendencias_agrupadas(pendencias_atuais)
        por_ordem = {str(p.ordem): p for p in obj.pontos.order_by("ordem")}
        for grupo in grupos_pendencias:
            grupo["ponto_links"] = [
                {"numero": numero, "url": reverse("admin:calibracao_trenaponto_change", args=(por_ordem[numero].pk,))}
                for numero in grupo.get("pontos", []) if numero in por_ordem
            ]
        return render(request, "admin/calibracao/calibracaotrena/emissao_oficial.html", {
            **self.admin_site.each_context(request), "original": obj, "opts": self.model._meta,
            "title": "Emissão oficial do certificado de trena", "form": form,
            "pendencias": pendencias_atuais,
            "pendencias_grupadas": grupos_pendencias,
            "oficial": oficial,
            "assinatura": assinatura, "erro_integridade": erro_integridade,
            "certificado": certificado_publico_da_calibracao(obj),
            "pontos": obj.pontos.order_by("ordem"),
            "resumo_aprovacao": itens_aprovacao,
            "analise_automatica": analise_auto,
            "incerteza_automatica": incerteza_auto,
            "probabilidade_automatica": probabilidade_auto,
            "pode_aprovar": request.user.has_perm("calibracao.aprovar_calibracaotrena"),
            "pode_publicar": request.user.has_perm("certificados.add_certificadocalibracao"),
        })

    def pdf_oficial_view(self, request, object_id):
        from documentos.services.assinaturas import assinatura_atual_para_pdf, abrir_pdf_assinado
        from documentos.services.documentos import verificar_integridade
        obj = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        try:
            if _oficial_aprovado(obj):
                pdf = pdf_oficial_integro(obj)
                assinatura = assinatura_atual_para_pdf(obj, pdf)
                if assinatura:
                    if not verificar_integridade(assinatura.documento_assinado)[0]:
                        raise ValidationError("O PDF assinado não passou na verificação de integridade.")
                    return FileResponse(abrir_pdf_assinado(assinatura), as_attachment=request.GET.get("download") == "1", filename=f"{obj.certificado_numero} - rev{obj.revisao} - assinado.pdf")
            else:
                # A prévia oficial deve imprimir o mesmo template HTML que o
                # operador visualiza, evitando divergência entre ReportLab e
                # a apresentação aprovada. A rota continua autenticada.
                html_response = self.previa_view(request, object_id)
                pdf = gerar_pdf_html(
                    html_response.content.decode("utf-8"),
                    nome=f"trena-{obj.pk}",
                )
        except (ValidationError, ValueError, TypeError) as exc:
            self.message_user(request, "Não foi possível gerar o PDF: " + str(exc), level=messages.ERROR)
            return redirect("admin:calibracao_calibracaotrena_emissao_oficial", obj.pk)
        return FileResponse(BytesIO(pdf), as_attachment=request.GET.get("download") == "1", filename=f"{obj.certificado_numero or 'previa'}-trena.pdf")

    def certificado_padrao_view(self, request, object_id, uso_id):
        obj = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        uso = get_object_or_404(obj.padroes_utilizados.select_related("padrao"), pk=uso_id)
        nome = (uso.identificacao_historica or {}).get("certificado_arquivo")
        if not nome:
            raise Http404("Certificado histórico não informado.")
        try:
            arquivo = uso.padrao.certificado.storage.open(nome, "rb")
        except FileNotFoundError:
            raise Http404("Arquivo do certificado histórico não encontrado.")
        return FileResponse(arquivo, as_attachment=False, filename=nome.rsplit("/", 1)[-1])

    def revisar_padroes_view(self, request, object_id):
        obj = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_change_permission(request, obj):
            raise PermissionDenied
        form = TrenaRastreabilidadeForm(request.POST if request.method == "POST" else None, calibracao=obj)
        if request.method == "POST" and form.is_valid():
            try:
                revisar_rastreabilidade(obj.pk, form.cleaned_data["padrao_utilizado"].pk,
                    usuario=request.user, justificativa=form.cleaned_data["justificativa"], confirmado=form.cleaned_data["confirmado"])
            except ValidationError as exc:
                form.add_error(None, " ".join(exc.messages))
            else:
                self.message_user(request, "Revisão do padrão registrada. Confira os demais padrões antes de aprovar a calibração.", level=messages.SUCCESS)
                return redirect("admin:calibracao_calibracaotrena_revisar_padroes", obj.pk)
        return render(request, "admin/calibracao/calibracaotrena/revisar_padroes.html", {
            **self.admin_site.each_context(request), "form": form, "original": obj, "opts": self.model._meta,
            "title": "Revisar rastreabilidade dos padrões", "padroes": obj.padroes_utilizados.select_related("padrao"),
        })

    def pdf_interno_view(self, request, object_id):
        obj = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_view_or_change_permission(request, obj) or not obj.certificado_pdf:
            raise PermissionDenied
        return FileResponse(obj.certificado_pdf.open("rb"), as_attachment=True, filename=obj.certificado_pdf.name.rsplit("/", 1)[-1])

    def rejeitar_view(self, request, object_id):
        obj = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_change_permission(request, obj):
            raise PermissionDenied
        if request.method == "POST":
            form = TrenaRejeicaoForm(request.POST)
            if form.is_valid():
                try:
                    rejeitar(obj, usuario=request.user, justificativa=form.cleaned_data["justificativa"])
                except (ValidationError, PermissionDenied) as exc:
                    form.add_error("justificativa", str(exc))
                else:
                    self.message_user(request, "Calibração rejeitada e registrada no histórico.", level=messages.WARNING)
                    return redirect("admin:calibracao_calibracaotrena_change", obj.pk)
        else:
            form = TrenaRejeicaoForm()
        return render(request, "admin/calibracao/calibracaotrena/rejeitar.html", {"form": form, "original": obj, "opts": self.model._meta, "title": "Rejeitar calibração de trena"})

    def assinar_view(self, request, object_id):
        obj = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_change_permission(request, obj) or not request.user.has_perm("calibracao.change_calibracaotrena"):
            raise PermissionDenied
        form = TrenaAssinaturaForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            try:
                assinar_a1(obj, certificado_a1=form.cleaned_data["certificado_a1"].read(), senha=form.cleaned_data["senha"], usuario=request.user)
            except (ValidationError, PermissionDenied) as exc:
                form.add_error(None, " ".join(exc.messages) if hasattr(exc, "messages") else str(exc))
            else:
                self.message_user(request, "Certificado oficial assinado e integridade verificada. Confira o arquivo antes de publicar.", level=messages.SUCCESS)
                return redirect("admin:calibracao_calibracaotrena_emissao_oficial", obj.pk)
        return render(request, "admin/calibracao/calibracaotrena/assinar.html", {"form": form, "original": obj, "opts": self.model._meta, "title": "Assinar certificado de trena"})

    def publicar_view(self, request, object_id):
        obj = get_object_or_404(self.get_queryset(request), pk=object_id)
        if request.method != "POST":
            self.message_user(request, "A publicação deve ser confirmada pelo botão do certificado.", level=messages.ERROR)
            return redirect("admin:calibracao_calibracaotrena_change", obj.pk)
        try:
            certificado = publicar_assinado(obj, usuario=request.user)
        except (ValidationError, PermissionDenied) as exc:
            self.message_user(request, " ".join(exc.messages) if hasattr(exc, "messages") else str(exc), level=messages.ERROR)
        else:
            self.message_user(request, format_html('Certificado publicado. <a href="{}" target="_blank">Abrir consulta pública</a>.', reverse("certificados:consulta", args=[certificado.uuid_publico])), level=messages.SUCCESS)
        return redirect("admin:calibracao_calibracaotrena_emissao_oficial", obj.pk)

    def previa_view(self, request, object_id):
        obj = get_object_or_404(self.get_queryset(request).select_related("instrumento__cliente", "procedimento"), pk=object_id)
        if not self.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        resultados = []
        for ponto in obj.pontos.order_by("ordem"):
            try:
                resumo = calcular_ponto_indicacao(ponto)
            except ValidationError:
                resumo = None
            orcamento = None
            if ponto.fator_abrangencia is not None:
                try:
                    orcamento = calcular_orcamento_ponto(ponto, ponto.fator_abrangencia)
                except (ValidationError, ValueError):
                    pass
            resumo_formatado = None
            if resumo:
                casas_erro = obj.casas_decimais_padrao
                resumo_formatado = {
                    "media": _formatar_resultado_trena(resumo["media"], obj.resolucao),
                    "erro": _formatar_numero_trena(resumo["erro"], casas_erro),
                    "correcao": _formatar_resultado_trena(resumo["correcao"], obj.resolucao),
                }
            veff = _veff_preliminar(ponto)
            leituras_brutas = list(ponto.leituras.order_by("ordem").values_list("valor", flat=True))
            leituras_formatadas = [
                _formatar_numero_trena(valor, obj.casas_decimais_padrao)
                for valor in leituras_brutas
            ]
            resultados.append({
                "ponto": ponto,
                "resumo": resumo,
                "resumo_formatado": resumo_formatado,
                "orcamento": orcamento,
                "nominal_formatado": _formatar_resultado_trena(ponto.nominal, obj.resolucao),
                "referencia_formatada": _formatar_numero_trena(ponto.referencia, obj.casas_decimais_padrao),
                "leituras_formatadas": leituras_formatadas,
                "leituras_colunas": [
                    {"rotulo": f"{indice}ª leitura", "valor": valor}
                    for indice, valor in enumerate(leituras_formatadas, start=1)
                ],
                "incerteza_formatada": _formatar_numero_trena(
                    orcamento["expandida"],
                    2,
                ) if orcamento else "—",
                "fator_formatado": _formatar_numero_trena(
                    orcamento["fator"],
                    2,
                ) if orcamento else "—",
                "veff_formatado": _formatar_numero_trena(
                    veff,
                    _casas_decimais_origem(ponto.graus_liberdade_efetivos, 2),
                ) if isinstance(veff, (Decimal, int, float)) else (veff or "—"),
            })
        max_repeticoes = max((len(item["leituras_colunas"]) for item in resultados), default=1)
        for item in resultados:
            item["leituras_colunas"] += [
                {"rotulo": f"{indice}ª leitura", "valor": "—"}
                for indice in range(len(item["leituras_colunas"]) + 1, max_repeticoes + 1)
            ]
        cliente = obj.instrumento.cliente
        responsavel_proposta = None
        if (obj.ordem_servico or "").strip():
            ordem = (
                OrdemServico.objects
                .filter(numero=obj.ordem_servico.strip())
                .select_related("cliente", "proposta__cliente", "proposta__responsavel")
                .first()
            )
            cliente_proposta = ordem.proposta.cliente if ordem and ordem.proposta_id else None
            mesma_empresa = bool(
                cliente_proposta
                and (
                    cliente_proposta.pk == cliente.pk
                    or (
                        cliente_proposta.cnpj
                        and cliente.cnpj
                        and cliente_proposta.cnpj == cliente.cnpj
                    )
                    or (
                        (cliente_proposta.razao_social or "").strip().casefold()
                        == (cliente.razao_social or "").strip().casefold()
                    )
                )
            )
            if ordem and mesma_empresa and ordem.proposta.responsavel_id:
                responsavel_proposta = ordem.proposta.responsavel
        endereco_cliente = ", ".join(
            parte for parte in (
                getattr(cliente, "endereco", ""), getattr(cliente, "numero", ""),
                getattr(cliente, "bairro", ""), getattr(cliente, "cidade", ""),
                getattr(cliente, "uf", ""), getattr(cliente, "cep", ""),
            ) if parte
        )
        condicoes = obj.condicoes_ambientais if isinstance(obj.condicoes_ambientais, dict) else {}
        inspecao = obj.inspecao if isinstance(obj.inspecao, dict) else {}
        return render(request, "calibracao/trena_previa.html", {
            "empresa": EMPRESA_CERTIFICADO,
            "calibracao": obj,
            "resultados": resultados,
            "padroes": obj.padroes_utilizados.all(),
            "pendencias": pendencias_rascunho(obj),
            "cliente": cliente,
            "responsavel_proposta": responsavel_proposta,
            "endereco_cliente": endereco_cliente or "Não informado",
            "faixa_indicacao": f"0 a {_formatar_resultado_trena(obj.capacidade, obj.resolucao)} {obj.unidade}",
            "faixa_utilizacao": f"{_formatar_resultado_trena(obj.faixa_inicial, obj.resolucao)} a {_formatar_resultado_trena(obj.faixa_final, obj.resolucao)} {obj.unidade}",
            "valor_divisao": f"{_formatar_resultado_trena(obj.resolucao, obj.resolucao)} {obj.unidade}" if obj.resolucao is not None else "Não informado",
            "local_calibracao": obj.local_calibracao or "Não informado",
            "local_instalacao": getattr(obj.instrumento, "local_instalacao", "") or "Não informado",
            "max_repeticoes": max_repeticoes,
            "declaracao_leituras": _texto_quantidade_leituras(resultados),
            "declaracao_incerteza": _texto_incerteza(resultados),
            "condicoes": condicoes,
            "criterio_display": obj.get_regra_decisao_display(),
            "procedimento_codigo": getattr(obj.procedimento, "codigo", "") or "Não informado",
            "procedimento_revisao": getattr(obj.procedimento, "revisao", "") or "Não informada",
            "metodo_descricao_exibicao": obj.descricao_metodo_certificado,
            "ajuste_previo": inspecao.get("ajuste_previo") or "Não informado",
            "ajuste_descricao": inspecao.get("ajuste_descricao") or "Não informado",
            "resultado_ajuste_antes": inspecao.get("resultado_ajuste_antes") or "Não informado",
            "resultado_ajuste_depois": inspecao.get("resultado_ajuste_depois") or "Não informado",
        })

    @admin.display(description="Pendências preliminares")
    def pendencias(self, obj):
        if obj is None:
            return "Salve o rascunho para verificar os dados."
        itens = pendencias_rascunho(obj)
        if not itens:
            return "Nenhuma pendência preliminar detectada. Acesse Emissão oficial para concluir a revisão técnica."
        return format_html_join("", "<div>• {}</div>", ((item,) for item in itens))

    @admin.action(description="Adicionar pontos sugeridos aos rascunhos", permissions=["change"])
    def gerar_pontos_sugeridos(self, request, queryset):
        if not request.user.has_perm("calibracao.add_trenaponto"):
            self.message_user(request, "Você não possui permissão para adicionar pontos.", level=messages.ERROR)
            return
        total = 0
        for calibracao in queryset:
            if not self.has_change_permission(request, calibracao):
                self.message_user(request, f"Sem permissão para alterar {calibracao}.", level=messages.ERROR)
                continue
            try:
                total += len(adicionar_pontos_sugeridos(calibracao.pk))
            except (ValidationError, ValueError) as exc:
                self.message_user(request, f"Não foi possível sugerir pontos para {calibracao}: {exc}", level=messages.ERROR)
        self.message_user(request, f"{total} ponto(s) adicionado(s). Revise a adequação ao procedimento.", level=messages.INFO)

    @admin.action(description="Enviar calibração para revisão técnica")
    def enviar_para_revisao(self, request, queryset):
        total = 0
        for obj in queryset:
            try:
                solicitar_revisao(obj, usuario=request.user)
                total += 1
            except (ValidationError, PermissionDenied) as exc:
                self.message_user(request, f"{obj}: {exc}", level=messages.ERROR)
        if total:
            self.message_user(request, f"{total} calibração(ões) enviada(s) para revisão técnica.", level=messages.INFO)

    @admin.action(description="Preparar / aprovar certificado oficial", permissions=["change"])
    def abrir_emissao_oficial(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, "Selecione uma calibração para revisar e aprovar individualmente.", level=messages.ERROR)
            return
        return redirect("admin:calibracao_calibracaotrena_emissao_oficial", queryset.first().pk)

    def save_model(self, request, obj, form, change):
        if not obj.pk:
            obj.criado_por = request.user
        super().save_model(request, obj, form, change)
        if obj.status == CalibracaoTrena.Status.RASCUNHO and not obj.configuracao_padrao_id:
            vincular_configuracao(obj)

    def save_formset(self, request, form, formset, change):
        if formset.model is TrenaPadrao:
            novos = formset.save(commit=False)
            for registro in novos:
                if registro._state.adding:
                    registrar_padrao(registro.calibracao_id, registro.padrao_id, registro.funcao)
            formset.save_m2m()
            return
        super().save_formset(request, form, formset, change)

    @admin.display(description="PDF interno")
    def certificado_pdf_link(self, obj):
        if not obj or not obj.certificado_pdf:
            return "—"
        return format_html('<a href="{}">Baixar PDF interno</a>', reverse("admin:calibracao_calibracaotrena_pdf", args=[obj.pk]))

    @admin.display(description="Imprimir certificado")
    def imprimir_certificado(self, obj):
        if not obj or not obj.pk:
            return "—"
        url = reverse("admin:calibracao_calibracaotrena_pdf_oficial", args=[obj.pk])
        return format_html('<a href="{}" target="_blank" rel="noopener">Imprimir / visualizar</a>', url)

    def has_delete_permission(self, request, obj=None):
        return False


class TrenaPontoAdmin(admin.ModelAdmin):
    list_display = ("calibracao", "ordem", "nominal", "referencia")
    raw_id_fields = ("calibracao",)
    inlines = (LeituraInline, FonteIncertezaInline, CorrelacaoInline)
    readonly_fields = ("previa_medicao", "previa_incerteza",)

    def has_change_permission(self, request, obj=None):
        return not _oficial_aprovado(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not _oficial_aprovado(obj) and super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        if _oficial_aprovado(obj.calibracao):
            raise PermissionDenied("A calibração oficial está congelada.")
        super().save_model(request, obj, form, change)

    @admin.display(description="Prévia da medição — revisão técnica pendente")
    def previa_medicao(self, obj):
        if not obj or not obj.pk:
            return "Salve o ponto e registre as leituras."
        try:
            resultado = calcular_ponto_indicacao(obj)
        except ValidationError as exc:
            return "; ".join(exc.messages)
        if resultado is None:
            return "Informe referência e leituras completas."
        resolucao = obj.calibracao.resolucao
        formatar = lambda valor: _formatar_resultado_trena(valor, resolucao)
        return f"Média = {formatar(resultado['media'])}; erro = {formatar(resultado['erro'])}; correção = {formatar(resultado['correcao'])}. Confirme o método e as unidades."

    @admin.display(description="Prévia da incerteza — revisão técnica pendente")
    def previa_incerteza(self, obj):
        if not obj or not obj.pk or obj.fator_abrangencia is None:
            return "Informe o fator e salve as fontes e correlações."
        try:
            resultado = calcular_orcamento_ponto(obj, obj.fator_abrangencia)
        except (ValidationError, ValueError) as exc:
            return f"Orçamento incompleto ou inválido: {exc}"
        veff = _veff_preliminar(obj)
        return f"u combinada = {_formatar_numero_trena(resultado['combinada'])}; U = {_formatar_numero_trena(resultado['expandida'])}; k = {_formatar_numero_trena(resultado['fator'], 2)}; Veff = {veff or '—'}. Confirme unidades e adequação técnica."
    def has_delete_permission(self, request, obj=None):
        return False


class TrenaPadraoForm(forms.ModelForm):
    class Meta:
        model = TrenaPadrao
        fields = ("calibracao", "padrao", "funcao")

    def clean(self):
        dados = super().clean()
        calibracao, padrao = dados.get("calibracao"), dados.get("padrao")
        if calibracao and padrao:
            padrao.validar_utilizacao_em(calibracao.data_calibracao)
            if padrao.data_calibracao and padrao.data_calibracao > calibracao.data_calibracao:
                raise ValidationError("O certificado atual do padrão é posterior à calibração; informe o certificado histórico aplicável.")
        return dados


class TrenaPadraoAdmin(admin.ModelAdmin):
    form = TrenaPadraoForm
    list_display = ("calibracao", "padrao", "funcao")
    raw_id_fields = ("calibracao", "padrao")
    readonly_fields = ("identificacao_historica",)

    def has_add_permission(self, request):
        return (super().has_add_permission(request)
                and request.user.has_perm("calibracao.change_calibracaotrena")
                and request.user.has_perm("calibracao.view_padrao"))

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        registro = registrar_padrao(obj.calibracao_id, obj.padrao_id, obj.funcao)
        obj.pk = registro.pk
        obj.identificacao_historica = registro.identificacao_historica
        obj._state.adding = False
        obj._state.db = registro._state.db


@admin.register(TrenaConfiguracaoPadrao)
class TrenaConfiguracaoPadraoAdmin(admin.ModelAdmin):
    list_display = ("padrao", "tipo", "unidade", "faixa_inicial", "faixa_final", "versao", "status", "aprovado_por", "aprovado_em")
    list_filter = ("status", "tipo", "unidade")
    search_fields = ("padrao__codigo", "padrao__descricao", "procedimento__codigo", "procedimento__titulo")
    autocomplete_fields = ("padrao", "procedimento", "versao_anterior")
    readonly_fields = ("versao", "status", "aprovado_por", "aprovado_em", "versao_anterior", "criado_em", "atualizado_em")
    actions = ("enviar_para_revisao", "aprovar_selecionadas", "criar_versao_selecionadas")
    fieldsets = (
        ("Aplicabilidade", {"fields": ("tipo", "unidade", "faixa_inicial", "faixa_final", "procedimento", "padrao")}),
        ("Dados aprováveis", {"fields": ("correcoes", "incertezas", "regra_calculo", "probabilidade_abrangencia", "regra_decisao", "limite_inferior", "limite_superior", "banda_guarda", "criterio_origem", "justificativa")}),
        ("Controle de versão", {"fields": ("versao", "status", "versao_anterior", "aprovado_por", "aprovado_em", "criado_em", "atualizado_em")}),
    )

    def get_readonly_fields(self, request, obj=None):
        campos = set(super().get_readonly_fields(request, obj))
        if obj and obj.status == "aprovada":
            campos.update(f.name for f in self.model._meta.fields)
        return tuple(campos)

    @admin.action(description="Enviar configurações para revisão")
    def enviar_para_revisao(self, request, queryset):
        atualizadas = queryset.filter(status="rascunho").update(status="em_revisao")
        self.message_user(request, f"{atualizadas} configuração(ões) enviada(s) para revisão.")

    @admin.action(description="Aprovar e ativar configurações selecionadas")
    def aprovar_selecionadas(self, request, queryset):
        total = 0
        for item in queryset.filter(status="em_revisao"):
            try:
                aprovar_configuracao(item, usuario=request.user)
                total += 1
            except (ValidationError, PermissionDenied) as exc:
                self.message_user(request, f"{item}: {exc}", level=messages.ERROR)
        if total:
            self.message_user(request, f"{total} configuração(ões) aprovada(s) e disponível(is) para novas calibrações.", level=messages.SUCCESS)

    @admin.action(description="Criar nova versão sem sobrescrever a anterior")
    def criar_versao_selecionadas(self, request, queryset):
        total = 0
        for item in queryset.filter(status="aprovada"):
            try:
                criar_nova_versao(item, usuario=request.user)
                total += 1
            except (ValidationError, PermissionDenied) as exc:
                self.message_user(request, f"{item}: {exc}", level=messages.ERROR)
        if total:
            self.message_user(request, f"{total} nova(s) versão(ões) criada(s) em rascunho. A versão anterior foi preservada.", level=messages.SUCCESS)


# Cadastro experimental somente mediante ativação explícita de ambiente.
def registrar_admin_experimental():
    if not admin.site.is_registered(CalibracaoTrena):
        admin.site.register(CalibracaoTrena, TrenaAdmin)
    if not admin.site.is_registered(TrenaPonto):
        admin.site.register(TrenaPonto, TrenaPontoAdmin)


    if not admin.site.is_registered(TrenaPadrao):
        admin.site.register(TrenaPadrao, TrenaPadraoAdmin)
