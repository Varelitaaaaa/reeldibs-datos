# reeldibs-datos

Datos públicos de la app Reeldibs (qué peli o serie ver en grupo, España). La app descarga los JSON de
`https://raw.githubusercontent.com/Varelitaaaaa/reeldibs-datos/main/www/data/<archivo>`.

## Qué hay (`www/data/`)

| Archivo | Contenido | Origen | Se actualiza |
|---|---|---|---|
| `cines.json` | Cines por provincia (52) | OpenStreetMap (`scripts/cines_osm.py`) fusionado con los cines ya existentes | Lunes |
| `quiz_auto.json` | Quizzes por película y banco cinéfilo | Wikidata (`scripts/wikidata_quiz.py`) | Diario |
| `quiz.json`, `votos.json` | Datos propios de la app | Reeldibs | A mano |

Los workflows están en `.github/workflows/` y también se pueden lanzar a mano (Actions > Run workflow).
El catálogo de plataformas no está aquí: lo sirve el servidor de la app.

## Licencias

- **Wikidata**: CC0, sin restricciones.
- **OpenStreetMap**: `cines.json` es una base de datos derivada de OpenStreetMap (© colaboradores de OpenStreetMap) y se publica con
  la misma licencia, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). La app muestra la atribución donde salen los cines.
