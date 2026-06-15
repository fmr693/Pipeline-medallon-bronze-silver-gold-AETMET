# 🎤 Guion de defensa — Medallón AEMET

Guion para acompañar a [`DEFENSA.md`](DEFENSA.md). Defensa de **~10–12 min** + preguntas.
Tiempos orientativos por slide entre paréntesis.

> 💡 **Regla de oro:** no leas las diapositivas. Cada slide es un dibujo con titulares;
> tú cuentas la historia del **viaje del dato** con tus palabras.

---

## Slide 1 — Portada (15 s)

"Buenos días. Os voy a contar **el viaje de un dato meteorológico**: cómo una medición
que toma una estación en cualquier punto de España acaba convertida en un mapa y unas
gráficas en una pantalla. Y todo el sistema lo hace **solo**, de principio a fin."

---

## Slide 2 — Qué hace, en una frase (45 s)

"En una frase: este proyecto **recoge la temperatura, la lluvia y el viento de unas 9.400
estaciones** de toda España, cada 5 minutos, y los convierte en mapas y gráficas fáciles
de leer.

La idea que quiero que os llevéis es la de una **'fábrica de datos'**: el dato entra
**sucio y en bruto**, y va pasando por estaciones de trabajo que lo **refinan**. De hecho
el proyecto se llama 'Medallón' porque el dato gana valor como un metal: **bronce, plata y
oro**."

---

## Slide 3 — El mapa del viaje (45 s)

"Este es el mapa completo del viaje, y vamos a recorrerlo caja por caja: el dato nace en
**AEMET**, alguien lo **recoge**, viaja por una **cinta**, se **guarda en crudo**, se
**limpia**, se **resume** y por fin se **muestra**.

Las tres cajas del medio —guardar, limpiar y resumir— son las **capas Medallón**, el
corazón del proyecto. Para que no os perdáis, abajo de cada diapositiva veréis esta misma
barra con el paso actual **resaltado**: es el 'estáis aquí'."

---

## Slide 4 — La metáfora del Medallón (45 s)

"¿Por qué nombres de metales? Porque el dato **vale más en cada paso**. Lo veo como una
cocina: el **bronce** son los ingredientes recién comprados, sin tocar; la **plata** son
ya lavados y cortados; y el **oro** es el plato terminado, listo para servir.

Y un detalle importante: **nunca se tira nada**. Si me equivoco en un paso, siempre puedo
volver al bronce —el dato crudo— y rehacerlo todo. Esa reproducibilidad es una de las
grandes fortalezas del diseño."

---

## Slide 5 — Paso 1: el origen, AEMET (30 s)

"El viaje empieza en **AEMET**, la Agencia Estatal de Meteorología: la fuente **oficial**
del tiempo en España. Aquí está la materia prima, miles de mediciones reales. Técnicamente,
me conecto a su **API pública**."

---

## Slide 6 — Paso 2: recoger el dato (40 s)

"El segundo paso es **recoger** ese dato. Tengo un pequeño programa que actúa como un
**repartidor**: cada 5 minutos llama a AEMET, descarga todas las observaciones y las pone
en la cinta transportadora. Lo hace **solo**, en bucle. Está escrito en **Python** y deja
los datos en **Kafka**, que es el paso siguiente."

---

## Slide 7 — Paso 3: transportar sin perder nada (45 s)

"El tercer paso es el transporte, y aquí está **Kafka**. Pensadlo como el **metro de los
datos**: una cinta que aguanta picos y averías. Su trabajo es **desacoplar** —el que
recoge y el que guarda no dependen el uno del otro— y garantizar que, si algo falla más
adelante, **el dato no se pierde**.

Un matiz de diseño que defiendo: Kafka **solo transporta**. El dato no se queda a vivir
aquí; vive en el almacén del paso siguiente."

---

## Slide 8 — Paso 4: 🥉 guardar el crudo (40 s)

"Cuarto paso, y primera capa del medallón: el **bronce**. Lo primero que hago es **guardar
el dato tal cual llega**, sin tocar nada. Es la 'foto original', la **despensa de materia
prima**: intocable. ¿Por qué? Porque si me equivoco más adelante, **siempre puedo volver
aquí**. Lo guardo en **MinIO**, que es como un disco de archivos en la nube."

---

## Slide 9 — Paso 5: 🥈 limpiar y enriquecer (60 s) ⭐

"Quinto paso, la **plata**: es donde más trabajo de ingeniería hay. Aquí dejo el dato
**presentable**, y hace tres cosas:

- **Limpia**: arregla números mal escritos y descarta lo que no sirve.
- **Deduplica**: si la misma medición llegó dos veces, deja **una sola**.
- **Enriquece**: el dato crudo solo trae un **código** de estación; aquí le añado **la
  provincia** y el nombre, cruzándolo con un listado de estaciones.

Lo hago con **DuckDB**, una base de datos ligera que procesa con SQL sin necesitar un
servidor enorme."

---

## Slide 10 — Paso 6: 🥇 resumir (45 s)

