"""
Tests unitarios para ecf_dgii_client (con mocks, sin red).

Verifica que las funciones parsean correctamente las respuestas JSON/XML
de la DGII y que los errores se levantan apropiadamente.
"""
import json
import pytest
from unittest.mock import MagicMock, patch, Mock

from ecf_dgii_client import (
    submit_ecf,
    anular_ecf,
    query_result_by_trackid,
    query_trackids,
    query_status,
    submit_rfce,
    submit_arecf,
    submit_acecf,
)
from ecf_dgii_client.exceptions import (
    ECFSubmitError,
    ECFRejectionError,
    RecoverableError,
    TrackIdQueryError,
    TemporaryDGIIError,
)
from ecf_dgii_client.retry import is_retryable


def _mock_response(status_code=200, json_data=None, xml_data=None, content_type="application/json"):
    """Crea un mock de httpx.Response."""
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = {"content-type": content_type}

    if json_data is not None:
        resp.json.return_value = json_data
        resp.text = json.dumps(json_data)
        resp.content = resp.text.encode("utf-8")
    elif xml_data is not None:
        resp.text = xml_data
        resp.content = xml_data.encode("utf-8")
    else:
        resp.text = ""
        resp.content = b""

    return resp


class TestSubmitECF:
    """Tests para submit_ecf()."""

    @patch("ecf_dgii_client.client.httpx.post")
    def test_submit_returns_trackid(self, mock_post):
        mock_post.return_value = _mock_response(200, {
            "trackId": "ABC123",
            "error": "",
            "mensaje": "Procesado correctamente"
        })

        result = submit_ecf(b"<ECF/>", "test-token")

        assert result["trackId"] == "ABC123"
        mock_post.assert_called_once()
        call_args = mock_post.call_args
        assert "Bearer test-token" in call_args.kwargs["headers"]["Authorization"]

    @patch("ecf_dgii_client.client.httpx.post")
    def test_submit_rejection_raises(self, mock_post):
        mock_post.return_value = _mock_response(400, {
            "trackId": "",
            "error": "Firma inválida",
            "mensaje": "La firma del XML no es válida"
        })

        with pytest.raises(ECFRejectionError, match="firma"):
            submit_ecf(b"<ECF/>", "test-token")

    @patch("ecf_dgii_client.client.httpx.post")
    def test_submit_server_error(self, mock_post):
        mock_post.return_value = _mock_response(500, json_data=None, content_type="text/plain")

        with pytest.raises(TemporaryDGIIError, match="HTTP 500"):
            submit_ecf(b"<ECF/>", "test-token")


class TestQueryResultByTrackId:
    """Tests para query_result_by_trackid()."""

    @patch("ecf_dgii_client.client.httpx.get")
    def test_query_returns_result(self, mock_get):
        mock_get.return_value = _mock_response(200, {
            "trackId": "ABC123",
            "codigo": 1,
            "estado": "Aceptado",
            "rnc": "131880600",
            "eNCF": "E310000000001",
            "secuenciaUtilizada": False,
            "fechaRecepcion": "2026-07-11T10:00:00",
            "mensajes": []
        })

        result = query_result_by_trackid("ABC123", "test-token")

        assert result["trackId"] == "ABC123"
        assert result["codigo"] == 1
        assert result["estado"] == "Aceptado"
        mock_get.assert_called_once()

    @patch("ecf_dgii_client.client.httpx.get")
    def test_query_not_found(self, mock_get):
        mock_get.return_value = _mock_response(200, {
            "trackId": "XYZ",
            "codigo": 0,
            "estado": "No encontrado",
            "rnc": "",
            "eNCF": "",
            "secuenciaUtilizada": False,
            "fechaRecepcion": "",
            "mensajes": []
        })

        result = query_result_by_trackid("XYZ", "test-token")

        assert result["codigo"] == 0
        assert result["estado"] == "No encontrado"


