# Bot SGP — Atendimento Omnichannel com IA

Bot de atendimento via WhatsApp desenvolvido para a **SEAD-PI (Secretaria de Estado da Administração do Piauí)**, com o objetivo de automatizar o atendimento a servidores e cidadãos sobre protocolos, processos administrativos e dúvidas frequentes, com classificação inteligente por IA e transbordo para atendimento humano quando necessário.

## Visão geral

O projeto integra um construtor de fluxos conversacionais (Typebot) a um gateway de WhatsApp (Evolution API) e a uma central de atendimento omnichannel (Chatwoot), permitindo que o usuário:

- Consulte horário de funcionamento e formas de atendimento (presencial ou virtual);
- Escolha entre diferentes tipos de processo/solicitação;
- Abra e acompanhe protocolos;
- Seja direcionado automaticamente por um agente de IA (classificação inteligente de intenção) para o fluxo correto;
- Seja transferido para um atendente humano via Chatwoot quando o fluxo automatizado não resolve a solicitação.

Os fluxos conversacionais (`meg-agente.json`, `fluxo_meg_lhama_opcoes.json`, `typebot-export-lead-generation-nlfmoyr.json`) foram construídos no Typebot e podem ser reimportados na ferramenta para inspeção ou reuso.

## Arquitetura

```
WhatsApp  →  Evolution API  →  Typebot (fluxo + IA)  →  Chatwoot (inbox humano)
                    │                    │
                    └────────── PostgreSQL + Redis ──────────┘

Stirling PDF → processamento/OCR de documentos anexados
Mailpit      → captura de e-mails em ambiente de desenvolvimento
```

| Serviço | Papel |
|---|---|
| **Evolution API** | Gateway de integração com o WhatsApp (envio/recebimento de mensagens) |
| **Typebot (builder + viewer)** | Motor de fluxo conversacional e árvore de decisão do atendimento |
| **Chatwoot (web + worker)** | Central omnichannel para transbordo e atendimento humano |
| **PostgreSQL (pgvector)** | Base de dados do Typebot, Evolution API e Chatwoot |
| **Redis** | Cache e filas (Evolution API e Chatwoot) |
| **Mailpit** | Servidor SMTP de testes, para não disparar e-mails reais em desenvolvimento |
| **Stirling PDF** | Processamento e OCR de documentos (pt-BR/en) recebidos no atendimento |

## Como rodar localmente

### Pré-requisitos
- Docker e Docker Compose instalados

### Passo a passo

1. Clone o repositório:
   ```bash
   git clone <url-do-repositorio>
   cd Bot_SGP_V2
   ```

2. Copie o arquivo de variáveis de ambiente e preencha com seus próprios valores:
   ```bash
   cp .env.example .env
   ```
   Gere segredos fortes para produção, por exemplo:
   ```bash
   openssl rand -hex 16   # TYPEBOT_ENCRYPTION_SECRET (32 caracteres)
   openssl rand -hex 32   # CHATWOOT_SECRET_KEY_BASE
   ```

3. Suba os containers:
   ```bash
   docker compose up -d
   ```

4. Acesse:
   - Typebot Builder: `http://localhost:3000`
   - Typebot Viewer: `http://localhost:3001`
   - Evolution API: `http://localhost:8080`
   - Chatwoot: `http://localhost:8000`
   - Mailpit (caixa de e-mail de testes): `http://localhost:8025`
   - Stirling PDF: `http://localhost:8081`

5. Importe os fluxos (`meg-agente.json`, `fluxo_meg_lhama_opcoes.json`, `typebot-export-lead-generation-nlfmoyr.json`) no Typebot Builder para restaurar os atendimentos configurados.

> ⚠️ **Nunca versione o arquivo `.env`** — ele contém credenciais e segredos reais. Use sempre o `.env.example` como referência.

## Serviço SGP (triagem e verificação de identidade)

A pasta `sgp-service/` traz um serviço em Python (FastAPI) que recebe as mensagens da Evolution API e conduz a triagem:

1. Nome completo → CPF (com validação dos dígitos) → número do processo SEI;
2. Pede a foto ou PDF de um documento com foto (RG, CNH ou CPF);
3. Confere o documento com os dados informados e com a foto de perfil (indicador extra);
4. Se a pessoa for interessada no processo, envia um resumo do andamento;
5. Repassa para um atendente (Chatwoot) quando a pessoa pede, após 3 tentativas com erro, quando não for possível confirmar a identidade ou quando o SEI estiver fora do ar.

**Verificação do documento** (`sgp-service/app/documento.py`): a foto ou a primeira página do PDF é lida por um modelo com visão do Groq (plano gratuito, chave em `GROQ_API_KEY`), que devolve nome, CPF e tipo do documento. O nome precisa bater no primeiro e no último sobrenome e o CPF precisa ser idêntico. A foto de perfil do WhatsApp é comparada com o rosto do documento usando OpenCV (YuNet + SFace, rodando no servidor); esse resultado é só um indicador e vai junto no repasse ao atendente, sem reprovar a pessoa sozinho.

**Consulta do processo** (`sgp-service/app/sei.py` e `planilha.py`):