"Sexto paso, el **oro**: el plato terminado. Con el dato ya limpio, calculo los
**resúmenes que de verdad interesan**: temperatura media, máxima y mínima por provincia,
**rankings** de las estaciones más cálidas, frías y lluviosas, y un control de **calidad**
que dice cuántas estaciones están reportando. Otra vez con **DuckDB**."

---

## Slide 11 — Zoom: DuckDB, el motor (y por qué no Spark) (45 s)

"Antes de seguir, me detengo un momento en **la herramienta que ha hecho el trabajo pesado de
los dos pasos anteriores**: DuckDB. Lo defino como **'el SQLite de la analítica'**: una base de
datos que procesa con SQL, muy potente, pero que **vive dentro del propio programa**, sin
necesitar un servidor ni un clúster.

Una pregunta típica: *¿por qué no Spark?* Porque mi volumen es de unas **10.000 filas por
ciclo**, y para eso Spark sería **matar moscas a cañonazos** —habría que montar y mantener un
clúster para nada—. DuckDB no necesita infraestructura: lee los archivos directamente, calcula
y escribe. Eso sí, en mi **proyecto gemelo de streaming sí uso Spark**, porque allí el flujo es
continuo y el caso lo pide. La idea de fondo: **elegir la herramienta adecuada a cada problema
también es ingeniería.**"

---

## Slide 12 — Paso 7: mostrarlo (40 s)

"Y el último paso: **enseñarlo**. Convierto esos resúmenes en una **web visual** que
cualquiera entiende: un **mapa de España** con la temperatura de cada estación, gráficas
por provincia y tablas de rankings. La web está hecha con **Streamlit**, que permite
montar una página interactiva **solo con Python**, sin programar aparte la parte visual."

---

## Slide 13 — Todo funciona solo (45 s)

"Una cosa que quiero destacar: esto no son siete programas que yo lanzo a mano. Todo está
**empaquetado en contenedores** y arranca con **un único comando**. Es una **fábrica llave
en mano**: se enciende sola, un temporizador repite 'limpiar y resumir' cada 5 minutos, y
si algo falla —por ejemplo, si la fuente está saturada— **se reintenta solo**. La
herramienta que orquesta todo es **Docker**."

---

## Slide 14 — El viaje completo + tecnología (40 s)

"Recapitulando el viaje entero, ahora con la tecnología de cada paso. Resumido en tres
bloques: **conseguir y transportar** el dato (AEMET, Python, Kafka); **almacenar y
refinar** —las tres capas— con MinIO y DuckDB; y **servir y mostrar** el resultado con
MongoDB y Streamlit. Cada herramienta elegida para lo que es buena."

---

## Slide 15 — ¿Por qué batch? (45 s)

"¿Por qué 'por lotes'? Hay dos formas de procesar datos. La **por lotes**, que es esta:
proceso a tandas cada pocos minutos, como el **camión de la basura**, que pasa a sus horas.
Y la **continua**, dato a dato al instante, como una **cinta sin fin** siempre encendida
—que es justo mi **otro proyecto**, el gemelo de streaming.

La de lotes es más barata; la continua es más rápida pero está siempre activa. Defiendo los
**dos juntos** porque son las **dos caras** de la ingeniería de datos, y haberlas hecho
ambas demuestra que domino las dos."

---

## Slide 16 — Demo (variable)

"Os enseño el sistema funcionando." → seguir el orden del slide (web → almacén → cinta).
Ver URLs en el recuadro de abajo.

> 🔀 **URLs en este equipo** (el batch corre en paralelo con el streaming, por eso puertos
> propios): Web `http://localhost:8501` · Almacén MinIO `http://localhost:9101`
> (admin/admin123) · Cinta Kafka UI `http://localhost:8090` · Mongo Express
> `http://localhost:8081`. *(El streaming usa 8080/9001.)*

---

## Slide 17 — Cierre (20 s)

"En resumen: una **fábrica de datos** que, sola y de principio a fin, recoge la
meteorología real de España, la guarda intacta, la limpia, la resume y la muestra. Un
diseño **robusto** —no pierde datos y se reintenta solo— y **reproducible**. Gracias, quedo
a vuestras preguntas."

---

# 🛡️ Banco de preguntas del tribunal

> Prepáralas en voz alta. Estructura ideal: **respuesta directa → razón → matiz**.
> La columna izquierda usa el lenguaje llano de las slides; aquí puedes ir más técnico.

### Sobre arquitectura y diseño

**P: Si es por lotes, ¿para qué necesitas Kafka? Podrías escribir directo al almacén.**
R: Cierto que para *este* proyecto aislado no es imprescindible. Lo mantengo por tres
razones: (1) **desacopla** ingesta y procesado —si el que guarda cae, el que recoge sigue y
no pierdo nada—; (2) da **capacidad de reproceso** y un colchón ante picos; y (3) es
deliberadamente el **gemelo** del proyecto de streaming, para que la comparación batch vs
streaming sea limpia. Es una decisión consciente.

**P: ¿Por qué las capas Bronze/Silver/Gold están en el almacén y no son colas de Kafka?**
R: Porque la definición **canónica** del patrón Medallón (Databricks/Delta Lake) define las
capas como **niveles de almacenamiento** en el data lake, no como colas. Kafka es transporte
efímero; la fuente de verdad es el bronce, en MinIO. Eso me da reproducibilidad: recalculo
plata y oro desde el bronce cuando quiera.

