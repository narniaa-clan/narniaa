# Registro de ataques · NARNIAA

Registro automático de los ataques del clan NARNIAA (`#2GRV9J08V`) en Clash of Clans:
guerras, Liga de Guerras de Clanes e incursiones de la capital.

GitHub Actions consulta la API oficial del juego cada hora, guarda el historial en `historial.sql`
y publica el reporte en GitHub Pages.

- **Reporte:** el link de GitHub Pages de este repositorio (Settings → Pages).
- **Ejecutar ahora:** pestaña Actions → «Registro de ataques» → Run workflow.
- La clave de la API está guardada como secreto `COC_API_KEY` (Settings → Secrets and variables → Actions)
  y tiene que permitir la IP `45.79.218.79` (se usa el proxy de RoyaleAPI).
