# Uso de la API de Mercado Libre

Este documento describe qué hace la aplicación con la API, para la revisión de la app en el DevCenter.

## Propósito

**ml-ofertas** es una herramienta personal, sin fines comerciales, que monitorea el precio de una lista
corta de productos de catálogo de Mercado Libre Argentina (hoy entre 4 y 10) y le avisa a su único usuario,
el dueño de la app, por un bot privado de Telegram cuando aparece una oferta con un precio muy por
debajo del habitual. El aviso incluye el link a la publicación en Mercado Libre, donde se hace cualquier compra.

## Qué hace y qué no

| Hace | No hace |
|---|---|
| Lee productos de catálogo y sus ofertas públicas | No compra, no publica, no pregunta ni modifica nada |
| Guarda localmente el historial de precios para comparar | No accede a datos de compradores ni a cuentas de terceros |
| Manda un aviso privado al dueño de la app | No redistribuye, publica ni revende los datos |
| Usa solo la API oficial con token de aplicación | No hace scraping ni usa endpoints no documentados |

## Autenticación

Token de aplicación con `POST /oauth/token` y `grant_type=client_credentials`. El token se guarda en un archivo
local fuera del control de versiones y se renueva solo cuando vence. No usa el flujo de autorización de usuarios.
No se piden permisos de escritura.

## Endpoints

| Endpoint | Para qué |
|---|---|
| `GET /products/search?site_id=MLA&q=...&status=active` | Encontrar los productos de catálogo de cada búsqueda configurada |
| `GET /products/{product_id}` | Nombre del producto cuando se fijan IDs de catálogo en la config |
| `GET /products/{product_id}/items` | Ofertas de vendedores para ese producto: precio, precio original, moneda, condición, vendedor, envío |
| `GET /users/{seller_id}` | Opcional: solo el nivel de reputación pública del vendedor, si se activa el filtro de reputación mínima. Se cachea por corrida |

## Volumen y buenas prácticas

- Frecuencia: una corrida cada 30 minutos por defecto (configurable, mínimo 5).
- Por producto monitoreado: 1 búsqueda y hasta 5 productos de catálogo, con 1 o 2 páginas de ofertas cada uno.
  Para una lista de 5 productos son del orden de 30 a 60 requests por corrida, o sea unos 1.500 a 3.000 por día.
- Pausa configurable entre requests (0,5 s por defecto); nunca hay requests en paralelo.
- Ante HTTP 429 o 5xx reintenta con backoff exponencial y respeta `Retry-After`. Ante 4xx no reintenta.
- Si la corrida falla entera, se detiene y avisa al dueño como máximo una vez por día.

## Datos almacenados

En un archivo DuckDB local (`data/historial.duckdb`), en la computadora del dueño:
fecha y hora, producto configurado, `product_id`, `item_id`, `seller_id`, precio, precio original, moneda,
condición, envío gratis sí o no, link a la publicación y si la oferta pasó los filtros.
No se guardan datos personales; `seller_id` se usa solo para el filtro de reputación.

## Seguridad

- Client ID, Client Secret y token del bot de Telegram viven solo en un archivo `.env` local, fuera del repositorio.
- Los logs redactan cualquier secreto o token.
- El código es abierto en este repositorio.
