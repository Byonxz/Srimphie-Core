# P3 · Camaron blanco con mascaras manuales — dataset derivado

**Versión 1.3 · 1-oct-2026**

Versión anterior: 1.2 · 23-sep-2026. Los cambios están en la sección 6.

Conjunto derivado de 148 especimenes de *Litopenaeus vannamei*, cada uno con **una** imagen de
cuerpo completo y **cuatro mascaras manuales**, mas cefalotorax, longitud y peso. Se construyo
para el experimento P3 y se publica por separado porque las mascaras manuales no existen en el
dataset padre y son el trabajo que este derivado aporta.

## Value of the data
- **Máscaras manuales que el dataset padre no tiene.** Cuatro anotaciones por espécimen (cuerpo completo, sin cola, sin cola ni ojos, y ojos + hepatopáncreas) sobre 148 animales. Las tres máscaras de cuerpo están registradas a su propia imagen y sirven como verdad de referencia espacial para evaluar segmentadores automáticos y medir solapamiento. La máscara original de ojos + hepatopáncreas registra la forma y el tamaño de cada órgano, no su posición; donde existe `_mask_organs_corregida.png`, esa es la referencia espacial (sección 8c y `organs_auditoria.csv`).
- **Trazabilidad completa al padre.** Cada imagen es una copia byte a byte de un cuadro del dataset padre, verificable por SHA-256, y cada animal conserva la identidad del padre. Las máscaras se pueden combinar con los demás cuadros del mismo animal, y las 17 etiquetas en disputa van marcadas para análisis con y sin ellas.
- **Biometría y escala en un mismo registro.** Peso, longitud de vernier y cefalotórax por animal, más una escala px/cm por base derivada de esas mediciones. Permiten estudiar alometría y pasar medidas de la silueta de píxeles a centímetros dentro de cada base.
- **Dos cohortes y cinco condiciones de captura.** Adultos de granja y juveniles de estanque académico, con juveniles reales entre adultos en el estanque resembrado. Permiten medir transferencia entre condiciones y separar la resolución individual de la simple separación entre cohortes.
- **Partición de referencia publicada.** `folds.csv` da la asignación de pliegues de la corrida de referencia para sus cinco semillas, y la sección 10 da la configuración exacta del pipeline. Un método nuevo se puede comparar con los resultados de P3 sobre exactamente la misma partición.

## 1. Procedencia

Todas las imagenes provienen, **byte a byte**, del dataset padre:

> DOI del padre: `10.17632/h8tcn6ykky.1`

Ninguna imagen se recorto, reescalo ni recomprimio. Cada archivo `Mk_sNN_frameFF.png` es una copia
binaria exacta del cuadro `sNN_FF.png` de la base `DBk` del padre, y su SHA-256 esta en
`checksums.sha256` y en `crosswalk_p3.csv`. Si se quiere verificar la procedencia, basta comparar
esos hashes con los del padre.

## 2. Como esta nombrado, y por que

    DBk/Mk_sNN_frameFF.png                      imagen (copia exacta del padre)
    DBk/Mk_sNN_mask_full.png                    cuerpo completo
    DBk/Mk_sNN_mask_organs.png                  ojos + hepatopancreas (forma y tamano; posicion: ver 4b)
    DBk/Mk_sNN_mask_organs_corregida.png        ojos + hepatopancreas en su posicion corregida (solo 36 especimenes, 4b)
    DBk/Mk_sNN_mask_without_tail.png            cuerpo sin telson ni uropodos
    DBk/Mk_sNN_mask_without_tail_and_eyes.png   lo anterior, sin ojos
    labels.csv                                  una fila por especimen (seccion 5)
    crosswalk_p3.csv                            nombre en P3 -> nombre aqui, con SHA-256
    offsets.csv                                 desplazamiento aplicado a cada mascara (8b)
    folds.csv                                   pliegues de la corrida de referencia (10)
    organs_auditoria.csv                        estado de la posicion de los organos, por especimen (4b)
    checksums.sha256                            SHA-256 de todo lo anterior (seccion 8)

`NN` es el **numero de muestra del dataset padre** y `FF` el numero de cuadro. La identidad de cada
animal es la del padre, no la numeracion interna de trabajo de P3. Esa numeracion interna se
conserva en la columna `id_trabajo_p3` de `labels.csv` y en `crosswalk_p3.csv`, que es lo que
permite reproducir las tablas del articulo.

