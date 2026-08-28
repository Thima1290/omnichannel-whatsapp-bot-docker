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

## Estrutura do repositório

```
.
├── docker-compose.yml     # Orquestração dos serviços
├── .env.example           # Modelo de variáveis de ambiente (sem segredos reais)
├── meg-agente.json                          # Fluxo: classificação por IA + protocolo
├── fluxo_meg_lhama_opcoes.json               # Fluxo: agente com opções (integração IA Lhama)
└── typebot-export-lead-generation-nlfmoyr.json  # Fluxo: atendimento e captação de tipos de processo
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
