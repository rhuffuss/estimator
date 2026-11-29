"""Static reference knowledge injected into every prompt (the "C" in CAG).

The historical estimations are stored as structured data instead of hand-written Markdown so
that their arithmetic is always consistent: costs and totals are derived from hours and the
rate card. Few-shot examples teach the model by imitation, so they must not contain mistakes.
All projects, clients and figures are fictitious.
"""

from types import MappingProxyType
from typing import Final, Literal, TypeGuard

from pydantic import NonNegativeInt, PositiveInt
from pydantic.dataclasses import dataclass

Role = Literal[
    "Gestión de proyecto",
    "Diseño UX/UI",
    "Backend",
    "Frontend",
    "Mobile",
    "QA",
    "DevOps",
]

# Hourly rates (EUR/hour) per role. Shared by the examples, the prompt and the post-processing.
RATE_CARD_EUR: Final = MappingProxyType[Role, int](
    {
        "Gestión de proyecto": 60,
        "Diseño UX/UI": 50,
        "Backend": 55,
        "Frontend": 55,
        "Mobile": 60,
        "QA": 45,
        "DevOps": 60,
    }
)


def is_role(value: str) -> TypeGuard[Role]:
    """Tell whether `value` is one of the roles of the rate card."""
    return value in RATE_CARD_EUR


def format_eur(amount: NonNegativeInt) -> str:
    """Format an integer amount using Spanish thousands separators (18440 -> '18.440')."""
    return f"{amount:,}".replace(",", ".")


# Pydantic dataclasses: the reference data is validated when the module is imported, so a
# typo in a role or a non-positive number of hours fails fast instead of reaching the prompt.
@dataclass(frozen=True, slots=True)
class Task:
    """A line of the task breakdown."""

    name: str
    role: Role
    hours: PositiveInt

    @property
    def cost_eur(self) -> int:
        """Cost of the task: hours x the hourly rate of its role."""
        return self.hours * RATE_CARD_EUR[self.role]


@dataclass(frozen=True, slots=True)
class EstimationExample:
    """A past project: what the client asked for and the estimation we delivered."""

    title: str
    meeting_summary: str
    tasks: tuple[Task, ...]
    team: str
    duration: str
    assumptions: tuple[str, ...]

    @property
    def total_hours(self) -> int:
        """Sum of the hours of every task."""
        return sum(task.hours for task in self.tasks)

    @property
    def total_cost_eur(self) -> int:
        """Sum of the cost of every task."""
        return sum(task.cost_eur for task in self.tasks)

    def estimation_markdown(self) -> str:
        """Render the estimation in the exact Markdown format we ask the model to produce."""
        rows = "\n".join(
            f"| {i} | {t.name} | {t.role} | {t.hours} | {format_eur(t.cost_eur)} |"
            for i, t in enumerate(self.tasks, start=1)
        )
        assumptions = "\n".join(f"- {item}" for item in self.assumptions)
        return (
            f"## Estimación: {self.title}\n\n"
            "### Desglose de tareas\n\n"
            "| # | Tarea | Rol | Horas | Coste (EUR) |\n"
            "|---|---|---|---:|---:|\n"
            f"{rows}\n\n"
            "### Resumen\n\n"
            f"- **Total horas:** {self.total_hours} h\n"
            f"- **Coste total:** {format_eur(self.total_cost_eur)} EUR\n"
            f"- **Equipo recomendado:** {self.team}\n"
            f"- **Duración estimada:** {self.duration}\n\n"
            "### Supuestos y preguntas abiertas\n\n"
            f"{assumptions}"
        )