El motivo de no publicar la numeracion de trabajo como identidad es concreto: en DB1 esa
numeracion esta **renumerada** respecto del padre (los 18 especimenes de P3 son, en orden, los 18
animales marcados como completos en el padre), y publicarla como si fuera la identidad ya causo
una confusion una vez.

## 3. Criterios de seleccion (§2.1 del manuscrito)

De cada animal del padre se eligio **un solo cuadro**, con estos criterios:

- cuerpo completo visible, sin partes fuera del encuadre ni ocluidas;
- postura extendida, sin el abdomen flexionado;
- plano del animal aproximadamente ortogonal al eje de la camara.

La seleccion **no es exhaustiva**: no todos los animales que el padre marca con imagen de cuerpo
completo entraron a P3, porque algunos no cumplian la postura o la ortogonalidad. La lista completa
de los que quedaron fuera, por base, esta en la seccion 7. Los cuadros restantes de cada animal
siguen disponibles en el padre; este derivado no los reempaqueta.

## 4. Mascaras manuales

Las cuatro mascaras se trazaron a mano sobre el cuadro seleccionado. Aqui se publican **binarias**, de un solo canal, con esta convencion:

    255 = region anotada        0 = fondo

**Cambio respecto de la version 1.0.** La version 1.0 usaba la convencion inversa, 0 = region anotada, que es la del pipeline de P3. En la version 1.1 se invirtieron las 592 mascaras y se verifico, mascara por mascara, que la region anotada es identica pixel a pixel antes y despues. Ningun contorno cambia.

Las anotaciones originales no eran binarias: eran recortes de la fotografia sobre fondo blanco, y el pipeline las binarizaba al leerlas con la regla `gris <= 200`. Al construir el release se aplico esa regla una sola vez y se verifico que la mascara binaria reproduce exactamente la mascara booleana que el pipeline obtenia de la anotacion original (592 comprobaciones, todas conformes). Publicar la version binaria evita que quien reutilice el dataset tenga que adivinar el umbral.

**Para usar estas mascaras con `p3_pipeline.py` hay que invertirlas antes**, porque el pipeline toma como objeto lo oscuro. La instruccion exacta esta en la seccion 10.

**Formato, confirmado en la version 1.2.** Los 592 archivos de mascara son PNG sin perdida, de **un
solo canal** (modo L de 8 bits), y contienen **solo dos valores: 255 = region anotada y 0 = fondo**.
Cada mascara tiene exactamente el mismo tamano que la imagen a la que acompana. Se comprobaron las
592, una por una, sin ninguna excepcion.

**Regla de ojos + hepatopancreas.** `mask_organs` contiene exactamente tres componentes conexas: el
hepatopancreas y los dos ojos. El pipeline las separa por area, descartando motas menores que la
mitad del area del ojo mas pequeno. Las areas en pixeles de cada componente estan en la auditoria
que acompana a este release.

## 4b. Posicion de los organos (version 1.3)

**Causa.** Las mascaras de ojos + hepatopancreas se hicieron recortando los organos a mano y pegandolos en una capa nueva. En ese momento la posicion no era un requisito del analisis (los organos se usaban por su forma y su tamano), y al pegarlos varios quedaron desplazados respecto de su lugar en la imagen. **`mask_organs` registra la forma y el tamano de los organos, no su posicion.** Los archivos `mask_organs_corregida.png` son un registro posterior de la posicion (28-sep-2026); no sustituyen a los originales, que se conservan byte a byte.

**Alcance.** Posicion desplazada en 52 de 148 especimenes (DB1 2, DB2 18, DB3 11, DB4 7, DB5 14). Criterio: posicion axial media de los ojos sobre el eje de `mask_full` mayor o igual a 0.15 del largo (0 = extremo de la cabeza); la distribucion es bimodal, con un hueco entre 0.13 y 0.18, y la revision a ojo lo confirma. El desplazamiento lleva los ojos hacia la cola, dentro del cefalotorax, por eso no lo detecta la fraccion de mascara fuera del cuerpo.

