# Evolution API Homolog

Stack isolado de homologação local da Evolution API para integração com o `apps/lang`.

## Portas

- API: `http://192.168.15.22:8081`
- Manager embutido: `http://192.168.15.22:8081/manager/`

## Subir

```bash
cd docker/evolution-homolog
docker compose up -d
```

## Parar

```bash
cd docker/evolution-homolog
docker compose down
```

## Ver logs

```bash
cd docker/evolution-homolog
docker compose logs -f evolution-api
```

## Webhook do Django

Na instância criada na Evolution, configurar:

```text
http://192.168.15.22:8000/bot/webhook/
```

## Instância de homologação

Instância já criada neste ambiente:

- Nome: `lang-homolog`
- Token: `3FCF57842FBA-4E96-8721-25A93254C4BB`

## Grupo de homologação

Usar no `.env` do Django:

```bash
BOT_ALLOWED_GROUP=120363387414003541@g.us
```
