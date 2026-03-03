import json
import requests
import pandas as pd
from typing import List
from datetime import datetime
from src.domain.entities import DataRow, DataSource
from src.domain.interfaces import DataReader

import re

def normalize_key_part(val) -> str:
    """Normaliza un valor para la llave cruzada. Fuerza strings numéricos a 2 decimales."""
    if val is None:
        return ""
    if isinstance(val, (int, float)):
        return f"{float(val):.2f}"
    val_str = str(val).strip()
    try:
        return f"{float(val_str):.2f}"
    except ValueError:
        # Si la cadena no es puramente numérica pero termina en un decimal corto, ej "ET-5000.0", lo estandariza.
        val_str = re.sub(r'(?<=\d)\.(\d)$', r'.\g<1>0', val_str)
        return val_str

class ApiParser(DataReader):
    def can_handle(self, format_type: str) -> bool:
        return format_type.lower() == 'api'

    def read_data(self, source: DataSource, fecha_inicio: 'datetime' = None, fecha_fin: 'datetime' = None, llaves: List[str] = None) -> List[DataRow]:
        try:
            # Append start_date and end_date if missing (required by CBS and AH)
            url = source.ruta_o_url
            if 'start_date=' not in url:
                if fecha_inicio and fecha_fin:
                    start_str = fecha_inicio.strftime('%Y-%m-%d')
                    end_str = fecha_fin.strftime('%Y-%m-%d')
                else:
                    start_str = end_str = datetime.utcnow().strftime('%Y-%m-%d')
                separator = '&' if '?' in url else '?'
                url = f"{url}{separator}start_date={start_str}&end_date={end_str}"

            # En un entorno real, manejaríamos auth, timeouts, y paginación
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            rows = []
            for item in data:
                if llaves:
                    id_origen = "-".join([normalize_key_part(item.get(k, '')) for k in llaves])
                else:
                    id_origen = str(item.get('id') or item.get('tx_id') or item.get('referencia') or '')
                
                # Para MVP mantenemos heurística de monto y fecha ya que regla sólo define llaves de cruce
                monto = float(item.get('monto') or item.get('amount') or item.get('valor') or 0.0)
                
                # Asumir que monto de CREDITO en AH es negativo (esto podría venir de otra regla después)
                if source.nombre.upper() == 'AH' and item.get('tipo', '').upper() == 'CREDITO':
                    monto = -monto

                fecha_str = item.get('fecha_transaccion') or item.get('fecha_contabilizacion') or item.get('date') or item.get('fecha') or item.get('created_at') or item.get('occurred_at') or item.get('entry_date')
                fecha = datetime.fromisoformat(fecha_str) if fecha_str else datetime.utcnow()

                rows.append(
                    DataRow(
                        id_origen=id_origen,
                        monto=monto,
                        fecha=fecha,
                        datos_extra=item
                    )
                )
            return rows
        except Exception as e:
            print(f"Error parseando API de {source.nombre} ({source.ruta_o_url}): {e}")
            return []

class JsonParser(DataReader):
    def can_handle(self, format_type: str) -> bool:
        return format_type.lower() == 'json'

    def read_data(self, source: DataSource, fecha_inicio: 'datetime' = None, fecha_fin: 'datetime' = None, llaves: List[str] = None) -> List[DataRow]:
        # Implementación real requeriría descargar de Source.ruta_o_url o leer archivo local
        # Aquí asumiremos que es un archivo local para el MVP
        try:
            with open(source.ruta_o_url, 'r') as f:
                data = json.load(f)
            
            rows = []
            for item in data:
                if llaves:
                    id_origen = "-".join([normalize_key_part(item.get(k, '')) for k in llaves])
                else:
                    id_origen = str(item.get('id', ''))
                    
                rows.append(
                    DataRow(
                        id_origen=id_origen,
                        monto=float(item.get('amount', 0.0)),
                        fecha=datetime.fromisoformat(item.get('date', datetime.utcnow().isoformat())),
                        datos_extra=item
                    )
                )
            return rows
        except Exception as e:
            print(f"Error parsing JSON from {source.ruta_o_url}: {e}")
            return []

