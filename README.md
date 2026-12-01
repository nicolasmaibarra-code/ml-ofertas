# ml-ofertas

Monitor personal de precios para Mercado Libre Argentina. Corre cada N minutos,
consulta las ofertas de los productos de catálogo que defino en una lista, guarda
el historial de precios y me avisa por Telegram cuando aparece una oferta que,
según un criterio configurable por producto, está muy por debajo de lo normal.

Es una herramienta de uso personal, de solo lectura, que usa exclusivamente la
API oficial de Mercado Libre. El detalle de qué endpoints usa, con qué frecuencia
y qué datos guarda está en [docs/uso-api-mercadolibre.md](docs/uso-api-mercadolibre.md).

## Cómo funciona

```
watchlist.yaml ──► búsqueda en catálogo ──► ofertas de cada producto ──► filtros
                    /products/search        /products/{id}/items          condición, moneda,
                                                                          palabras, reputación
                                                                               │
          Telegram ◄── deduplicación ◄── criterio del producto ◄── historial DuckDB
```

1. Carga la config y obtiene un token de aplicación (`client_credentials`), que se cachea y se renueva solo.
2. Para cada producto busca en el catálogo (o usa `product_ids` fijos) y trae todas las ofertas de vendedores.
3. Filtra por condición, moneda, palabras excluidas y reputación mínima del vendedor.
4. Guarda todas las observaciones en `data/historial.duckdb`, incluidas las filtradas (con el motivo).
5. Evalúa el criterio del producto y, si dispara, avisa por Telegram con precio, referencia, % de descuento y link.
6. No repite la alerta del mismo item salvo que el precio baje más de `redisparo_baja_pct` desde el último aviso.

Si la corrida falla entera (credenciales inválidas, API caída), manda un aviso de error, como máximo uno por día.

## Criterios

| tipo | dispara cuando | usa historial |
|---|---|---|
| `precio_max` | precio ≤ `valor` | no |
| `pct_bajo_mediana` | precio ≤ mediana × (1 − `valor`) | sí, o `referencia: actual` |
| `z_mad` | (mediana − precio) / (1,4826 × MAD) ≥ `valor` | sí, o `referencia: actual` |
| `percentil` | precio < percentil `valor` | sí, o `referencia: actual` |
| `any` / `all` | alguna / todas las `reglas` | según las reglas |

- Los criterios estadísticos no disparan si hay menos de `min_muestras` precios, y lo dejan en el log.
- El historial toma una muestra por item y por día (el último precio), para que un item visto cada 15 minutos no pese más que el resto.
- Si el MAD es 0 (más de la mitad de los precios son idénticos), `z_mad` usa el desvío absoluto medio escalado por 1,2533 (Iglewicz y Hoaglin). Si todos los precios son iguales, no dispara.
- Para agregar un criterio nuevo alcanza con una clase con `@registrar` en `src/ml_ofertas/criterios/`.

## Setup en Windows

Requisitos: Python 3.11 o superior ([python.org](https://www.python.org/downloads/windows/)) y Git.

```powershell
git clone https://github.com/nicolasmaibarra-code/MELI_consult.git
cd MELI_consult
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
copy .env.example .env
```

### 1. App de Mercado Libre

1. Entrá a <https://developers.mercadolibre.com.ar/devcenter> con tu cuenta y creá una aplicación.
2. Copiá el **Client ID** y el **Client Secret** a `.env` (`ML_CLIENT_ID`, `ML_CLIENT_SECRET`).
3. Verificá que la API responde como se espera: `py scripts\probe_api.py`. Imprime status y campos de cada endpoint y guarda las respuestas en `tests/fixtures/probe/`.

### 2. Bot de Telegram

1. Hablale a [@BotFather](https://t.me/BotFather), mandá `/newbot` y copiá el token a `TELEGRAM_BOT_TOKEN`.
2. Mandale cualquier mensaje a tu bot y abrí `https://api.telegram.org/bot<TOKEN>/getUpdates`. El `chat.id` que aparece va en `TELEGRAM_CHAT_ID`.

### 3. Primera corrida

```powershell
ml-ofertas validate-config          # valida config/watchlist.yaml
ml-ofertas run --dry-run            # imprime las alertas en consola en vez de mandarlas
ml-ofertas run --producto "Kindle Paperwhite"
```

### 4. Programador de tareas

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1 -IntervaloMinutos 30
# para sacarla: ... register_task.ps1 -Eliminar
```

Los logs quedan en `logs\ml-ofertas.log`. Como alternativa opcional hay un workflow de
GitHub Actions en `.github/workflows/ml-ofertas.yml` (instrucciones en el propio archivo).

## Calibrar criterios con `stats`

Dejá correr el monitor unos días con `--dry-run` o con criterios conservadores y después mirá la distribución (valores ilustrativos):

```
> ml-ofertas stats "Monitor 27 4K" --dias 30
Monitor 27 4K - ultimos 30 dias (1 muestra por item y dia, solo ofertas filtradas)
  n                         214
  mediana             $ 612.000
  MAD                  $ 38.500
  1.4826*MAD           $ 57.080
  p5                  $ 529.900
  p25                 $ 579.000
  ...
```

Con eso:
- `precio_max`: un valor cercano al `p5` es un buen punto de partida.
- `z_mad: 2.5` dispara aproximadamente debajo de `mediana − 2,5 × 1,4826 × MAD` (en el ejemplo, unos $ 469.300).
- `pct_bajo_mediana: 0.15` dispara debajo de `mediana × 0,85`.
- Si `n` es menor que `min_muestras`, los criterios estadísticos todavía no disparan.

## Configuración

Ver [config/watchlist.yaml](config/watchlist.yaml), que está comentado. Cada producto hereda `defaults` y puede
sobreescribir cualquier valor. `ml-ofertas validate-config` falla con un mensaje que indica el producto y el campo con problemas.

## Desarrollo

```powershell
pytest -q
ruff check . ; ruff format .
```

Estructura:

```
src/ml_ofertas/
  api/          cliente HTTP (token, reintentos, rate limit) y modelos de respuesta
  criterios/    estrategias de alerta y registro tipo -> clase
  config.py     validación de watchlist.yaml con pydantic
  filtros.py    condición, moneda, palabras excluidas, reputación
  historial.py  DuckDB: observaciones, alertas, avisos de error
  alertas.py    formato y envío por Telegram
  runner.py     flujo de una corrida
  cli.py        ml-ofertas run | stats | validate-config
scripts/        probe_api.py (spike), register_task.ps1
```

## Estado

- Los modelos de respuesta (`src/ml_ofertas/api/models.py`) y las fixtures de `tests/fixtures/api/` están armados a
  partir de la documentación pública. Falta confirmarlos con la salida real de `scripts/probe_api.py`.
- Solo cubre publicaciones asociadas a productos de catálogo. No hay scraping.

## Seguridad

Las credenciales van solo en `.env`, que está en `.gitignore` junto con `data/` y `logs/`. El logging
redacta el client secret, el token de la API y el token del bot aunque aparezcan dentro de una URL o una excepción.
