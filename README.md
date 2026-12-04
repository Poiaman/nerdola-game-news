# nerdola-game-news

Newsletter semanal de games para **grupo de WhatsApp**, toda segunda de manhã:
os **10 lançamentos mais aguardados da semana** (por hype no IGDB), **promoções da Steam em reais**
e **eventos geek perto de você**. Ainda monitora preços a pedido do grupo (`/monitorar`).
Feito em *vibecoding* com o Claude para o grupo de games dos amigos.

## Como fica

```
🎮 NERDOLA GAME NEWS
semana de 30/11 a 06/12

🚀 LANÇAMENTOS — TOP 10

📅 QUI 03/12
• Rayman Legends Retold
   PC, PS5, Switch 2, Xbox
• Thief: The Dark Project Remastered
   PC, PS4, PS5, Switch, Switch 2, Xbox
…

💸 PROMOÇÕES STEAM
• Red Dead Redemption 2
   R$ 74,97 (-75%)
• Cyberpunk 2077
   R$ 59,97 (-70%)
…

🕹️ EVENTOS — TOP 5
• Corujão Gamer - Venha Jogar a noite Toda com a gente
   sex 04/12 · Jundiaí  ⬅️ esta semana!
• ABC Geek Fair - Edição especial de dezembro
   sáb 12/12 · Santo André
…
```

A mensagem vai limpa (sem links) e logo depois vem uma segunda com o link da **página completa da edição**
(capas, lojas, links dos eventos), servida pelo próprio container. É o que a pessoa vê quando clica para ver tudo:

![Página da edição: lançamentos da semana](docs/pagina-lancamentos.png)

![Página da edição: promoções da Steam](docs/pagina-promocoes.png)

## De onde vem cada parte

| Parte | Fonte | Precisa de |
|---|---|---|
| Lançamentos | [IGDB](https://api-docs.igdb.com) (Twitch), ordenado por hype | `secrets/igdb.env` (grátis: app no [dev.twitch.tv](https://dev.twitch.tv/console)) |
| Promoções | Endpoints públicos da Steam (preços em R$) | nada |
| Eventos | Sympla filtrado pela IA + grandes eventos anuais (CCXP, BGS, Anime Friends…) com data conferida em notícias | `ANTHROPIC_API_KEY`; SearXNG opcional |
| `/monitorar <jogo>` | [IsThereAnyDeal](https://isthereanydeal.com/apps/my/) — preço atual e menor preço histórico no Brasil | `secrets/itad.env` (opcional) |

Comandos no grupo: `/monitorar <jogo>`, `/remover <jogo>`, `/monitorados`. Uma vez por dia ele avisa
quando um jogo monitorado entra em promoção.

## Instalação

Pré-requisito: um [WAHA](https://waha.devlike.pro) (WhatsApp HTTP API) conectado ao número que vai postar.

```bash
git clone https://github.com/Poiaman/nerdola-game-news && cd nerdola-game-news
cp .env.example .env                                  # WAHA, grupo, seu chat, chave da Anthropic
cp secrets/igdb.env.example secrets/igdb.env          # Client ID/Secret do Twitch
cp secrets/itad.env.example secrets/itad.env          # opcional (monitoramento de preços)
docker compose up -d --build
```

Teste sem enviar nada:

```bash
docker compose exec nerdola-game-news python -m app.main preview       # imprime a edição
docker compose exec nerdola-game-news python -m app.main send owner    # manda só para você
```

Quando gostar, troque `SEND_TARGET=group` no `.env` e `docker compose up -d`.
Para os comandos do grupo, aponte o webhook do WAHA (evento `message`) para
`http://host.docker.internal:3023/webhook/waha/<WEBHOOK_TOKEN>`.

## Personalizar

- **Região dos eventos:** lista `REGIAO` em `app/events.py` (hoje: SP capital, interior e litoral).
- **Grandes eventos acompanhados:** lista `BIG_EVENTS` em `app/events.py`.
- **Dia e hora:** `SEND_CRON` no `.env` (padrão: segunda 7h30).
- **Custo da IA:** usa o Claude Haiku; cada edição custa centavos. O uso fica em `data/uso-claude.csv`.

## Licença

MIT — use, copie e modifique. Sugestões e melhorias são bem-vindas (issue ou pull request).
