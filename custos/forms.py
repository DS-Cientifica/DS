from django import forms
from django.contrib.admin.helpers import ActionForm
from .models import OperacaoEconomica


class AcaoJustificada(ActionForm):
    motivo = forms.CharField(label="Justificativa", required=False, max_length=2000)


class RevisaoForm(forms.Form):
    motivo = forms.CharField(label="Justificativa da aprovação/revisão", widget=forms.Textarea)
    receita = forms.DecimalField(label="Receita contratada (obrigatória sem proposta; opcional para aprovação parcial)", required=False,
                                 max_digits=16, decimal_places=2, min_value=0)


class SituacaoForm(forms.Form):
    situacao = forms.ChoiceField(choices=OperacaoEconomica._meta.get_field("situacao").choices)
    motivo = forms.CharField(label="Justificativa", widget=forms.Textarea)
    permitir_pendencias = forms.BooleanField(label="Encerrar com exceções justificadas (exige permissão específica)", required=False)

