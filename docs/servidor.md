# Camada do LM Studio — \`servidor.py\`

Este módulo é a parte 2 da divisão do projeto. Ele recebe o texto Markdown já preparado por \`documentos.py\`, envia uma tarefa ao modelo local pelo LM Studio e devolve a resposta acompanhada de métricas.

## O que foi implementado

- Cliente da biblioteca \`openai\` apontando para \`http://localhost:1234/v1\`.
- Temperatura fixa em \`0.1\`.
- Descoberta do ID do modelo pelo endpoint \`/v1/models\`, com opção de fixá-lo por variável de ambiente.
- Prefixo estável: instruções de sistema constantes e, na mensagem do usuário, o conteúdo do documento antes da instrução variável da tarefa.
- Modo sem raciocínio solicitado por padrão com o comando \`/no_think\`, reconhecido por modelos da família Qwen3. Pode ser desligado pela variável \`LM_STUDIO_DISABLE_THINKING=false\`.
- Medição do tempo da chamada e cálculo aproximado de tokens por segundo.
- Erros de conexão e de geração convertidos em mensagens compreensíveis para a interface.

## Instalação

Na pasta do projeto, instale as dependências:

\`\`\`bash
python -m pip install -r requirements.txt
\`\`\`

A dependência adicionada por esta parte é \`openai\`. O endereço padrão do servidor é \`http://localhost:1234/v1\`.

## Configurar o LM Studio

1. Abra o LM Studio e carregue o modelo GGUF escolhido pelo grupo.
2. Abra a área **Developer / Local Server** e inicie o servidor local na porta \`1234\`.
3. Confira se o identificador do modelo aparece em \`http://localhost:1234/v1/models\`.
4. Para o teste do grupo, use o mesmo modelo e mantenha as configurações de contexto e quantização definidas pela pessoa responsável pelo ambiente.

O nome mostrado na interface pode não ser igual ao ID da API. O código tenta descobrir o primeiro modelo listado. Para fixar exatamente o ID correto, defina \`LM_STUDIO_MODEL\`.

### Variáveis opcionais no Windows PowerShell

Use o ID retornado por \`/v1/models\`:

\`\`\`powershell
$env:LM_STUDIO_MODEL = "ID-DO-MODELO"
$env:LM_STUDIO_BASE_URL = "http://localhost:1234/v1"
$env:LM_STUDIO_DISABLE_THINKING = "true"
python -c "from servidor import testar_conexao; print(testar_conexao())"
\`\`\`

As variáveis acima valem para a sessão atual do PowerShell. O padrão de \`LM_STUDIO_BASE_URL\` e \`LM_STUDIO_DISABLE_THINKING\` já é o mesmo mostrado no exemplo.

## Como integrar com \`documentos.py\` e \`app.py\`

A função recebe uma string com o conteúdo do caderno Markdown. A leitura e o processamento do PDF continuam sendo responsabilidade de \`documentos.py\`.

\`\`\`python
from pathlib import Path

from servidor import gerar_resposta, testar_conexao

# Exemplo: caminho retornado por salvar_caderno() em documentos.py
caminho_md = Path("cadernos/aula.md")
documento_md = caminho_md.read_text(encoding="utf-8")

conectado, mensagem = testar_conexao()
if not conectado:
    raise RuntimeError(mensagem)

resultado = gerar_resposta(
    documento=documento_md,
    instrucao="Faça um resumo em tópicos para revisão.",
)

print(resultado.resposta)
print(f"Tempo: {resultado.tempo_total:.2f} s")
print(f"Velocidade: {resultado.tok_s:.2f} tok/s")
print(f"Tokens de entrada: {resultado.tokens_entrada}")
print(f"Tokens de saída: {resultado.tokens_saida}")
\`\`\`

Na interface Streamlit, a linha discreta de desempenho pode usar:

\`\`\`python
st.caption(
    f"{resultado.tempo_total:.2f} s · "
    f"{resultado.tok_s:.2f} tok/s"
)
\`\`\`

Para as três abas, basta trocar a instrução e enviar o mesmo \`documento_md\`:

- Flashcards: \`"Gere flashcards de pergunta e resposta em JSON."\`
- Quiz: \`"Crie um quiz de múltipla escolha em JSON."\`
- Resumo: \`"Faça um resumo organizado por tópicos."\`

A formatação exata dos JSONs deve ser definida junto à pessoa responsável por \`funcoes.py\`.

## Retorno da função

\`gerar_resposta(documento, instrucao)\` retorna um objeto imutável \`ResultadoGeracao\` com:

| Campo | Significado |
| --- | --- |
| \`resposta\` | Texto gerado pelo modelo |
| \`tempo_total\` | Segundos gastos na chamada de geração |
| \`tokens_entrada\` | Tokens de entrada informados pelo servidor ou estimados |
| \`tokens_saida\` | Tokens de saída informados pelo servidor ou estimados |
| \`tok_s\` | \`tokens_saida / tempo_total\`, aproximação de tokens por segundo |
| \`modelo\` | ID do modelo usado |
| \`tokens_saida_estimados\` | Indica quando a quantidade de saída precisou ser estimada |

Quando o servidor fornece \`usage\`, seus contadores são usados. Se não fornecer, o módulo estima tokens usando aproximadamente 1,3 token por palavra. Portanto, nesse último caso, \`tok_s\` também é estimado. A taxa calculada considera o tempo total da chamada, não é uma medição isolada do tempo de decodificação do modelo.

## Prefixo fixo e KV Cache

A montagem das mensagens é intencionalmente estável:

1. A mensagem \`system\` permanece constante.
2. O conteúdo completo do mesmo documento Markdown aparece no começo da mensagem \`user\`.
3. A instrução específica da aba aparece somente depois do documento.

Assim, ao alternar entre Resumo, Quiz e Flashcards para o mesmo caderno, a maior parte inicial do prompt continua igual. Isso é uma condição importante para que um mecanismo de cache de prefixo possa reutilizar estados KV já calculados.

**Importante:** o código não controla diretamente a memória KV do LM Studio, não salva o cache em disco e não garante um cache hit. O reaproveitamento depende da versão do LM Studio, do backend/modelo, de o processo continuar com o modelo carregado e de as partes iniciais efetivamente renderizadas pelo template permanecerem idênticas. Alterar o documento, o modelo ou as instruções anteriores ao texto do documento pode impedir a reutilização. A comparação da primeira e da segunda aba deve ser medida no computador de teste; uma resposta mais rápida é indício, não prova isolada de cache hit.

## Modo Thinking / No-think

O módulo mantém \`LM_STUDIO_DISABLE_THINKING=true\` por padrão e acrescenta \`/no_think\` ao final da instrução. A documentação oficial do Qwen3 descreve \`/no_think\` como uma chave suave para solicitar o modo sem raciocínio. A disponibilidade depende da família, da variante e do template de conversa efetivamente carregado.

Se o modelo usado não reconhecer esse comando, defina \`LM_STUDIO_DISABLE_THINKING=false\` ou configure o modo de raciocínio diretamente no template/opções do modelo no LM Studio. A opção de template \`enable_thinking=False\` é um controle de template/tokenização, não um parâmetro universal da API OpenAI; não se deve presumir que toda versão/backend do LM Studio aceite esse campo.

## Teste rápido

Com o modelo carregado e o servidor iniciado:

\`\`\`bash
python servidor.py
\`\`\`

O script testa a conexão, envia uma solicitação curta e mostra resposta, tempo e velocidade. Esse teste exige que o LM Studio esteja aberto; os testes unitários de montagem do prompt não exigem modelo carregado.

## Limites desta parte

- Não extrai PDF: recebe o texto pronto de \`documentos.py\`.
- Não cria flashcards, quiz ou resumo especializado: recebe a instrução preparada por \`funcoes.py\`.
- Não implementa telas Streamlit: devolve dados para \`app.py\`.
- Não garante funcionamento offline até que o modelo esteja baixado e carregado localmente.

## Referências

- [LM Studio — OpenAI Compatibility Endpoints](https://lmstudio.ai/docs/developer/openai-compat)
- [Qwen — Quickstart (modo Thinking e No-thinking)](https://qwen.readthedocs.io/en/stable/getting_started/quickstart.html)
