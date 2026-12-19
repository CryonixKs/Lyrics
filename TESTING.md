# Lyrics Labs — Builds de prueba

> **Rama experimental:** `testing/lyrics-labs`  
> **No es una versión estable ni un lanzamiento oficial.**

Esta rama existe para experimentar con la próxima evolución de Lyrics y recibir pruebas de usuarios voluntarios antes de integrar cambios en la versión estable.

## Objetivos

- Investigar y reducir los problemas de rendimiento y los bloqueos de la interfaz.
- Mantener Python como núcleo y probar HTML, CSS y JavaScript como capa de interfaz.
- Evaluar pywebview con Edge WebView2 y la comunicación entre la interfaz web y Python.
- Investigar la reproducción de vídeos y la aceleración por hardware.
- Distinguir los FPS de la interfaz, la frecuencia del monitor y las métricas de presentación del escritorio.
- Probar cambios visuales y nuevas funciones sin afectar la rama estable.

## Obtener Lyrics Labs

1. Abre la pestaña **Actions** del repositorio.
2. Selecciona el workflow **Build Lyrics Labs (Experimental)**.
3. Abre la ejecución más reciente que haya terminado correctamente.
4. Descarga el artefacto `Lyrics-Labs-0.1.0-Windows` y extrae la carpeta.
5. Ejecuta `Lyrics Labs.exe` desde la carpeta extraída.

El artefacto de Actions es temporal y puede caducar. No compartas una copia antigua como si fuera la versión más reciente. El equipo debe distribuir builds identificadas por su versión y commit.

## Aviso para testers

- Pueden aparecer errores, cierres inesperados, funciones incompletas o cambios frecuentes.
- No utilices esta edición como sustituto de la versión estable.
- Mantén Lyrics Labs en una carpeta separada de Lyrics Stable.
- Haz una copia de seguridad de tus ajustes y datos importantes antes de probar otras builds.
- Informa los errores con pasos claros para reproducirlos.
- No compartas archivos personales, tokens, contraseñas ni información privada en los reportes.

## Cómo reportar un problema

Incluye, cuando sea posible:

1. Sistema operativo y versión.
2. CPU, GPU y memoria RAM.
3. Versión y commit de Lyrics Labs.
4. Qué estabas haciendo cuando ocurrió el problema.
5. Pasos para reproducirlo.
6. Qué esperabas que ocurriera y qué ocurrió realmente.
7. Si hubo lag, indica si afectó a toda la aplicación, al vídeo o solamente a una animación.
8. Capturas, registros o vídeos del error, evitando mostrar información privada.

## Criterio de integración

Los cambios de esta rama **no se integran automáticamente** en `main`. Primero deben revisarse, probarse y aprobarse. La publicación de versiones oficiales requiere autorización del mantenedor del proyecto.

## Importante

Los comentarios de los testers ayudan a detectar problemas, pero no garantizan que una función esté lista para publicarse. La estabilidad y la compatibilidad tienen prioridad sobre añadir funciones rápidamente.
