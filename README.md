# reeldibs-datos

Datos públicos de la app Reeldibs (qué peli o serie ver en grupo, España). La app descarga los JSON de
`https://raw.githubusercontent.com/Varelitaaaaa/reeldibs-datos/main/www/data/<archivo>`.

## Qué hay (`www/data/`)

| Archivo | Contenido | Origen | Se actualiza |
|---|---|---|---|
| `catalogo.json` | Películas y series con plataformas de España | Items curados a mano + Streaming Availability API (`scripts/plataformas.py`) | Diario |
| `cines.json` | Cines por provincia (52) | OpenStreetMap (`scripts/cines_osm.py`) fusionado con los cines ya existentes | Lunes |
| `quiz_auto.json` | Quizzes por película y banco cinéfilo | Wikidata (`scripts/wikidata_quiz.py`) | Diario |
| `quiz.json`, `sesiones.json`, `votos.json` | Datos propios de la app | Reeldibs | A mano |

Los workflows están en `.github/workflows/` y también se pueden lanzar a mano (Actions > Run workflow).
Los items del catálogo con id `cN` son curados y nunca se borran; los demás llevan el id de la API.

## Licencias

- **Wikidata**: CC0, sin restricciones.
- **OpenStreetMap**: `cines.json` es una base de datos derivada de OpenStreetMap (© colaboradores de OpenStreetMap) y se publica con
  la misma licencia, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). La app muestra la atribución donde salen los cines.
- **Streaming Availability API**: permite el uso comercial en una app, con atribución, pero prohíbe publicar los datos como base de datos.
  Lo que venga de ella no debe guardarse en este repositorio público.

## Poner el secreto SA_KEY

1. Consigue una clave de [Streaming Availability en RapidAPI](https://rapidapi.com/movie-of-the-night-movie-of-the-night-default/api/streaming-availability).
2. En GitHub: repositorio > **Settings > Secrets and variables > Actions > New repository secret**.
3. Nombre `SA_KEY`, valor la clave. Sin el secreto, `plataformas.yml` no hace nada.

El primer recorrido completo se hace por tandas (`SA_MAX_REQ`, por defecto 900 peticiones por ejecución) y se
reanuda solo al día siguiente (`scripts/cache/sa_estado.json`); después solo procesa altas y bajas.
