# Cartelera de Valencia

Página personal con las sesiones de cine de Valencia, con filtro por día, cine, versión y hora, más precios y descuentos. Se actualiza sola cada noche con GitHub Actions y se publica con GitHub Pages.

## Puesta en marcha (unos 10 minutos)

1. En GitHub, crea un repositorio **público** nuevo (por ejemplo `cartelera`). Los repositorios públicos pueden usar Pages gratis.
2. Sube todos los archivos de esta carpeta, incluida la carpeta oculta `.github`. La forma más segura es con git:
   ```
   git init -b main
   git add .
   git commit -m "Primera versión"
   git remote add origin https://github.com/TU_USUARIO/cartelera.git
   git push -u origin main
   ```
   Si prefieres la web de GitHub, crea el archivo `.github/workflows/update.yml` con "Add file > Create new file" y pega su contenido.
3. En **Settings > Actions > General > Workflow permissions**, elige **Read and write permissions** y guarda.
4. En **Settings > Pages**, elige **Deploy from a branch**, rama `main` y carpeta `/ (root)`.
5. En la pestaña **Actions**, abre **Actualizar cartelera** y pulsa **Run workflow**. Tarda un par de minutos.
6. Abre `https://TU_USUARIO.github.io/cartelera/`. A partir de ahí se actualiza cada noche (02:30 UTC, es decir, 03:30 o 04:30 en Valencia).

## Si algo falla

- Abre la ejecución en **Actions** y mira el registro del paso **Recoger sesiones**. Dice cuántas sesiones ha encontrado por cine y cuáles no ha localizado.
- Si termina con `ERROR: no se ha conseguido ninguna sesión`, Sensacine habrá cambiado algo. Copia el registro y pásaselo a Claude para ajustar el script. Si hay archivos en la carpeta `debug/`, también sirven.
- Si un cine sale como no encontrado, edita la lista `CINES` de `scraper/scrape.py` y fija su identificador con `"sensacine_id": "E0000"` (lo ves en la URL de su página en Sensacine).

## Qué editar

- **Cines que se recogen:** lista `CINES` en `scraper/scrape.py`.
- **Precios y descuentos:** lista `CINES` dentro de `index.html`.
- **Hora de la actualización:** línea `cron` de `.github/workflows/update.yml` (en UTC).

## Aviso

Los datos de sesiones se obtienen de Sensacine. Su web puede prohibir el acceso automático en sus condiciones de uso y puede cambiar su diseño en cualquier momento, lo que rompería el script. El script espera 1,5 segundos entre peticiones para no sobrecargar el servidor. Úsalo solo para uso personal.