ESTIMATION_EXAMPLES: tuple[EstimationExample, ...] = (
    EstimationExample(
        title="Portal de citas para una cadena de clínicas veterinarias",
        meeting_summary=(
            "Cadena de 4 clínicas veterinarias. Quieren que sus clientes reserven citas online "
            "eligiendo clínica, veterinario y servicio, que reciban recordatorios por email y SMS "
            "y que puedan consultar la ficha de sus mascotas. Recepción necesita un panel para ver "
            "la agenda del día, mover citas y bloquear huecos. Tienen manual de marca pero no "
            "maquetas. Les gustaría estar en producción en unos 3 meses."
        ),
        tasks=(
            Task("Descubrimiento y definición funcional", "Gestión de proyecto", 16),
            Task(
                "Diseño UX/UI: reserva, ficha de mascota y panel de recepción", "Diseño UX/UI", 40
            ),
            Task("Modelo de datos y API REST (clínicas, agendas, citas, mascotas)", "Backend", 48),
            Task("Motor de disponibilidad y reglas de agenda", "Backend", 32),
            Task("Portal de cliente: reserva, historial y fichas", "Frontend", 56),
            Task("Panel de recepción: agenda diaria, reprogramación y bloqueos", "Frontend", 40),
            Task("Recordatorios por email y SMS con proveedor externo", "Backend", 16),
            Task("Autenticación y roles (cliente, recepción, administración)", "Backend", 16),
            Task("QA funcional y pruebas de regresión", "QA", 32),
            Task("Entornos, despliegue y monitorización", "DevOps", 12),
            Task("Seguimiento y coordinación con el cliente", "Gestión de proyecto", 20),
        ),
        team=(
            "1 backend, 1 frontend, 1 diseñadora UX/UI (parcial), 1 QA (parcial), "
            "1 DevOps (parcial) y 1 project manager (parcial)"
        ),
        duration="6-7 semanas",
        assumptions=(
            "El proveedor de SMS lo contrata el cliente; su coste no está incluido.",
            "Sin pagos online en esta fase.",
            "Los datos del sistema actual se cargan manualmente; no hay migración automatizada.",
            (
                "¿El historial de las mascotas debe sincronizarse con el software de gestión "
                "que ya usan las clínicas?"
            ),
        ),
    ),
    EstimationExample(
        title="App móvil de fidelización para una cadena de cafeterías",
        meeting_summary=(
            "Cadena de 12 cafeterías. Quieren una app iOS y Android para acumular puntos "
            "escaneando un QR en caja, canjear recompensas y recibir notificaciones de "
            "promociones, más un backoffice web para crear campañas y ver métricas básicas. Su "
            "TPV actual expone una API. El presupuesto es ajustado: piden un MVP."
        ),
        tasks=(
            Task("Taller de alcance del MVP", "Gestión de proyecto", 12),
            Task("Diseño UX/UI de la app y del backoffice", "Diseño UX/UI", 48),
            Task("App multiplataforma: registro, saldo, QR y recompensas", "Mobile", 120),
            Task("Notificaciones push", "Mobile", 16),
            Task("API de puntos, recompensas y campañas", "Backend", 64),
            Task("Integración con el TPV para validar compras", "Backend", 32),
            Task("Backoffice web de campañas y métricas", "Frontend", 48),
            Task("QA en dispositivos reales y beta cerrada", "QA", 40),
            Task("Publicación en App Store y Google Play", "DevOps", 12),
            Task("Infraestructura cloud y CI/CD", "DevOps", 16),
            Task("Seguimiento y coordinación con el cliente", "Gestión de proyecto", 24),
        ),
        team=(
            "1 desarrollador mobile, 1 backend, 1 frontend (parcial), 1 diseñador UX/UI "
            "(parcial), 1 QA (parcial), 1 DevOps (parcial) y 1 project manager (parcial)"
        ),
        duration="7-8 semanas (incluye beta cerrada y revisión de las stores)",
        assumptions=(
            "Las cuentas de desarrollador de Apple y Google las aporta el cliente.",
            "La API del TPV permite consultar los tickets en tiempo real.",
            "No hay pagos dentro de la app.",
            "¿Las recompensas son comunes a toda la cadena o configurables por cafetería?",
        ),
    ),
    EstimationExample(
        title="Integración de tienda online con ERP y facturación automática",
        meeting_summary=(
            "Tienda online de cosmética con unos 300 pedidos al día. Hoy introducen a mano "
            "pedidos y stock en su ERP y generan las facturas con una plantilla. Quieren "
            "sincronizar automáticamente pedidos, stock y clientes, y que las facturas se emitan "
            "y se envíen solas por email. No necesitan interfaz nueva salvo un panel para ver y "
            "reintentar los errores de sincronización."
        ),
        tasks=(
            Task("Análisis de flujos y mapeo de datos tienda-ERP", "Gestión de proyecto", 12),
            Task("Conector de pedidos basado en webhooks", "Backend", 32),
            Task("Sincronización de stock bidireccional con control de conflictos", "Backend", 28),
            Task("Sincronización de clientes y direcciones", "Backend", 12),
            Task("Emisión y envío automático de facturas en PDF", "Backend", 20),
            Task("Panel de incidencias y reintentos", "Frontend", 20),
            Task("Pruebas de integración con datos anonimizados", "QA", 20),
            Task("Despliegue, alertas y logs", "DevOps", 8),
            Task("Seguimiento y coordinación con el cliente", "Gestión de proyecto", 8),
        ),
        team=(
            "1 backend senior, 1 frontend (parcial), 1 QA (parcial), 1 DevOps (parcial) "
            "y 1 project manager (parcial)"
        ),
        duration="3-4 semanas",
        assumptions=(
            "El ERP expone una API accesible desde internet.",
            "El volumen se mantiene por debajo de 1.000 pedidos al día.",
            "La numeración fiscal de las facturas la sigue gestionando el ERP.",
            "¿Qué debe pasar con un pedido de la tienda si el ERP no tiene stock en ese momento?",
        ),
    ),
)
