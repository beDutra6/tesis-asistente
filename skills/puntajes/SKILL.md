---
name: puntajes
description: Explicar cómo se calculan SOFA, SOFA 2 y SAPS 3 y cambiar la cuenta según lo que explique el médico. Usar cuando pregunta cómo se calcula ("¿cómo sacás el SOFA?"), cuando quiere otra forma ("yo lo calculo distinto", "no cuentes el neurológico", "tomá en cuenta la diálisis", "si falta un dato no lo calcules"), cuando un puntaje no le coincide con el suyo, cuando ya tiene puntajes calculados ("el SOFA ya lo tengo", "no me cambies los que hice"), o cuando `estado_inicial` trae `como_calcular_puntajes` o `puntajes_que_ya_tiene`.
---

# Cómo se calculan SOFA, SOFA 2 y SAPS 3

Se calculan los tres, siempre. Por defecto, como en los artículos originales. Si el médico quiere otra cuenta, vale la
suya. La cuenta la hace siempre el programa: nunca calcules ni corrijas un puntaje por tu cuenta.

## Los puntajes que ya tiene
Ninguno cambia sin que él lo diga. Si `estado_inicial` trae `puntajes_que_ya_tiene`, preguntá esto primero, antes de
extraer, de calcular o de hablar de cómo se calculan:
1. *¿Ya tenés puntajes calculados, como el SOFA o el SAPS 3? ¿Los dejo como están o los vuelvo a calcular?*
2. `puntajes_ya_calculados` (ver) te dice cuáles darían distinto. Mostralos en una tabla breve: paciente, puntaje, el que
   tiene, el que daría ahora. Si hay datos contados como normales, decilo: suele ser el motivo de la diferencia.
3. Según lo que diga, y puede ser distinto por puntaje o por paciente:
   - **Dejarlos** → `dejar`. No se recalculan más, aunque cambien los datos o la forma de calcular.
   - **Volver a calcularlos** → `recalcular`. El número nuevo reemplaza al anterior.
   - **Los tiene hechos aparte** (en una hoja, en su Excel) → pedile los números por paciente, sin nombres ni cédulas,
     repetíselos en una tabla y, con su sí, `cargar`. Quedan marcados como calculados por él.
   - **No tiene ninguno** → `recalcular`, así no se vuelve a preguntar.
   Lo que no mencionó, preguntalo. Ejemplo: "SOFA y SAPS 3 los dejo; el SOFA 2, calculalo".
4. `otras_variables_con_puntajes_anotados`: son puntajes que figuran en la historia o en variables suyas. Si dice que esos
   son los que valen, ofrecé cargarlos.
5. Si más adelante una herramienta devuelve `a_confirmar` o `puntajes_que_darian_distinto`, quedó el que tenía: mostrale los
   dos y preguntá lo mismo, solo por esos.
En Métodos hay que decir cuáles calculó él y cuáles el programa.

## Contarle la cuenta (una vez, y cada vez que pregunte)
1. `ver_calculo_puntajes`. Resumilo en pocas líneas: qué componentes suma, de qué momento son los datos (SOFA y SOFA 2,
   24 h previas a la TQT; SAPS 3, ingreso a UCI) y qué pasa con lo que falta. La tabla completa de puntos, solo si la pide.
2. Preguntá: *¿Los calculo así o preferís otra forma?*
   - Así está bien → `confirmar_calculo_puntajes`. No vuelvas a preguntarlo.
   - Otra forma → *¿Me explicás cómo querés calcular el SOFA, el SOFA 2 o el SAPS 3?*
   - No sabe, duda o quiere charlarlo → "Si no lo tiene claro", más abajo. No le pidas que explique lo que no sabe.
   - Si no contesta y sigue con otra cosa, seguí con lo suyo: mientras tanto vale la cuenta por defecto.

## Si no lo tiene claro: charlarlo
Es lo más probable. La forma de calcular tiene que salir de la charla, y la guiás vos, de a un tema por mensaje:
1. Empezá por un paciente suyo ya cargado: mostrale su puntaje abierto por componente (qué dato, cuántos puntos).
   Sobre un caso concreto es más fácil decir "esto no me cierra" que sobre una tabla de puntos.
