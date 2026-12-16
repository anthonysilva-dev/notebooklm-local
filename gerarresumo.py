from typing import Any, Callable

ChamarModeloFn = Callable[[str], Any]


def _extrair_texto_resposta(resultado_modelo: Any) -> str:
    if hasattr(resultado_modelo, "resposta"):
        return str(resultado_modelo.resposta)
    if isinstance(resultado_modelo, dict):
        return str(resultado_modelo.get("resposta", ""))
    return str(resultado_modelo)


def gerar_resumo(
    contexto_md: str,
    chamar_modelo: ChamarModeloFn,
) -> str:
    """Gera um resumo curto e objetivo em tópicos a partir do conteúdo .md."""
    prompt = (
        f"{contexto_md}\n\n"
        f"Tarefa: Faça um resumo curto, claro e objetivo em tópicos com os pontos principais "
        f"do texto acima. Não invente informações fora do texto."
    )

    try:
        bruto = chamar_modelo(prompt)
        texto = _extrair_texto_resposta(bruto).strip()
        return texto if texto else "Não foi possível gerar um resumo para este conteúdo."
    except Exception as exc:
        return f"Erro ao gerar resumo: {exc}"
