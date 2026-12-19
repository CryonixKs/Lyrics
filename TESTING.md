# Lyrics Labs — Builds de prueba

> **Rama experimental:** `testing/lyrics-labs`  
> **No es una versión estable ni un lanzamiento oficial.**

Esta rama existe para experimentar con la próxima evolución de Lyrics y recibir pruebas de usuarios voluntarios antes de integrar cambios en la versión estable.

## Objetivos

- Investigar y reducir los problemas de rendimiento y los bloqueos de la interfaz.
- Probar una arquitectura donde **Python siga siendo el núcleo de Lyrics** y HTML, CSS y JavaScript formen la capa de interfaz.
- Evaluar WebView2 y la comunicación entre la interfaz web y Python.
- Investigar la reproducción de vídeos y la aceleración por hardware.
- Corregir la medición de FPS para distinguir entre FPS de Lyrics, frecuencia del monitor y métricas del escritorio.
- Probar cambios visuales y nuevas funciones sin afectar la rama estable.

## Aviso para testers

- Pueden aparecer errores, cierres inesperados, funciones incompletas o cambios frecuentes.
- No utilices esta edición como sustituto de la versión estable.
- Haz una copia de seguridad de tus ajustes y datos importantes antes de probar.
- Informa los errores con pasos claros para reproducirlos.
- No compartas archivos personales, tokens, contraseñas ni información privada en los reportes.

## Cómo reportar un problema

Incluye, cuando sea posible:

1. Sistema operativo y versión.
2. CPU, GPU y memoria RAM.
3. Versión o commit de Lyrics que probaste.
4. Qué estabas haciendo cuando ocurrió el problema.
5. Pasos para reproducirlo.
6. Qué esperabas que ocurriera y qué ocurrió realmente.
7. Si hubo lag, indica si afectó a toda la aplicación, al vídeo o solamente a una animación.
8. Capturas, registros o vídeos de reproducción del error, evitando mostrar información privada.

## Criterio de integración

Los cambios de esta rama **no se integran automáticamente** en `main`. Primero deben revisarse, probarse y aprobarse. La publicación de versiones oficiales requiere autorización del mantenedor del proyecto.

## Importante

Los comentarios de los testers ayudan a detectar problemas, pero no garantizan que una función esté lista para publicarse. La estabilidad y la compatibilidad tienen prioridad sobre añadir funciones rápidamente.
