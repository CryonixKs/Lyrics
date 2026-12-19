# Lyrics Labs 0.1.2

Prototipo experimental e independiente. Esta etapa valida una arquitectura con Python como núcleo y HTML/CSS/JavaScript como interfaz, usando pywebview con Edge Chromium en Windows.

## Requisitos

- Windows 10/11.
- Python 3.10 o posterior para ejecutar desde el código fuente.
- Microsoft Edge WebView2 Runtime.
- Dependencias fijadas en `requirements-labs.txt`; pywebview 4.4.1 se mantiene para evitar la regresión de inicialización de Python.NET observada con pywebview 6.1.

## Ejecutar desde el código fuente

Desde la raíz del repositorio:

~~~powershell
py -m pip install -r requirements-labs.txt
py labs/app.py
~~~

## Compilar

~~~powershell
powershell -ExecutionPolicy Bypass -File .\build_labs.ps1
~~~

El resultado es un único archivo `dist/Lyrics Labs.exe`. La compilación verifica Python.NET y ejecuta las pruebas antes de empaquetar.

## Aislamiento

- No importa módulos de la aplicación estable.
- No modifica version.json ni el actualizador estable.
- No comparte archivos de configuración con Lyrics Stable.
- No publica ni instala actualizaciones.
- No debe distribuirse como versión estable.

## Diagnósticos 0.1.2

- CPU total del sistema y CPU del proceso Lyrics Labs, por separado.
- RAM total del sistema y memoria residente (RSS) del proceso Lyrics Labs, por separado.
- CPU de proceso normalizada respecto a la capacidad total del equipo.
- Gráficas locales con historial reciente de CPU y RAM.
- Actualización de métricas cada 1.5 segundos.
- Contador de FPS del ciclo de animación de esta interfaz.

**El contador de FPS de esta prueba no mide los FPS del escritorio de Windows.** La medición del escritorio requiere instrumentación separada.

## Interpretación

- La CPU del sistema mide la utilización global reportada por psutil.
- La CPU de Labs mide el consumo del proceso, dividido por el número de procesadores lógicos para expresarlo como porcentaje de la capacidad total del equipo.
- La RAM de Labs muestra memoria residente (RSS) en MB y su porcentaje aproximado de la memoria física total.
- Las gráficas mantienen una ventana móvil de las últimas 36 muestras.
