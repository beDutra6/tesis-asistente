# tesis-asistente

Vault local para una monografía de Medicina Intensiva (traqueostomía percutánea guiada por FBC, 63 casos).
Convierte historias clínicas en PDF a texto **anonimizado**, permite que una IA extraiga variables con página de
origen, calcula APACHE II / SAPS 3 / SOFA / SOFA 2 / PaFi / IMC y exporta un dataset. Funciona con cualquier IA: CLI + archivos,
y un plugin de Claude (MCP + skills) arriba.

## Carpetas

| Carpeta | Contenido | ¿La ve la IA? |
|---|---|---|
| `~/TesisPrivado` | `originales/` (PDF), `claves.csv` (001 ↔ paciente), `anonimizacion.yaml` | **Nunca** |
| `~/TesisVault` | `tesis.sqlite` (texto anonimizado + variables), `diccionario.yaml`, `INSTRUCCIONES.md`, `exportes/` | Sí |

Se cambian con `TESIS_VAULT` / `TESIS_PRIVADO` o `--vault` / `--privado`.

## Instalación

Requiere [uv](https://docs.astral.sh/uv/) (instala Python y dependencias solo). Los instaladores de
`instalar/` lo ponen y dejan el programa listo:

```bash
# Mac
curl -LsSf https://raw.githubusercontent.com/beDutra6/tesis-asistente/main/instalar/mac.sh | sh
```
```powershell
# Windows
irm https://raw.githubusercontent.com/beDutra6/tesis-asistente/main/instalar/windows.ps1 | iex
```

**Plugin de Claude:** en Claude Desktop → Customize → Browse plugins → Personal → **+** → Add marketplace from
GitHub → URL de este repo → instalar `tesis-asistente`.

**Solo CLI:** `uv tool install git+https://github.com/beDutra6/tesis-asistente` → comando `tesis`.

## Para el médico

Ver [INSTALAR.md](INSTALAR.md): un solo mensaje en modo Cowork instala todo; después, en una conversación nueva, "Empezar"
arranca la bienvenida, que arma las carpetas y lo guía paso a paso. Después alcanza con pedir "extraé los datos del paciente 5".

## Uso

```bash
tesis init                      # crea las dos carpetas
# copiar los PDF a ~/TesisPrivado/originales
tesis ingestar                  # extrae, anonimiza, guarda (motor rápido; --motor docling para tablas/escaneados)
tesis pacientes                 # estado de cada paciente
tesis mapa 1                    # índice de páginas del Paciente 001
tesis buscar "traqueostomía" --paciente 1
tesis leer 1 30 40              # páginas 30 a 40
tesis diccionario               # variables y reglas
tesis guardar 1 datos.json      # {"bloque.variable": {"valor": ..., "pagina": "34", "nota": "..."}}
tesis marcar 1 completo         # calcula puntajes
tesis reporte                   # calidad de todos
tesis consultar "SELECT clave, valor, count(*) FROM datos GROUP BY 1,2"
tesis exportar                  # exportes/dataset.xlsx, dataset.json, resumenes/
```

### Cómo organizar los PDF en `originales/`

- **Un PDF por paciente:** se ingresa tal cual.
- **Varios PDF del mismo paciente** (historia + descripción operatoria): se unen en una sola historia si
  - tienen el mismo nombre y la parte lleva un agregado entre paréntesis: `Historia.pdf` + `Historia (DO).pdf`, o
  - están juntos en una subcarpeta propia del paciente.
  El archivo principal (sin paréntesis, o el más grande) va primero y las partes al final.
- **Referencias** (por ejemplo, un registro de complicaciones hecho a mano para comparar): no se ingresan si
  están en `originales/referencias/` o si su nombre empieza con "Registro".

### Planilla de paraclínicas (Excel)

`tesis paraclinicas` (o la herramienta `cargar_paraclinicas`) lee los `.xlsx` de `originales/` con Hb, leucocitos,
plaquetas, creatininemia, BT, TP e INR, al ingreso y el día de la TQT. Une cada fila con su paciente por la
cédula, en la computadora, y al Vault pasan solo los números. Reconoce los dos momentos por títulos, columnas,
hojas, renglones o fechas; si no puede saberlo, pregunta. No pisa lo leído de la historia ni lo corregido a mano.
Se vuelve a aplicar sola al ingresar historias nuevas.

El MCP (`tesis-mcp`) expone las mismas operaciones como herramientas.

## Desarrollo

```bash
uv venv && uv pip install -e '.[dev]'
.venv/bin/pytest            # prueba completa con historias ficticias (tests/ficticias.py)
```

**Nunca** commitear PDFs, `.sqlite` ni las carpetas del Vault (ver `.gitignore`).
