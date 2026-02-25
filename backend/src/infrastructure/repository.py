from typing import List
from sqlalchemy.orm import Session
from src.domain.interfaces import ResultRepository
from src.domain.entities import ConciliationSummary
# from src.infrastructure.models import ConciliationResultDBModel # TODO: Create SQLAlchemy Models

class PostgresResultRepository(ResultRepository):
    def __init__(self, db_session: Session):
        self.db = db_session

    def save_result(self, summary: ConciliationSummary) -> None:
        """Saves a reconciliation result to PostgreSQL."""
        import json
        from src.infrastructure.models import ConciliationResultDBModel
        
        detalles_json = json.dumps([d.dict() for d in summary.detalles], default=str)
        
        db_result = ConciliationResultDBModel(
            nombre_cruce=summary.nombre_cruce,
            fecha_ejecucion=summary.fecha_ejecucion,
            total_registros_a=summary.total_registros_a,
            total_registros_b=summary.total_registros_b,
            total_exitosos=summary.total_exitosos,
            total_diferencias=summary.total_diferencias,
            total_faltantes_a=summary.total_faltantes_a,
            total_faltantes_b=summary.total_faltantes_b,
            detalles=detalles_json
        )
        self.db.add(db_result)
        self.db.commit()

    def get_results_by_date(self, date) -> List[ConciliationSummary]:
        """Retrieves results for a specific date."""
        # TODO: Implement DB query
        return []
