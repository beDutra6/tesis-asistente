"""Genera historias clínicas FICTICIAS en PDF, con formato parecido a Geo Salud, para probar el flujo.
Todos los nombres, documentos y datos son inventados."""
from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

CASOS = [
    {
        "archivo": "HC_gonzalez.pdf",
        "encabezado": ["Nombre: GONZÁLEZ PÉREZ, María Inés    C.I.: 3.456.789-1    Historia: 1234567",
                       "Fecha de nacimiento: 14/03/1958    Sexo: F    Teléfono: 099 123 456"],
        "paginas": [
            ["INGRESO A UCI", "Fecha de ingreso: 10/05/2023",
             "Domicilio: Av. Italia 1234, Montevideo",
             "Hijo: Carlos Martínez (contacto)",
             "Paciente de 65 años, HTA, diabetes. Ingresa por neumonía grave con insuficiencia respiratoria.",
             "Primeras 24 h: T 38,7 °C, PAM 62 mmHg, FC 118 lpm, FR 30 rpm.",
             "Gasometría: FiO2 0,6, PaO2 70 mmHg, PaCO2 45 mmHg, pH 7,30.",
             "Na 138, K 4,2, creatinina 1,6 mg/dL, sin insuficiencia renal aguda.",
             "Hto 36 %, leucocitos 16.500. Glasgow previo a sedación 15. Ingreso médico.",
             "Peso 78 kg, talla 165 cm. IOT y VM el 10/05/2023."],
            ["EVOLUCIÓN 12/05/2023 08:30", "La paciente María González persiste en VM, PEEP 10, FiO2 0,5.",
             "Se comenta con familia (Carlos)."],
            ["EVOLUCIÓN 17/05/2023", "Destete difícil. Se plantea TQT percutánea.",
             "Laboratorio 17/05/2023: Hb 9,8 g/dL, plaquetas 210.000, INR 1,1, bilirrubina 0,8 mg/dL,",
             "creatinina 1,1 mg/dL, diuresis 1800 mL/24 h. PAM 75 sin vasopresores. Glasgow 10 (sedada).",
             "PaO2 85 con FiO2 0,4 (PaFi 212). Sin anticoagulación ni antiagregación."],
            ["DESCRIPCIÓN OPERATORIA 18/05/2023",
             "Traqueostomía percutánea con dilatación única guiada por fibrobroncoscopía (FBC).",
             "Un intento, sin dificultad. Sangrado leve autolimitado. Sin desaturación.",
             "Sin lesión de pared posterior. Indicación: VM prolongada y destete difícil."],
            ["EVOLUCIÓN 22/05/2023", "Estoma con signos de infección local, se inicia curación.",
             "Sin enfisema subcutáneo."],
            ["EGRESO DE UCI 02/06/2023", "Egresa viva a sala, con cánula. VM total 20 días."],
        ],
    },
    {
        "archivo": "HC_rodriguez.pdf",
        "encabezado": ["Nombre: RODRÍGUEZ SILVA, Juan Pablo    C.I.: 4.987.654-3    Historia: 7654321",
                       "Fecha de nacimiento: 02/11/1980    Sexo: M"],
        "paginas": [
            ["INGRESO A UCI", "Fecha de ingreso: 03/02/2024",
             "Paciente de 43 años, TEC grave por siniestro de tránsito. Glasgow 6 al ingreso.",
             "Contacto: juan.rodriguez@correo.com"],
            ["EVOLUCIÓN 09/02/2024", "Sr. Rodríguez sin cambios neurológicos. Se indica TQT."],
            ["DESCRIPCIÓN OPERATORIA 10/02/2024",
             "TQT percutánea guiada por FBC. Dos intentos. Desaturación transitoria a 85 %."],
        ],
    },
]


def escribir_pdf(ruta: Path, encabezado: list[str], paginas: list[list[str]]) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(ruta), pagesize=A4)
    for lineas in paginas:
        y = 800
        for l in encabezado + [""] + lineas:
            c.drawString(40, y, l)
            y -= 16
        c.showPage()
    c.save()
    return ruta


def generar(destino: Path) -> list[Path]:
    destino.mkdir(parents=True, exist_ok=True)
    return [escribir_pdf(destino / caso["archivo"], caso["encabezado"], caso["paginas"]) for caso in CASOS]


if __name__ == "__main__":
    import sys

    for p in generar(Path(sys.argv[1] if len(sys.argv) > 1 else "ficticias")):
        print(p)
