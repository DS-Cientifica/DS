(function () {
  function showTab(target) {
    document.querySelectorAll("[data-trena-section]").forEach(function (section) {
      section.style.display = section.getAttribute("data-trena-section") === target ? "" : "none";
    });
    document.querySelectorAll(".turbidez-tab").forEach(function (tab) {
      tab.classList.toggle("is-active", tab.getAttribute("data-tab-target") === target);
    });
  }

  function decorateTabs() {
    var tabs = document.querySelectorAll(".turbidez-tab");
    if (!tabs.length) return;
    // Os inlines de Padrões e Calibração também possuem fieldsets internos.
    // Selecionamos somente os fieldsets principais; caso contrário o último
    // fieldset da tabela de pontos era classificado como Certificado e os
    // campos dos inlines ficavam ocultos quando a aba era aberta.
    var fieldsets = document.querySelectorAll("#content-main form > div > fieldset.module");
    if (!fieldsets.length) {
      fieldsets = document.querySelectorAll("#content-main form fieldset.module:not(.inline-related fieldset)");
    }
    fieldsets.forEach(function (fieldset, index) {
      fieldset.setAttribute("data-trena-section", index === fieldsets.length - 1 ? "certificado" : "planilha");
    });
    var inlineGroups = document.querySelectorAll("#content-main form .inline-group");
    if (inlineGroups.length >= 1) inlineGroups[0].setAttribute("data-trena-section", "padroes");
    if (inlineGroups.length >= 2) inlineGroups[1].setAttribute("data-trena-section", "calibracao");
    tabs.forEach(function (tab) {
      tab.addEventListener("click", function () { showTab(tab.getAttribute("data-tab-target")); });
    });
    showTab("planilha");
  }

  document.addEventListener("DOMContentLoaded", decorateTabs);
})();