- **SEI**: usa a mesma API REST do [robo-verbas-sei](https://github.com/Thima1290/robo-verbas-sei) (login com usuário e senha, token renovado sozinho). Lista os documentos do processo e mostra o último andamento, a data e a unidade.
- **Planilha**: lê a planilha auxiliar do Google Sheets (somente leitura, cache de 5 minutos) e procura a linha com o mesmo processo e CPF, de onde vêm o valor calculado e a data do despacho.
- **Só para interessados**: a pessoa precisa aparecer na planilha com aquele processo, ou o CPF dela precisa constar em um dos 5 documentos mais recentes. Se não, o atendimento vai para a equipe.
- Se o SEI estiver fora do ar e não houver dado na planilha, o bot avisa e repassa.

> ⚠️ Este repositório é público: nunca versione planilha, `credentials.json`, `.env` ou dados de servidores. Os testes usam só dados fictícios.

**Repasse para atendente** (`sgp-service/app/chatwoot.py`): a Evolution API espelha as conversas no Chatwoot. No repasse, o serviço acha a conversa da pessoa, escreve uma **nota privada** com o resumo da triagem (nome, CPF mascarado, processo, motivo e resultado da conferência do documento), coloca a etiqueta `atendimento-humano` e deixa a conversa aberta na fila. Depois disso o bot fica em silêncio por 12 horas (`HORAS_SILENCIO_APOS_REPASSE`) ou até a pessoa digitar *menu*.

Para ligar: no Chatwoot, crie um usuário/bot para o serviço e copie o *Access Token* do perfil para `CHATWOOT_TOKEN`; o número da conta aparece na URL (`/app/accounts/<N>/`) e vai em `CHATWOOT_CONTA`. Na Evolution API, ative a integração com o Chatwoot na instância de teste.

Na primeira vez, prepare o banco do Chatwoot antes de subir (só precisa uma vez):

```bash
docker compose run --rm chatwoot-web bundle exec rails db:chatwoot_prepare
docker compose up -d chatwoot-web chatwoot-worker
```

Num servidor, defina no `.env` a porta (`CHATWOOT_PORTA`) e o endereço que você abre no navegador (`CHATWOOT_URL_PUBLICA`, ex.: `http://IP_DO_SERVIDOR:8000`).

### Subindo só o essencial

Para um teste em máquina com pouca memória, dá para subir só o que o bot precisa (sem Typebot, Chatwoot, Mailpit e Stirling PDF):

```bash
docker compose up -d --build postgres redis evolution-api sgp-service
```

Se as portas 8080 ou 8090 já estiverem em uso, troque `EVOLUTION_PORTA` e `SGP_PORTA` no `.env`.

### Ligando o serviço ao WhatsApp

1. Preencha `EVOLUTION_INSTANCE` e `EVOLUTION_API_KEY` no `.env` e rode `docker compose up -d --build`.
2. Na Evolution API, crie a instância com um **número de teste** (não use o número oficial da SGP no protótipo) e **desative a integração com o Typebot** nessa instância, para os dois não responderem juntos.
3. Aponte o webhook da instância para o serviço:
   ```bash
   curl -X POST http://localhost:8080/webhook/set/$EVOLUTION_INSTANCE \
     -H "apikey: $EVOLUTION_API_KEY" -H "Content-Type: application/json" \
     -d '{"webhook":{"enabled":true,"url":"http://sgp-service:8090/webhook/evolution","headers":{"x-webhook-token":"SEU_WEBHOOK_TOKEN"},"events":["MESSAGES_UPSERT"]}}'

   Gere o `WEBHOOK_TOKEN` com `openssl rand -hex 24`, coloque no `.env` e use o mesmo valor no header acima.
   Prefira o header a `?token=` na URL: a URL aparece nos logs de acesso.
   Sem ele, qualquer um que alcance a porta do serviço consegue simular mensagens.
   ```
4. Mande "oi" para o número de teste.

Testes: `cd sgp-service && pip install -r requirements.txt && python -m pytest`.

## Estrutura do repositório

```
.
├── docker-compose.yml     # Orquestração dos serviços
├── .env.example           # Modelo de variáveis de ambiente (sem segredos reais)
├── meg-agente.json                          # Fluxo: classificação por IA + protocolo
├── fluxo_meg_lhama_opcoes.json               # Fluxo: agente com opções (integração IA Lhama)
├── typebot-export-lead-generation-nlfmoyr.json  # Fluxo: atendimento e captação de tipos de processo
└── sgp-service/          # Serviço Python: triagem, documento, SEI, repasse humano
```

## Sobre o projeto

Este bot foi desenvolvido durante estágio na SEAD-PI, com o objetivo de reduzir o volume de atendimento manual sobre dúvidas repetitivas de protocolo e processos administrativos, direcionando automaticamente cada solicitação para o fluxo correto e liberando a equipe humana para casos que realmente exigem atendimento personalizado.

## Tecnologias

- [Typebot](https://typebot.io/) — construtor de chatbots conversacionais
- [Evolution API](https://evolution-api.com/) — gateway de integração com WhatsApp
- [Chatwoot](https://www.chatwoot.com/) — plataforma de atendimento omnichannel
- [Stirling PDF](https://github.com/Stirling-Tools/Stirling-PDF) — manipulação e OCR de PDFs
- PostgreSQL (pgvector) e Redis
- Docker / Docker Compose
