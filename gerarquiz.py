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


def gerar_quiz(
    contexto_md: str,
    chamar_modelo: ChamarModeloFn,
    quantidade: int = 4,
) -> List[Dict[str, Any]]:
    """Gera questões de múltipla escolha a partir do conteúdo .md."""
    prompt = (
        f"{contexto_md}\n\n"
        f"Tarefa: Crie {quantidade} questões de múltipla escolha com 4 alternativas (A, B, C, D) "
        f"baseadas apenas no texto acima.\n"
        f"Responda APENAS com um JSON válido no formato:\n"
        f'[{{"pergunta": "...", "alternativas": ["A) ...", "B) ...", "C) ...", "D) ..."], '
        f'"correta": "A", "explicacao": "motivo curto"}}]'
    )

    fallback = [
        {
            "pergunta": "Não foi possível interpretar o JSON do quiz.",
            "alternativas": ["A) Tentar novamente", "B) Reduzir quantidade", "C) Revisar contexto", "D) Ignorar"],
            "correta": "A",
            "explicacao": "O modelo retornou um JSON malformado e o bloco try/except evitou falha na interface.",
        }
    ]

    try:
        bruto = chamar_modelo(prompt)
        texto = _extrair_texto_resposta(bruto)
        dados = _extrair_json(texto, fallback)

        if isinstance(dados, dict) and "questoes" in dados:
            dados = dados["questoes"]

        if not isinstance(dados, list) or not dados:
            return fallback

        questoes_validas: List[Dict[str, Any]] = []
        for item in dados:
            if isinstance(item, dict):
                pergunta = str(item.get("pergunta") or item.get("question") or "").strip()
                alternativas = item.get("alternativas") or item.get("opcoes") or []
                correta = str(item.get("correta") or item.get("resposta") or "A").strip().upper()[:1]
                explicacao = str(item.get("explicacao") or "").strip()

                if isinstance(alternativas, list) and pergunta and len(alternativas) >= 2:
                    questoes_validas.append(
                        {
                            "pergunta": pergunta,
                            "alternativas": [str(alt).strip() for alt in alternativas],
                            "correta": correta if correta in {"A", "B", "C", "D"} else "A",
                            "explicacao": explicacao,
                        }
                    )

        return questoes_validas if questoes_validas else fallback

    except Exception as exc:
        return [
            {
                "pergunta": f"Erro ao gerar quiz: {exc}",
                "alternativas": ["A) Tentar novamente", "B) Verificar modelo"],
                "correta": "A",
                "explicacao": "Exceção capturada durante a geração.",
            }
        ]
