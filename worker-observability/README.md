# worker-observability

A self-contained local project for learning observability end to end.
No HTTP server. No Kubernetes. No cloud deployment.

---

## Lesson index

| # | Lesson | Redis | DD account |
|---|--------|:-----:|:----------:|
| 00 | [The Test Suite](docs/lessons/00-tests.md) | — | — |
| 01 | [What and Why](docs/lessons/01-what-and-why.md) | — | — |
| 02 | [Queue and Producer](docs/lessons/02-queue-and-producer.md) | ✓ | — |
| 03 | [Worker and Retries](docs/lessons/03-worker-and-retries.md) | ✓ | — |
| 04 | [Structured Logs](docs/lessons/04-logs.md) | ✓ | — |
| 05 | [Metrics](docs/lessons/05-metrics.md) | ✓ | optional |
| 06 | [Distributed Traces](docs/lessons/06-traces.md) | ✓ | optional |
| 07 | [Monitors and Dashboard](docs/lessons/07-monitors-and-dashboard.md) | — | — |
| 08 | [Terraform](docs/lessons/08-terraform.md) | — | ✓ |
| 09 | [Failure Test](docs/lessons/09-failure-test.md) | ✓ | ✓ |
| 10 | [Teardown and Trade-offs](docs/lessons/10-teardown-and-tradeoffs.md) | ✓ | ✓ |

---

## Glosario

**ACK / acknowledge**
Señal que envía el worker a Redis (`XACK`) para confirmar que un mensaje fue procesado. Hasta que llega el ACK, el mensaje permanece en el PEL.

**APM (Application Performance Monitoring)**
Suite de Datadog que recolecta y visualiza trazas distribuidas. Requiere el agente de Datadog y la librería `ddtrace`.

**Consumer group**
Cursor con nombre adjunto a un Redis Stream. Varios consumers en el mismo grupo se reparten los mensajes: cada mensaje se entrega a exactamente uno. Permite escalar workers horizontalmente sin duplicar trabajo.

**Dead-letter queue (DLQ)**
Stream separado (`jobs:dlq`) donde van a parar los mensajes que agotaron todos sus reintentos. Sirve para inspección manual, alertas y replay.

**Distribution**
Tipo de métrica de Datadog que almacena la distribución estadística completa de los valores (p50, p75, p95, p99, max). Más costoso que un gauge, pero necesario para percentiles precisos.

**DogStatsD**
Protocolo UDP que usa el agente de Datadog para recibir métricas de las aplicaciones. El worker envía counts, gauges y distributions a `localhost:8125`.

**E2e latency (end-to-end latency)**
Tiempo total desde que el producer publica un job hasta que el worker lo procesa. Se calcula como `now − published_at` en milisegundos.

**Gauge**
Métrica que representa un valor en un instante concreto (por ejemplo, `queue.lag = 12`). Puede subir o bajar. Contrasta con un counter, que solo sube.

**Infrastructure as code (IaC)**
Práctica de definir recursos de infraestructura (monitores, dashboards, servidores) en archivos de texto versionables en lugar de crearlos manualmente en la UI.

**Monitor**
Regla automatizada en Datadog que evalúa una métrica contra un umbral en una ventana de tiempo y dispara una alerta cuando la condición se cumple.

**Observability**
Propiedad de un sistema que permite entender su estado interno a partir de sus salidas externas — logs, métricas y trazas — sin necesidad de modificarlo o redesployarlo.

**PEL (Pending Entries List)**
Registro por consumer que mantiene Redis con los mensajes leídos pero no confirmados. Garantiza at-least-once delivery: si el worker muere, el mensaje no se pierde.

**Producer**
Proceso que genera jobs sintéticos y los publica en el Redis Stream cada 200 ms con `XADD`.

**Redis Stream**
Log append-only de Redis. Cada entrada es un dict de pares `string:string` identificado por un ID con precisión de milisegundo (`1718000000000-0`). Los entries no se eliminan al leerlos.

**Span**
Unidad de trabajo con nombre y duración dentro de una traza distribuida. Cada span tiene un `trace_id` (compartido con toda la traza) y un `span_id` propio.

