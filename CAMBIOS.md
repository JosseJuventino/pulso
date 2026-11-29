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
