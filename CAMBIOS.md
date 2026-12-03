# Rediseño de Pulso · 28 de noviembre de 2026

| Acción | Motivo y comprobación |
|---|---|
| Medir la versión instalada y guardar su estado en Git | La lectura inicial de cinco archivos tardó 60 ms y el resumen, 0.3 ms en una medición local. Se conservó Python. |
| Escribir pruebas con sesiones de ejemplo | Antes del cambio fallaron las pruebas de horas locales, comparación entre períodos y contenido del panel. |
| Separar lectura, agregación y presentación | Las sesiones se leen de forma incremental. Los totales se actualizan cada cinco segundos en el panel y al cambiar de período. |
| Construir las vistas de actividad y PC | Se verificaron las tarjetas, las dos escalas de tokens, las teclas de navegación, el mapa semanal, la vista de procesos y dos anchos de terminal. |
| Comprobar el cálculo de incrementos | Mutator encontró dos variantes supervivientes. Se añadió un caso con caché constante y eventos repetidos. Se detectaron las tres mutaciones seleccionadas de esta función. En Windows se usaron copias aisladas para los trabajadores de Mutator. |
| Revisar el código con las herramientas de ub-mode | Pasaron nueve pruebas. Crapper dio un máximo de 9.8 y Dryer no encontró duplicación al umbral de 0.8 en los tres módulos de la aplicación. |
| Verificar la instalación y empaquetar | Se ejecutó el comando instalado con estadísticas reales y se generó una vista previa del panel. Se conservó el historial en la rama local main. El proyecto carecía de un remoto configurado. |

## Ajuste de pantalla en Warp

Se reprodujeron dos problemas de tamaño con pruebas: el diseño anterior ocupaba 30 filas en una ventana de 14 y aprovechaba solo 21 en una ventana de 34. El panel ahora mide el área disponible, reserva margen lateral y distribuye las filas entre los gráficos. El modo compacto mantiene las métricas y los atajos a la vista.

El dibujo interactivo compara cada fila con la anterior y escribe los cambios juntos usando posiciones absolutas. Una vista idéntica genera cero escrituras. Se verificaron el borrado de filas sobrantes, el redimensionado y la restauración de la pantalla al salir. Pasaron 13 pruebas. También se abrió la aplicación en Warp y se recorrieron las vistas principal, horaria y de PC. La vista principal aprovechó las 39 filas disponibles.

## Rediseño visual · 3 de diciembre de 2026

La interfaz adopta el estilo de linecast: paneles de borde fino, una barra superior con el período y la hora, y una barra inferior con el estado de la PC y los atajos. Los tokens de entrada se dibujan como columnas braille con degradado sobre un fondo que marca los fines de semana, y comparten eje con una franja de sesiones y las barras de salida. El mapa horario usa celdas contiguas con degradado de azul a amarillo y rotula la hora pico. Modelos, meta mensual y medidores de la PC usan barras con degradado sobre una pista fina. Pasaron las 13 pruebas y se revisaron capturas de las vistas principal, horaria, de PC, estrecha y compacta generadas con los datos reales. Falta recorrerlo en vivo dentro de Warp.

## Tarjetas, tiempo de agente y sprite · 3 de diciembre de 2026

El panel pasa a un diseño sin marcos: cuatro tarjetas con minigráfica (entrada, salida, tareas y tiempo de agente), barras espejadas de tokens por día, mapa horario con celdas separadas, modelos con línea apilada de reparto y tareas por modelo. El lector registra ahora la duración de cada turno, desde su registro de contexto hasta su último reporte de tokens, y calcula el máximo de turnos simultáneos. Un Pokémon al azar ocupa la esquina superior izquierda en cada ejecución. La sección de agentes del diseño de referencia quedó fuera porque Pulso solo lee sesiones de Codex. Pasaron las 13 pruebas y se revisaron capturas con datos reales. Falta recorrerlo en vivo dentro de Warp.

## Jerarquía unificada · 3 de diciembre de 2026

Resumen y Agentes adoptan el lenguaje abierto de Proyectos y Modelos: filas sin superficies sólidas, divisores finos, cifras tabulares y barras discretas. Los gráficos dejan de crecer indefinidamente y el espacio restante se reserva para mostrar hasta doce proyectos y modelos por columna. En ventanas estrechas, las listas también reciben las filas adicionales disponibles antes de ampliar el gráfico. La cuota de Codex pasa al encabezado de Agentes para conservarla sin recurrir a una tarjeta. Pasaron las 12 pruebas y se revisó una captura con datos locales.

El bloque de identidad incorpora aire antes del resumen sin aumentar la altura cuando el Pokémon ya ocupa esas filas. Los nombres de proyecto conservan ahora su ruta completa y emiten hipervínculos de terminal para abrir la carpeta con `Ctrl+clic`; los nombres asociados a más de una ruta permanecen sin enlace para evitar ambigüedad. Pasaron las 13 pruebas.

Toda la interfaz se separa una fila del borde superior de la consola. Proyectos deja de inferirse del último segmento de cualquier `cwd`: ahora busca el repositorio Git padre más cercano, toma el nombre de su remoto `origin` cuando está disponible y excluye carpetas de documentos que no pertenecen a un repositorio.

El lienzo interactivo reserva tres columnas simétricas a cada lado. El encabezado de Resumen elimina la nota redundante de comparación y el pie incorpora gráficas de CPU y RAM con escala fija de 0 a 100% e historial móvil de 60 segundos, conservado al cambiar de vista.

El monitor inferior crece a tres filas de gráfica y tres columnas iguales: CPU, RAM y la primera GPU NVIDIA. La utilización de GPU se obtiene con `nvidia-smi`, sin añadir dependencias, y degrada a un estado sin datos si la herramienta o el dispositivo no están disponibles.

Los encabezados del monitor muestran ahora el modelo compacto de CPU, la capacidad y tipo DDR de la memoria, y el modelo de GPU junto a sus porcentajes. Tokens, Agentes, Proyectos y Modelos ganan separación vertical en la disposición estrecha y un canal horizontal más amplio cuando se muestran en paralelo.

El disco del sistema se suma como cuarta columna con porcentaje, espacio usado y capacidad total. Las cuatro métricas separan el detalle del encabezado y amplían la gráfica a cuatro filas para hacer más visibles las variaciones del historial.

Disco deja de representarse como serie temporal y pasa a una barra estática de capacidad, acompañada por espacio usado, total y libre. En el encabezado, la fecha queda separada de los filtros, que ganan una fila propia rotulada como Período.
