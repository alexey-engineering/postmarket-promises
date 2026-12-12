# Estudios pendientes con la FDA tras aprobar un medicamento

**Cuando un medicamento se aprueba con preguntas pendientes, ¿cuántos de los estudios que el laboratorio aún debe van tarde?**

Uno de cada cuatro: el 26 % de los estudios sin informe final ya superó su primera fecha límite (IC 95 %: 22 a 31 %). En los pediátricos es el 39 %, pero la base oficial aparenta un 22 %, porque cada prórroga sustituye la fecha original.

El análisis cubre los 1741 estudios sin informe final de la base pública de la Food and Drug Administration (FDA), publicada el 30 de octubre de 2026. El resultado se entrega como [dashboard de Excel](reports/dashboard.xlsx) y como [JSON](reports/results.json).

![Hoja Resumen: 26 % de estudios con la primera fecha vencida, calendario de vencimientos y comparación por tipo de estudio](docs/dashboard.png)

<sub>Recreación de la hoja Resumen a partir de los mismos resultados. El Excel usa gráficos nativos y puede variar en detalles tipográficos.</sub>

## Resultados

| Pregunta | Resultado | Lectura |
|---|---|---|
| ¿Cuánto llevan vencidos? | Mediana de 1,8 años; 96 superan los 5 años | El más antiguo debía entregarse en 2004 |
| ¿Cuándo empieza el retraso? | 241 de los 611 estudios retrasados o cancelados aún no llegan a su fecha final | La FDA marca el retraso desde las etapas intermedias, como el protocolo |
| ¿Qué oculta la prórroga? | Los pediátricos vencidos pasan de 22 % a 39 % al recuperar la primera fecha | Hasta 42 % si también vencieron las prórrogas que no conservan la fecha original |
| ¿Va peor la aprobación acelerada? | 26 % vencidos, con un intervalo de 17 a 37 % | Con 89 estudios no hay evidencia de que se retrase más que el resto |
| ¿Depende del laboratorio? | Los laboratorios difieren 1,3 veces lo esperable por azar (p < 0,001) | Aun así, el retraso no está en pocas manos: la mitad se reparte entre 35 de 331 |

## Lo que estos datos no permiten afirmar