import os
import tempfile
from urllib.parse import urlparse

def fetch_file_if_needed(ruta_o_url: str) -> str:
    """
    Si la ruta es un archivo local, lo retorna.
    Si es un SFTP (sftp://user:pass@host/path), lo descarga a un temp file y retorna el temp path.
    Si es HTTP/HTTPS, pandas directamente lo soporta, retornamos la misma URL.
    """
    if ruta_o_url.startswith("sftp://"):
        import paramiko
        parsed = urlparse(ruta_o_url)
        
        host = parsed.hostname
        port = parsed.port or 22
        user = parsed.username
        password = parsed.password
        # El path de urlparse comienza con '/'
        remote_path = parsed.path
        
        transport = paramiko.Transport((host, port))
        try:
            transport.connect(username=user, password=password)
            sftp = paramiko.SFTPClient.from_transport(transport)
            
            # Crear temp file
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".file")
            temp_path = temp_file.name
            temp_file.close()
            
            print(f"Descargando {remote_path} desde {host} vía SFTP a {temp_path}...")
            sftp.get(remote_path, temp_path)
            
            return temp_path
        finally:
            transport.close()
    
    return ruta_o_url

class CsvParser(DataReader):
    def can_handle(self, format_type: str) -> bool:
        return format_type.lower() == 'csv'

    def read_data(self, source: DataSource, fecha_inicio: 'datetime' = None, fecha_fin: 'datetime' = None, llaves: List[str] = None) -> List[DataRow]:
        try:
            target_path = fetch_file_if_needed(source.ruta_o_url)
            
            df = pd.read_csv(target_path)
            rows = []
            for _, row in df.iterrows():
                if llaves:
                    id_origen = "-".join([normalize_key_part(row.get(k, '')) for k in llaves])
                else:
                    id_origen = str(row.get('ID') or row.get('id') or row.get('tx_id') or '')
                    
                rows.append(
                    DataRow(
                        id_origen=id_origen,
                        monto=float(row.get('Monto') or row.get('amount') or row.get('valor') or 0.0),
                        fecha=pd.to_datetime(row.get('Fecha') or row.get('fecha') or row.get('date'), format="ISO8601", errors='coerce') if not pd.isna(row.get('Fecha') or row.get('fecha') or row.get('date')) else datetime.utcnow(),
                        datos_extra=row.to_dict()
                    )
                )
                
            # Limpiar archivo temporal si se descargó por SFTP
            if target_path != source.ruta_o_url and os.path.exists(target_path):
                os.remove(target_path)
                
            return rows
        except Exception as e:
            print(f"Error parseando CSV desde {source.ruta_o_url}: {e}")
            return []

class XlsxParser(DataReader):
    def can_handle(self, format_type: str) -> bool:
        return format_type.lower() == 'xlsx'

    def read_data(self, source: DataSource, fecha_inicio: 'datetime' = None, fecha_fin: 'datetime' = None, llaves: List[str] = None) -> List[DataRow]:
        try:
            target_path = fetch_file_if_needed(source.ruta_o_url)
            
            df = pd.read_excel(target_path)
            rows = []
            for _, row in df.iterrows():
                if llaves:
                    id_origen = "-".join([normalize_key_part(row.get(k, '')) for k in llaves])
                else:
                    id_origen = str(row.get('ID') or row.get('id') or '')
                    
                rows.append(
                    DataRow(
                        id_origen=id_origen,
                        monto=float(row.get('Monto') or row.get('amount') or 0.0),
                        fecha=pd.to_datetime(row.get('Fecha') or row.get('fecha') or row.get('date'), format="ISO8601", errors='coerce') if not pd.isna(row.get('Fecha') or row.get('fecha') or row.get('date')) else datetime.utcnow(),
                        datos_extra=row.to_dict()
                    )
                )
                
            if target_path != source.ruta_o_url and os.path.exists(target_path):
                os.remove(target_path)
                
            return rows
        except Exception as e:
            print(f"Error parsing XLSX from {source.ruta_o_url}: {e}")
            return []