**Correccion.** 36 corregidos (DB1 1, DB2 13, DB3 11, DB4 6, DB5 5): 35 por traslacion (la anotacion original se traslada a la posicion donde coinciden, a 8 px o menos, dos metodos independientes: correlacion de colores y oscuridad) y 1 por rotacion y traslacion (DB2_s2, girada 68 grados respecto del animal). Todos cumplen ademas posicion axial menor que 0.15 y menos de 10 % fuera de `mask_full`. **16 sin resolver** (DB1 1, DB2 5, DB3 0, DB4 1, DB5 9): DB1_s10, DB2_s6, DB2_s22, DB2_s28, DB2_s32, DB2_s34, DB4_s19, DB5_s3, DB5_s4, DB5_s5, DB5_s7, DB5_s10, DB5_s11, DB5_s15, DB5_s16, DB5_s17. Entre ellos DB2_s6, girada unos 21 grados, cuyos dos metodos no coinciden. Para ellos solo existe la mascara original.

**Uso.** Para forma y tamano de los organos, `mask_organs` (sin cambios). Para posicion (distancias entre organos y cuerpo, verdad espacial para segmentadores), `mask_organs_corregida` donde existe, `mask_organs` donde `organs_auditoria.csv` dice `posicion_correcta`, y excluir o marcar los `sin_resolver`.

`organs_auditoria.csv`: `id_trabajo_p3`, `base`, `mascara_v12`, `mascara_corregida`, `estado` (`posicion_correcta` / `corregida_traslacion` / `corregida_rotacion_traslacion` / `sin_resolver`), `posicion_desplazada_v12`, `t_ojos_v12`, `t_ojos_corregida`, `dy_px`, `dx_px` (desplazamiento del centroide, corregida menos original) y `rotacion_grados`.

## 5. Etiquetas

`labels.csv` tiene una fila por espécimen:

| columna | significado |
|---|---|
| `base`, `base_nombre` | base del padre y su descripcion |
| `muestra_mendeley` | numero de muestra en el dataset padre (identidad) |
| `cuadro` | numero de cuadro elegido |
| `archivo` | nombre del archivo de imagen en este release |
| `cefalotorax_cm`, `longitud_cm`, `peso_g` | biometria, tomada del padre |
| `cohorte_peso` | adulto 17-41 g, juvenil 6-12 g, intermedio en otro caso |
| `id_trabajo_p3` | identificador interno de P3, para reproducir el articulo |
| `n_cuadros_disponibles` | cuadros de ese animal en el padre |
| `etiqueta_en_disputa` | ver seccion 6 |
| `px_por_cm_base` | escala de la base en px/cm, derivada de las mediciones (ver abajo) |

Todas las etiquetas se tomaron **del dataset padre** por (base, numero de muestra). DB1 no trae
cefalotorax en el padre, asi que esa columna va vacia en esa base.

### Escala por base: `px_por_cm_base`

Es una escala **derivada de las propias mediciones y valida en el plano del animal**. No es una calibracion de la camara: en las imagenes no hay ningun patron de escala.

Se obtuvo asi. Para cada especimen, el diametro de Feret de la mascara de cuerpo completo registrada, en pixeles: la mayor distancia entre dos puntos de su contorno, medida entre centros de pixel sobre la componente mayor con los huecos rellenos. Por base, una regresion **sin intercepto** de ese Feret contra la longitud de vernier, `px = k · cm`. La columna `px_por_cm_base` es la pendiente `k` de la base del especimen, la misma para todos los animales de una base.

| Base | Variante | n | px_por_cm (pendiente) [IC 95 %] | R² |
|---|---|---|---|---|
| DB1 | todos | 18 | 24.784 [24.103, 25.337] | 0.123 |
| DB2 | todos | 48 | 26.402 [26.103, 26.685] | 0.397 |
| DB3 | todos | 42 | 27.605 [27.323, 27.891] | 0.770 |
| DB3 | sin etiquetas en disputa | 25 | 27.254 [26.899, 27.631] | 0.628 |
| DB4 | todos | 20 | 25.632 [25.347, 25.924] | 0.717 |
| DB5 | todos | 20 | 26.634 [26.326, 26.950] | 0.746 |

El intervalo es del 95 % por bootstrap sobre especimenes, con 10,000 remuestreos. El R² es el centrado, 1 − SC_res / SC_tot con SC_tot respecto de la media: en una regresion sin intercepto el R² no centrado sale casi siempre cerca de uno y no informa.

