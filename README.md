# Server Health Monitor

Script Python para monitoramento de saude de servidores Linux/Windows com alertas automatizados.

## Funcionalidades

- **CPU** — uso com threshold configuravel
- **Memoria** — RAM usage percent
- **Disco** — uso por particao configuravel
- **Load Average** — 1, 5 e 15 minutos
- **Rede** — conectividade com hosts externos
- **Processos** — contagem de processos ativos
- **Servicos** — status de servicos systemd configuraveis
- **Alertas** — Telegram, Slack, email e arquivo de log
- **Relatorio HTML** — geracao automatica com timestamp

## Requisitos

```bash
pip install -r requirements.txt
```

## Uso

```bash
# Checar uma vez
python health_monitor.py

# Modo watch a cada 60 segundos
python health_monitor.py --watch 60

# Gerar relatorio HTML
python health_monitor.py --report
```

## Configuracao

Edite `config.json`:

| Seção                     | Descrição                        |
| ------------------------- | -------------------------------- |
| `checks.cpu_threshold`    | Threshold de CPU (%)             |
| `checks.memory_threshold` | Threshold de memoria (%)         |
| `checks.disk_threshold`   | Threshold de disco (%)           |
| `checks.custom_services`  | Lista de servicos para monitorar |
| `alerting.telegram`       | Credenciais do bot Telegram      |
| `alerting.email`          | Credenciais SMTP                 |
| `alerting.slack`          | Webhook do Slack                 |
| `report.generate_html`    | Gerar relatorio HTML             |

## Cron (Linux)

Para rodar a cada 5 minutos:

```cron
*/5 * * * * /usr/bin/python3 /path/to/health_monitor.py --report >> /var/log/health_monitor.log 2>&1
```