**P: ¿Por qué DuckDB y no algo más potente como Spark?**
R: Por **volumen y simplicidad**. Mi ciclo mueve unas 10.000 filas; Spark exigiría un
clúster para nada. DuckDB es SQL analítico embebido, lee los ficheros y procesa sin
servidor. En el gemelo de streaming sí uso Spark, porque allí el caso lo pide. Saber
**cuándo NO usar la herramienta pesada** también es ingeniería.

**P: Guardas en MinIO *y* en MongoDB. ¿No es redundante?**
R: Tienen funciones distintas. **MinIO** es el lago: barato y bueno para recalcular y para
analítica. **MongoDB** es la capa de servicio: lecturas rápidas y puntuales para que la web
pinte al instante. Es el patrón clásico *lago + base de servicio*, no redundancia.

### Sobre garantías y robustez

**P: ¿Garantizas que no se pierden datos? ¿Y duplicados?**
R: Sí. El consumidor confirma que ha recibido un mensaje **solo después** de guardarlo
(esto se llama *at-least-once*): así **nunca pierdo**. A cambio podría duplicar, y eso lo
neutralizo aguas abajo: **deduplico** en la capa plata y guardo con **clave única** en
Mongo. Resultado neto: ni pierdo ni quedan duplicados.

**P: ¿Qué pasa si un paso falla a mitad?**
R: Como el bronce es **inmutable**, puedo recalcular plata y oro tantas veces como quiera
sin efectos secundarios; los trabajos son **idempotentes**. Además el sistema se
**auto-recupera**: detecté que, si la fuente daba error justo al arrancar, la tabla de
estaciones no se creaba y el pipeline se quedaba atascado; lo rediseñé para que **cada ciclo
lo reintente** y se construya en cuanto sea posible.

**P: ¿Cómo controlas la calidad del dato?**
R: En dos sitios: al limpiar, un valor corrupto se convierte en 'vacío' en vez de romper el
proceso; y en la capa oro tengo una **métrica de calidad** que cuenta estaciones reportando
y huecos por hora, visible en la web.

**P: ¿Y si una estación no aparece en el listado y se queda sin provincia?**
R: **No pierdo** la observación: queda con provincia 'vacía', y lo monitorizo. Las gráficas
por provincia simplemente filtran esos casos para no ensuciar.

### Sobre operación

**P: Estás corriendo este proyecto y el de streaming a la vez. ¿Cómo evitas que choquen?**
R: Cada proyecto vive en su **propia red aislada**; lo único que comparten es el ordenador.
Así que basta con darles **puertos distintos**: al batch le asigné 9100/9101 y 8090 en su
configuración. Internamente nada cambia. Es justo la ventaja de contenerizar: dos
arquitecturas opuestas conviviendo sin tocar una línea de código.

**P: El temporizador es un bucle sencillo. ¿No deberías usar algo como Airflow?**
R: En producción sí, por dependencias, reintentos y monitorización. El bucle es la versión
mínima que cumple ese papel sin meter otra herramienta pesada en un proyecto académico. La
lógica ya está lista para colgarla de un orquestador real.

**P: ¿Por qué reprocesas todo cada vez y no solo lo nuevo?**
R: Por **simplicidad y correctitud** al volumen actual; rehacer todo garantiza consistencia
y es barato. El diseño ya soporta lo incremental: como el bronce está organizado por
fecha/hora, bastaría con filtrar solo lo nuevo.

### Sobre seguridad y detalles

**P: Veo credenciales tipo `admin/admin123`.**
R: Son valores por defecto **solo para el entorno local**. El secreto real —la clave de la
API de AEMET— va en un archivo aparte que **nunca** se sube al repositorio (lo verifiqué).
En producción iría en un gestor de secretos.

**P: ¿Qué mejorarías si tuvieras más tiempo?**
R: Pruebas automatizadas, procesado incremental, un orquestador real y alertas. Son los
siguientes pasos naturales; la base —separación por capas, idempotencia y
auto-recuperación— ya lo permite sin rediseñar.

---

# ✅ Checklist antes de la defensa

- [ ] `docker compose up -d --build` arranca sin errores.
- [ ] Si tienes el **streaming** arrancado a la vez: puertos del batch remapeados en `.env`
      (web 8501, MinIO 9100/9101, Kafka UI 8090) — ya configurado.
- [ ] La web pinta el **mapa** y los **rankings** (http://localhost:8501).
- [ ] Hay datos visibles en el almacén (bronze/silver/gold) y en Mongo.
- [ ] **Capturas de respaldo** por si falla la red o AEMET el día D (plan B).
- [ ] Presentación **exportada a PDF** (no depender de Marp en vivo).
- [ ] Repasados los slides ⭐: **9 (limpiar/enriquecer)** y el banco de **garantías**.
- [ ] Frase preparada: *"detecté que un fallo de la fuente podía bloquear el pipeline y lo
      hice auto-recuperable"* — el tipo de detalle de fiabilidad que valora un tribunal.