**Aviso:** DB1 y DB2 quedan por debajo del criterio de alarma declarado (R² < 0.5 o n < 10). La pendiente esta bien determinada en todas las bases, con semiamplitud del intervalo de 2.5 % como mucho, asi que el factor de conversion de cada base es estable. Lo que el R² bajo refleja es que, **animal por animal**, el Feret y la longitud de vernier concuerdan peor en esas bases: el error relativo mediano de convertir un Feret individual con la escala de su base es 3.4 % en DB1, 2.6 % en DB2, frente a 1.6 % a 2.4 % en el resto. No se debe a un rango de longitudes estrecho: DB1 tiene el rango mas amplio de las cinco bases (coeficiente de variacion de la longitud 8.3 %), y entre bases la correlacion entre ese rango y el R² es -0.30.

**Como leerla.** Convierte pixeles en centimetros para objetos **en el plano del animal y en esa base**, y es mas fiable como factor de la base que para un animal suelto. Absorbe la curvatura del cuerpo, la diferencia entre la longitud de vernier y el Feret de la silueta, y la inclinacion del animal respecto de la camara, asi que no debe usarse como calibracion general de la imagen. DB3 se da tambien sin los 17 especimenes con etiqueta en disputa, porque la longitud de vernier es una de las etiquetas en disputa.

## 6. Correcciones aplicadas, con fecha

- **DB2, muestras 32 y 33 — 10-sep-2026.** El cefalotorax figuraba como 33.1 cm en lugar de 3.31 cm, un error de un factor de diez al capturar. El propio Excel de trabajo llevaba una nota manuscrita en la fila de la muestra 33 que decia *"Solo tenia un punto"*, que es la anotacion de quien detecto el problema. Corregido desde el padre.
- **DB3, muestras 33 a 49 (17 especimenes, 46 valores) — 10-sep-2026.** El Excel de trabajo de P3 asignaba a esas imagenes peso, longitud y cefalotorax distintos de los del padre. Se comprobo por SHA-256 que la imagen `sNN.png` de P3 es un cuadro del animal `sNN` del padre, con el **mismo** numero y sin corrimiento, de modo que no era una renumeracion sino etiquetas cruzadas. Este release usa las del padre.
- Los originales con error se conservan como `DB2_original_con_error.xlsx` y `DB3_original_con_error.xlsx` en el arbol de trabajo de P3; no se distribuyen en este release.
- **Evidencia adicional, medida al reejecutar el pipeline.** Tras corregir las etiquetas se volvio a correr el pipeline completo de P3 sobre los mismos descriptores. Los descriptores geometricos salen identicos, como tenia que ser, porque no dependen de las etiquetas. El ajuste, en cambio, **mejora en los seis descriptores del cuerpo completo y en ninguno empeora**: el descriptor primario pasa de MAE 1.98 g y R2 0.907 a MAE 1.71 g y R2 0.949. Si las etiquetas de trabajo hubieran sido las correctas, sustituirlas habria empeorado el ajuste.
- **DB1 — sin correccion.** La numeracion de P3 esta renumerada respecto del padre, pero las etiquetas coinciden una vez aplicada la correspondencia, asi que no se cambio ningun valor. La correspondencia esta en `crosswalk_p3.csv`.

- **Version 1.1 — registro de las mascaras, 12-sep-2026.** Cada mascara se traslado a su sitio en su imagen. Ver seccion 8b.
- **Version 1.1 — convencion de las mascaras, 14-sep-2026.** Las 592 mascaras pasan a 255 = region anotada. Ver seccion 4.
- **Version 1.1 — escala por base y particion, 14-sep-2026.** Se anaden la columna `px_por_cm_base` a `labels.csv` (seccion 5) y el archivo `folds.csv` (seccion 10). Ningun valor existente de `labels.csv` cambio, y se comprobo.

**Sobre las etiquetas en disputa.** La columna `etiqueta_en_disputa` marca 17 especimenes de DB3 cuyas etiquetas diferian entre el Excel de trabajo de P3 y el del padre. Este release se alinea con el padre, que es la decision editorial conservadora para un derivado. La evidencia disponible apoya esa eleccion sin cerrarla: la longitud de la silueta medida sobre las mascaras manuales ordena a esos animales como las etiquetas del padre y no como las de P3. La confirmacion definitiva requiere las hojas de campo, que no estaban disponibles al construir este release. Quien necesite las etiquetas de trabajo originales las tiene en los archivos `*_original_con_error.xlsx` del arbol de P3.

