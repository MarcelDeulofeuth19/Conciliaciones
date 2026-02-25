from typing import List, Protocol
from src.domain.entities import DataRow, DataSource

class DataReader(Protocol):
    """Interface for all data parsers (JSON, XLSX, etc.)."""
    
    def can_handle(self, format_type: str) -> bool:
        """Returns true if this reader can handle the specified format."""
        ...

    def read_data(self, source: DataSource, fecha_inicio: 'datetime' = None, fecha_fin: 'datetime' = None, llaves: List[str] = None) -> List[DataRow]:
        """Reads data from the source and normalizes it into DataRow objects using specified keys."""
        ...

class ResultRepository(Protocol):
    """Interface for storing and retrieving reconciliation results."""
    
    def save_result(self, summary) -> None:
        ...
        
    def get_results_by_date(self, date) -> List:
        ...
