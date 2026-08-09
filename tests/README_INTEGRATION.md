# Tests de Integración contra la DGII (Testecf)

Los tests marcados con `@pytest.mark.integration` requieren **acceso a red**
y **un certificado real** de una PSC autorizada en el ambiente de
pre-certificación de la DGII. **NO corren en CI automático**; se ejecutan
manualmente cuando se dispone del certificado.

## Pre-requisitos

1. **Certificado .p12** de una PSC autorizada para el ambiente Testecf.
   Es el mismo certificado que se usa para autenticarse en
   `https://ecf.dgii.gov.do/testecf`. NO es el `test_certificate.p12`
   autofirmado de `tests/fixtures/` (la DGII lo rechaza).

2. **Variables de entorno**:

   | Variable | Descripción |
   |----------|-------------|
   | `ECF_TEST_P12_PATH` | Ruta absoluta al archivo `.p12` del certificado real |
   | `ECF_TEST_P12_PASSWORD` | Contraseña del `.p12` |

   Sin estas variables, el test se **salta automáticamente**
   (`@pytest.mark.skipif`). Esto garantiza que CI corre sin fallar cuando
   no hay certificado.

## Cómo correr el test

```bash
export ECF_TEST_P12_PATH=/ruta/al/certificado.p12
export ECF_TEST_P12_PASSWORD=password_del_p12
pytest tests/test_integration_ecf_submit.py -v -s
```

- `-s` es importante: muestra el `print` de diagnóstico si la DGII rechaza
  algún paso.
- El flag `-m integration` es opcional aquí; el archivo ya está marcado.
  Si se corre la suite completa, los tests de integración quedan fuera por
  defecto (`-m "not integration"`).

## Qué verifica

El test `test_flujo_completo_submit_y_consulta_no_rechazado` ejecuta el
flujo completo contra Testecf:

1. `get_access_token()` contra `TESTECF_BASE`.
2. Construye un **e-CF tipo 32** mínimo válido (Factura de Consumo).
3. Lo firma con `sign_ecf()`.
4. Lo envía con `submit_ecf()` y obtiene el `trackId`.
5. Consulta el resultado con `query_result_by_trackid()`.
6. **Afirma que el estado NO es `RECHAZADO`.**

Si cualquier paso falla con un error de la DGII (no de red), el test
imprime el **mensaje exacto de la DGII** como `[DIAGNÓSTICO DGII] ...`
para facilitar la corrección.

## Frecuencia recomendada

- **Una vez por semana**, en forma manual, para detectar tempranamente
  cambios de contrato en Testecf.
- **Antes de cada release a producción**, como parte del checklist de
  salida (verifica que el certificado, la firma y el pipeline de envío
  sigan operando contra el ambiente real).

> Nota: este test **consume una secuencia de e-NCF** en el ambiente
> Testecf cada vez que se ejecuta. En Testecf las secuencias son
> ilimitadas y de prueba, por lo que no hay costo ni riesgo.
