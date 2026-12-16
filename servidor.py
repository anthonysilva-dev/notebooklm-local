"""
Camada de comunicação com o LM Studio para o projeto NotebookLM Local.

Uso básico:
    from servidor import gerar_resposta

    resultado = gerar_resposta(
        documento_md,
        "Faça um resumo em tópicos do documento."
    )
    print(resultado.resposta)
    print(resultado.tempo_total, resultado.tok_s)

Configuração opcional por variáveis de ambiente:
    LM_STUDIO_BASE_URL          padrão: http://localhost:1234/v1
    LM_STUDIO_API_KEY           padrão: lm-studio (valor local de preenchimento)
    LM_STUDIO_MODEL             ID exato do modelo exibido em /v1/models
    LM_STUDIO_TIMEOUT           padrão: 180 segundos
    LM_STUDIO_DISABLE_THINKING  padrão: true; desativa thinking em templates compatíveis
"""

from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass

from openai import OpenAI, OpenAIError


BASE_URL = os.getenv("LM_STUDIO_BASE_URL", "http://localhost:1234/v1")
API_KEY = os.getenv("LM_STUDIO_API_KEY", "lm-studio")
TEMPERATURA = 0.1
MAX_TOKENS_RESPOSTA = 1800
TIMEOUT_SEGUNDOS = float(os.getenv("LM_STUDIO_TIMEOUT", "180"))


def _env_ativado(nome: str, padrao: bool = True) -> bool:
    """Converte uma variável de ambiente em booleano."""
    valor = os.getenv(nome)
    if valor is None:
        return padrao
    return valor.strip().lower() in {"1", "true", "yes", "sim", "on"}


DESATIVAR_THINKING = _env_ativado("LM_STUDIO_DISABLE_THINKING", True)

# Mantenha este prompt e o formato da mensagem estáveis entre as chamadas.
# O conteúdo do documento vem antes da tarefa variável para favorecer o
# reaproveitamento de prefixo/KV cache quando o servidor oferecer esse recurso.
PROMPT_SISTEMA = (
    "Você é um assistente de estudos que trabalha com o documento fornecido. "
    "Use o conteúdo do documento como fonte principal, não invente informações "
    "e responda em português brasileiro. Seja claro, direto e objetivo. "
    "Entregue somente a resposta solicitada."
)

_CLIENTE: OpenAI | None = None


@dataclass(frozen=True)
class ResultadoGeracao:
    """Resposta do modelo acompanhada das métricas da chamada."""

    resposta: str
    tempo_total: float
    tokens_entrada: int
    tokens_saida: int
    tok_s: float
    modelo: str
    tokens_saida_estimados: bool = False

    @property
    def tempo_formatado(self) -> str:
        """Tempo total em formato pronto para exibição na interface."""
        return f"{self.tempo_total:.2f} s"


def _cliente() -> OpenAI:
    """Cria o cliente uma única vez e o reutiliza nas próximas chamadas."""
    global _CLIENTE

    if _CLIENTE is None:
        _CLIENTE = OpenAI(
            base_url=BASE_URL,
            api_key=API_KEY,
            timeout=TIMEOUT_SEGUNDOS,
            max_retries=0,
        )

    return _CLIENTE


def _estimar_tokens(texto: str) -> int:
    """
    Estima tokens sem depender de um tokenizador específico do modelo.

    A regra palavras * 1,3 é aproximada. Quando o LM Studio retorna usage,
    os valores informados pelo servidor são priorizados.
    """
    return math.ceil(len(texto.split()) * 1.3)


def obter_modelo_disponivel() -> str:
    """
    Retorna o modelo configurado ou identifica o primeiro modelo listado
    pelo endpoint /v1/models do LM Studio.
    """
    modelo_configurado = os.getenv("LM_STUDIO_MODEL", "").strip()
    if modelo_configurado:
        return modelo_configurado

    try:
        modelos = _cliente().models.list()
    except OpenAIError as erro:
        raise ConnectionError(
            "Não foi possível acessar o LM Studio em "
            f"{BASE_URL}. Abra o LM Studio, inicie o servidor local "
            "e confirme o endereço configurado."
        ) from erro

    disponiveis = getattr(modelos, "data", [])
    if not disponiveis:
        raise ConnectionError(
            "O LM Studio respondeu, mas nenhum modelo foi encontrado em "
            "/v1/models. Carregue o modelo no LM Studio e tente novamente."
        )

    return str(disponiveis[0].id)


def testar_conexao() -> tuple[bool, str]:
    """
    Verifica se o servidor local responde e se há um modelo listado.

    Retorna (sucesso, mensagem), facilitando a exibição do status no Streamlit.
    """
    try:
        modelos = _cliente().models.list()
        disponiveis = getattr(modelos, "data", [])

        if not disponiveis:
            return (
                False,
                "Servidor acessível, mas nenhum modelo está disponível. "
                "Carregue o modelo no LM Studio.",
            )

        modelo_configurado = os.getenv("LM_STUDIO_MODEL", "").strip()
        ids_disponiveis = [str(modelo.id) for modelo in disponiveis]

        if modelo_configurado and modelo_configurado not in ids_disponiveis:
            return (
                False,
                "O servidor respondeu, mas o modelo definido em "
                f"LM_STUDIO_MODEL ({modelo_configurado}) não aparece em "
                "/v1/models. Confira o ID do modelo carregado.",
            )

        modelo = modelo_configurado or ids_disponiveis[0]
        return True, f"Conectado ao LM Studio. Modelo disponível: {modelo}"

    except OpenAIError as erro:
        return (
            False,
            "Não foi possível conectar ao LM Studio. Verifique se o servidor "
            f"está iniciado em {BASE_URL}. Detalhes: {erro}",
        )


