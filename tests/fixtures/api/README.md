# Fixtures de la API

Estos JSON son **sinteticos**: estan armados a mano con la forma documentada en
developers.mercadolibre.com.ar, porque el spike (`scripts/probe_api.py`) todavia
no se corrio con credenciales reales.

Cuando se corra el probe, sus respuestas quedan en `tests/fixtures/probe/`. El
paso siguiente es reemplazar estos archivos por esas respuestas (solo el `body`)
y ajustar `src/ml_ofertas/api/models.py` si algun campo difiere.