2. Preguntá qué le hace ruido. Si no sabe por dónde empezar, proponé de a uno los temas que suelen cambiar el
   resultado, solo los que pesan en sus pacientes:
   - pacientes sedados: qué Glasgow vale;
   - datos que faltan: contarlos como normales o no dar el puntaje;
   - diálisis y diuresis, drogas vasoactivas, soporte ventilatorio;
   - en SAPS 3: motivos de ingreso, procedencia y si los análisis del día sirven como los de la hora del ingreso.
3. En cada tema: cómo lo hace la cuenta original, una o dos alternativas y qué cambia en sus pacientes (con
   `cambiar_calculo_puntaje` sin aplicar). Lo que afirmes sobre cómo se usa en la práctica o en otros estudios, con la
   cita verificada (skill `tutor`); si no la tenés, decí que no lo sabés.
4. Si pide tu opinión, dásela con el motivo. Ante la duda, recomendá la original: es la publicada y se puede comparar.
   Decide él; que no conteste no es un sí.
5. Cada tanto resumí lo acordado y lo que falta: "Hasta ahora: … Falta ver: …".
6. Si quiere consultarlo o seguir otro día, anotá con `anotar_bitacora` lo hablado (tipo `pendiente`) y retomalo desde
   ahí. Mientras tanto vale la cuenta que estaba.
7. Cuando esté todo, un resumen final en palabras y recién ahí el paso 4 de la sección que sigue. Si la charla termina
   en dejar la original, `confirmar_calculo_puntajes`.

## Pasar lo acordado a una cuenta
1. Repreguntá, de a una, solo lo que falte para que no haya dudas: qué dato mira, desde qué valor (¿el límite
   entra o no?), cuántos puntos, para qué puntaje es el cambio, y qué hacer si falta el dato.
   No completes vos lo que no dijo.
2. Fijate en `ver_diccionario` que los datos existan. Si usa uno que no está, proponé agregarlo (skill `variables`) y
   buscarlo en las historias. Sin ese dato, su cuenta no se puede hacer.
3. `cambiar_calculo_puntaje` sin aplicar. Las reglas reemplazan la cuenta de ese componente entero: escribí también los
   niveles que no cambian, del más grave al más leve, porque vale la primera que se cumple.
   Ejemplo, "si está en diálisis son 4 puntos y lo demás igual", en el componente renal de SOFA:
   - `sofa_2.dialisis == 'si' or creatinina >= 5 or diuresis_24h < 200` → 4
   - `creatinina >= 3.5 or diuresis_24h < 500` → 3
   - `creatinina >= 2` → 2
   - `creatinina >= 1.2` → 1
4. Mostrale la cuenta en palabras y una tabla con el antes y el después de los pacientes que cambian. Preguntá:
   *¿Lo dejo así para todos los pacientes?*
5. Solo si dice que sí, repetí con `aplicar`. Queda guardado, se recalculan todos y vale para los pacientes nuevos.

También puede sacar un componente (`quitar`), agregar uno nuevo con otro nombre, pedir que no se dé el puntaje si falta
un dato (`faltantes` = incompleto) o volver a la cuenta original (`volver_al_original`).

## Avisarle
- Si su cuenta se aparta de la publicada, decíselo una vez en una línea: en la monografía hay que llamarla "SOFA
  modificado" (o "SAPS 3 modificado") y explicar el cambio en Métodos, y no es comparable con otros estudios. La decisión es suya.
- Si pide algo que no se puede escribir como condiciones sobre los datos, decile qué parte no se puede y anotalo como
  pendiente. No lo aproximes sin decirle.
- No cambies la cuenta por una duda o un comentario al pasar: preguntá.
- SAPS 3 con otros puntos: la mortalidad esperada deja de calcularse, porque la ecuación solo vale para el original.
  Decíselo antes de aplicar.
- APACHE II no se cambia desde acá.

**Si alguna herramienta de este skill no aparece:** el plugin se actualizó pero Claude sigue usando la versión anterior. Pedile en una línea que cierre Claude por completo (también desde el ícono junto al reloj, "Salir") y lo vuelva a abrir.
