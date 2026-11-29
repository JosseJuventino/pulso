# Pulso

Monitor de consola para Windows. Muestra el uso de CPU, memoria y disco del sistema, junto con el consumo de OpenAI registrado por Codex en esta PC.

Ejecuta `pulso` en Warp o PowerShell. Usa **1**, **2**, **3** o **4** para cambiar entre 7 días, 30 días, 90 días y todo el historial. **M** cambia la meta mensual. **Q** o **Esc** cierra el panel.

**P** alterna entre el panel y la vista de PC, que incluye los cinco procesos que más RAM ocupan. **H** abre o cierra el mapa horario ampliado. Los dos gráficos se muestran lado a lado en ventanas de al menos 84 columnas. En ventanas pequeñas, **H** permite ver el mapa completo.

Las barras claras muestran tokens de entrada y las azules, tokens de salida. Ambas series usan su propia escala y muestran su pico. Las tarjetas comparan con el período anterior cuando hay registros y una base mayor que cero. El mapa agrupa la suma de tokens de entrada y salida por día de semana y hora local. Las minigráficas de sesiones y turnos cuentan identificadores distintos por día.

~~~powershell
pulso --resumen
pulso --dias 7
pulso --pc
pulso --meta 5000000 --resumen
pulso --meta 0 --resumen
~~~

La meta suma entrada y salida del mes calendario local. La caché ya forma parte de la entrada. La meta sirve para seguimiento personal y no bloquea peticiones. La cuota de Codex aparece con la hora de su último reporte. Se marca cuando la ventana ya venció.

El programa lee los eventos de uso de `sessions` y `archived_sessions` en `CODEX_HOME` o en `%USERPROFILE%\.codex`. Las sesiones cuentan cuando tienen consumo en el período. Los turnos se cuentan por identificador disponible. El historial refleja los archivos presentes en este equipo. La facturación de la API de OpenAI y los chats de la web quedan fuera de este cálculo. El programa funciona sin red y guarda la meta en `%LOCALAPPDATA%\Pulso\config.json`.

## Ejecutar desde el código fuente

Con Python 3.11 o posterior en Windows, abre PowerShell en la carpeta del proyecto y ejecuta

~~~powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\pulso.cmd
~~~
