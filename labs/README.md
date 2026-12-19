# Lyrics Labs 0.1.1

Prototipo experimental e independiente. Esta etapa valida una arquitectura con Python como núcleo y HTML/CSS/JavaScript como interfaz, usando pywebview con Edge Chromium en Windows.

## Requisitos

- Windows 10/11.
- Python 3.10 o posterior para ejecutar desde el código fuente.
- Microsoft Edge WebView2 Runtime.
- Las dependencias Python están fijadas en `requirements-labs.txt`; se usa pywebview 4.4.1 para evitar la regresión de inicialización de Python.NET observada con pywebview 6.1.

## Ejecutar desde el código fuente

Desde la raíz del repositorio:

~~~powershell
py -m pip install -r requirements-labs.txt
py labs/app.py
~~~

## Compilar

Desde la raíz del repositorio:

~~~powershell
powershell -ExecutionPolicy Bypass -File .\build_labs.ps1
~~~

El resultado es un único archivo `dist/Lyrics Labs.exe`. La compilación verifica primero que Python.NET pueda inicializarse y falla si PyInstaller produce una carpeta `_internal` en lugar de un ejecutable único.

## Aislamiento

- No importa módulos de la aplicación estable.
- No modifica version.json ni el actualizador estable.
- No comparte archivos de configuración con Lyrics Stable.
- No publica ni instala actualizaciones.
- No debe distribuirse como versión estable.

## Alcance actual

- Ventana nativa Python mediante pywebview.
- Interfaz local HTML/CSS/JavaScript.
- Puente explícito JavaScript ↔ Python.
- Métricas de CPU y RAM mediante psutil.
- Contador de FPS del ciclo de animación de esta interfaz.

**El contador de FPS de esta prueba no mide los FPS del escritorio de Windows.** La medición del escritorio requiere instrumentación separada y se implementará después de validar esta base.

## Próximas pruebas

1. Confirmar que Edge WebView2 Runtime inicia correctamente.
2. Comparar RAM/CPU frente a la interfaz Qt actual en condiciones equivalentes.
3. Probar respuesta de controles y estabilidad durante varias horas.
4. Probar vídeo y aceleración por hardware en una etapa separada.
5. Investigar métricas de presentación del escritorio mediante APIs de Windows/ETW.
