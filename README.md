# Pulso

Monitor de consola para Windows. Muestra el uso de CPU, memoria y disco del sistema, junto con el consumo de OpenAI registrado por Codex en esta PC.

Ejecuta `pulso` en Warp o PowerShell. Usa **1**, **2**, **3** o **4** para cambiar entre 7 días, 30 días, 90 días y todo el historial. **M** cambia la meta mensual. **Q** o **Esc** cierra el panel.

**P** alterna entre el panel y la vista de PC, que incluye hasta doce procesos ordenados por RAM. **H** abre o cierra el mapa horario ampliado. Los dos gráficos se muestran lado a lado en ventanas de al menos 84 columnas. En ventanas pequeñas, **H** permite ver el mapa completo.

Un resumen sin tarjetas abre el período con tokens de entrada y su porcentaje servido desde caché, tokens de salida con el promedio por turno, tareas (sesiones con consumo) y tiempo de agente. Las cuatro cifras comparten el mismo lenguaje de filas y líneas finas de Proyectos y Modelos, e indican la variación frente al período anterior cuando hay registros y una base mayor que cero. El tiempo de agente suma, por turno, lo transcurrido entre su inicio y su último reporte de tokens.

En "Tokens por día" las barras de entrada suben desde la línea base y las de salida cuelgan de ella, cada serie con su propia escala y su pico a la izquierda. El mapa agrupa la suma de tokens de entrada y salida por día de semana y hora local, con una escala de color de raíz cuadrada que va de azul a amarillo. "Modelos" muestra el reparto del consumo en una línea apilada y, por modelo, entrada, salida y tareas. En la meta mensual, la marca vertical señala cuánto del mes ha transcurrido.

Proyectos incluye únicamente sesiones ejecutadas dentro de repositorios Git locales. Usa el nombre del remoto `origin` cuando existe —por ejemplo, el nombre real del repositorio de GitHub— y deja fuera carpetas sueltas de documentos. Los nombres subrayados son enlaces a la raíz local: en terminales compatibles, `Ctrl+clic` abre la carpeta. Si varias rutas comparten el mismo nombre, Pulso omite el enlace para no abrir una ubicación ambigua.

En ventanas de al menos 84 columnas, cada ejecución muestra en la esquina superior izquierda un Pokémon elegido al azar entre los 151 de `pokemon.json`. Son los iconos de la séptima generación del repositorio de sprites de PokeAPI, convertidos a filas con paleta. Los personajes pertenecen a Nintendo, Game Freak y Creatures.

Los colores están pensados para un terminal de fondo oscuro con color verdadero.

El modo interactivo deja una fila libre arriba y tres columnas de margen a cada lado. La fecha y los filtros de período ocupan filas distintas. Tokens, Agentes, Proyectos y Modelos mantienen separación visual entre secciones. En el pie, CPU, RAM y la primera GPU NVIDIA conservan un historial móvil de 60 segundos con escala fija de 0 a 100%; el disco del sistema usa una barra de capacidad estática. Cada métrica separa su porcentaje de una segunda línea descriptiva: modelo de CPU, capacidad y generación DDR de la RAM, modelo de GPU, y espacio usado frente al total del disco. La GPU se consulta mediante `nvidia-smi` y muestra un guion cuando no está disponible.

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
