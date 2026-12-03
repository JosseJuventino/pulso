# Pulso

Monitor de consola para Windows que combina métricas de CPU, memoria, disco y GPU con el consumo local de agentes de IA registrado por Codex y Claude Code.

Pulso funciona sin red: lee los archivos que ya existen en el equipo, agrega su consumo por período y dibuja un panel adaptable para terminales de fondo oscuro con color verdadero.

## Clonar y ejecutar

Requisitos:

- Windows 10 u 11.
- Git.
- Python 3.11 o posterior.
- PowerShell, Warp u otra terminal compatible con ANSI y color verdadero.

En PowerShell:

```powershell
git clone https://github.com/JosseJuventino/pulso.git
cd pulso
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\pulso.cmd
```

No es necesario activar el entorno virtual: `pulso.cmd` usa directamente `.venv\Scripts\python.exe`.

## Uso

En el panel interactivo:

- `1`, `2`, `3` y `4` cambian entre 7 días, 30 días, 90 días y todo el historial.
- `P` alterna entre la actividad de agentes y la vista de hardware y procesos.
- `Q` o `Esc` cierran el panel.
- En terminales compatibles, `Ctrl+clic` abre la carpeta de un proyecto subrayado.

También se puede imprimir una captura y salir:

```powershell
.\pulso.cmd --resumen
.\pulso.cmd --dias 7 --resumen
.\pulso.cmd --pc --resumen
```

`--dias` acepta `7`, `30`, `90` o `0`; el valor `0` incluye todo el historial disponible.

### Datos que lee

- Codex: `sessions` y `archived_sessions` dentro de `CODEX_HOME` o `%USERPROFILE%\.codex`.
- Claude Code: `projects` dentro de `CLAUDE_CONFIG_DIR` o `%USERPROFILE%\.claude`.
- Proyectos: el repositorio Git padre de cada sesión y, cuando existe, el nombre del remoto `origin`.
- PC: `psutil` para CPU, memoria, disco y procesos; `nvidia-smi` para la primera GPU NVIDIA.

La caché ya forma parte de los tokens de entrada. El historial refleja únicamente los archivos locales: no incluye facturación de la API ni conversaciones de la web. Si `nvidia-smi` no está disponible, la GPU aparece sin datos.

## Arquitectura

[Abrir el diagrama autocontenido](docs/architecture.html).

![Arquitectura de Pulso](docs/architecture.png)

El flujo principal es: archivos JSONL → `usage.py` → `pulso.py` → `views.py` → `screen.py` → terminal. Las métricas de Windows entran en paralelo durante el ciclo de actualización.

## Desarrollar nuevas funcionalidades

### Preparar una rama

```powershell
git switch -c feature/nombre-corto
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s . -p "test_*.py"
```

### Elegir el punto de cambio

| Archivo | Responsabilidad | Cámbialo cuando… |
|---|---|---|
| `usage.py` | Descubrimiento, lectura incremental y agregación de sesiones | agregues una fuente, métrica o agrupación de uso |
| `pulso.py` | CLI, ciclo de actualización, navegación y estado | agregues una opción, tecla, página o dato compartido |
| `views.py` | Composición visual, gráficas y métricas de la PC | cambies contenido, formato o disposición del panel |
| `screen.py` | Lienzo ANSI, redimensionado y repintado diferencial | cambies el comportamiento de pantalla de bajo nivel |
| `test_pulso.py` | Casos de uso, lectores, CLI y vistas | cambies comportamiento funcional |
| `test_screen.py` | Límites de terminal, enlaces y repintado | cambies presentación o manejo de pantalla |

### Flujo recomendado

1. Añade o ajusta una prueba que describa el comportamiento nuevo.
2. Implementa el cambio en el módulo responsable y evita mezclar lectura, agregación y presentación.
3. Ejecuta toda la suite:

   ```powershell
   .\.venv\Scripts\python.exe -m unittest discover -s . -p "test_*.py"
   ```

4. Comprueba una salida no interactiva:

   ```powershell
   .\pulso.cmd --dias 7 --resumen
   .\pulso.cmd --pc --resumen
   ```

5. Recorre el panel en una terminal real y prueba al menos un ancho estrecho y uno amplio, las teclas `1`–`4`, `P`, `Q` y el redimensionado de la ventana.

### Reglas que conviene preservar

- Mantén la aplicación sin llamadas de red.
- Usa fechas locales al asignar eventos a un día.
- Conserva la lectura incremental: un refresco no debe volver a contar eventos ya procesados.
- Aísla las pruebas de los historiales reales pasando una raíz temporal a `Usage`.
- Verifica que las vistas no excedan el ancho ni la altura de la terminal.
- No conviertas `nvidia-smi` en requisito: la integración de GPU debe seguir siendo opcional.

Al terminar, actualiza este README y el [diagrama de arquitectura](docs/architecture.html) si cambió el flujo entre módulos o fuentes de datos.