class TestQueryTrackIds:
    """Tests para query_trackids()."""

    @patch("ecf_dgii_client.client.httpx.get")
    def test_query_returns_list(self, mock_get):
        mock_get.return_value = _mock_response(200, [
            {"trackId": "T1", "estado": "Aceptado", "fechaRecepcion": "2026-07-11"},
            {"trackId": "T2", "estado": "Rechazado", "fechaRecepcion": "2026-07-11"},
        ])

        result = query_trackids("131880600", "E310000000001", "test-token")

        assert len(result) == 2
        assert result[0]["trackId"] == "T1"
        assert result[1]["estado"] == "Rechazado"

    @patch("ecf_dgii_client.client.httpx.get")
    def test_query_single_item_wrapped(self, mock_get):
        mock_get.return_value = _mock_response(200, {
            "trackId": "T1",
            "estado": "Aceptado",
            "fechaRecepcion": "2026-07-11"
        })

        result = query_trackids("131880600", "E310000000001", "test-token")

        assert len(result) == 1
        assert result[0]["trackId"] == "T1"


class TestQueryStatus:
    """Tests para query_status()."""

    @patch("ecf_dgii_client.client.httpx.get")
    def test_query_returns_status(self, mock_get):
        mock_get.return_value = _mock_response(200, {
            "codigo": 1,
            "estado": "Aceptado",
            "rncEmisor": "131880600",
            "ncfElectronico": "E310000000001",
            "montoTotal": 1000.00,
            "totalITBIS": 180.00,
            "fechaEmision": "2026-07-11",
            "fechaFirma": "11-07-2026 10:00:00",
            "rncComprador": "131880700",
            "codigoSeguridad": "ABC123",
            "idExtranjero": ""
        })

        result = query_status("131880600", "E310000000001", "test-token")

        assert result["estado"] == "Aceptado"
        assert float(result["montoTotal"]) == 1000.00
        mock_get.assert_called_once()

    @patch("ecf_dgii_client.client.httpx.get")
    def test_query_with_optional_params(self, mock_get):
        mock_get.return_value = _mock_response(200, {"codigo": 1, "estado": "Aceptado"})

        query_status(
            "131880600", "E310000000001", "test-token",
            rnc_comprador="131880700", codigo_seguridad="ABC123",
        )

        call_params = mock_get.call_args.kwargs["params"]
        assert call_params["rnccomprador"] == "131880700"
        assert call_params["codigoseguridad"] == "ABC123"


class TestSubmitRFCE:
    """Tests para submit_rfce()."""

    @patch("ecf_dgii_client.client.httpx.post")
    def test_submit_rfce_returns_result(self, mock_post):
        mock_post.return_value = _mock_response(200, {
            "codigo": 1,
            "estado": "Aceptado",
            "mensajes": [],
            "encf": "E320000000001",
            "secuenciaUtilizada": False
        })

        result = submit_rfce(b"<RFCE/>", "test-token")

        assert result["codigo"] == 1
        assert result["encf"] == "E320000000001"
        mock_post.assert_called_once()

    @patch("ecf_dgii_client.client.httpx.post")
    def test_submit_rfce_rejection(self, mock_post):
        mock_post.return_value = _mock_response(400, {
            "codigo": 2,
            "estado": "Rechazado",
            "mensajes": [{"codigo": "E01", "valor": "Estructura inválida"}],
            "encf": "",
            "secuenciaUtilizada": True
        })

        with pytest.raises(ECFRejectionError):
            submit_rfce(b"<RFCE/>", "test-token")


