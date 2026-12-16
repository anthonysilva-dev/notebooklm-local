import csv
import io
import json
import re
from typing import Any, Callable, Dict, List

ChamarModeloFn = Callable[[str], Any]


def _extrair_texto_resposta(resultado_modelo: Any) -> str:
    if hasattr(resultado_modelo, "resposta"):
        return str(resultado_modelo.resposta)
    if isinstance(resultado_modelo, dict):
        return str(resultado_modelo.get("resposta", ""))
    return str(resultado_modelo)


def _limpar_cerca_json(texto: str) -> str:
    texto = texto.strip()
    if texto.startswith("```"):
        texto = re.sub(r"^```(?:json)?\s*", "", texto, flags=re.IGNORECASE)
        texto = re.sub(r"\s*```$", "", texto)
    return texto.strip()


def _extrair_json(texto: str, padrao_fallback: Any) -> Any:
    limpo = _limpar_cerca_json(texto)
    try:
        return json.loads(limpo)
    except json.JSONDecodeError:
        pass

    match_obj = re.search(r"(\{.*\}|\[.*\])", limpo, flags=re.DOTALL)
    if match_obj:
        trecho = match_obj.group(1)
        trecho_sem_virgula = re.sub(r",\s*([\]}])", r"\1", trecho)
        for candidato in (trecho, trecho_sem_virgula):
            try:
                return json.loads(candidato)
            except json.JSONDecodeError:
                continue

    return padrao_fallback


def gerar_flashcards(
    contexto_md: str,
    chamar_modelo: ChamarModeloFn,
    quantidade: int = 5,
) -> List[Dict[str, str]]:
    """Gera flashcards (frente e verso) a partir do conteúdo .md."""
    prompt = (
        f"{contexto_md}\n\n"
        f"Tarefa: Crie {quantidade} flashcards curtos e objetivos com base no texto acima.\n"
        f"Responda APENAS com um JSON válido no formato:\n"
        f'[{{"frente": "pergunta ou conceito", "verso": "resposta direta"}}]'
    )

    fallback = [
        {
            "frente": "Não foi possível gerar o JSON de flashcards",
            "verso": "A resposta do modelo veio fora do formato JSON. Tente gerar novamente.",
        }
    ]

    try:
        bruto = chamar_modelo(prompt)
        texto = _extrair_texto_resposta(bruto)
        dados = _extrair_json(texto, fallback)

        if isinstance(dados, dict) and "flashcards" in dados:
            dados = dados["flashcards"]

        if not isinstance(dados, list) or not dados:
            return fallback

        flashcards_validos: List[Dict[str, str]] = []
        for item in dados:
            if isinstance(item, dict):
                frente = str(item.get("frente") or item.get("pergunta") or item.get("front") or "").strip()
                verso = str(item.get("verso") or item.get("resposta") or item.get("back") or "").strip()
                if frente and verso:
                    flashcards_validos.append({"frente": frente, "verso": verso})

        return flashcards_validos if flashcards_validos else fallback

    except Exception as exc:
        return [
            {
                "frente": "Erro ao gerar flashcards",
                "verso": f"Detalhes: {exc}",
            }
        ]


def exportar_anki_csv(
    flashcards: List[Dict[str, str]],
    delimitador: str = ";",
) -> bytes:
    """Gera arquivo CSV em bytes (sem cabeçalho) pronto para importar no Anki."""
    buffer_texto = io.StringIO()
    escritor = csv.writer(
        buffer_texto,
        delimiter=delimitador,
        quotechar='"',
        quoting=csv.QUOTE_MINIMAL,
        lineterminator="\n",
    )

    for card in flashcards:
        frente = " ".join(str(card.get("frente", "")).splitlines()).strip()
        verso = " ".join(str(card.get("verso", "")).splitlines()).strip()
        if frente or verso:
            escritor.writerow([frente, verso])

    return buffer_texto.getvalue().encode("utf-8-sig")
