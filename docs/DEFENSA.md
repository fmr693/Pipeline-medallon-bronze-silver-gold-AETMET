---
marp: true
theme: default
paginate: true
size: 16:9
header: '🌦️ Medallón AEMET · El viaje de un dato meteorológico'
footer: 'f.michael.rodrigo · Defensa de proyecto'
style: |
  section {
    font-size: 22px;
    line-height: 1.32;
    font-family: 'Segoe UI', 'Helvetica Neue', sans-serif;
    color: #1c2833;
    padding: 42px 56px;
  }
  h1 { color: #1f4e79; font-size: 1.34em; margin: 0 0 0.3em; }
  h2 { color: #2a6099; margin: 0.2em 0; }
  h3 { margin: 0.2em 0; }
  p  { margin: 0.32em 0; }
  ul { margin: 0.2em 0; }
  li { margin: 0.08em 0; }
  strong { color: #1f4e79; }
  blockquote {
    background: #eef4fb; border-left: 6px solid #2a6099;
    padding: 0.25em 0.7em; margin: 0.4em 0; border-radius: 4px;
  }
  table { font-size: 0.76em; margin: 0.3em 0; }
  th, td { padding: 0.22em 0.5em; }
  pre { font-size: 0.7em; margin: 0.3em 0; }
  /* "Antes → después": cómo se transforma el dato en este paso */
  .io {
    background:#ffffff; border:2px dashed #2a6099; border-radius:10px;
    padding:0.25em 0.7em; font-size:0.9em; display:inline-block; margin-top:0.25em;
  }
  /* "Estás aquí": barra de flujo al pie de cada paso */
  .flow { font-size: 0.74em; color: #7f8c8d; margin-top: 0.45em; }
  .flow b { color: #1f4e79; background: #ffe9a8; padding: 0.05em 0.4em; border-radius: 5px; }
  /* Etiqueta de tecnología */
  .tech { background:#1f4e79; color:#fff; padding:0.08em 0.5em; border-radius:14px; font-size:0.82em; white-space:nowrap; }
  /* Portada / cierre centrados */
  section.lead { text-align: center; }
  section.lead h1 { font-size: 2em; }
  /* Tintes por capa del medallón */
  section.bronze { background: linear-gradient(135deg,#ffffff 58%,#f4e3d0); border-top: 14px solid #cd7f32; }
  section.silver { background: linear-gradient(135deg,#ffffff 58%,#e8ecef); border-top: 14px solid #9fa8b0; }
  section.gold   { background: linear-gradient(135deg,#ffffff 58%,#faf0cf); border-top: 14px solid #d4af37; }
---

<!--
GUION: docs/GUION.md tiene el discurso slide a slide y el banco de preguntas.
EXPORTAR: extensión "Marp for VS Code" → "Marp: Export slide deck" → PDF.
Plantilla de cada fase: Qué hace · Por qué · Cómo · Tecnología y papel · Antes→Después.
-->

<!-- _class: lead -->

# 🌦️ Medallón AEMET

## El viaje de un dato meteorológico
### desde una estación en España hasta un gráfico en pantalla

**Un sistema que recoge, limpia y resume la meteorología de toda España, solo.**

f.michael.rodrigo

---

<!-- _class: lead -->

# ¿Qué hace este proyecto, en una frase?

> Recoge la temperatura, lluvia y viento de **~9.400 estaciones** de España cada 5 minutos,
> y los convierte en **mapas y gráficas** fáciles de leer.

### 🏭 La idea clave: una "fábrica de datos"

El dato entra **sucio y en bruto**… y va pasando por estaciones de trabajo que lo **refinan**.

*Igual que una mina refina el mineral:* 🥉 bronce → 🥈 plata → 🥇 oro.

---

# 🗺️ El mapa del viaje (visión global)

```text
  🌍          📤          🚇            🥉          🥈          🥇          📊
 AEMET  ─► Recoger ─► Transportar ─► Guardar ─► Limpiar ─► Resumir ─► Mostrar
 (origen)  el dato     el dato       en bruto   y enriquecer  en informes  al usuario
```

- Cada caja es **un paso** del viaje. Vamos a recorrerlos uno a uno.
- Las tres del medio —**🥉 Guardar, 🥈 Limpiar, 🥇 Resumir**— son las **capas Medallón**:
  el dato vale más en cada paso.

> 💡 En cada paso verás abajo la barra del **"estás aquí"** y un recuadro **"antes → después"**.

---

# 🥉🥈🥇 La metáfora del Medallón

Las tres capas centrales tienen nombre de metal **a propósito**: el dato gana valor.

| Capa | Qué es | Como en una cocina… |
|------|--------|----------------------|
| 🥉 **Bronce** | El dato **crudo**, tal cual llega | Ingredientes recién comprados, sin tocar |
| 🥈 **Plata** | El dato **limpio y completo** | Ingredientes lavados, pelados y cortados |
| 🥇 **Oro** | El dato **resumido y listo** | El plato terminado, servido en la mesa |

> Nunca se tira nada: si algo sale mal, siempre puedo volver al **bronce** (el crudo) y rehacer.

---

# 🌍 Paso 1 — El origen: AEMET

> **Qué hace:** es de **dónde nace el dato** — la agencia oficial del tiempo en España.

**🤔 Por qué** — necesitamos una fuente **real y fiable**; no nos inventamos nada.

**⚙️ Cómo** — AEMET publica sus mediciones en una "web para programas" (una *API*) a la que nos conectamos.

**🛠️ Tecnología y papel** — <span class="tech">🌐 API de AEMET</span>: la **cantera** de materia prima.

<span class="io">🌍 estaciones por toda España → 📦 **miles de mediciones en bruto**</span>

<span class="flow">🌍 <b>「Origen」</b> ▸ 📤 Recoger ▸ 🚇 Transportar ▸ 🥉 Guardar ▸ 🥈 Limpiar ▸ 🥇 Resumir ▸ 📊 Mostrar</span>

---

# 📤 Paso 2 — Recoger el dato

> **Qué hace:** cada 5 minutos descarga todo de AEMET y lo suelta en la cinta.

**🤔 Por qué** — para tener datos **frescos automáticamente**, sin lanzar nada a mano.

**⚙️ Cómo** — un bucle: **pide → recibe** miles de mediciones → **las envía** una a una.

**🛠️ Tecnología y papel** — <span class="tech">🐍 Python</span> + <span class="tech">🚇 Kafka</span>: el **repartidor** 🛵.

<span class="io">🌍 AEMET → 📤 recogida cada 5 min → 🚇 a la cinta</span>

<span class="flow">🌍 Origen ▸ 📤 <b>「Recoger」</b> ▸ 🚇 Transportar ▸ 🥉 Guardar ▸ 🥈 Limpiar ▸ 🥇 Resumir ▸ 📊 Mostrar</span>

---

# 🚇 Paso 3 — Transportar sin perder nada

> **Qué hace:** lleva el dato de quien lo recoge a quien lo guarda, **sin perder ninguno**.

**🤔 Por qué** — si la parte de guardar se cae, los datos **esperan en la cinta** en vez de perderse.

**⚙️ Cómo** — funciona como una **cola**: entran por un lado y se leen por el otro, en orden.

**🛠️ Tecnología y papel** — <span class="tech">🚇 Apache Kafka</span>: la **cinta transportadora** (el "metro" de los datos).

<span class="io">📨📨📨 mensajes **en cola y a salvo** hasta que se guarden</span>

<span class="flow">🌍 Origen ▸ 📤 Recoger ▸ 🚇 <b>「Transportar」</b> ▸ 🥉 Guardar ▸ 🥈 Limpiar ▸ 🥇 Resumir ▸ 📊 Mostrar</span>

---

<!-- _class: bronze -->

# 🥉 Paso 4 — Guardar el dato CRUDO

> **Qué hace:** guarda el dato **tal cual llega**, sin cambiar ni una coma.

**🤔 Por qué** — es la **"foto original" intocable**: si algo falla después, siempre puedo volver aquí.

**⚙️ Cómo** — lo escribe en archivos ordenados por **fecha y hora**, y **nunca** los modifica.

**🛠️ Tecnología y papel** — <span class="tech">🗄️ MinIO</span> (disco en la nube): la **despensa** de materia prima.

<span class="io">📨 mensaje → 🥉 **archivo crudo guardado para siempre**</span>

<span class="flow">🌍 Origen ▸ 📤 Recoger ▸ 🚇 Transportar ▸ 🥉 <b>「Guardar crudo」</b> ▸ 🥈 Limpiar ▸ 🥇 Resumir ▸ 📊 Mostrar</span>

---

<!-- _class: silver -->

# 🥈 Paso 5 — Limpiar y enriquecer

> **Qué hace:** deja el dato **limpio y completo**, listo para usar.

**🤔 Por qué** — el crudo viene **sucio** (formatos raros, repetidos) y **le falta info** (solo trae un código, no la provincia).

**⚙️ Cómo** — 🧽 corrige formatos y tira basura · 👯 **quita los repetidos** · 🏷️ **le añade la provincia**.

**🛠️ Tecnología y papel** — <span class="tech">🦆 DuckDB</span>: la **cocina de preparación**.

<span class="io">🗑️ sucio · duplicado · sin provincia → ✨ **limpio · único · con provincia**</span>

<span class="flow">🌍 Origen ▸ 📤 Recoger ▸ 🚇 Transportar ▸ 🥉 Guardar ▸ 🥈 <b>「Limpiar」</b> ▸ 🥇 Resumir ▸ 📊 Mostrar</span>

---

<!-- _class: gold -->

# 🥇 Paso 6 — Resumir en informes útiles

> **Qué hace:** convierte miles de filas en **los resúmenes que de verdad interesan**.

**🤔 Por qué** — nadie quiere leer 10.000 filas: quiere *"la media de Madrid"* o *"la estación más calurosa"*.

**⚙️ Cómo** — **agrupa y calcula**: medias, máximos, mínimos y **rankings** por provincia y día.

**🛠️ Tecnología y papel** — <span class="tech">🦆 DuckDB</span>: el **plato terminado**.

<span class="io">📋 miles de filas limpias → 📊 **4 informes claros** (medias, rankings, calidad…)</span>

<span class="flow">🌍 Origen ▸ 📤 Recoger ▸ 🚇 Transportar ▸ 🥉 Guardar ▸ 🥈 Limpiar ▸ 🥇 <b>「Resumir」</b> ▸ 📊 Mostrar</span>

---

# 🦆 Zoom: el motor de los pasos 5 y 6 — DuckDB

> **DuckDB = "el SQLite de la analítica":** procesa datos con SQL, potente, pero **sin servidor ni clúster** (vive dentro del propio programa).

**Su papel aquí** — es el **motor** que limpia (🥈) y resume (🥇): lee directo de MinIO, calcula y escribe.

**🤔 ¿Por qué DuckDB y no Spark?**

| | 🦆 **DuckDB** (elegido) | ⚡ **Spark** |
|---|---|---|
| Cómo funciona | Embebido: se enciende y se apaga | Necesita un **clúster** encendido |
| Ideal para | MB–GB (**este caso**) | TB y muchas máquinas |
| Montaje | **Cero** configuración | Complejo |

> 🎯 Para **~10.000 filas/ciclo**, Spark sería excesivo. En el gemelo de **streaming sí uso Spark**. Elegir bien la herramienta **también es ingeniería**.

---

# 📊 Paso 7 — Mostrarlo al usuario

> **Qué hace:** enseña todo en una **web visual** que cualquiera entiende de un vistazo.

**🤔 Por qué** — es el **objetivo final**: que una persona vea el tiempo de España sin saber de datos.

**⚙️ Cómo** — lee los resúmenes y los **pinta**: mapa, gráficas y tablas; se actualiza solo.

**🛠️ Tecnología y papel** — <span class="tech">📊 Streamlit + Plotly</span> (la web) y <span class="tech">🍃 MongoDB</span> (sirve los datos): el **escaparate** 🪟.

<span class="io">🥇 datos resumidos → 🗺️ mapa · 📈 gráficas · 🏆 rankings</span>

<span class="flow">🌍 Origen ▸ 📤 Recoger ▸ 🚇 Transportar ▸ 🥉 Guardar ▸ 🥈 Limpiar ▸ 🥇 Resumir ▸ 📊 <b>「Mostrar」</b></span>

---

# ⚙️ Y todo esto… funciona solo

> **Qué hace:** las 7 piezas viven en **contenedores** y arrancan con **un único comando**.

```bash
docker compose up -d --build
```

- 🏭 Es una **fábrica llave en mano**: se enciende sola y se mantiene sola.
- ⏱️ Un **temporizador** repite "limpiar → resumir" cada 5 min → el panel siempre al día.
- 🔁 Si algo falla (p. ej. la fuente saturada), **se reintenta solo** en el siguiente ciclo.

**🛠️ Tecnología y papel** — <span class="tech">🐳 Docker Compose</span>: el **capataz** que empaqueta, conecta y orquesta todo.

---

# 🗺️ El viaje completo… y su tecnología

```text
 🌍 AEMET ─► 📤 Recoger ─► 🚇 Transportar ─► 🥉 Guardar ─► 🥈 Limpiar ─► 🥇 Resumir ─► 📊 Mostrar
   API        Python        Kafka            MinIO         DuckDB        DuckDB       Streamlit
  oficial   (repartidor)   (la cinta)     (la despensa)  (la cocina)   (el plato)  (el escaparate)
                                          └─────────── 🥉🥈🥇 Medallón ───────────┘
```

| Bloque | Piezas | Su papel en una palabra |
|---|---|---|
| **Conseguir y transportar** | 🌐 AEMET · 🐍 Python · 🚇 Kafka | Traer el dato a casa |
| **Almacenar y refinar** | 🗄️ MinIO · 🦆 DuckDB | Guardar y dar valor (las 3 capas) |
| **Servir y mostrar** | 🍃 MongoDB · 📊 Streamlit | Enseñar el resultado |

---

# 🤔 ¿Por qué "por baches" (batch)?

Hay dos formas de procesar datos. Yo he hecho la de **lotes**. *(El gemelo es la otra: streaming.)*

| | 🟦 **Por lotes** (este) | 🟧 **Continuo** (el gemelo) |
|---|---|---|
| Cuándo procesa | Cada X minutos, **a tandas** | **Al instante**, dato a dato |
| Como… | El **camión de la basura** | Una **cinta sin fin** |
| Latencia | Minutos | Segundos |
| **Motor** | 🦆 DuckDB (ligero, sin clúster) | ⚡ Spark (potente, para flujo) |
| Coste | Más barato | Siempre encendido |

> Defiendo **los dos proyectos juntos**: son las **dos caras** de la ingeniería de datos.

---

# 🎬 Demo en vivo

1. Enseñar la **web** 📊 → http://localhost:8501
   *(mapa de España, gráficas por provincia, rankings)*
2. Enseñar el **almacén** 🗄️ → http://localhost:9101
   *(las carpetas bronze / silver / gold con el dato en cada estado)*
3. Enseñar la **cinta** 🚇 → http://localhost:8090
   *(los mensajes circulando en tiempo real)*

> 🔀 Puertos propios porque el batch corre **en paralelo** con el proyecto de streaming.
> 🛟 *Plan B:* capturas de pantalla por si falla la red el día de la defensa.

---

<!-- _class: lead -->

# ✅ En resumen

**Una fábrica de datos que, sola y de principio a fin:**

🌍 recoge la meteorología real de España → 🥉 la guarda intacta →
🥈 la limpia y enriquece → 🥇 la resume → 📊 la muestra en una web.

Diseño **robusto** (no pierde datos, se reintenta solo) y **reproducible**
(siempre puede rehacerse desde el dato crudo).

## ¿Preguntas? 🙋  ¡Gracias!