class TestAnularECF:
    """Tests para anular_ecf() — contrato DGII: XML firmado vía multipart."""

    ANULAR_URL = "https://ecf.dgii.gov.do/testecf/anulacionrangos/api/operaciones/anularrango"
    FIRMADO = b"<?xml version='1.0'?><AnulacionRango><Encabezado/><DetalleAnulacion/></AnulacionRango>"

    @patch("ecf_dgii_client.client.httpx.post")
    def test_anular_envia_multipart_al_endpoint_correcto(self, mock_post):
        mock_post.return_value = _mock_response(200, {
            "rnc": "101234567",
            "codigo": 1,
            "nombre": "Test Corp",
            "mensajes": [],
        })

        result = anular_ecf(self.FIRMADO, "test-token")

        assert result["codigo"] == 1
        assert result["rnc"] == "101234567"
        call_args = mock_post.call_args
        url = call_args.args[0]
        assert url == self.ANULAR_URL
        assert "Bearer test-token" in call_args.kwargs["headers"]["Authorization"]
        files = call_args.kwargs["files"]
        assert "xml" in files
        fname, content, ctype = files["xml"]
        assert ctype == "application/xml"
        assert content == self.FIRMADO

    @patch("ecf_dgii_client.client.httpx.post")
    def test_anular_rechazo_dgii(self, mock_post):
        mock_post.return_value = _mock_response(400, {
            "rnc": "101234567",
            "codigo": 2,
            "nombre": "",
            "mensajes": [{"valor": "Rango fuera de la secuencia autorizada"}],
        })

        with pytest.raises(ECFRejectionError, match="Rango fuera"):
            anular_ecf(self.FIRMADO, "test-token")

    @patch("ecf_dgii_client.client.httpx.post")
    def test_anular_usa_ambiente(self, mock_post):
        mock_post.return_value = _mock_response(200, {"codigo": 1, "mensajes": []})

        anular_ecf(self.FIRMADO, "token", ambiente=3)

        url = mock_post.call_args.args[0]
        assert url == "https://ecf.dgii.gov.do/ecf/anulacionrangos/api/operaciones/anularrango"

    @patch("ecf_dgii_client.client.httpx.post")
    def test_anular_error_http(self, mock_post):
        mock_post.return_value = _mock_response(500, json_data=None, content_type="text/plain")

        with pytest.raises(TemporaryDGIIError, match="HTTP 500"):
            anular_ecf(self.FIRMADO, "test-token")

    @patch("ecf_dgii_client.client.httpx.post")
    def test_anular_rate_limited(self, mock_post):
        resp = _mock_response(429, json_data=None, content_type="text/plain")
        resp.headers = {"content-type": "text/plain", "Retry-After": "2"}
        mock_post.return_value = resp

        with pytest.raises(TemporaryDGIIError, match="429"):
            anular_ecf(self.FIRMADO, "test-token")


class TestSubmitARECF:
    """Tests para submit_arecf()."""

    ARECF = b"<ARECF><DetalleAcusedeRecibo/></ARECF>"

    @patch("ecf_dgii_client.client.httpx.post")
    def test_envia_via_emisor_receptor_testecf(self, mock_post):
        mock_post.return_value = _mock_response(200, {"estado": "ok"})

        result = submit_arecf(self.ARECF, "test-token", ambiente=1)

        assert result["estado"] == "ok"
        call_args = mock_post.call_args
        url = call_args.args[0]
        assert url == "https://ecf.dgii.gov.do/testecf/emisorreceptor/fe/recepcion/api/ecf"
        assert "Bearer test-token" in call_args.kwargs["headers"]["Authorization"]
        files = call_args.kwargs["files"]
        fname, content, ctype = files["xml"]
        assert ctype == "application/xml"
        assert content == self.ARECF

    @patch("ecf_dgii_client.client.httpx.post")
    def test_envia_con_url_receptor(self, mock_post):
        mock_post.return_value = _mock_response(200, {"estado": "ok"})

        submit_arecf(
            self.ARECF, "test-token", ambiente=3,
            url_receptor="https://emisor.com/recepcion",
        )

        url = mock_post.call_args.args[0]
        assert url == "https://emisor.com/recepcion/fe/recepcion/api/ecf"

    @patch("ecf_dgii_client.client.httpx.post")
    def test_fuera_de_testecf_exige_url(self, mock_post):
        with pytest.raises(ECFSubmitError, match="url_receptor"):
            submit_arecf(self.ARECF, "test-token", ambiente=3)

    @patch("ecf_dgii_client.client.httpx.post")
    def test_rechazo_emisor(self, mock_post):
        mock_post.return_value = _mock_response(400, {
            "codigo": 2, "estado": "rechazado",
            "mensajes": [{"valor": "Firma inválida"}],
        })

        with pytest.raises(ECFRejectionError, match="Firma"):
            submit_arecf(self.ARECF, "test-token")

    @patch("ecf_dgii_client.client.httpx.post")
    def test_error_http(self, mock_post):
        mock_post.return_value = _mock_response(500, json_data=None, content_type="text/plain")

        with pytest.raises(TemporaryDGIIError, match="HTTP 500"):
            submit_arecf(self.ARECF, "test-token")

    @patch("ecf_dgii_client.client.httpx.post")
    def test_respuesta_xml(self, mock_post):
        mock_post.return_value = _mock_response(
            200, xml_data="<Respuesta><estado>ok</estado></Respuesta>",
            content_type="application/xml",
        )

        result = submit_arecf(self.ARECF, "test-token")

        assert result["estado"] == "ok"


