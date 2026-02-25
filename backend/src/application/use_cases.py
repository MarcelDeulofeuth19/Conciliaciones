from typing import List
from datetime import datetime
from src.domain.entities import ConciliationConfig, DataRow, ConciliationSummary, ConciliationResultRow
from src.domain.interfaces import DataReader, ResultRepository

class ExecuteConciliationUseCase:
    def __init__(self, readers: List[DataReader], repository: ResultRepository):
        self.readers = readers
        self.repository = repository
        
    def _get_reader(self, format_type: str) -> DataReader:
        for reader in self.readers:
            if reader.can_handle(format_type):
                return reader
        raise ValueError(f"No reader found for format: {format_type}")

    def execute(self, config: ConciliationConfig) -> ConciliationSummary:
        # 1. Lea datos de fuente A
        reader_a = self._get_reader(config.fuente_a.formato)
        data_a: List[DataRow] = reader_a.read_data(config.fuente_a, config.fecha_inicio, config.fecha_fin, config.campos_llave_a)
        
        # 2. Lea datos de fuente B
        reader_b = self._get_reader(config.fuente_b.formato)
        data_b: List[DataRow] = reader_b.read_data(config.fuente_b, config.fecha_inicio, config.fecha_fin, config.campos_llave_b)
        
        # 3. Lógica core de consolidación
        summary = ConciliationSummary(
            nombre_cruce=config.nombre_cruce,
            fecha_ejecucion=datetime.utcnow(),
            total_registros_a=len(data_a),
            total_registros_b=len(data_b),
            total_exitosos=0,
            total_diferencias=0,
            total_faltantes_a=0,
            total_faltantes_b=0,
            detalles=[]
        )
        
        # Optimize search, ignoring those with empty/invalid IDs
        dict_b = {}
        for row in data_b:
            if row.id_origen and row.id_origen.strip() and row.id_origen != "-":
                dict_b[row.id_origen] = row
            else:
                summary.total_diferencias += 1
                summary.detalles.append(
                    ConciliationResultRow(
                        id_origen_b="SIN_LLAVE",
                        estado='LLAVE_FALTANTE_B',
                        detalle="El registro en B no contiene la(s) llave(s) requerida(s)"
                    )
                )

        encontrados_en_b = set()

        for a_row in data_a:
            if not a_row.id_origen or not a_row.id_origen.strip() or a_row.id_origen == "-":
                summary.total_diferencias += 1
                summary.detalles.append(
                    ConciliationResultRow(
                        id_origen_a="SIN_LLAVE",
                        estado='LLAVE_FALTANTE_A',
                        detalle="El registro en A no contiene la(s) llave(s) requerida(s)"
                    )
                )
                continue

            b_row = dict_b.get(a_row.id_origen)
            
            if b_row:
                encontrados_en_b.add(a_row.id_origen)
                
                # Check amounts with tolerance
                diferencia = abs(abs(a_row.monto) - abs(b_row.monto))
                if diferencia <= config.tolerancia_monto:
                    summary.total_exitosos += 1
                    estado = 'EXITOSO'
                else:
                    summary.total_diferencias += 1
                    estado = 'FALLIDO_MONTO'
                
                summary.detalles.append(
                    ConciliationResultRow(
                        id_origen_a=a_row.id_origen,
                        id_origen_b=b_row.id_origen,
                        estado=estado,
                        diferencia=diferencia,
                        detalle=f"A: {a_row.monto} | B: {b_row.monto}"
                    )
                )
            else:
                summary.total_faltantes_b += 1
                summary.total_diferencias += 1
                summary.detalles.append(
                    ConciliationResultRow(
                        id_origen_a=a_row.id_origen,
                        estado='FALTANTE_EN_B',
                        detalle="Registro existe en A pero no en B"
                    )
                )

        # Buscar faltantes en A
        for b_row in data_b:
            if b_row.id_origen and b_row.id_origen.strip() and b_row.id_origen != "-":
                if b_row.id_origen not in encontrados_en_b:
                    summary.total_faltantes_a += 1
                    summary.total_diferencias += 1
                    summary.detalles.append(
                        ConciliationResultRow(
                            id_origen_b=b_row.id_origen,
                            estado='FALTANTE_EN_A',
                            detalle="Registro existe en B pero no en A"
                        )
                    )
        
        # 4. Guardar resultados
        self.repository.save_result(summary)
        
        return summary