**Structured log**
Línea de log escrita como JSON en lugar de texto libre. Cada campo tiene nombre, tipo y significado consistente, lo que permite filtrar y agregar en herramientas como Datadog Log Management.

**Terraform**
Herramienta de IaC que compara el estado deseado (archivos `.tf`) con el estado real y aplica solo los cambios necesarios. Gestiona los monitores y dashboard de Datadog en este proyecto.

**Trace propagation**
Mecanismo para pasar el contexto de una traza (trace ID, span ID) entre servicios. En este proyecto los campos `_dd_trace_id` y `_dd_parent_id` viajan dentro del payload del Redis Stream.

**Worker**
Proceso que lee jobs del stream con `XREADGROUP`, los procesa, reintenta los fallidos hasta 3 veces y manda al DLQ los que agotan los reintentos.

**XADD**
Comando de Redis que añade una entrada a un stream. Devuelve el ID asignado (`<ms>-<seq>`).

**XREADGROUP**
Comando de Redis que entrega mensajes de un stream a un consumer de un grupo. Los mensajes entregados pasan al PEL del consumer hasta recibir `XACK`.

---

## Prerrequisitos

| Herramienta | Necesaria para |
|---|---|
| Python 3.11+ | todo |
| Docker o Podman | lecciones 02–10 (contenedor Redis) |
| Terraform ≥ 1.7 | lecciones 08–10 |
| Cuenta Datadog (API key + APP key) | lecciones 05–10 con agente |

---

## Instalación

```bash
cd worker-observability/

pip install redis==5.0.4 datadog==0.49.1 pytest==8.3.5
pip install --no-build-isolation ddtrace==4.17.2
```

> **¿Por qué `--no-build-isolation`?** El script de build de `ddtrace` usa `pkg_resources`, eliminado de la stdlib en Python 3.12. Este flag le indica a pip que compile el wheel en el entorno actual (donde `setuptools` está disponible) en lugar de uno aislado limpio.

---

## Runtime de contenedores

El proyecto usa `docker compose`. Si tu máquina tiene **Podman** en vez de Docker:

```bash
podman system service --time=0 &
export DOCKER_HOST=unix:///run/user/$(id -u)/podman/podman.sock
```

Agrega el `export` a `~/.bashrc` o `~/.zshrc` para no repetirlo. Todos los targets de `make` funcionan igual después.

Si usas **Docker del sistema** pero no estás en el grupo `docker`:
```bash
sudo usermod -aG docker $USER   # luego cierra sesión y vuelve a entrar
```

---

## Makefile

| Target | Qué hace |
|---|---|
| `make up` | Levanta Redis |
| `make up-dd` | Levanta Redis + Datadog Agent (`--profile datadog`) |
| `make down` | Para todos los contenedores |
| `make producer` | Ejecuta el producer (Ctrl-C para parar) |
| `make worker` | Ejecuta el worker (Ctrl-C para parar) |
| `make test` | Corre unit tests; también integration tests si Redis está levantado |
| `make queue-status` | Muestra longitudes de stream e info del consumer group |
| `make failure-test` | Ejecuta `scripts/failure_test.sh` |
| `make tf-init` | Descarga providers de Terraform |
| `make tf-plan` | Preview de cambios en Datadog (dry run) |
| `make tf-apply` | Crea monitores y dashboard en Datadog |
| `make tf-destroy` | Elimina monitores y dashboard de Datadog |

---

## Versiones

| Componente | Imagen / Librería | Versión |
|---|---|---|
| Redis | `docker.io/redis` | 7.2.4 |
| Datadog Agent | `docker.io/datadog/agent` | 7.57.1 |
| Python | — | 3.11+ (probado en 3.14) |
| redis-py | `redis` | 5.0.4 |
| Datadog DogStatsD | `datadog` | 0.49.1 |
| Datadog APM | `ddtrace` | 4.17.2 |
| pytest | `pytest` | 8.3.5 |
| Terraform | hashicorp/terraform | ≥ 1.7 |
| Datadog TF provider | DataDog/datadog | ~> 3.37 |
