"""
Cliente de autenticación y servicios contra la DGII.

Flujo de autenticación:
1. GET /autenticacion/api/autenticacion/semilla → XML con semilla
2. Firmar el XML de semilla con ecf_signing.sign_ecf()
3. POST /autenticacion/api/autenticacion/validarsemilla → token

Flujo de envío de e-CF:
1. Obtener token (get_access_token o token preexistente)
2. POST /recepcion/api/facturaselectronicas → TrackId
3. GET /consultaresultado/api/consultas/estado?trackid=X → estado
"""
import httpx
from datetime import datetime
from lxml import etree

from ecf_signing import sign_ecf

from .exceptions import (
    SeedFetchError,
    SeedSignError,
    CertificateNotAuthorizedError,
    ECFSubmitError,
    ECFSubmitTimeoutError,
    ECFRejectionError,
    RecoverableError,
    TrackIdQueryError,
    PermanentRejectionError,
    TemporaryDGIIError,
)
from .retry import retry_dgii

TESTECF_BASE = "https://ecf.dgii.gov.do/testecf"
CERTIFICACION_BASE = "https://ecf.dgii.gov.do/certecf"
PRODUCCION_BASE = "https://ecf.dgii.gov.do/ecf"
SEED_ENDPOINT = "/autenticacion/api/autenticacion/semilla"
VALIDATE_ENDPOINT = "/autenticacion/api/autenticacion/validarsemilla"
RECEIVE_ECF_ENDPOINT = "/recepcion/api/facturaselectronicas"
ANULAR_ENDPOINT = "/anulacionrangos/api/operaciones/anularrango"
QUERY_RESULT_ENDPOINT = "/consultaresultado/api/consultas/estado"
QUERY_TRACKIDS_ENDPOINT = "/consultatrackids/api/trackids/consulta"
QUERY_STATUS_ENDPOINT = "/consultaestado/api/consultas/estado"
RFCE_BASE = "https://fc.dgii.gov.do/testecf/recepcionfc"
RFCE_CERTIFICACION_BASE = "https://fc.dgii.gov.do/certecf/recepcionfc"
RFCE_PRODUCCION_BASE = "https://fc.dgii.gov.do/recepcionfc"
RFCE_ENDPOINT = "/api/recepcion/ecf"
# Servicio Emisor-Receptor (DGII): permite a un receptor responder a un
# contribuyente con un Acuse de Recibo (ARECF) — ver "Comunicación
# Emisor-Receptor" en "Descripción Técnica de Facturación Electrónica".
EMISOR_RECEPTOR_BASE = "https://ecf.dgii.gov.do/testecf/emisorreceptor"
EMISOR_RECEPTOR_ENDPOINT = "/fe/recepcion/api/ecf"
# Aprobación Comercial (ACECF): servicio que el emisor debe exponer para
# recibir la decisión comercial del receptor (URL de aprobación del Directorio).
EMISOR_ACEPTACION_ENDPOINT = "/fe/aprobacioncomercial/api/ecf"
EMISOR_ENVIO_ACEPTACION_TEST = "/api/emision/envioaprobacioncomercial"
# Consulta Directorio de Servicios (Contribuyentes Electrónicos).
DIRECTORIO_LISTADO_ENDPOINT = "/consultadirectorio/api/consultas/listado"
DIRECTORIO_RNC_ENDPOINT = "/consultadirectorio/api/consultas/obtenerdirectorioporrnc"
# Consulta Timbre (QR) — validez de un e-CF / RFCE por los datos de la RI.
TIMBRE_PATH = "consultatimbre"
TIMBRE_FC_PATH = "consultatimbrefc"
TIMBRE_FC_BASE = "https://fc.dgii.gov.do/testecf/consultatimbrefc"
# Estatus de Servicios (disponibilidad / ventanas de mantenimiento).
STATUS_BASE = "https://statusecf.dgii.gov.do"
STATUS_OBTENER_ESTATUS = "/api/estatusservicios/obtenerestatus"
STATUS_VENTANAS_MANTENIMIENTO = "/api/estatusservicios/obtenerventanasmantenimiento"
STATUS_VERIFICAR_ESTADO = "/api/estatusservicios/verificarestado"
REQUEST_TIMEOUT = 30.0


def get_base_url(ambiente: int) -> str:
    """Obtiene la base URL según el ambiente DGII.

    Args:
        ambiente: 1=TESTECF, 2=CERTIFICACION, 3=PRODUCCION (ver AmbienteDGII)

    Returns:
        Base URL del ambiente correspondiente.
    """
    from ecf_data.models import AmbienteDGII
    return {
        AmbienteDGII.TEST: TESTECF_BASE,
        AmbienteDGII.CERTIFICACION: CERTIFICACION_BASE,
        AmbienteDGII.PRODUCCION: PRODUCCION_BASE,
    }.get(ambiente, TESTECF_BASE)


def get_rfce_base_url(ambiente: int) -> str:
    """Obtiene la base URL RFCE según el ambiente DGII."""
    return {
        1: RFCE_BASE,
        2: "https://fc.dgii.gov.do/certecf/recepcionfc",
        3: "https://fc.dgii.gov.do/recepcionfc",
    }.get(ambiente, RFCE_BASE)


def _safe_parser() -> etree.XMLParser:
    """Parser XML seguro contra XXE (XML External Entity attacks)."""
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        dtd_validation=False,
        load_dtd=False,
    )