- **Version 1.2 — 23-sep-2026.** Tres cambios, ninguno toca las imagenes ni las mascaras:
  (a) se retira una cadena suelta (`ey `) que se habia colado en la seccion «Value of the data» el
  16-sep y que dejaba a `README.md` fuera de su propio SHA-256;
  (b) se anade la seccion «Known limitations», con la nota sobre `mask_organs` de DB4;
  (c) se regenera `checksums.sha256` sobre los 745 archivos y se verifica desde una copia
  descomprimida del ZIP de distribucion.
  **Las 592 mascaras y las 148 imagenes son byte a byte las de la version 1.1**, comprobado por
  SHA-256 antes y despues.
- **Versión 1.3 — 1-oct-2026.** Se añaden 36 máscaras `_mask_organs_corregida.png` junto a sus originales y `organs_auditoria.csv`, y se actualizan las secciones 8b, 8c y la línea de cita. Las 148 imágenes, las 592 máscaras originales y los CSV de la versión 1.2 no cambian, comprobado por SHA-256.

## 7. Composicion

| Base | Origen | Animales en el padre | Con cuerpo completo | En este release | Adultos | Juveniles |
|---|---|---|---|---|---|---|
| DB1 | Granja industrial 1 | 22 | 18 | 18 | 18 | 0 |
| DB2 | Granja industrial 2, ciclo 1 | 58 | 49 | 48 | 48 | 0 |
| DB3 | Granja industrial 2, ciclo 2 | 50 | 43 | 42 | 41 | 1 |
| DB4 | Estanque academico S1 | 20 | 20 | 20 | 0 | 20 |
| DB5 | Estanque academico S2 | 20 | 20 | 20 | 0 | 20 |
| Total | — | 170 | 150 | 148 | 107 | 41 |

**Resiembra del estanque 2.** DB2 y DB3 comparten estanque, y ese estanque fue resembrado con
animales ya en engorda. Por eso contiene **juveniles reales entre adultos**, y no son errores de
medicion. La consecuencia practica es que **la cohorte se define por peso, nunca por base**: la
columna `cohorte_peso` de `labels.csv` esta calculada asi. Quien reutilice este dataset y separe
por base estara mezclando cohortes.

**Animales del padre con imagen de cuerpo completo que NO entraron a P3:**

- **DB1**: ninguno
- **DB2**: s43
- **DB3**: s50
- **DB4**: ninguno
- **DB5**: ninguno

## 8. Verificacion

    # todos los archivos
    sha256sum -c checksums.sha256

`crosswalk_p3.csv` da, para cada archivo, el nombre que tenia en P3, el nombre en este release y su
SHA-256.

## 8b. Registro de las máscaras (2026-09-12)

**masks registered post hoc; per-mask offsets in offsets.csv.**

En la primera versión de este release las máscaras tenían la forma correcta pero no estaban en el sistema de coordenadas de su propia imagen: el desplazamiento era distinto en cada máscara y su mediana era de unos 100 px. Cada archivo de máscara se ha **trasladado** a su sitio por correlación con la imagen. No se ha redibujado ni retocado ningún contorno, y las imágenes no se han modificado: siguen siendo copias byte a byte del dataset padre.

El desplazamiento aplicado a cada máscara está en `offsets.csv`, junto con la oscuridad media bajo la máscara tras el registro, en desviaciones típicas, que es la medida de calidad.

Consecuencia de la corrección: las máscaras vuelven a ser trazos anidados (el cuerpo completo contiene al de sin cola ni ojos en un 97.2 % de su área, frente a un 76.0 % antes).

El registro de 2026-09-12 se hizo por archivo y es válido para las tres máscaras de cuerpo. Para `mask_organs`, una auditoría posterior (2026-09-28) encontró que en 52 de 148 especímenes la posición de los órganos no coincide con el animal; ver sección 8c.

## 8c. Known limitations

