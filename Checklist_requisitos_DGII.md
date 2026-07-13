Parte 1 — Requisitos administrativos ante la DGII (antes de tocar código)
Según la documentación oficial, necesitas tener esto resuelto antes de poder siquiera enviar el primer documento de prueba:

 RNC de Auron Software EIRL (o el RNC del contribuyente que vaya a certificarse — confirma si es tu empresa o el RNC del cliente final, como D'Yiya) activo y al día con obligaciones tributarias
 Clave de acceso a la Oficina Virtual (OFV) de la DGII
 Formulario FI-GDF-016 ("Solicitud para ser Emisor Electrónico") completado y aprobado — esto te da usuario/clave al Portal de Certificación FE
 Certificado Digital para Procesos Tributarios, emitido por una entidad certificadora autorizada por INDOTEL (el PSC que estás esperando)
 Definidas las 3 URLs que la DGII te va a pedir en el formulario de postulación: URL Recepción (para recibir e-CF de otros como receptor), URL Aprobación (para aprobaciones/rechazos comerciales), URL Autenticación — estas deben ser endpoints reales, accesibles públicamente, no localhost

El último punto es importante y probablemente no está resuelto todavía — necesitas tener auron-ecf-engine desplegado en un dominio real y accesible antes de poder completar la postulación, no solo corriendo en tu máquina.
Parte 2 — Checklist técnico, ligado directamente a los 3 bloques que auditamos
Bloque 1 — Firma (antes de generar el set de 25 documentos):

 Firma verificada con herramienta externa real (xmlsec1 --verify o equivalente) usando el certificado PSC real, no uno de prueba
 Confirmado que el hack de orden alfabético de xmlns sigue produciendo un DigestValue válido con el certificado real (los certificados de distintas entidades certificadoras pueden variar en estructura)

Bloque 2 — Builder XML:

 Los 4 tipos (31, 32, 33, 34) validan contra el XSD vigente actual descargado directo del portal DGII (no una copia vieja guardada en tu repo — confirma la fecha/versión)
 Casos especiales cubiertos: notas de crédito/débito con referencia correcta a la factura original (uno de los "errores más comunes" que menciona la documentación)
 Catálogo de bienes/servicios actualizado — la DGII rechaza comprobantes con códigos desactualizados

Bloque 3 — Cliente HTTP DGII:

 Endpoint base cambiado de hardcoded a configurable (ya lo identificamos como hallazgo "Medium" — necesitas poder apuntar a testecf primero y a producción después sin tocar código)
 Probado contra ecf.dgii.gov.do/testecf real, no solo mocks — este es el paso que falta por completo según la auditoría

Parte 3 — Secuencia recomendada cuando llegue el certificado

Primero, un solo documento de cada tipo (4 en total, no los 25 completos) contra testecf, para validar que el pipeline completo (firmar → construir → enviar → recibir respuesta) funciona de punta a punta
Corrige lo que falle en esa ronda pequeña
Recién ahí, genera el set completo de 25 documentos que pide la DGII para la certificación formal
En paralelo, cierra los 3 críticos de seguridad (RBAC, tenant isolation, webhook secret) — no bloquean la DGII pero si D'Yiya va a ser tu primer cliente real, no querrás tenerlos abiertos cuando conectes datos reales de facturación