def montar_mensagens(documento: str, instrucao: str) -> list[dict[str, str]]:
    """
    Monta as mensagens na ordem fixa: documento primeiro, tarefa por último.

    Não acrescente dados variáveis antes do documento. Para um mesmo caderno,
    o prefixo até o início da instrução permanece igual entre as abas.
    """
    if not isinstance(documento, str) or not documento.strip():
        raise ValueError("O conteúdo do documento está vazio.")

    if not isinstance(instrucao, str) or not instrucao.strip():
        raise ValueError("A instrução da tarefa está vazia.")

    mensagem_usuario = (
        "CONTEÚDO DO DOCUMENTO:\n"
        f"{documento.strip()}\n\n"
        "INSTRUÇÃO DA TAREFA:\n"
        f"{instrucao.strip()}"
    )

    return [
        {"role": "system", "content": PROMPT_SISTEMA},
        {"role": "user", "content": mensagem_usuario},
    ]


def gerar_resposta(
    documento: str,
    instrucao: str,
    *,
    modelo: str | None = None,
    max_tokens: int = MAX_TOKENS_RESPOSTA,
) -> ResultadoGeracao:
    """
    Envia o documento e a tarefa ao LM Studio e devolve texto + métricas.

    O documento deve ser o texto do arquivo .md preparado por documentos.py.
    Esta função não reprocessa PDF nem altera o documento.
    """
    if max_tokens <= 0:
        raise ValueError("max_tokens precisa ser maior que zero.")

    mensagens = montar_mensagens(documento, instrucao)
    identificador_modelo = modelo or obter_modelo_disponivel()

    parametros = {
        "model": identificador_modelo,
        "messages": mensagens,
        "temperature": TEMPERATURA,
        "max_tokens": max_tokens,
        "stream": False,
    }

    # Extensão usada por templates compatíveis com Qwen3 para desligar
    # o modo de raciocínio. A disponibilidade depende do template/backend.
    if DESATIVAR_THINKING:
        parametros["extra_body"] = {
            "chat_template_kwargs": {"enable_thinking": False}
        }

    inicio = time.perf_counter()

    try:
        completion = _cliente().chat.completions.create(**parametros)
    except OpenAIError as erro:
        raise ConnectionError(
            "Falha ao gerar resposta pelo LM Studio. Verifique se o modelo "
            "está carregado e se o servidor continua ativo. Se o servidor "
            "recusar chat_template_kwargs, desative LM_STUDIO_DISABLE_THINKING "
            "ou configure o modo Thinking/Reasoning no template do modelo. "
            f"Detalhes: {erro}"
        ) from erro

    tempo_total = time.perf_counter() - inicio

    if not completion.choices:
        raise RuntimeError("O LM Studio retornou uma resposta sem conteúdo.")

    conteudo = completion.choices[0].message.content
    if not isinstance(conteudo, str) or not conteudo.strip():
        raise RuntimeError(
            "O modelo não retornou texto. Verifique o modo Thinking/Reasoning, "
            "o limite de tokens e o template de conversa do modelo."
        )

    uso = getattr(completion, "usage", None)
    tokens_entrada = getattr(uso, "prompt_tokens", None)
    tokens_saida = getattr(uso, "completion_tokens", None)

    if tokens_entrada is None:
        texto_entrada = mensagens[0]["content"] + mensagens[1]["content"]
        tokens_entrada = _estimar_tokens(texto_entrada)

    tokens_saida_estimados = tokens_saida is None
    if tokens_saida is None:
        tokens_saida = _estimar_tokens(conteudo)

    taxa_tokens = tokens_saida / tempo_total if tempo_total > 0 else 0.0

    return ResultadoGeracao(
        resposta=conteudo.strip(),
        tempo_total=tempo_total,
        tokens_entrada=int(tokens_entrada),
        tokens_saida=int(tokens_saida),
        tok_s=taxa_tokens,
        modelo=identificador_modelo,
        tokens_saida_estimados=tokens_saida_estimados,
    )


if __name__ == "__main__":
    conectado, mensagem = testar_conexao()
    print(mensagem)

    if conectado:
        resultado = gerar_resposta(
            "Este é um documento de teste do NotebookLM Local.",
            "Resuma o conteúdo em uma frase.",
            max_tokens=80,
        )
        print("\nResposta:", resultado.resposta)
        print(f"Tempo: {resultado.tempo_formatado}")
        print(f"Velocidade: {resultado.tok_s:.2f} tok/s")