**Position of the organ masks.** `mask_organs` records the shape and size of the eyes and hepatopancreas, not their position: the organs were cut out by hand and pasted into a new layer, and position was not a requirement at the time. The position is displaced in 52 of 148 specimens (DB1 2, DB2 18, DB3 11, DB4 7, DB5 14), towards the tail and inside the cephalothorax. A later position registration is provided for 36 of them as `mask_organs_corregida.png`: 35 by translation, and DB2_s2 by rotation (68°) plus translation. 16 remain unresolved: DB1 1, DB2 5, DB3 0, DB4 1, DB5 9 (6 adults in DB1–DB2 and 10 juveniles in DB4–DB5). The original `mask_organs` files are kept unchanged. See section 4b and `organs_auditoria.csv`, which gives the status of each specimen.

La posición de `mask_organs` está desplazada en 52 de 148 especímenes. Hay registro corregido para 36 (35 por traslación y DB2_s2 por rotación de 68° más traslación) y quedan 16 sin resolver: DB1 1, DB2 5, DB3 0, DB4 1 y DB5 9, es decir, 6 adultos y 10 juveniles (sección 4b). La causa es la forma en que se hicieron las anotaciones: los órganos se recortaron a mano y se pegaron en otra capa cuando solo importaban su forma y su tamaño; no la introdujo el registro de la versión 1.1. La nota de la versión 1.2, que limitaba el problema a 7 de 20 especímenes de DB4, se queda corta: afecta a las cinco bases. Las máscaras originales se conservan sin cambios, byte a byte, y `organs_auditoria.csv` da el estado de cada espécimen.

**Que implica para el articulo asociado.** Los descriptores que se reportan a partir de
`mask_organs` son de forma y de tamano, y se calculan sobre cada componente por separado, de modo
que no dependen de donde este la componente dentro de la imagen. La posicion de los ojos no entra
en ninguna de las cifras publicadas.

## 9. Licencia y cita

Licencia **CC BY 4.0**.

Al reutilizar, cita **este derivado y el dataset padre**:

> **Este dataset.** Ramírez-Coronel, F. J., et al. (2026). *Litopenaeus vannamei anatomical segmentation subset: 148 curated top-view images with four manual masks per specimen and verified weight and size measurements (derived from Mendeley Data 10.17632/h8tcn6ykky.1)*. Mendeley Data, Version 1 (internal release 1.3). DOI: see this dataset's Mendeley Data page.

> **Dataset padre.** Ramírez-Coronel, F. et al. (2024). *Data in Brief*. Mendeley Data.
> DOI: `10.17632/h8tcn6ykky.1`

El derivado no sustituye al padre: las imagenes son copias byte a byte de sus cuadros, y lo que este
registro aporta son las mascaras manuales, la biometria conciliada y la escala por base.

## 10. Reproducir los resultados de P3

    python p3_pipeline.py --dataset DATASET --out resultados_p3 --stage all

sobre la estructura de trabajo de P3 (`DATASET/DBk/s{n}_*.png` y `DATASET/DBk.xlsx`), que se
reconstruye desde este release con `crosswalk_p3.csv`. La corrida de referencia usa
`--organ-rule exclude_all --organ-speck-frac 0.5 --seeds 42,0,1,2,3 --clf-impl v2
--clf-open-body 5`.

**Mascaras.** Desde la version 1.1 las mascaras estan en 255 = region anotada y el pipeline espera 0 = objeto, asi que al reconstruir `DATASET/` hay que invertir cada mascara, `255 - m`. Con OpenCV:

    cv2.imwrite(destino, 255 - cv2.imread(origen, cv2.IMREAD_GRAYSCALE))

Se comprobo con la funcion `read_mask` del propio pipeline que las mascaras invertidas de vuelta dan exactamente la misma region que en la version 1.0.

**Pliegues.** `folds.csv` tiene una fila por especimen con su base, su numero de muestra del padre, su archivo, su `id_trabajo_p3` y el pliegue asignado para cada una de las cinco semillas de la corrida de referencia (`fold_semilla_42`, que es la primaria, y `fold_semilla_0` a `fold_semilla_3`). Los pliegues son los de `KFold(n_splits=10, shuffle=True, random_state=semilla)` sobre los especimenes ordenados por base y por el numero de `id_trabajo_p3`, que es el orden del pipeline. Se verifico que la semilla 42 coincide especimen a especimen con las predicciones fuera de muestra de la corrida de referencia, y que las cinco semillas reproducen exactamente el error de una celda determinista de esa corrida, longitud manual con modelo alometrico.