- **No dicen qué parte de los estudios se cumple.** La FDA retira los cerrados al cabo de un año. Los atrasados permanecen y se acumulan, así que esta foto contiene más retrasos que el conjunto de estudios exigidos. De hecho, la oficina del inspector general concluyó en 2016 que [la mayoría se completa a tiempo](https://oig.hhs.gov/reports/all/2016/fda-is-issuing-more-postmarketing-requirements-but-challenges-with-oversight-persist/) y unos pocos se retrasan durante años.
- **Vencido no significa incumplimiento legal.** La FDA puede conceder prórrogas o aceptar que hubo una causa justificada.
- **No miden la seguridad de ningún medicamento.** Un estudio atrasado es una pregunta sin responder, no una respuesta negativa.
- **No son una clasificación de laboratorios.** Algunos heredaron estudios al comprar productos, y las filiales con otro nombre se cuentan aparte.
- **No explican la causa del retraso.** Un tercio de las notas no menciona qué etapa falló, así que se descartó clasificarlas.

## Datos

| | |
|---|---|
| **Fuente** | [Postmarketing Requirements and Commitments](https://www.fda.gov/drugs/postmarketing-requirements-and-commitments-introduction/postmarketing-requirements-and-commitments-downloadable-database-file), FDA |
| **Publicación** | 30 de octubre de 2026; se actualiza cada trimestre |
| **Cobertura** | 2576 registros de 2372 estudios; 1741 sin informe final, 1706 de ellos con fecha límite |
| **Definiciones** | [Estados y categorías](https://www.fda.gov/drugs/postmarketing-requirements-and-commitments-introduction/postmarketing-requirements-and-commitments-status-and-fulfillment-categories) de la FDA |

| Tipo | Por qué se debe el estudio |
|---|---|
| **Pediátricos** | La ley PREA exige estudiar el fármaco en menores, a veces después de aprobarlo en adultos |
| **Aprobación acelerada** | Debe confirmarse el beneficio de un fármaco aprobado con evidencia preliminar |
| **Seguridad** | La FDA exige aclarar un riesgo grave, según la sección 505(o)(3) |
| **Compromisos acordados** | El laboratorio se comprometió por escrito, sin obligación legal de origen (506B) |

La base describe estudios, no pacientes. El repositorio incluye una instantánea de 90 KB con 11 de sus 19 columnas. [`manifest.json`](data/snapshot/manifest.json) guarda su SHA-256 y el de la tabla original.

## Método

```mermaid
flowchart LR
    A[ZIP de la FDA] -->|"--refresh"| B[Revisión en memoria]
    B --> C[Instantánea CSV + SHA-256]
    C --> D[Recuperar la fecha original]
    D --> E[(SQLite)]
    E --> F[SQL: una fila por estudio]
    F --> G[Incertidumbre y modelos]
    G --> H[results.json]
    G --> I[dashboard.xlsx]
```

1. **Primera fecha límite.** La columna «Original Final Report Due Date» deja de ser la original cuando se prorroga un estudio pediátrico; la propia FDA lo documenta en la descripción de columnas que acompaña a la tabla. La fecha sustituida se extrae de las notas de estado.
2. **Vencimiento.** Un estudio cuenta como vencido si no hay informe final y su primera fecha conocida es anterior a la publicación.
3. **Intervalos.** Remuestreo de laboratorios completos, porque los estudios de una misma empresa no son independientes.
4. **Efecto del laboratorio.** Los productos se reparten al azar entre laboratorios, sin separar los estudios de un mismo producto, y se compara la dispersión.
5. **Comparación por tipo.** Regresión logística del estado de retraso, ajustada por tiempo restante y centro de la FDA, con errores agrupados por laboratorio.

### Decisiones y alternativas

| Decisión | Alternativa descartada | Motivo |
|---|---|---|
| Medir contra la primera fecha | Usar la fecha publicada | La publicada oculta los retrasos prorrogados y solo afecta a los pediátricos |
| Una fila por estudio | Contar registros | 154 estudios se repiten porque cubren varias solicitudes |
| Excluir los informes ya entregados | Contarlos como abiertos | 259 esperan la revisión de la FDA, no del laboratorio |
| Reasignar productos completos | Reasignar estudios sueltos | Los estudios de un producto suelen retrasarse juntos y exagerarían el efecto |
| Publicar dos modelos | Elegir el más favorable | La desventaja pediátrica es moderada y depende de qué estudios se incluyan |

La razón de momios de retraso de los pediátricos frente a los de seguridad es 1,51 (IC 95 %: 1,05 a 2,17) entre los estudios que aún no vencen, y 1,34 (0,98 a 1,85) entre todos. Con 6 meses de margen para registrar los informes recibidos, el 26 % general baja a 20 %.

### Verificación

- Se revisaron las notas de las prórrogas sin fecha recuperada y las que mencionan una fecha original no reconocida. Ese repaso añadió variantes de redacción que ahora cubren las pruebas.
- Las razones de momios coinciden con `glm` de R en seis decimales.
- Las pruebas simulan laboratorios iguales y distintos, y exigen que el método solo encuentre diferencias en el segundo caso.
- La prueba de extremo a extremo recalcula todo desde la instantánea y exige que coincida con `results.json`.
- Cada fórmula del Excel y cada valor de sus gráficos se contrasta con los resultados.

### Trabajo previo

Una [revisión sistemática de 2022](https://pubmed.ncbi.nlm.nih.gov/35182362/) concluye que estos estudios a menudo se retrasan o quedan incompletos. El informe del inspector general citado arriba evaluó cómo los supervisa la FDA. Este proyecto aporta la recuperación de las fechas sustituidas y una medición reproducible con los datos de 2026.

## Reproducir

Requiere Python 3.14.

```bash
python3.14 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements-dev.txt
PYTHONPATH=src .venv/bin/python -m postmarket_promises
.venv/bin/pytest -q
```

El análisis tarda unos segundos y no usa la red una vez instaladas las dependencias. Para actualizar a la base vigente de la FDA (unos 1,4 MB), añade `--refresh`. Las cifras cambiarán, y con ellas `results.json`.

```
sql/         vistas y preguntas
src/         descarga, carga, modelos y dashboard
data/        instantánea pública con su manifiesto
reports/     resultados y Excel
tests/       unidad, simulación y extremo a extremo
```

## Seguridad

- Descarga solo por HTTPS desde una dirección fija de `www.fda.gov`, con certificado verificado, sin redirecciones y con límite de tamaño.
- El ZIP se revisa en memoria. Si contiene un tipo de archivo inesperado, cifrado o con compresión sospechosa, el proceso se detiene. Solo se lee la tabla de texto; nada se ejecuta ni se extrae al disco.
- Cada valor se comprueba al cargarlo. El texto de la fuente nunca se convierte en fórmulas, y el Excel no contiene macros ni vínculos externos.
- Dependencias fijadas por SHA-256. Las acciones de CI se fijan por *commit*.

## Licencia

Código bajo [MIT](LICENSE). Los datos son información pública de la FDA. Proyecto independiente, sin relación con la FDA; no es consejo clínico ni legal.
