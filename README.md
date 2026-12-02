# John Deere — Simulación multiagente de siembra autónoma

Motor de simulación en Python y AgentPy para estudiar la cooperación de tres tractores autónomos que deben sembrar un terreno con obstáculos y recursos limitados. El proyecto compara una línea base reactiva con una arquitectura coordinada mediante Blackboard y una extensión de aprendizaje por refuerzo tabular para el abastecimiento de semillas.

Proyecto académico del reto John Deere en sistemas multiagente. La visualización tridimensional se encuentra en un repositorio independiente: [MultiagentesUnity](https://github.com/woloqo/MultiagentesUnity).

## Índice

- [Objetivo y modelo](#objetivo-y-modelo)
- [Instalación](#instalación)
- [Ejecución e integración con Unity](#ejecución-e-integración-con-unity)
- [Arquitectura del software](#arquitectura-del-software)
- [Algoritmos de navegación](#algoritmos-de-navegación)
- [Políticas de los agentes](#políticas-de-los-agentes)
- [Coordinación mediante Blackboard](#coordinación-mediante-blackboard)
- [Q-learning](#q-learning)
- [API HTTP](#api-http)
- [Experimentos y pruebas](#experimentos-y-pruebas)
- [Métricas y resultados](#métricas-y-resultados)
- [Diagnóstico y solución de problemas](#diagnóstico-y-solución-de-problemas)
- [Limitaciones](#limitaciones)

## Objetivo y modelo

Completar la siembra de todas las celdas válidas del campo minimizando tiempo, desplazamiento, consumo energético, esperas, colisiones y desequilibrio de trabajo. Los tractores no tienen recursos infinitos: deben regresar a las estaciones cuando sea necesario y coordinar el uso del espacio.

El mundo es una cuadrícula discreta con coordenadas `(fila, columna)`, indexadas desde cero. No se permiten movimientos diagonales. Las rocas son obstáculos estáticos; los demás tractores son obstáculos dinámicos. Las estaciones son transitables, pero no sembrables.

### Configuración predeterminada

| Parámetro | Valor |
|---|---|
| Campo | 15 × 15 (225 celdas) |
| Tractores | 3 |
| Gasolinera G | (14, 4) |
| Estación de semillas S | (14, 10) |
| Inicios fijos | (0, 0), (0, 5), (0, 10) |
| Orientación inicial | S (sur) |
| Capacidad de combustible | 80 unidades |
| Capacidad de semillas | 30 unidades |
| Coste de avance | 1 unidad |
| Coste adicional de giro | 0.5 unidades por cambio de dirección |
| Coste nominal de espera | 0.1 unidades por tick |
| Margen energético | 5 unidades |
| Umbral de semillas Improved sin Q | 2 |
| Límite predeterminado | 3000 ticks |
| Densidades experimentales principales | 0 %, 5 %, 10 % |

Todos estos parámetros generales se encuentran en [`config/params.yaml`](config/params.yaml). La API acepta densidades desde 0 hasta menos de 0.5; el panel principal de Unity limita su selección a 30 %. Una densidad alta puede dificultar la generación de un campo conectado y no implica factibilidad energética.

El número de obstáculos se calcula redondeando `densidad × 225`. Sin obstáculos hay 223 celdas sembrables; las dos estaciones se excluyen. La cobertura se mide exclusivamente sobre las celdas sembrables.

### Generación reproducible

`world.py` genera obstáculos sin reemplazo y protege las estaciones y, en modo fijo, los inicios. Comprueba conectividad mediante BFS y reintenta hasta 500 veces si es necesario. En modo aleatorio selecciona tres celdas distintas, transitables, sembrables y accesibles desde ambas estaciones después de generar el mapa. El generador aleatorio de AgentPy utiliza la semilla del episodio. Para repetir un escenario, conserva también el modo de inicio, la densidad, el código, los parámetros y las políticas utilizadas.

## Instalación

### Requisitos

- Git.
- Python 3.12 recomendado (es la versión de la imagen Docker del repositorio).
- `pip` y `venv` para ejecución nativa.
- Docker y Docker Compose v2 como alternativa para el servidor de Unity.
- Unity no es necesario para ejecutar experimentos o pruebas de Python.

```sh
git clone https://github.com/clarisabazalduatec/tractoresEmulador.git
cd tractoresEmulador
```

### Linux/macOS (Bash o Zsh)

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### Linux con Fish (incluido Arch Linux)

```fish
python -m venv .venv
source .venv/bin/activate.fish
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

En Arch Linux, el entorno virtual evita `externally-managed-environment`. No es necesario instalar paquetes globalmente ni usar `--break-system-packages`.

### Windows (PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
```

También es posible activar el entorno con `.\.venv\Scripts\Activate.ps1` si la política de ejecución local lo permite.

`requirements.txt` instala AgentPy, NumPy, pandas, SciPy, PyYAML, pytest, Matplotlib, Jupyter, ipywidgets y tabulate. Si únicamente se desea servir la simulación a Unity, usar `requirements-unity.txt` en su lugar. Todas las instrucciones de ejecución nativa siguientes presuponen estar en la raíz y utilizar el intérprete del entorno virtual.

## Ejecución e integración con Unity

### Docker (servidor de visualización)

```sh
docker compose up -d --build
docker compose ps
docker compose logs -f sim
```

El servicio `sim` utiliza Python 3.12-slim, instala las dependencias mínimas y copia `src/` y `config/` a `/app`. El servidor escucha dentro del contenedor en `0.0.0.0:8000`; Compose publica el puerto exclusivamente en `127.0.0.1:8000` del host.

El comando predeterminado del Dockerfile inicia Improved, densidad 10 %, semilla 0 e inicios fijos. La versión actual del servidor carga por defecto `config/qlearning_demo_policies.json` y activa Q-learning: no es necesario agregar `--q-policies` al Compose existente.

```sh
curl -s http://127.0.0.1:8000/health
curl -s http://127.0.0.1:8000/state
```

Para reconstruir tras actualizar el código o las tablas:

```sh
docker compose up -d --build --force-recreate
```

Para detener y eliminar el contenedor:

```sh
docker compose down
```

El Dockerfile actual no copia `experiments/` ni `tests/`: para experimentos y pytest usar la instalación nativa. Los episodios activos viven en memoria y se pierden al reiniciar el proceso.

### Ejecución manual del servidor

```sh
python -m pip install -r requirements-unity.txt
python -m src.unity_server --architecture improved --density 0.10 --seed 0 --q-policies config/qlearning_demo_policies.json
```

Para iniciar un escenario conocido con posiciones aleatorias:

```sh
python -m src.unity_server --architecture improved --density 0.30 --seed 71812 --start-mode random --q-policies config/qlearning_demo_policies.json
```

En Windows se incluye `run_unity_demo.bat` y `run_unity_demo.ps1`. El lanzador prepara el entorno virtual y las dependencias mínimas y arranca el servidor con las tablas incluidas. Mantener su ventana abierta. Para usar otro puerto, PowerShell admite `-Port`.

**Importante:** en la versión actual `--q-policies` tiene una ruta predeterminada y el servidor inicia con Q-learning habilitado. Omitir la opción no lo desactiva. Para ejecutar Improved sin Q-learning o Baseline a través de HTTP, iniciar primero el servidor normalmente y enviar un `POST /reset` con `q_learning: false` y la arquitectura deseada. El arranque directo con `--architecture baseline` no es apropiado mientras la sesión inicial active Q-learning por defecto.

### Conectar Unity

1. Clonar [MultiagentesUnity](https://github.com/woloqo/MultiagentesUnity) y abrir el proyecto con la versión del Editor indicada en su `ProjectSettings/ProjectVersion.txt`.
2. Importar las dependencias gráficas según `ASSET_STORE_DEPENDENCIES.md` del proyecto Unity.
3. Abrir `Assets/Scenes/SampleScene.unity` y pulsar Play.
4. Elegir **Iniciar episodio** para crear un escenario nuevo o **Conectar con el episodio activo de Python** para reproducir uno preparado mediante la API.

El panel principal genera automáticamente una semilla al iniciar un episodio nuevo. Para una semilla exacta, preparar el episodio con el servidor o `/reset` y utilizar **Conectar**. No pulsar **Iniciar episodio** después de preparar el escenario, pues lo reemplazaría.

## Arquitectura del software

```mermaid
flowchart TD
    U[Unity: panel y visualización] <-->|HTTP JSON| H[unity_server.py]
    H --> M[FarmModel / AgentPy]
    M --> A[TractorAgent o ImprovedTractor]
    A --> P[A* y políticas de recursos]
    A --> B[Blackboard solo Improved]
    P --> A
    B --> W[WorldState: validación y ejecución]
    A -->|Baseline| W
    W --> M
    W --> F[Campo, recursos, siembra y métricas]
```

Python es la fuente de verdad. Unity no calcula rutas ni autoriza acciones. El adaptador HTTP controla una sesión de `FarmModel`; las reglas se mantienen en `WorldState`.

### Estructura

```text
tractoresEmulador/
├── config/
│   ├── params.yaml
│   └── qlearning_demo_policies.json
├── src/
│   ├── agents.py         # Agente baseline
│   ├── improved.py       # Agente coordinado y decisión Q
│   ├── blackboard.py     # Tareas, reservas, cesión y recuperación
│   ├── planner.py        # A*, BFS, franjas y zigzag
│   ├── world.py          # Campo, conectividad y Dijkstra
│   ├── state.py          # Estado individual y resultados de acciones
│   ├── rules.py          # Motor de reglas y métricas
│   ├── model.py          # Ciclo de AgentPy
│   ├── qlearning.py      # Política tabular y carga de tablas
│   └── unity_server.py   # API HTTP
├── experiments/          # Simulaciones, evaluación y diagnóstico
├── notebooks/            # Dashboard y análisis
├── tests/                # Pruebas automatizadas
├── results/              # Resultados y figuras
├── docs/                 # Documentación técnica y académica
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── requirements-unity.txt
├── run_unity_demo.bat
└── run_unity_demo.ps1
```

### Ciclo de un tick

```text
Inicializar campo, tractores y tareas
Mientras no se complete la siembra ni se alcance el límite:
    Recoger una acción propuesta por cada tractor
    Si la arquitectura es Improved:
        Construir intenciones (acción, destino)
        Coordinar movimientos y reservas mediante Blackboard
    Validar y aplicar las acciones en WorldState
    Actualizar posiciones, recursos, ocupación y matriz de siembra
    Actualizar contadores y telemetría
    Si Improved: actualizar propiedad y reparto de tareas
    Registrar métricas y comprobar condición de terminación
```

Las acciones son `N`, `S`, `E`, `O`, `sembrar`, `esperar`, `cargar_G` y `cargar_S`. Sembrar consume una semilla y marca la celda; recargar repone la capacidad correspondiente y requiere encontrarse en su estación. El motor impide sembrar rocas, estaciones o celdas ya sembradas y valida los recursos antes de ejecutar. La arquitectura baseline permite y contabiliza colisiones; Improved intenta evitarlas mediante coordinación y una validación adicional del mundo.

## Algoritmos de navegación

### A* con orientación

El estado de búsqueda no es solamente una celda, sino `(celda, dirección)`. Dos llegadas a la misma celda pueden tener diferentes costes futuros porque girar consume energía.

Para una transición de dirección `d` a `d'`:

```math
c(s,s') = c_{move} + c_{turn}\,\mathbf{1}_{d \ne d'}
```

La función de evaluación es:

```math
f(s)=g(s)+h(s),\qquad h(s)=c_{move}(|r-r_g|+|c-c_g|)
```

La heurística Manhattan no sobreestima el coste en la cuadrícula cardinal con costes no negativos. Con los parámetros predeterminados, avanzar recto cuesta 1 y cambiar de dirección y avanzar cuesta 1.5. No hay un coste separado para girar 90° frente a 180°: cualquier cambio de dirección tiene el mismo recargo.

El algoritmo mantiene una cola de prioridad, el menor coste conocido por estado y un mapa de padres; devuelve acciones, celdas de la ruta y coste total, o `None` si no existe ruta. Si origen y destino coinciden, devuelve una ruta vacía de coste cero.

```text
Insertar estado inicial en cola de prioridad
Mientras la cola no esté vacía:
    Extraer estado con menor g + h
    Ignorar entradas obsoletas
    Si la celda es el destino, reconstruir la ruta
    Para cada vecino transitable no excluido:
        Calcular coste de movimiento y cambio de orientación
        Si mejora el coste conocido:
            Guardar padre y actualizar la cola
Retornar None si no se alcanza la meta
```

Con V celdas y E aristas cardinales, hay como máximo 4V estados orientados y un número lineal de transiciones respecto a V. Con heap, el coste temporal de peor caso es O(V log V) en esta cuadrícula y el espacio O(V), sin incluir las búsquedas adicionales que realiza cada agente por tick. La optimalidad es para la ruta individual y el conjunto de celdas excluidas en ese instante; no garantiza una solución global óptima multiagente.

### BFS y Dijkstra

- BFS comprueba la conectividad del campo y la accesibilidad de las posiciones iniciales. También existe `bfs_path` como comparación de rutas de mínimo número de pasos, sin coste de giro. Complejidad O(V + E).
- `Field.min_cost` implementa Dijkstra sobre `(celda, dirección)` para calcular el coste mínimo estático entre dos puntos, incluyendo cambios de orientación. Sus resultados se almacenan en una caché LRU de hasta 12000 entradas.
- Improved primero intenta A* evitando las posiciones de otros tractores. Si no encuentra ruta, vuelve a intentar sobre el mapa estático; el Blackboard decide si los movimientos propuestos pueden ejecutarse o si hace falta esperar o ceder.

### Franjas y zigzag

Las columnas se dividen en tres franjas contiguas de cinco columnas. `zigzag_order` recorre una columna hacia abajo y la siguiente hacia arriba, omitiendo celdas no sembrables. En baseline el orden permanece fijo; en Improved proporciona la asignación inicial y luego se seleccionan objetivos mediante coste de ruta y reparto dinámico. No se utiliza un algoritmo independiente de Coverage Path Planning global.

## Políticas de los agentes

| Característica | Baseline | Improved | Improved + Q-learning |
|---|---|---|---|
| Tareas | Franja fija | Blackboard | Blackboard |
| Navegación | A* | A* con ocupación dinámica y alternativa estática | Igual |
| Coordinación | Sin intenciones compartidas | Reservas y cesión | Igual |
| Gasolina | Regla reactiva de retorno | Regla anticipada y validación energética | Igual |
| Semillas | Cuando quedan menos de 1 | Umbral configurable (2) | Decisión tabular y recarga forzada al agotarse |
| Prevención de colisiones | No coordinada | Blackboard + WorldState | Igual |

### Combustible

Sea F el combustible disponible y R el coste mínimo de regresar a G. `WorldState.needs_refuel` solicita recarga cuando F es menor que R más el margen configurado. Improved añade una condición anticipada: F menor o igual al coste de la ruta calculada a G más 12 unidades. El combustible tiene prioridad sobre la recarga de semillas y la siembra.

El Blackboard verifica cada movimiento con:

```math
F \ge c_{paso}+c_{retorno}+m
```

El margen m vale 0 cuando el objetivo es G y, en otro caso, el margen configurado (5). Se intenta calcular el retorno evitando otros tractores y se usa el coste estático como cota inferior si no existe ruta dinámica. Una espera solo consume combustible si conserva el mínimo estático de retorno; en caso contrario se representa como una espera con motor apagado.

Después de recargar, Improved prioriza abandonar G. `station_exit` busca una celda vecina libre, distinta de S, energéticamente segura, y prefiere mayor separación respecto a los otros tractores activos.

## Coordinación mediante Blackboard

El Blackboard mantiene propiedad de tareas (`claims`), reservas por tick, contadores de subastas, cesiones y recuperación. No reemplaza la validación física del mundo.

### Asignación y redistribución

1. Eliminar de las tareas las celdas sembradas.
2. Liberar las tareas de los agentes incapacitados energéticamente o terminados. La incapacidad se estima comprobando si existe un paso vecino con energía suficiente para regresar después a G; no es una prueba completa de accesibilidad dinámica.
3. Si no hay propiedad de tareas, asignar las pendientes según las franjas iniciales de los agentes disponibles.
4. Para celdas sin propietario, buscar candidatos con ruta evitando la ocupación actual y minimizar:

```math
b_i(c)=C_{A^*}(i,c)+0.35\,L_i
```

L es la cantidad de tareas actualmente asignadas al tractor. Se actualiza después de cada adjudicación. El identificador desempata las ofertas iguales. Si nadie tiene ruta dinámica, la celda permanece sin asignar hasta otra subasta.

5. Si un tractor disponible ya no tiene tareas, puede recibir del agente con mayor carga hasta `max(1, count // 4)` tareas, si el donante tiene al menos dos y existen rutas; se priorizan los objetivos de menor coste.

### Selección de objetivos

Se excluyen las celdas sembradas y las ocupadas por otros tractores. El objetivo vigente se conserva mientras sea válido; si no, se elige el de menor coste A*, con alternativa estática. Tras ocho movimientos bloqueados consecutivos detectados por el modelo, un objetivo de trabajo puede abandonarse y entrar en un período de enfriamiento de 20 ticks. Si todos los candidatos están en enfriamiento, se permite reintentarlos.

### Reservas y conflictos

- Validar energía antes de reservar.
- Restringir la entrada a estaciones ocupadas y proteger G cuando otro agente necesita recargar.
- Para destinos duplicados, priorizar la salida de G después de recargar, luego los agentes con objetivo G, menor reserva energética y menor ID.
- Permitir movimientos de seguimiento cuando el ocupante está abandonando una celda hacia otra posición válida.
- Intentar cesiones laterales seguras cuando un ocupante bloquea el paso; no se autoriza un intercambio directo de posiciones.
- Revalidar las maniobras y cancelar conflictos pendientes hasta alcanzar un punto fijo. Una cadena de movimientos deja de ser válida si alguno de sus ocupantes no se mueve.
- Entregar el conjunto final de acciones a `WorldState`, que vuelve a validar los movimientos.

### Recuperación condicional de congestión (V6_T4)

La versión actual incorpora un mecanismo conservador contra el bloqueo de los tres tractores cerca de G. No permite libremente atravesar estaciones durante toda la simulación.

```text
Al comienzo de plan_moves:
    recovery_active = (esperas simultáneas consecutivas >= 4)
                      y (G no tiene ocupante)
                      y (algún agente tiene objetivo G)
    Si recovery_active:
        permitir tránsito excepcional hacia G aunque otro agente la necesite
        incrementar recovery_attempts
    Mantener las validaciones de energía, ocupación y reservas
    Mantener la prohibición de usar G para cesión si el agente no va a recargar
Al finalizar la coordinación:
    Si todas las acciones aprobadas son esperar y quedan tareas:
        incrementar global_wait_ticks
    En otro caso:
        reiniciar global_wait_ticks
```

El permiso se recalcula cada tick; no se otorga combustible artificial ni se teletransportan tractores. Es una heurística de recuperación, no una demostración de ausencia de deadlocks. Detecta espera simultánea aprobada, no necesariamente oscilaciones, bloqueos parciales o cualquier falta de progreso efectivo. La constante de cuatro ticks se seleccionó experimentalmente.

## Q-learning

### Qué aprende y qué no

Cada tractor tiene su propia tabla Q. La política decide si conviene **continuar** sembrando o **reabastecer** semillas. No aprende a navegar, asignar tareas, evitar colisiones ni decidir la gasolina; esas funciones permanecen en las reglas, A* y Blackboard.

El agente consulta la política cuando tiene como máximo cinco semillas, tiene más tareas pendientes que semillas disponibles y el nivel de semillas cambió desde la última decisión (o llegó a cero). Si se agotan las semillas, el abastecimiento es obligatorio. La decisión de gasolina sigue teniendo prioridad.

### Estado discreto

```python
(min(int(seeds), 10),
 min(int(distance // 5), 4),
 min(int(pending // 10), 4))
```

`distance` representa coste energético mínimo estático a S, incluyendo cambios de orientación; `pending` representa tareas asignadas por Blackboard. La discretización limita nominalmente el espacio a 11 × 5 × 5 estados, aunque la política se consulta solo en un subconjunto. El combustible no es una dimensión explícita del estado Q.

### Acciones, recompensa y actualización

Las acciones disponibles son `continuar` y `reabastecer`. Durante entrenamiento se usa una política epsilon-greedy: exploración aleatoria con probabilidad ε, y explotación de la acción de mayor Q en otro caso. En estados sin tabla, la estrategia de respaldo es recargar con dos semillas o menos, continuar en otro caso.

```math
r=5\Delta S-0.1\Delta t-0.05\Delta E
```

ΔS es el número de celdas sembradas por el tractor desde la decisión anterior, Δt los ticks transcurridos y ΔE el combustible consumido en ese intervalo. La actualización al observar la siguiente decisión o el fin del episodio es:

```math
Q(s,a)\leftarrow Q(s,a)+\alpha[r+\gamma^{\max(1,\Delta t)}\max_{a'}Q(s',a')-Q(s,a)]
```

El término futuro es cero en una transición terminal. Los hiperparámetros predeterminados de entrenamiento son α=0.2, γ=0.9 y ε=0.1. El descuento depende de la duración, pues una decisión de recarga puede extenderse varios ticks.

En evaluación las tablas se cargan con ε=0 y `q_training=False`: no se exploran acciones ni se actualizan valores. `config/qlearning_demo_policies.json` contiene tres tablas experimentales de demostración procedentes de un entrenamiento de 20 semillas por cada una de tres densidades; no requiere reentrenamiento para iniciar Unity.

### Entrenar y evaluar

```sh
python -m experiments.train_qlearning --episodes 30 --density 0.05 --output results/qlearning/policies.json
```

Evaluación con entrenamiento previo y semillas de evaluación separadas:

```sh
python -m experiments.evaluate_qlearning --train-per-density 40 --eval-per-density 20 --eval-start-seed 10000 --start-mode fixed --output results/qlearning_experiment
```

Evaluar las tablas de demostración sin modificarlas, usando posiciones aleatorias:

```sh
python -m experiments.evaluate_qlearning --policy config/qlearning_demo_policies.json --eval-per-density 20 --eval-start-seed 50000 --start-mode random --output results/qlearning_random
```

El evaluador comprueba igualdad de mapas e inicios dentro de cada par Improved/Q-learning, y que las tablas y su archivo no cambien durante evaluación. Los tiempos de finalización comparables se calculan para pares en los que ambos episodios terminan; otros acumulados se interpretan hasta el límite de ticks. No sustituir las tablas de demostración sin evaluar las nuevas.

## API HTTP

El adaptador utiliza `ThreadingHTTPServer` de la biblioteca estándar de Python, no FastAPI. Mantiene una sola sesión compartida, protegida por un bloqueo de concurrencia. URL local predeterminada: `http://127.0.0.1:8000`.

| Método | Ruta | Efecto |
|---|---|---|
| GET | `/health` | Estado del servicio y versión del esquema |
| GET | `/state` | Snapshot actual, sin avanzar |
| POST | `/step` | Ejecuta un tick si el episodio sigue activo |
| POST | `/reset` | Construye un episodio nuevo y devuelve su tick 0 |

### Crear un escenario específico

Comando compatible con Fish, Bash y Zsh:

```sh
curl -s -X POST http://127.0.0.1:8000/reset \
  -H 'Content-Type: application/json' \
  -d '{"density":0.30,"seed":71812,"start_mode":"random","q_learning":true,"architecture":"improved"}'
```

Para Improved sin aprendizaje, cambiar `q_learning` a `false`; para Baseline, utilizar además `architecture: "baseline"`. En PowerShell usar `curl.exe` o `Invoke-RestMethod`:

```powershell
$body = @{density=0.30; seed=71812; start_mode='random'; q_learning=$true; architecture='improved'} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/reset -ContentType 'application/json' -Body $body
```

Los campos omitidos conservan la configuración de sesión, excepto `seed`, cuya omisión genera una semilla aleatoria. Se admiten los alias `obstacle_density` e `initial_positions`. Q-learning solo es compatible con Improved. El reset requiere un objeto JSON válido y no sustituye la sesión hasta construir el nuevo modelo.

### Consultar y avanzar

```sh
curl -s http://127.0.0.1:8000/state
curl -s -X POST http://127.0.0.1:8000/step -H 'Content-Type: application/json' -d '{}'
```

Opcionalmente, utilizar `jq` para consultar únicamente `.scenario`, `.tick`, `.metrics` o `.tractors`. No ejecutar un bucle de avance manual a la vez que Unity reproduce el episodio, pues ambos clientes avanzarían la misma sesión.

### Snapshot (esquema 1)

| Campo | Contenido |
|---|---|
| `scenario` | Arquitectura, densidad, semilla, modo de inicio, Q-learning y máximo de ticks |
| `tick` | Tiempo discreto actual |
| `complete` | Cobertura completa |
| `finished` | Episodio detenido, por finalización o límite |
| `field` | Filas, columnas, rocas, estaciones y cantidad de celdas sembrables |
| `planted` | Todas las celdas sembradas hasta el tick |
| `tractors` | ID, fila, columna, dirección, combustible, semillas y modo de cada tractor |
| `metrics` | Cobertura porcentual, colisiones y acciones rechazadas |

El JSON utiliza objetos `{ "row": 14, "col": 4 }` para celdas. Unity convierte a `x = col`, `z = row`. Tras finalizar, `/step` devuelve el último estado sin avanzar. Los errores se presentan como JSON con un campo `error`; se utilizan códigos HTTP 400, 404 o 500 según la causa. El servidor no ofrece autenticación ni TLS y está pensado para uso local.

## Experimentos y pruebas

```sh
python -m pytest -q
python -m experiments.quick_run baseline
python -m experiments.quick_run improved
python -m experiments.validate_stage3
python -m experiments.stage4 --output results/stage4
```

La corrida rápida usa cinco semillas por cada una de tres densidades. La validación de etapa 3 emplea 60 escenarios Improved y la etapa 4 compara 120 episodios (dos arquitecturas × tres densidades × veinte semillas emparejadas).

```sh
# Reanalizar CSV existente, sin ejecutar episodios otra vez
python -m experiments.stage4 --from-csv results/stage4/episodes.csv --output results/stage4
# Ensayo reducido (no utilizar como evidencia estadística principal)
python -m experiments.stage4 --seeds 2 --output results/smoke
```

| Módulo / recurso | Finalidad |
|---|---|
| `quick_run` | Comprobación rápida por arquitectura |
| `validate_stage3` | Validación de Improved |
| `stage4` | Comparación pareada, CSV, intervalos, gráficas e informe |
| `visualizaciones` | Cobertura temporal, mapa y distribución de ticks |
| `secuencia_estados` | Fotografías de la evolución espacial y trayectorias |
| `sensibilidad` | Efecto de capacidad de combustible y umbral de semillas |
| `sensibilidad_J` | Recalcular función objetivo con distintos pesos |
| `train_qlearning` | Entrenar tablas de semillas |
| `evaluate_qlearning` | Entrenar opcionalmente y evaluar Q frente a Improved |
| `diagnose_deadlock` | Diagnóstico por semilla y trazas de recursos/coordinación |
| `notebooks/dashboard_experimentos.ipynb` | Análisis interactivo de resultados |

```sh
python -m experiments.visualizaciones
python -m experiments.secuencia_estados
python -m experiments.sensibilidad
python -m experiments.sensibilidad_J
jupyter lab notebooks/dashboard_experimentos.ipynb
```

`visualizaciones` y `sensibilidad_J` requieren el CSV de etapa 4; `secuencia_estados` y `sensibilidad` simulan por su cuenta. El notebook permite utilizar resultados existentes o regenerarlos según su configuración. La etapa 4 produce `episodes.csv`, `summary.csv`, `paired_ci.csv`, `dashboard.png`, `paired_effects.png` y `REPORT.md`.

## Métricas y resultados

| Métrica | Interpretación |
|---|---|
| Cobertura | 100 × celdas sembradas / celdas sembrables |
| Ticks | Tiempo discreto hasta terminar o alcanzar el límite |
| Distancia | Total de movimientos cardinales de los tractores |
| Combustible | Consumo acumulado, incluidos giros y esperas con coste |
| Esperas | Suma de ticks de espera individuales, no tiempo de espera global |
| Colisiones | Conflictos de ocupación/intercambio contabilizados por el mundo |
| Acciones rechazadas | Acciones inválidas según el motor |
| Resiembras | Celdas con contador de siembra superior a uno |
| Pisadas | Entradas a celdas previamente sembradas |
| Visitas G/S | Operaciones de recarga por tractor |
| Desbalance | Distancia máxima individual menos distancia mínima individual |

La función objetivo (menor es mejor) es:

```math
J=T+0.5D+1000C+0.5W+0.2E+\Delta
```

La cobertura y completitud se deben evaluar antes de interpretar J. Un episodio incompleto puede tener menos consumo por no haber terminado el trabajo; una colisión tiene una penalización de 1000 y domina muchas comparaciones.

### Resultados históricos de etapa 4

Datos documentados en los CSV de etapa 4 anteriores a los cambios recientes de coordinación; no constituyen una nueva ejecución de la versión actual.

| Densidad | Baseline completos | Improved completos | Ticks medios baseline | Ticks medios Improved |
|---|---:|---:|---:|---:|
| 0 % | 20/20 | 20/20 | 331.00 | 254.00 |
| 5 % | 19/20 | 20/20 | 435.75 | 265.55 |
| 10 % | 20/20 | 20/20 | 296.85 | 269.80 |

Improved registró cero colisiones en ese conjunto. El episodio baseline incompleto al 5 % alcanza 3000 ticks y sesga su promedio. Los intervalos pareados son exploratorios y no ajustados por comparaciones múltiples.

### Validación de la recuperación condicional

Resultados de la evaluación local de V6_T4, realizada el 2 de diciembre de 2026 por el equipo durante el desarrollo (no regenerados para este README):

| Escenario | Ticks antes | Ticks con recuperación | Espera simultánea máxima antes → después |
|---|---:|---:|---:|
| 5 %, seed 16, fijo, sin Q | 282 | 282 | 0 → 0 |
| 10 %, seed 50016, aleatorio, sin Q | 406 | 406 | 94 → 94 |
| 10 %, seed 50016, aleatorio, con Q | 289 | 289 | 0 → 0 |
| 30 %, seed 71812, aleatorio, sin Q | 850 | 505 | 320 → 4 |
| 30 %, seed 71812, aleatorio, con Q | 877 | 460 | 428 → 4 |

Los cinco escenarios completaron 100 %, sin colisiones, acciones rechazadas, resiembras ni advertencias de combustible en esta evaluación. La suma de ticks pasó de 2704 a 1942 (28.18 % menos). El equipo reportó 98 pruebas aprobadas con V6_T4. Se conserva el caso de 94 ticks como limitación conocida; no se afirma que todos los bloqueos hayan sido eliminados.

## Diagnóstico y solución de problemas

Para reproducir una semilla concreta sin depender de Unity:

```sh
python -m experiments.diagnose_deadlock --density 0.30 --seed 71812 --start-mode random --q-learning --log-size 100 > diagnostico_71812_q.txt
python -m experiments.diagnose_deadlock --density 0.30 --seed 71812 --start-mode random --log-size 100 > diagnostico_71812_sin_q.txt
```

El diagnóstico imprime estado final, pendientes, propietarios, reservas, mapa, rutas evitando/ignorando tractores, reserva energética y últimas acciones. Las trazas `[TRACE]` muestran intenciones y acciones aprobadas antes de aplicar el tick; `[FUEL WARNING]` indica una reserva negativa y `[RECOVERY]` indica activación de la recuperación. `--log-size` limita el listado final de acciones, no necesariamente las trazas.

| Problema | Acción sugerida |
|---|---|
| Error de pip por entorno administrado | Crear y activar `.venv` |
| `Connection refused` en Unity | Comprobar `/health`, puerto y proceso/contenedor |
| Puerto 8000 ocupado | Detener la instancia previa o cambiar puerto en ambos extremos |
| Q-learning no carga | Verificar JSON de políticas y tres tablas disponibles |
| Unity muestra un resultado antiguo | Reconstruir contenedor y comprobar la semilla y modo en `/state` |
| Episodio se queda esperando | Verificar si avanzan ticks y cobertura; reproducir con `diagnose_deadlock` |
| No se puede generar mapa conectado | Reducir densidad |
| Diferencias con resultados anteriores | Revisar commit, YAML, versión de dependencias, semilla, modo y política |

## Limitaciones

- La simulación es discreta e idealizada; no modela dinámica vehicular, terreno real, sensores, GNSS ni latencias de control físico.
- A* es óptimo para una ruta individual bajo sus hipótesis, no para la programación conjunta de todas las tareas.
- Conectividad topológica no garantiza factibilidad energética ni ausencia de congestión.
- La recuperación es local y heurística. Pueden existir esperas prolongadas, oscilaciones o casos incompletos.
- Las tablas Q no garantizan mejor rendimiento fuera de los escenarios entrenados, especialmente a densidades altas.
- Los experimentos deben repetirse con versiones y parámetros equivalentes. Los episodios limitados a 3000 ticks se tratan como incompletos, no como tiempos reales de finalización.
- La API es una sesión local compartida, no un servicio multiusuario de producción.

## Documentación adicional

- [Integración con Unity](UNITY_INTEGRATION.md)
- [Dashboard](DASHBOARD.md)
- [Documentación técnica y académica](docs/)
- [Código del visualizador Unity](https://github.com/woloqo/MultiagentesUnity)

Revisión del código de referencia: [`adc07c1`](https://github.com/clarisabazalduatec/tractoresEmulador/commit/adc07c1ea3ae4c5239b6b48e6bc2462afc432c6b). Para contribuciones, ejecutar las pruebas antes de enviar cambios y no versionar entornos virtuales, cachés ni diagnósticos temporales innecesarios.