class TestSubmitACECF:
    """Tests para submit_acecf() — aprobación comercial del receptor."""

    ACECF = b"<ACECF/>"

    @patch("ecf_dgii_client.client.httpx.post")
    def test_usa_url_aceptacion(self, mock_post):
        mock_post.return_value = _mock_response(200, {"estado": "aceptado", "mensaje": "ok"})

        submit_acecf(
            self.ACECF, "test-token", ambiente=3,
            url_aceptacion="https://emisor.com/aprobacion",
        )

        url = mock_post.call_args.args[0]
        assert url == "https://emisor.com/aprobacion/fe/aprobacioncomercial/api/ecf"

    @patch("ecf_dgii_client.client.httpx.post")
    def test_fuera_de_testecf_exige_url_aceptacion(self, mock_post):
        with pytest.raises(ECFSubmitError, match="url_aceptacion"):
            submit_acecf(self.ACECF, "test-token", ambiente=3)

    @patch("ecf_dgii_client.client.httpx.post")
    def test_testecf_sin_url_usa_emisor_receptor(self, mock_post):
        mock_post.return_value = _mock_response(200, {"estado": "aceptado", "mensaje": "ok"})

        submit_acecf(self.ACECF, "test-token", ambiente=1)

        url = mock_post.call_args.args[0]
        assert url == "https://ecf.dgii.gov.do/testecf/emisorreceptor/api/emision/envioaprobacioncomercial"


class TestRechazoRecuperable:
    """ESCAFO 64 / EsRetry=1 → RecoverableError (corregible, no reintentable)."""

    @patch("ecf_dgii_client.client.httpx.post")
    def test_error_datos_escaFo_64(self, mock_post):
        mock_post.return_value = _mock_response(400, {
            "trackId": "",
            "codigo": 1,
            "estado": "RECHAZADO",
            "escaFo": "RECHAZADO",
            "mensajes": [{"codigo": 64, "valor": "Error de datos: el e-CF puede corregirse y reenviarse"}],
        })

        with pytest.raises(RecoverableError) as exc_info:
            submit_ecf(b"<ECF/>", "test-token")

        err = exc_info.value
        assert err.dgii_code == 64
        assert err.es_retry is True
        assert isinstance(err, ECFRejectionError)

    @patch("ecf_dgii_client.client.httpx.post")
    def test_es_retry_1(self, mock_post):
        mock_post.return_value = _mock_response(400, {
            "trackId": "",
            "codigo": 1,
            "estado": "RECHAZADO",
            "EsRetry": 1,
            "mensajes": [{"codigo": 9, "valor": "Datos incorrectos"}],
        })

        with pytest.raises(RecoverableError):
            submit_ecf(b"<ECF/>", "test-token")

    @patch("ecf_dgii_client.client.httpx.post")
    def test_rechazo_permanente_no_es_recoverable(self, mock_post):
        mock_post.return_value = _mock_response(400, {
            "codigo": 2, "estado": "rechazado",
            "mensajes": [{"codigo": 1, "valor": "Firma inválida"}],
        })

        with pytest.raises(ECFRejectionError) as exc_info:
            submit_ecf(b"<ECF/>", "test-token")
        assert not isinstance(exc_info.value, RecoverableError)

    def test_recoverable_no_es_reintentable(self):
        err = RecoverableError("datos corregibles", status_code=400, dgii_code=64)
        assert is_retryable(err) is False