def get_access_token(
    p12_bytes: bytes,
    password: str,
    *,
    ambiente: int = 1,  # AmbienteDGII.TEST
    timeout: float = REQUEST_TIMEOUT,
) -> str:
    """
    Obtiene un token de autenticación de la DGII.

    Args:
        p12_bytes: Contenido del certificado .p12.
        password:  Contraseña del .p12.
        ambiente:  Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        timeout:   Timeout en segundos para cada request HTTP.

    Returns:
        Token de autenticación (string).

    Raises:
        SeedFetchError: No se pudo obtener la semilla.
        SeedSignError: La DGII rechazó la semilla firmada.
        CertificateNotAuthorizedError: El certificado no es válido para la DGII.
    """
    token, _ = get_access_token_with_expiry(
        p12_bytes, password, ambiente=ambiente, timeout=timeout
    )
    return token


def get_access_token_with_expiry(
    p12_bytes: bytes,
    password: str,
    *,
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> tuple[str, datetime | None]:
    """Como get_access_token, pero además retorna la expiración reportada por
    la DGII (datetime con timezone, o None si la DGII no la envía).
    """
    base_url = get_base_url(ambiente)
    seed_xml = _fetch_seed(base_url, timeout)
    signed_xml = _sign_seed(seed_xml, p12_bytes, password)
    return _validate_seed(signed_xml, base_url, timeout)


@retry_dgii()
def _fetch_seed(base_url: str, timeout: float) -> bytes:
    """Paso 1: obtiene el XML de semilla de autenticación."""
    url = f"{base_url}{SEED_ENDPOINT}"
    try:
        resp = httpx.get(url, timeout=timeout, follow_redirects=True)
        resp.raise_for_status()
    except httpx.TimeoutException as exc:
        raise SeedFetchError(f"Timeout al obtener semilla: {exc}") from exc
    except httpx.HTTPStatusError as exc:
        raise SeedFetchError(
            f"HTTP {exc.response.status_code} al obtener semilla: {exc.response.text[:200]}"
        ) from exc
    except httpx.RequestError as exc:
        raise SeedFetchError(f"Error de red al obtener semilla: {exc}") from exc

    return resp.content


def _sign_seed(seed_xml: bytes, p12_bytes: bytes, password: str) -> bytes:
    """Paso 2: firma el XML de semilla con el certificado del contribuyente.

    La semilla no requiere <FechaHoraFirma> (su XSD solo permite
    <valor>, <fecha>, y un solo elemento wildcard para la firma).
    """
    try:
        return sign_ecf(
            seed_xml, p12_bytes, password,
            inject_fecha_hora_firma=False,
        )
    except Exception as exc:
        raise SeedSignError(f"Error al firmar semilla: {exc}") from exc


@retry_dgii()
def _validate_seed(signed_xml: bytes, base_url: str, timeout: float) -> tuple[str, datetime | None]:
    """Paso 3: envía la semilla firmada y obtiene el token y su expiración."""
    url = f"{base_url}{VALIDATE_ENDPOINT}"
    try:
        resp = httpx.post(
            url,
            files={"xml": ("semilla_firmada.xml", signed_xml, "application/xml")},
            timeout=timeout,
            follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise SeedSignError(f"Timeout al validar semilla: {exc}") from exc
    except httpx.RequestError as exc:
        raise SeedSignError(f"Error de red al validar semilla: {exc}") from exc

    if resp.status_code == 401 or resp.status_code == 403:
        raise CertificateNotAuthorizedError(
            f"DGII rechazó el certificado (HTTP {resp.status_code}): {resp.text[:300]}"
        )

    if resp.status_code != 200:
        raise SeedSignError(
            f"HTTP {resp.status_code} al validar semilla: {resp.text[:300]}"
        )

    return _extract_token_data(resp)


def _extract_token_data(resp: httpx.Response) -> tuple[str, datetime | None]:
    """Extrae (token, expiración) de la respuesta de validarsemilla.

    La DGII responde {token, expira} (ISO 8601 o epoch). Si no envía
    expira, se retorna None y el caller usa su fallback.
    """
    content_type = resp.headers.get("content-type", "")
    expira = None

    if "json" in content_type:
        data = resp.json()
        if isinstance(data, dict):
            token = None
            for key in ("token", "Token", "access_token", "accessToken"):
                if key in data:
                    token = str(data[key])
                    break
            if token is None:
                raise SeedSignError(f"Token no encontrado en respuesta JSON: {data}")
            for key in ("expira", "expire", "expires", "expiration", "exp"):
                if key in data:
                    expira = _parse_expira(data[key])
                    break
            return token, expira
        raise SeedSignError(f"Respuesta de validarsemilla inesperada: {data}")

    if "xml" in content_type or resp.content.startswith(b"<"):
        root = etree.fromstring(resp.content, parser=_safe_parser())
        token = None
        for tag in ("token", "Token", "accessToken"):
            el = root.find(tag)
            if el is not None and el.text:
                token = el.text
                break
        if token is None:
            raise SeedSignError(
                f"Token no encontrado en respuesta XML: {etree.tostring(root, encoding='unicode')[:300]}"
            )
        for tag in ("expira", "expire", "expires", "expiration"):
            el = root.find(tag)
            if el is not None and el.text:
                expira = _parse_expira(el.text)
                break
        return token, expira

    text = resp.text.strip()
    if text:
        return text, None

    raise SeedSignError(f"Respuesta vacía de la DGII (status {resp.status_code})")


def _parse_expira(value) -> datetime | None:
    """Parsea la expiración del token DGII (ISO 8601, epoch o fecha simple)."""
    from datetime import datetime, timezone

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    if isinstance(value, str):
        value = value.strip()
        if value.isdigit():
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f"):
            try:
                dt = datetime.strptime(value, fmt)
            except ValueError:
                continue
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
    return None


@retry_dgii()
def submit_ecf(
    signed_xml: bytes,
    token: str,
    *,
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> dict:
    """
    Envía un e-CF firmado a la DGII.

    Args:
        signed_xml: XML del e-CF firmado digitalmente.
        token:      Token de autenticación (obtenido de get_access_token).
        ambiente:   Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        timeout:    Timeout en segundos.

    Returns:
        dict con {trackId, error, mensaje} de la respuesta.

    Raises:
        ECFSubmitTimeoutError: Timeout — resultado INCIERTO, NO reintentar.
        TemporaryDGIIError: Error transitorio (red/5xx/429) — seguro reintentar.
        ECFRejectionError: La DGII rechazó el e-CF.
    """
    base_url = get_base_url(ambiente)
    url = f"{base_url}{RECEIVE_ECF_ENDPOINT}"
    headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = httpx.post(
            url,
            headers=headers,
            files={"xml": ("ecf_firmado.xml", signed_xml, "application/xml")},
            timeout=timeout,
            follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise ECFSubmitTimeoutError(
            f"Timeout al enviar e-CF: {exc} — resultado incierto, no reintentar."
        ) from exc
    except httpx.RequestError as exc:
        raise TemporaryDGIIError(
            f"Error de red al enviar e-CF: {exc} — el request no llegó a la DGII."
        ) from exc

    if resp.status_code >= 500:
        raise TemporaryDGIIError(
            f"HTTP {resp.status_code} al enviar e-CF: {resp.text[:300]}",
            status_code=resp.status_code,
        )
    if resp.status_code == 429:
        # Rate limited by DGII - temporary, retryable
        retry_after = resp.headers.get("Retry-After")
        raise TemporaryDGIIError(
            f"HTTP 429 (rate limited) al enviar e-CF: {resp.text[:300]}",
            retry_after=retry_after,
            status_code=429,
        )
    if resp.status_code == 400:
        # Rechazo de negocio de la DGII (permanente, no reintentable).
        return _parse_response(resp, ECFRejectionError)
    if resp.status_code not in (200, 201):
        raise PermanentRejectionError(
            f"HTTP {resp.status_code} al enviar e-CF: {resp.text[:300]}",
            status_code=resp.status_code,
        )

    return _parse_response(resp, ECFRejectionError)


@retry_dgii()
def anular_ecf(
    signed_xml: bytes,
    token: str,
    *,
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> dict:
    """Envía una Solicitud de Anulación de Rangos firmada a la DGII.

    El servicio `anulacionrangos/api/operaciones/anularrango` SOLO anula
    e-NCF no usados o e-CF que nunca fueron firmados/enviados. Un e-CF
    aceptado se anula emitiendo una Nota de Crédito (tipo 34).

    Args:
        signed_xml: XML de la solicitud de anulación firmado digitalmente
            (generado con ecf_builder.anulacion.solicitud_anulacion_to_xml
            y firmado con ecf_signing.sign_ecf(inject_fecha_hora_firma=False)).
        token: Token de autenticación.
        ambiente: Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        timeout: Timeout en segundos.

    Returns:
        dict con la respuesta {rnc, codigo, nombre, mensajes}.

    Raises:
        ECFSubmitTimeoutError: Timeout — resultado INCIERTO, NO reintentar.
        TemporaryDGIIError: Error transitorio (red/5xx/429) — seguro reintentar.
        ECFRejectionError: La DGII rechazó la anulación.
    """
    base_url = get_base_url(ambiente)
    url = f"{base_url}{ANULAR_ENDPOINT}"
    headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = httpx.post(
            url,
            headers=headers,
            files={"xml": ("anulacion_firmada.xml", signed_xml, "application/xml")},
            timeout=timeout,
            follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise ECFSubmitTimeoutError(
            f"Timeout al anular e-CF: {exc} — resultado incierto, no reintentar."
        ) from exc
    except httpx.RequestError as exc:
        raise TemporaryDGIIError(
            f"Error de red al anular e-CF: {exc} — el request no llegó a la DGII."
        ) from exc

    if resp.status_code >= 500:
        raise TemporaryDGIIError(
            f"HTTP {resp.status_code} al anular e-CF: {resp.text[:300]}",
            status_code=resp.status_code,
        )
    if resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        raise TemporaryDGIIError(
            f"HTTP 429 (rate limited) al anular e-CF: {resp.text[:300]}",
            retry_after=retry_after,
            status_code=429,
        )
    if resp.status_code == 400:
        return _parse_response(resp, ECFRejectionError)
    if resp.status_code not in (200, 201):
        raise PermanentRejectionError(
            f"HTTP {resp.status_code} al anular e-CF: {resp.text[:300]}",
            status_code=resp.status_code,
        )

    return _parse_response(resp, ECFRejectionError)


@retry_dgii()
def query_result_by_trackid(
    track_id: str,
    token: str,
    *,
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> dict:
    """
    Consulta el resultado/estado de un e-CF por su TrackId.

    Args:
        track_id: TrackId devuelto por submit_ecf().
        token:    Token de autenticación.
        ambiente: Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        timeout:  Timeout en segundos.

    Returns:
        dict con {trackId, codigo, estado, rnc, eNCF, secuenciaUtilizada,
                  fechaRecepcion, mensajes}.

    Raises:
        TrackIdQueryError: Error de red o HTTP.
    """
    base_url = get_base_url(ambiente)
    url = f"{base_url}{QUERY_RESULT_ENDPOINT}"
    params = {"trackid": track_id}
    headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = httpx.get(
            url, params=params, headers=headers,
            timeout=timeout, follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise TrackIdQueryError(f"Timeout al consultar resultado: {exc}") from exc
    except httpx.RequestError as exc:
        raise TrackIdQueryError(f"Error de red al consultar resultado: {exc}") from exc

    if resp.status_code != 200:
        raise TrackIdQueryError(
            f"HTTP {resp.status_code} al consultar resultado: {resp.text[:300]}"
        )

    return _parse_response(resp, TrackIdQueryError)


@retry_dgii()
def query_trackids(
    rnc_emisor: str,
    encf: str,
    token: str,
    *,
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> list[dict]:
    """
    Consulta los TrackIds de un e-NCF específico.

    Args:
        rnc_emisor: RNC del emisor.
        encf:       Número de comprobante fiscal electrónico.
        token:      Token de autenticación.
        ambiente:   Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        timeout:    Timeout en segundos.

    Returns:
        Lista de dicts con {trackId, estado, fechaRecepcion}.

    Raises:
        TrackIdQueryError: Error de red o HTTP.
    """
    base_url = get_base_url(ambiente)
    url = f"{base_url}{QUERY_TRACKIDS_ENDPOINT}"
    params = {"rncemisor": rnc_emisor, "encf": encf}
    headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = httpx.get(
            url, params=params, headers=headers,
            timeout=timeout, follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise TrackIdQueryError(f"Timeout al consultar trackIds: {exc}") from exc
    except httpx.RequestError as exc:
        raise TrackIdQueryError(f"Error de red al consultar trackIds: {exc}") from exc

    if resp.status_code != 200:
        raise TrackIdQueryError(
            f"HTTP {resp.status_code} al consultar trackIds: {resp.text[:300]}"
        )

    return _parse_response_list(resp)


@retry_dgii()
def query_status(
    rnc_emisor: str,
    ncf_electronico: str,
    token: str,
    *,
    rnc_comprador: str = "",
    codigo_seguridad: str = "",
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> dict:
    """
    Consulta el estado de un e-CF por RNC emisor + eNCF.

    Args:
        rnc_emisor:       RNC del emisor.
        ncf_electronico:  Número de comprobante fiscal electrónico.
        token:            Token de autenticación.
        rnc_comprador:    RNC del comprador (opcional).
        codigo_seguridad: Código de seguridad del e-CF (opcional).
        ambiente:         Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        timeout:          Timeout en segundos.

    Returns:
        dict con {codigo, estado, rncEmisor, ncfElectronico, montoTotal,
                  totalITBIS, fechaEmision, fechaFirma, rncComprador,
                  codigoSeguridad, idExtranjero}.

    Raises:
        TrackIdQueryError: Error de red o HTTP.
    """
    base_url = get_base_url(ambiente)
    url = f"{base_url}{QUERY_STATUS_ENDPOINT}"
    params = {
        "rncemisor": rnc_emisor,
        "ncfelectronico": ncf_electronico,
    }
    if rnc_comprador:
        params["rnccomprador"] = rnc_comprador
    if codigo_seguridad:
        params["codigoseguridad"] = codigo_seguridad

    headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = httpx.get(
            url, params=params, headers=headers,
            timeout=timeout, follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise TrackIdQueryError(f"Timeout al consultar estado: {exc}") from exc
    except httpx.RequestError as exc:
        raise TrackIdQueryError(f"Error de red al consultar estado: {exc}") from exc

    if resp.status_code != 200:
        raise TrackIdQueryError(
            f"HTTP {resp.status_code} al consultar estado: {resp.text[:300]}"
        )

    return _parse_response(resp, TrackIdQueryError)


@retry_dgii()
def submit_rfce(
    signed_xml: bytes,
    token: str,
    *,
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> dict:
    """
    Envía un Resumen de Factura de Consumo Electrónica (RFCE) a la DGII.

    Aplica a facturas de consumo tipo 32 con monto < RD$250,000.00.

    Args:
        signed_xml: XML del RFCE firmado digitalmente.
        token:      Token de autenticación.
        ambiente:   Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        timeout:    Timeout en segundos.

    Returns:
        dict con {codigo, estado, mensajes, encf, secuenciaUtilizada}.

    Raises:
        ECFSubmitTimeoutError: Timeout — resultado INCIERTO, NO reintentar.
        TemporaryDGIIError: Error transitorio (red/5xx/429) — seguro reintentar.
        ECFRejectionError: La DGII rechazó el RFCE.
    """
    rfce_base = get_rfce_base_url(ambiente)
    url = f"{rfce_base}{RFCE_ENDPOINT}"
    headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = httpx.post(
            url,
            headers=headers,
            files={"xml": ("rfce_firmado.xml", signed_xml, "application/xml")},
            timeout=timeout,
            follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise ECFSubmitTimeoutError(
            f"Timeout al enviar RFCE: {exc} — resultado incierto, no reintentar."
        ) from exc
    except httpx.RequestError as exc:
        raise TemporaryDGIIError(
            f"Error de red al enviar RFCE: {exc} — el request no llegó a la DGII."
        ) from exc

    if resp.status_code >= 500:
        raise TemporaryDGIIError(
            f"HTTP {resp.status_code} al enviar RFCE: {resp.text[:300]}",
            status_code=resp.status_code,
        )
    if resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        raise TemporaryDGIIError(
            f"HTTP 429 (rate limited) al enviar RFCE: {resp.text[:300]}",
            retry_after=retry_after,
            status_code=429,
        )
    if resp.status_code == 400:
        return _parse_response(resp, ECFRejectionError)
    if resp.status_code not in (200, 201):
        raise PermanentRejectionError(
            f"HTTP {resp.status_code} al enviar RFCE: {resp.text[:300]}",
            status_code=resp.status_code,
        )

    return _parse_response(resp, ECFRejectionError)


@retry_dgii()
def submit_arecf(
    signed_xml: bytes,
    token: str,
    *,
    ambiente: int = 1,
    url_receptor: str = "",
    timeout: float = REQUEST_TIMEOUT,
) -> dict:
    """Envía un Acuse de Recibo (ARECF) firmado al emisor del e-CF.

    El ARECF es la constancia que el receptor envía al emisor confirmando la
    recepción (o no) del e-CF. Se envía a la URL de recepción del emisor
    (obtenida vía el servicio de Consulta Directorio) o, en el ambiente de
    pre-certificación, al servicio Emisor-Receptor de la DGII.

    Args:
        signed_xml: XML del ARECF firmado digitalmente
            (generado con ecf_builder.acuse.acuse_to_xml y firmado con
            ecf_signing.sign_ecf(inject_fecha_hora_firma=False)).
        token: Token de autenticación.
        ambiente: Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        url_receptor: URL de recepción del emisor (del Directorio DGII). Si se
            omite, se usa el servicio Emisor-Receptor de pre-certificación.
        timeout: Timeout en segundos.

    Returns:
        dict con la respuesta del emisor (p. ej. {estado, mensaje}).

    Raises:
        ECFSubmitTimeoutError: Timeout — resultado INCIERTO, NO reintentar.
        TemporaryDGIIError: Error transitorio (red/5xx/429) — seguro reintentar.
        ECFRejectionError: El emisor rechazó el acuse.
    """
    if url_receptor:
        url = url_receptor.rstrip("/") + EMISOR_RECEPTOR_ENDPOINT
    else:
        base_url = get_base_url(ambiente)
        if base_url.endswith("/testecf"):
            url = f"{EMISOR_RECEPTOR_BASE}{EMISOR_RECEPTOR_ENDPOINT}"
        else:
            raise ECFSubmitError(
                "El envío de ARECF requiere la URL de recepción del emisor "
                "(url_receptor) fuera del ambiente de pre-certificación."
            )
    headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = httpx.post(
            url,
            headers=headers,
            files={"xml": ("arecf_firmado.xml", signed_xml, "application/xml")},
            timeout=timeout,
            follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise ECFSubmitTimeoutError(
            f"Timeout al enviar ARECF: {exc} — resultado incierto, no reintentar."
        ) from exc
    except httpx.RequestError as exc:
        raise TemporaryDGIIError(
            f"Error de red al enviar ARECF: {exc} — el request no llegó al emisor."
        ) from exc

    if resp.status_code >= 500:
        raise TemporaryDGIIError(
            f"HTTP {resp.status_code} al enviar ARECF: {resp.text[:300]}",
            status_code=resp.status_code,
        )
    if resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        raise TemporaryDGIIError(
            f"HTTP 429 (rate limited) al enviar ARECF: {resp.text[:300]}",
            retry_after=retry_after,
            status_code=429,
        )
    if resp.status_code == 400:
        return _parse_response(resp, ECFRejectionError)
    if resp.status_code not in (200, 201):
        raise PermanentRejectionError(
            f"HTTP {resp.status_code} al enviar ARECF: {resp.text[:300]}",
            status_code=resp.status_code,
        )

    return _parse_response(resp, ECFRejectionError)


@retry_dgii()
def submit_acecf(
    signed_xml: bytes,
    token: str,
    *,
    ambiente: int = 1,
    url_aceptacion: str = "",
    timeout: float = REQUEST_TIMEOUT,
) -> dict:
    """Envía una Aprobación Comercial (ACECF) firmada al emisor del e-CF.

    El ACECF expresa si el receptor acepta o rechaza comercialmente el e-CF
    recibido. Se envía al servicio de aprobación comercial del emisor
    (URL `urlAceptacion` del Directorio + `/fe/aprobacioncomercial/api/ecf`).
    En el ambiente de pre-certificación se usa el servicio Emisor-Receptor de
    la DGII (que simula al emisor) si no se indica `url_aceptacion`.

    Args:
        signed_xml: XML del ACECF firmado digitalmente
            (generado con ecf_builder.aprobacion.acecf_to_xml y firmado con
            ecf_signing.sign_ecf(inject_fecha_hora_firma=False)).
        token: Token de autenticación.
        ambiente: Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        url_aceptacion: URL del servicio de aprobación comercial del emisor
            (campo urlAceptacion del Directorio DGII). Si se omite, se usa el
            servicio Emisor-Receptor de pre-certificación.
        timeout: Timeout en segundos.

    Returns:
        dict con la respuesta del emisor (p. ej. {estado, mensaje}).

    Raises:
        ECFSubmitTimeoutError: Timeout — resultado INCIERTO, NO reintentar.
        TemporaryDGIIError: Error transitorio (red/5xx/429) — seguro reintentar.
        ECFRejectionError: El emisor rechazó la aprobación.
    """
    if url_aceptacion:
        url = url_aceptacion.rstrip("/") + EMISOR_ACEPTACION_ENDPOINT
    else:
        base_url = get_base_url(ambiente)
        if base_url.endswith("/testecf"):
            url = f"{EMISOR_RECEPTOR_BASE}{EMISOR_ENVIO_ACEPTACION_TEST}"
        else:
            raise ECFSubmitError(
                "El envío de ACECF requiere la URL de aprobación comercial del "
                "emisor (url_aceptacion, del Directorio DGII) fuera del ambiente "
                "de pre-certificación."
            )
    headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = httpx.post(
            url,
            headers=headers,
            files={"xml": ("acecf_firmado.xml", signed_xml, "application/xml")},
            timeout=timeout,
            follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise ECFSubmitTimeoutError(
            f"Timeout al enviar ACECF: {exc} — resultado incierto, no reintentar."
        ) from exc
    except httpx.RequestError as exc:
        raise TemporaryDGIIError(
            f"Error de red al enviar ACECF: {exc} — el request no llegó al emisor."
        ) from exc

    if resp.status_code >= 500:
        raise TemporaryDGIIError(
            f"HTTP {resp.status_code} al enviar ACECF: {resp.text[:300]}",
            status_code=resp.status_code,
        )
    if resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        raise TemporaryDGIIError(
            f"HTTP 429 (rate limited) al enviar ACECF: {resp.text[:300]}",
            retry_after=retry_after,
            status_code=429,
        )
    if resp.status_code == 400:
        return _parse_response(resp, ECFRejectionError)
    if resp.status_code not in (200, 201):
        raise PermanentRejectionError(
            f"HTTP {resp.status_code} al enviar ACECF: {resp.text[:300]}",
            status_code=resp.status_code,
        )

    return _parse_response(resp, ECFRejectionError)


@retry_dgii()
def consulta_directorio_listado(
    token: str,
    *,
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> list[dict]:
    """Consulta Directorio de Servicios — listado de contribuyentes autorizados.

    Retorna todos los contribuyentes electrónicos autorizados con las URLs de
    sus servicios de recepción, aprobación comercial y autenticación.

    Args:
        token: Token de autenticación (bearer).
        ambiente: Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        timeout: Timeout en segundos.

    Returns:
        list de dicts con {nombre, rnc, urlRecepcion, urlAceptacion, urlOpcional}.
    """
    base_url = get_base_url(ambiente)
    url = f"{base_url}{DIRECTORIO_LISTADO_ENDPOINT}"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        resp = httpx.get(url, headers=headers, timeout=timeout, follow_redirects=True)
    except httpx.TimeoutException as exc:
        raise TrackIdQueryError(f"Timeout al consultar directorio: {exc}") from exc
    except httpx.RequestError as exc:
        raise TrackIdQueryError(f"Error de red al consultar directorio: {exc}") from exc
    if resp.status_code != 200:
        raise TrackIdQueryError(
            f"HTTP {resp.status_code} al consultar directorio: {resp.text[:300]}"
        )
    return _parse_response_list(resp)


@retry_dgii()
def consulta_directorio_por_rnc(
    rnc: str,
    token: str,
    *,
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> list[dict]:
    """Consulta Directorio de Servicios filtrando por RNC.

    Retorna las URLs de recepción, aprobación comercial y autenticación
    (opcional) del contribuyente indicado, si está autorizado como electrónico.
    Es la vía oficial para obtener `url_receptor` al enviar un ARECF/ACECF.

    Args:
        rnc: RNC del contribuyente a consultar.
        token: Token de autenticación (bearer).
        ambiente: Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        timeout: Timeout en segundos.

    Returns:
        list de dicts con {nombre, rnc, urlRecepcion, urlAceptacion, urlOpcional}.
    """
    base_url = get_base_url(ambiente)
    url = f"{base_url}{DIRECTORIO_RNC_ENDPOINT}"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        resp = httpx.get(
            url, params={"RNC": rnc}, headers=headers,
            timeout=timeout, follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise TrackIdQueryError(
            f"Timeout al consultar directorio por RNC {rnc}: {exc}"
        ) from exc
    except httpx.RequestError as exc:
        raise TrackIdQueryError(
            f"Error de red al consultar directorio por RNC {rnc}: {exc}"
        ) from exc
    if resp.status_code != 200:
        raise TrackIdQueryError(
            f"HTTP {resp.status_code} al consultar directorio por RNC {rnc}: "
            f"{resp.text[:300]}"
        )
    return _parse_response_list(resp)


def consulta_timbre(
    rnc_emisor: str,
    encf: str,
    rnc_comprador: str,
    fecha_emision: str,
    monto_total: str,
    fecha_firma: str,
    codigo_seguridad: str,
    *,
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> str:
    """Consulta Timbre (QR) — validez de un e-CF según su representación impresa.

    Construye la URL oficial del timbre de un e-CF (la misma que codifica el
    QR de la RI) y devuelve el estatus reportado por la DGII.

    Args:
        rnc_emisor: RNC del emisor.
        encf: Número de comprobante fiscal electrónico.
        rnc_comprador: RNC del comprador.
        fecha_emision: Fecha de emisión en formato dd-MM-yyyy.
        monto_total: Monto total con 2 decimales (p. ej. "1500.00").
        fecha_firma: Fecha y hora de firma dd-MM-yyyy HH:mm:ss.
        codigo_seguridad: Código de seguridad (6 caracteres).
        ambiente: Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        timeout: Timeout en segundos.

    Returns:
        Texto del estatus (p. ej. "Aceptado", "Rechazado",
        "No fue encontrada la factura (e-CF)").
    """
    base_url = get_base_url(ambiente)
    params = {
        "rncemisor": rnc_emisor,
        "rnccomprador": rnc_comprador,
        "encf": encf,
        "fechaemision": fecha_emision,
        "montototal": monto_total,
        "fechafirma": fecha_firma,
        "codigoseguridad": codigo_seguridad,
    }
    try:
        resp = httpx.get(
            f"{base_url}/{TIMBRE_PATH}", params=params,
            timeout=timeout, follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise TrackIdQueryError(f"Timeout al consultar timbre: {exc}") from exc
    except httpx.RequestError as exc:
        raise TrackIdQueryError(f"Error de red al consultar timbre: {exc}") from exc
    if resp.status_code != 200:
        raise TrackIdQueryError(
            f"HTTP {resp.status_code} al consultar timbre: {resp.text[:300]}"
        )
    return resp.text


def consulta_timbre_fc(
    rnc_emisor: str,
    encf: str,
    monto_total: str,
    codigo_seguridad: str,
    *,
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> str:
    """Consulta Timbre FC (QR) — validez de un RFCE (tipo 32 < RD$250k).

    Args:
        rnc_emisor: RNC del emisor.
        encf: Número de comprobante fiscal electrónico.
        monto_total: Monto total con 2 decimales (p. ej. "6225.09").
        codigo_seguridad: Código de seguridad (6 caracteres).
        ambiente: Ambiente DGII (1=TEST, 2=CERTIFICACION, 3=PRODUCCION).
        timeout: Timeout en segundos.

    Returns:
        Texto del estatus del RFCE.
    """
    base_url = get_rfce_base_url(ambiente)
    params = {
        "rncemisor": rnc_emisor,
        "encf": encf,
        "montototal": monto_total,
        "codigoseguridad": codigo_seguridad,
    }
    try:
        resp = httpx.get(
            f"{base_url}/{TIMBRE_FC_PATH}", params=params,
            timeout=timeout, follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise TrackIdQueryError(f"Timeout al consultar timbre FC: {exc}") from exc
    except httpx.RequestError as exc:
        raise TrackIdQueryError(f"Error de red al consultar timbre FC: {exc}") from exc
    if resp.status_code != 200:
        raise TrackIdQueryError(
            f"HTTP {resp.status_code} al consultar timbre FC: {resp.text[:300]}"
        )
    return resp.text


@retry_dgii()
def estatus_servicios(
    api_key: str,
    *,
    timeout: float = REQUEST_TIMEOUT,
) -> list[dict]:
    """Estatus de los servicios de facturación electrónica de la DGII.

    Requiere una APIKEY entregada por la DGII. Se envía como
    `Authorization: Apikey {api_key}`.

    Returns:
        list de dicts con {servicio, estatus, ambiente}.
    """
    url = f"{STATUS_BASE}{STATUS_OBTENER_ESTATUS}"
    headers = {"Authorization": f"Apikey {api_key}"}
    try:
        resp = httpx.get(url, headers=headers, timeout=timeout, follow_redirects=True)
    except httpx.TimeoutException as exc:
        raise TrackIdQueryError(f"Timeout al consultar estatus de servicios: {exc}") from exc
    except httpx.RequestError as exc:
        raise TrackIdQueryError(f"Error de red al consultar estatus: {exc}") from exc
    if resp.status_code != 200:
        raise TrackIdQueryError(
            f"HTTP {resp.status_code} al consultar estatus: {resp.text[:300]}"
        )
    return _parse_response_list(resp)


@retry_dgii()
def ventanas_mantenimiento(
    api_key: str,
    *,
    timeout: float = REQUEST_TIMEOUT,
) -> list[dict]:
    """Ventanas de mantenimiento programadas de los servicios DGII.

    Returns:
        list de dicts con {ambiente, horaInicio, horaFin, dias}.
    """
    url = f"{STATUS_BASE}{STATUS_VENTANAS_MANTENIMIENTO}"
    headers = {"Authorization": f"Apikey {api_key}"}
    try:
        resp = httpx.get(url, headers=headers, timeout=timeout, follow_redirects=True)
    except httpx.TimeoutException as exc:
        raise TrackIdQueryError(
            f"Timeout al consultar ventanas de mantenimiento: {exc}"
        ) from exc
    except httpx.RequestError as exc:
        raise TrackIdQueryError(
            f"Error de red al consultar ventanas de mantenimiento: {exc}"
        ) from exc
    if resp.status_code != 200:
        raise TrackIdQueryError(
            f"HTTP {resp.status_code} al consultar ventanas de mantenimiento: "
            f"{resp.text[:300]}"
        )
    return _parse_response_list(resp)


@retry_dgii()
def verificar_estado(
    api_key: str,
    *,
    ambiente: int = 1,
    timeout: float = REQUEST_TIMEOUT,
) -> str:
    """Verifica si los servicios DGII están en ventana de mantenimiento.

    Args:
        api_key: APIKEY DGII para el servicio de estatus.
        ambiente: 1=PreCertificacion, 2=Producción, 3=Certificación.
        timeout: Timeout en segundos.

    Returns:
        "Disponible" (sin mantenimiento) o "No Disponible" (en mantenimiento).
    """
    url = f"{STATUS_BASE}{STATUS_VERIFICAR_ESTADO}"
    headers = {"Authorization": f"Apikey {api_key}"}
    try:
        resp = httpx.get(
            url, params={"ambiente": ambiente}, headers=headers,
            timeout=timeout, follow_redirects=True,
        )
    except httpx.TimeoutException as exc:
        raise TrackIdQueryError(f"Timeout al verificar estado DGII: {exc}") from exc
    except httpx.RequestError as exc:
        raise TrackIdQueryError(f"Error de red al verificar estado DGII: {exc}") from exc
    if resp.status_code != 200:
        raise TrackIdQueryError(
            f"HTTP {resp.status_code} al verificar estado: {resp.text[:300]}"
        )
    return resp.text.strip()


def _raise_dgii_error(error_cls: type, message: str, resp: httpx.Response, data) -> None:
    """Crea y lanza una excepción DGII adjuntando status_code y dgii_code."""
    err = error_cls(message)
    err.status_code = getattr(err, "status_code", None) or resp.status_code
    err.dgii_code = getattr(err, "dgii_code", None)
    if isinstance(data, dict) and err.dgii_code is None:
        err.dgii_code = data.get("codigo") or data.get("Codigo")
    raise err


def _raise_dgii_recoverable(message: str, resp: httpx.Response, data) -> None:
    """Lanza RecoverableError (rechazo corregible, ESCAFO 64 / EsRetry=1)."""
    dgii_code = _ESCAFO_CODIGO_ERROR_DATOS
    if isinstance(data, dict):
        for m in data.get("mensajes") or data.get("Mensajes") or []:
            if isinstance(m, dict) and str(m.get("codigo", "")).strip():
                dgii_code = m.get("codigo")
                break
        if data.get("codigo") is not None and not isinstance(dgii_code, (int, float)):
            dgii_code = data.get("codigo")
    raise RecoverableError(
        message,
        status_code=resp.status_code,
        dgii_code=dgii_code,
        es_retry=True,
    )


_ESCAFO_CODIGO_ERROR_DATOS = 64


def _es_rechazo_recuperable(data) -> bool:
    """True si una respuesta de rechazo DGII indica un error CORREGIBLE.

    Señales (según ESCAFO — estados y códigos de la facturación oficial):
    - `EsRetry`/`esRetry` == 1 en una respuesta con estado RECHAZADO.
    - `mensajes[]` con un item cuyo `codigo` == 64 (error de datos).
    """
    if not isinstance(data, dict):
        return False
    if str(data.get("EsRetry", "")).strip() == "1" or str(data.get("esRetry", "")).strip() == "1":
        return True
    mensajes = data.get("mensajes") or data.get("Mensajes") or []
    for m in mensajes:
        if isinstance(m, dict) and str(m.get("codigo", "")).strip() == str(_ESCAFO_CODIGO_ERROR_DATOS):
            return True
        if isinstance(m, dict) and str(m.get("Codigo", "")).strip() == str(_ESCAFO_CODIGO_ERROR_DATOS):
            return True
    return False


def _parse_response(resp: httpx.Response, error_cls: type) -> dict:
    """Parsea la respuesta JSON o XML de la DGII en un dict.

    Un status code >= 400 SIEMPRE lanza error_cls (la DGII rechazó el
    documento). Nunca devuelve un dict en un error HTTP: antes el motor
    marcaba el documento como ENVIADO con track_id vacío al recibir un
    400 con JSON de formato no reconocido.
    """
    content_type = resp.headers.get("content-type", "")

    if "json" in content_type:
        try:
            data = resp.json()
        except ValueError:
            data = None

        if resp.status_code >= 400:
            msg = f"DGII (HTTP {resp.status_code})"
            if isinstance(data, dict):
                if data.get("mensaje"):
                    msg += f": {data['mensaje']}"
                elif data.get("error"):
                    msg += f": {data['error']}"
                elif data.get("mensajes"):
                    msg += f": {data['mensajes'][0].get('valor', data['mensajes'][0])}"
            elif data is not None:
                msg += f": {data}"
            else:
                msg += f": {resp.text[:300]}"
            if _es_rechazo_recuperable(data):
                _raise_dgii_recoverable(msg, resp, data)
            _raise_dgii_error(error_cls, msg, resp, data)

        if isinstance(data, dict):
            if "error" in data and data.get("error"):
                if _es_rechazo_recuperable(data):
                    _raise_dgii_recoverable(
                        f"DGII: {data.get('mensaje', data['error'])}", resp, data
                    )
                _raise_dgii_error(
                    error_cls, f"DGII: {data.get('mensaje', data['error'])}", resp, data
                )
            if data.get("codigo") == 2 or data.get("Codigo") == 2:
                msgs = data.get("mensajes", [])
                detail = msgs[0].get("valor", "") if msgs else data.get("estado", "")
                if _es_rechazo_recuperable(data):
                    _raise_dgii_recoverable(f"DGII rechazó: {detail}", resp, data)
                _raise_dgii_error(error_cls, f"DGII rechazó: {detail}", resp, data)
            return data
        _raise_dgii_error(error_cls, f"Respuesta inesperada de DGII: {data}", resp, data)

    if "xml" in content_type or resp.content.startswith(b"<"):
        root = etree.fromstring(resp.content, parser=_safe_parser())
        result = {}
        for child in root:
            result[child.tag] = child.text
        if resp.status_code >= 400:
            _raise_dgii_error(
                error_cls,
                f"DGII (HTTP {resp.status_code}): {etree.tostring(root, encoding='unicode')[:300]}",
                resp, None,
            )
        return result

    if resp.status_code >= 400:
        _raise_dgii_error(
            error_cls, f"DGII (HTTP {resp.status_code}): {resp.text[:300]}", resp, None,
        )
    raise error_cls(f"Formato de respuesta no reconocido: {content_type}")


def _parse_response_list(resp: httpx.Response) -> list[dict]:
    """Parsea una respuesta JSON que contiene una lista de items."""
    content_type = resp.headers.get("content-type", "")

    if "json" in content_type:
        data = resp.json()
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return [data]
        raise TrackIdQueryError(f"Respuesta inesperada de DGII: {data}")

    if "xml" in content_type or resp.content.startswith(b"<"):
        root = etree.fromstring(resp.content, parser=_safe_parser())
        items = []
        for item in root:
            d = {}
            for child in item:
                d[child.tag] = child.text
            if d:
                items.append(d)
        return items

    raise TrackIdQueryError(f"Formato de respuesta no reconocido: {content_type}")


__all__ = [
    "get_base_url",
    "get_rfce_base_url",
    "get_access_token",
    "get_access_token_with_expiry",
    "submit_ecf",
    "anular_ecf",
    "query_result_by_trackid",
    "query_trackids",
    "query_status",
    "submit_rfce",
    "submit_arecf",
    "submit_acecf",
    "consulta_directorio_listado",
    "consulta_directorio_por_rnc",
    "consulta_timbre",
    "consulta_timbre_fc",
    "estatus_servicios",
    "ventanas_mantenimiento",
    "verificar_estado",
    "TESTECF_BASE",
    "CERTIFICACION_BASE",
    "PRODUCCION_BASE",
]
